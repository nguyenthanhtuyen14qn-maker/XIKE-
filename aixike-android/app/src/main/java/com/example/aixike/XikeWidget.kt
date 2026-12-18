package com.example.aixike

import android.app.Activity
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.util.TypedValue
import android.view.View
import android.widget.RemoteViews
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URI
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import kotlin.math.abs

// 📱 Widget màn hình chính: giá vàng MT5, Kết quả XIKE, số lệnh đang mở và lãi/lỗ, bậc Nhật Ký gấp thếp, cập nhật mỗi giây khi màn hình sáng.
// Số liệu lấy từ cầu nối VPS (GET /widget). Vòng hỏi mỗi giây chạy trong AlertService (dịch vụ chạy ngầm của app),
// màn hình tắt thì ngừng hỏi. Địa chỉ VPS và token do trang AI Cloud gửi qua link aixike://widget (MainActivity chuyển tới).
// Giao diện: res/layout/xike_widget.xml (lõi vòng tròn xoay như màn Hệ thống), res/xml/xike_widget_info.xml,
// res/drawable/xike_widget_bg.xml, xike_widget_logo.xml, xike_core_base.xml, xike_ring_*.xml, xike_spin_*.xml
private const val W_PREFS = "xike_widget"
private const val C_UP = "#00F0A0"
private const val C_DOWN = "#FF3D6E"
private const val C_TEXT = "#E4F8FF"
private const val C_MUTED = "#86A7BA"
private const val C_GOLD = "#FFC857"
private const val C_CYAN = "#2EE6FF"
private const val C_DIM = "#14304A"              // vạch tắt của thanh sức mạnh

class XikeWidget : AppWidgetProvider() {

    companion object {
        // Số liệu mới nhất giữ trong bộ nhớ, ghi xuống máy 1 phút một lần cho đỡ hao bộ nhớ
        @Volatile private var last: JSONObject? = null
        @Volatile private var lastAt = 0L          // lúc nhận số liệu (giờ điện thoại, mili giây)
        @Volatile private var lastErr = ""
        @Volatile private var savedAt = 0L

        private fun prefs(ctx: Context) = ctx.getSharedPreferences(W_PREFS, Context.MODE_PRIVATE)

        fun ids(ctx: Context): IntArray = try {
            AppWidgetManager.getInstance(ctx).getAppWidgetIds(ComponentName(ctx, XikeWidget::class.java))
        } catch (e: Exception) {
            IntArray(0)
        }

        // Có widget trên màn hình chính và đã biết địa chỉ VPS: dịch vụ chạy ngầm cần hỏi số liệu
        fun active(ctx: Context): Boolean = ids(ctx).isNotEmpty() && !prefs(ctx).getString("base", "").isNullOrEmpty()

        private fun baseOk(b: String) = b.startsWith("https://") || b.startsWith("http://127.0.0.1") || b.startsWith("http://localhost")

        // Trang gọi aixike://widget?base=...&token=...&hide=0|1 ; base rỗng = ngắt. Trả số widget đang đặt trên màn hình chính.
        fun configure(act: Activity, base: String, token: String, hide: Boolean): Int {
            val b = base.trim().trimEnd('/')
            val ok = baseOk(b) && token.length in 24..200
            val p = prefs(act)
            val changed = p.getString("base", "") != (if (ok) b else "") || p.getString("token", "") != (if (ok) token else "")
            p.edit().apply {
                if (ok) {
                    putString("base", b)
                    putString("token", token)
                } else {
                    remove("base")
                    remove("token")
                }
                putBoolean("hide", hide)
                if (changed) {
                    remove("last")
                    remove("at")
                }
            }.apply()
            if (changed) {
                last = null
                lastAt = 0
                lastErr = ""
            }
            render(act)
            AlertService.start(act)
            return ids(act).size
        }

        // Tin "dia chi VPS moi" trong kênh cảnh báo (khoi_dong.ps1 ký bằng token): chữ ký đúng thì widget đổi sang địa chỉ mới
        fun newAddress(ctx: Context, message: String) {
            try {
                val p = prefs(ctx)
                val token = p.getString("token", "") ?: ""
                if (token.isEmpty()) return
                val lines = message.lines().map { it.trim() }
                val url = lines.firstOrNull() ?: return
                val sig = lines.firstOrNull { it.startsWith("xike-sig:") }?.removePrefix("xike-sig:")?.lowercase() ?: return
                val b = url.trimEnd('/')
                if (!b.startsWith("https://")) return
                val mac = Mac.getInstance("HmacSHA256")
                mac.init(SecretKeySpec(token.toByteArray(Charsets.UTF_8), "HmacSHA256"))
                val hex = mac.doFinal(url.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it.toInt() and 0xff) }
                if (hex != sig) return                  // chữ ký sai: không phải VPS của mình
                p.edit().putString("base", b).apply()
                lastErr = ""
            } catch (e: Exception) {
                // tin lạ: bỏ qua
            }
        }

        // Hỏi VPS một lần (chỉ gọi từ luồng nền của AlertService). Trả true khi lấy được số liệu.
        fun poll(ctx: Context): Boolean {
            val p = prefs(ctx)
            val base = p.getString("base", "") ?: ""
            val token = p.getString("token", "") ?: ""
            if (base.isEmpty()) return false
            var ok = false
            try {
                val c = URI("$base/widget").toURL().openConnection() as HttpURLConnection
                c.connectTimeout = 5000
                c.readTimeout = 5000
                c.useCaches = false
                c.setRequestProperty("X-Token", token)
                c.setRequestProperty("Accept", "application/json")
                val code = c.responseCode
                val stream = if (code in 200..299) c.inputStream else c.errorStream
                val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""   // đọc hết để dùng lại kết nối
                val j = try { JSONObject(text) } catch (e: Exception) { null }
                if (code == 200 && j != null && j.optBoolean("ok")) {
                    last = j
                    lastAt = System.currentTimeMillis()
                    lastErr = ""
                    ok = true
                } else {
                    lastErr = when (code) {
                        401 -> "Sai token VPS: mở app XIKE kiểm tra kết nối"
                        404, 501 -> "Cầu nối VPS bản cũ: chạy lại cai_dat.ps1"
                        else -> j?.optString("error")?.takeIf { it.isNotEmpty() } ?: "VPS lỗi $code"
                    }
                }
            } catch (e: Exception) {
                lastErr = "Mất kết nối VPS, đang thử lại"
            }
            val now = System.currentTimeMillis()
            if (ok && now - savedAt > 60_000) {
                savedAt = now
                prefs(ctx).edit().putString("last", last.toString()).putLong("at", lastAt).apply()
            }
            render(ctx)
            return ok
        }

        private fun num(x: Double, dg: Int): String =
            if (x.isNaN()) "—" else String.format(Locale.US, "%,." + dg + "f", x).replace(',', ' ')

        private fun signed(x: Double, dg: Int): String = (if (x > 0) "+" else if (x < 0) "−" else "") + num(abs(x), dg)

        private val BARS = intArrayOf(R.id.wB0, R.id.wB1, R.id.wB2, R.id.wB3, R.id.wB4, R.id.wB5, R.id.wB6, R.id.wB7, R.id.wB8, R.id.wB9)
        private val VERDICTS = intArrayOf(R.id.wVdUp, R.id.wVdDown, R.id.wVdFlat)

        // Kết quả XIKE: hiện một trong ba chữ (xanh / đỏ / vàng), mỗi chữ phát sáng đúng màu của nó
        private fun verdict(v: RemoteViews, dir: Int, text: String) {
            val show = if (dir > 0) R.id.wVdUp else if (dir < 0) R.id.wVdDown else R.id.wVdFlat
            for (id in VERDICTS) v.setViewVisibility(id, if (id == show) View.VISIBLE else View.GONE)
            v.setTextViewText(show, text)
        }

        // Đồng thuận nhiều khung: "H1 MUA ✓  H4 BÁN ✗" (ĐN = đứng ngoài), mỗi chữ đúng màu; VPS bản cũ không gửi htf thì ẩn
        private fun htfLine(v: RemoteViews, vd: JSONObject?, f: Int) {
            val arr = vd?.optJSONArray("htf")
            if (arr == null || arr.length() == 0) {
                v.setViewVisibility(R.id.wHtf, View.GONE)
                return
            }
            val sb = SpannableStringBuilder()
            fun add(t: String, c: String) = sb.append(t, ForegroundColorSpan(Color.parseColor(c)), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            add("KHUNG LỚN ", C_MUTED)
            for (k in 0 until arr.length()) {
                val h = arr.optJSONObject(k) ?: continue
                val d = if (h.isNull("d")) null else h.optInt("d")
                val w = when {
                    d == null -> "…"
                    d > 0 -> "MUA"
                    d < 0 -> "BÁN"
                    else -> "ĐN"                      // đứng ngoài: viết gọn để dòng luôn đủ chỗ cho cả H1 và H4
                }
                val mark = if (f != 0 && d != null) (if (d == f) " ✓" else if (d == -f) " ✗" else "") else ""
                if (k > 0) add("  ", C_MUTED)
                add(h.optString("tf") + " ", C_TEXT)
                add(w + mark, if (d == null || d == 0) C_GOLD else if (d > 0) C_UP else C_DOWN)
            }
            v.setTextViewText(R.id.wHtf, sb)
            v.setViewVisibility(R.id.wHtf, View.VISIBLE)
        }

        // 📓 Bậc Nhật Ký gấp thếp (VPS gửi "nk" khi app đã gửi Nhật Ký lên VPS): "BẬC 3 · $1 033 · còn $567"; ẩn số tiền khi bật ẩn số dư
        private fun nkLine(v: RemoteViews, nk: JSONObject?, hide: Boolean) {
            if (nk == null || nk.optInt("t") < 1) {
                v.setViewVisibility(R.id.wNk, View.GONE)
                return
            }
            val sb = SpannableStringBuilder()
            fun add(t: String, c: String) = sb.append(t, ForegroundColorSpan(Color.parseColor(c)), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            val t = nk.optInt("t")
            add("BẬC ", C_MUTED)
            add(t.toString(), C_GOLD)
            if (hide) {
                add(" · ••••", C_MUTED)
            } else {
                add(" · $" + num(nk.optDouble("real", Double.NaN), 0), C_TEXT)
                val need = nk.optDouble("need", 0.0)
                if (t >= 10 || nk.isNull("next")) add(" · bậc cuối", C_GOLD)
                else if (need <= 0.0) add(" · đủ lên B" + (t + 1), C_UP)
                else add(" · còn $" + num(need, 0), C_CYAN)
            }
            v.setTextViewText(R.id.wNk, sb)
            v.setViewVisibility(R.id.wNk, View.VISIBLE)
        }

        // Thanh sức mạnh xu hướng 10 vạch: lit vạch sáng màu color, còn lại tối
        private fun bars(v: RemoteViews, lit: Int, color: String) {
            for (i in BARS.indices) v.setInt(BARS[i], "setBackgroundColor", Color.parseColor(if (i < lit) color else C_DIM))
        }

        // Vẽ lại mọi widget XIKE trên màn hình chính từ số liệu mới nhất
        fun render(ctx: Context) {
            val ids = ids(ctx)
            if (ids.isEmpty()) return
            val p = prefs(ctx)
            if (last == null) {                          // app vừa chạy lại: lấy số liệu đã lưu
                val s = p.getString("last", null)
                if (s != null) {
                    try {
                        last = JSONObject(s)
                        lastAt = p.getLong("at", 0)
                    } catch (e: Exception) { }
                }
            }
            val v = RemoteViews(ctx.packageName, R.layout.xike_widget)
            val open = PendingIntent.getActivity(
                ctx, 3, Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
            v.setOnClickPendingIntent(R.id.wRoot, open)
            val base = p.getString("base", "") ?: ""
            val hide = p.getBoolean("hide", false)
            val j = last
            val now = System.currentTimeMillis()
            var state = ""
            v.setTextViewText(R.id.wVdLbl, "KẾT QUẢ")
            if (base.isEmpty() || j == null) {
                v.setTextViewText(R.id.wPrice, "—")
                v.setTextViewText(R.id.wChg, "")
                v.setTextViewText(R.id.wTime, "--:--:--")
                v.setTextViewText(R.id.wLive, "")
                verdict(v, 0, "—")
                v.setTextViewText(R.id.wVdPct, "")
                bars(v, 0, C_CYAN)
                htfLine(v, null, 0)
                v.setTextViewText(R.id.wPos, "")
                nkLine(v, null, hide)
                state = if (base.isEmpty()) "Mở app XIKE → Cài đặt → 🏦 Tài khoản để kết nối VPS" else lastErr.ifEmpty { "Đang kết nối VPS…" }
            } else {
                val dg = j.optInt("dg", 2).coerceIn(0, 5)
                val bid = j.optDouble("b", Double.NaN)
                val fresh = now - lastAt < 6000 && lastErr.isEmpty()
                val open1 = j.optBoolean("mk", true)
                v.setTextViewText(R.id.wSym, j.optString("sym", "XAUUSD"))
                // Trong lõi xoay: giá 2 số lẻ, không dấu cách (giống "3794.64" ở màn Hệ thống)
                v.setTextViewText(R.id.wPrice, if (bid.isNaN()) "—" else String.format(Locale.US, "%.2f", bid))
                v.setTextColor(R.id.wPrice, Color.parseColor(if (fresh) "#FFFFFF" else C_MUTED))
                val o = j.optDouble("o", Double.NaN)
                if (o > 0 && !bid.isNaN()) {
                    val d = bid - o
                    v.setTextViewText(R.id.wChg, (if (d >= 0) "▲ " else "▼ ") + signed(d, 2) + "  " + signed(d / o * 100, 2) + "%")
                    v.setTextColor(R.id.wChg, Color.parseColor(if (d >= 0) C_UP else C_DOWN))
                } else {
                    v.setTextViewText(R.id.wChg, "")
                }
                val vd = j.optJSONObject("vd")
                if (vd == null) {
                    verdict(v, 0, "CHƯA ĐỦ NẾN")
                    v.setTextViewText(R.id.wVdPct, "")
                    bars(v, 0, C_CYAN)
                    htfLine(v, null, 0)
                } else {
                    val f = vd.optInt("final")
                    val pct = if (vd.isNull("pct")) -1 else vd.optInt("pct").coerceIn(0, 100)
                    val strong = f != 0 && vd.optBoolean("strong")
                    v.setTextViewText(R.id.wVdLbl, "KẾT QUẢ " + vd.optString("tf", "M15"))
                    verdict(v, f, (if (f > 0) "MUA" else if (f < 0) "BÁN" else "ĐỨNG NGOÀI") + (if (strong) " MẠNH" else ""))
                    val why = vd.optString("stand")
                    if (f == 0 && why.isNotEmpty()) {
                        v.setTextViewText(R.id.wVdPct, why)
                        v.setTextViewTextSize(R.id.wVdPct, TypedValue.COMPLEX_UNIT_SP, 11f)
                        v.setTextColor(R.id.wVdPct, Color.parseColor(C_MUTED))
                    } else {
                        v.setTextViewText(R.id.wVdPct, if (pct >= 0) "$pct%" else "")
                        v.setTextViewTextSize(R.id.wVdPct, TypedValue.COMPLEX_UNIT_SP, 15f)
                        v.setTextColor(R.id.wVdPct, Color.parseColor(C_TEXT))
                    }
                    htfLine(v, vd, f)
                    val lit = if (pct < 0) 0 else maxOf(1, (pct + 5) / 10)
                    bars(v, lit, if (f > 0) C_UP else if (f < 0) C_DOWN else if (vd.optInt("trend") != 0) C_GOLD else C_CYAN)
                }
                nkLine(v, j.optJSONObject("nk"), hide)
                val n = j.optInt("n")
                val pl = j.optDouble("pl", 0.0)
                if (n == 0) {
                    v.setTextViewText(R.id.wPos, "Không có")
                    v.setTextColor(R.id.wPos, Color.parseColor(C_MUTED))
                } else {
                    v.setTextViewText(R.id.wPos, "$n lệnh · " + (if (hide) "••••" else signed(pl, 2) + " " + j.optString("cur", "USD")))
                    v.setTextColor(R.id.wPos, Color.parseColor(if (hide) C_TEXT else if (pl >= 0) C_UP else C_DOWN))
                }
                v.setTextViewText(R.id.wTime, SimpleDateFormat("HH:mm:ss", Locale.US).format(Date(lastAt)))
                v.setTextColor(R.id.wTime, Color.parseColor(if (fresh) C_CYAN else C_MUTED))
                v.setTextViewText(R.id.wLive, if (!fresh) "○ CHỜ" else if (open1) "● LIVE" else "● NGHỈ")
                v.setTextColor(R.id.wLive, Color.parseColor(if (!fresh) C_MUTED else if (open1) C_UP else C_GOLD))
                if (lastErr.isNotEmpty()) state = lastErr
            }
            v.setTextViewText(R.id.wState, state)
            v.setViewVisibility(R.id.wState, if (state.isEmpty()) View.GONE else View.VISIBLE)
            try {
                AppWidgetManager.getInstance(ctx).updateAppWidget(ids, v)
            } catch (e: Exception) {
                // màn hình chính đang bận: lần sau vẽ lại
            }
        }
    }

    override fun onUpdate(context: Context, appWidgetManager: AppWidgetManager, appWidgetIds: IntArray) {
        render(context)
        AlertService.start(context)                     // app đang tắt hẳn thì Android có thể chưa cho chạy: mở app XIKE một lần
    }

    override fun onEnabled(context: Context) {
        AlertService.start(context)
    }
}
