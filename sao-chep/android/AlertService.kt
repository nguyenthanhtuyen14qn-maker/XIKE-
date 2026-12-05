package com.example.aixike

import android.Manifest
import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

// Cảnh báo XIKE hiện thẳng trên màn hình điện thoại, kể cả khi app đang tắt.
// VPS (canh_bao.py) gửi cảnh báo vào kênh ntfy; dịch vụ này giữ một kết nối tới kênh đó
// và hiện thông báo hệ thống cho mỗi tin mới. Không cần cài app ntfy.
// 📱 Dịch vụ này cũng cập nhật widget màn hình chính mỗi giây khi màn hình sáng (XikeWidget.kt),
// kể cả khi tắt cảnh báo: chạy khi bật cảnh báo HOẶC có widget XIKE trên màn hình chính.
private const val PREFS = "xike_alerts"
private const val CH_ALERT = "xike_alert"
private const val CH_SERVICE = "xike_service"
private const val ID_SERVICE = 7101
private const val FGS_REMOTE_MESSAGING = 512   // ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING
private const val REQ_NOTIFY = 4103

class AlertService : Service() {

    companion object {
        // Trang gọi aixike://alerts?on=1&topic=...&server=... (MainActivity chuyển tới đây)
        fun configure(act: Activity, on: Boolean, topic: String, server: String) {
            val okTopic = Regex("^[A-Za-z0-9_-]{1,64}$").matches(topic)
            val okServer = server.startsWith("https://")
            val enable = on && okTopic && okServer
            val p = act.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val changed = p.getString("topic", "") != topic || p.getString("server", "") != server.trimEnd('/')
            p.edit().apply {
                putBoolean("on", enable)
                if (okTopic) putString("topic", topic)
                if (okServer) putString("server", server.trimEnd('/'))
                if (changed) remove("since")             // đổi kênh: không lấy tin cũ của kênh mới
            }.apply()
            if (enable) {
                if (Build.VERSION.SDK_INT >= 33 &&
                    act.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                ) {
                    act.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFY)
                }
            }
            act.stopService(Intent(act, AlertService::class.java))   // chạy lại với kênh mới (tắt cảnh báo mà còn widget thì vẫn chạy)
            start(act)
        }

        // Gọi khi mở app, khi điện thoại khởi động lại, khi cài bản app mới
        fun start(ctx: Context) {
            val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            if (!p.getBoolean("on", false) && !XikeWidget.active(ctx)) return
            try {
                val i = Intent(ctx, AlertService::class.java)
                if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
            } catch (e: Exception) {
                // Android không cho chạy lúc này: lần mở app sau sẽ chạy lại
            }
        }
    }

    @Volatile
    private var running = false
    private var worker: Thread? = null
    private var wWorker: Thread? = null              // 📱 luồng cập nhật widget mỗi giây

    @Volatile
    private var conn: HttpURLConnection? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        createChannels()
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        val alertsOn = getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("on", false)
        val n = Notification.Builder(this, CH_SERVICE)
            .setSmallIcon(android.R.drawable.stat_notify_sync_noanim)
            .setContentTitle(if (alertsOn) "XIKE đang theo dõi cảnh báo" else "XIKE đang cập nhật widget")
            .setContentText(if (alertsOn) "Giá chạm mức, tín hiệu chỉ báo, lệnh mở/đóng" else "Giá vàng và lệnh đang mở trên màn hình chính")
            .setContentIntent(open)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 34) startForeground(ID_SERVICE, n, FGS_REMOTE_MESSAGING)
        else startForeground(ID_SERVICE, n)

        running = true
        if (worker?.isAlive != true) {
            worker = Thread({ loop() }, "xike-alerts").also { it.start() }
        }
        if (wWorker?.isAlive != true) {
            wWorker = Thread({ widgetLoop() }, "xike-widget").also { it.start() }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        try { conn?.disconnect() } catch (e: Exception) { }
        worker?.interrupt()
        wWorker?.interrupt()
        super.onDestroy()
    }

    private fun createChannels() {
        val nm = getSystemService(NotificationManager::class.java)
        // Kênh cảnh báo: mức cao nhất để hiện nổi trên màn hình, có tiếng và rung
        val alert = NotificationChannel(CH_ALERT, "Cảnh báo XIKE", NotificationManager.IMPORTANCE_HIGH)
        alert.description = "Giá chạm mức, tín hiệu chỉ báo, lệnh mở/đóng"
        alert.enableVibration(true)
        nm?.createNotificationChannel(alert)
        val svc = NotificationChannel(CH_SERVICE, "XIKE chạy ngầm", NotificationManager.IMPORTANCE_MIN)
        svc.description = "Thông báo cố định khi XIKE đang theo dõi cảnh báo"
        nm?.createNotificationChannel(svc)
    }

    // Giữ một kết nối tới https://<máy chủ>/<kênh>/json; ntfy gửi từng tin một dòng JSON.
    // Mất mạng thì tự nối lại; nhờ "since" nên không bỏ sót tin trong lúc mất mạng.
    private fun loop() {
        var wait = 2000L
        while (running) {
            val p = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val topic = p.getString("topic", "") ?: ""
            val server = p.getString("server", "https://ntfy.sh") ?: "https://ntfy.sh"
            if (!p.getBoolean("on", false) || topic.isEmpty()) return     // tắt cảnh báo: luồng widget tự dừng dịch vụ khi hết việc
            val since = p.getString("since", "") ?: ""
            try {
                val url = URL("$server/$topic/json" + if (since.isNotEmpty()) "?since=$since" else "")
                val c = url.openConnection() as HttpURLConnection
                c.connectTimeout = 15000
                c.readTimeout = 120000          // ntfy gửi tin giữ kết nối khoảng 45 giây một lần
                conn = c
                c.inputStream.bufferedReader(Charsets.UTF_8).use { r ->
                    wait = 2000L
                    while (running) {
                        val line = r.readLine() ?: break
                        if (line.isBlank()) continue
                        val m = try { JSONObject(line) } catch (e: Exception) { continue }
                        if (m.optString("event") != "message") continue
                        p.edit().putString("since", m.optString("id")).apply()
                        show(m)
                    }
                }
            } catch (e: Exception) {
                // mất mạng hoặc máy chủ đóng kết nối: chờ rồi nối lại
            } finally {
                try { conn?.disconnect() } catch (e: Exception) { }
                conn = null
            }
            if (!running) break
            try { Thread.sleep(wait) } catch (e: InterruptedException) { break }
            wait = minOf(wait * 2, 60000L)
        }
    }

    // 📱 Widget: hỏi VPS mỗi giây khi màn hình sáng và có widget XIKE trên màn hình chính; màn hình tắt thì nghỉ.
    // Không còn widget và đã tắt cảnh báo: dừng dịch vụ.
    private fun widgetLoop() {
        var fails = 0
        var idle = 0
        while (running) {
            if (!XikeWidget.active(this)) {
                if (!getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("on", false)) {
                    if (++idle >= 3) { stopSelf(); return }
                } else {
                    idle = 0
                }
                if (!nap(5000)) return
                continue
            }
            idle = 0
            val pm = getSystemService(PowerManager::class.java)
            if (pm != null && !pm.isInteractive) {
                if (!nap(1500)) return
                continue
            }
            val t0 = SystemClock.elapsedRealtime()
            val ok = XikeWidget.poll(this)
            fails = if (ok) 0 else fails + 1
            val wait = if (ok) 1000L - (SystemClock.elapsedRealtime() - t0) else minOf(2000L * fails, 15000L)
            if (!nap(maxOf(wait, 100L))) return
        }
    }

    private fun nap(ms: Long): Boolean = try {
        Thread.sleep(ms)
        running
    } catch (e: InterruptedException) {
        false
    }

    private fun show(m: JSONObject) {
        var title = m.optString("title").ifEmpty { "XIKE" }
        var text = m.optString("message")
        // Tin địa chỉ VPS mới: chỉ hiện địa chỉ, bỏ dòng chữ ký
        if (title.contains("dia chi VPS moi")) {
            XikeWidget.newAddress(this, text)            // 📱 widget đổi sang địa chỉ mới nếu chữ ký đúng
            title = "XIKE: địa chỉ VPS mới"
            text = text.lineSequence().firstOrNull() ?: text
        }
        val open = PendingIntent.getActivity(
            this, 1, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE
        )
        val n = Notification.Builder(this, CH_ALERT)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setWhen(m.optLong("time", System.currentTimeMillis() / 1000) * 1000)
            .setShowWhen(true)
            .setAutoCancel(true)
            .setContentIntent(open)
            .setCategory(Notification.CATEGORY_EVENT)
            .build()
        try {
            getSystemService(NotificationManager::class.java)?.notify(m.optString("id").hashCode(), n)
        } catch (e: SecurityException) {
            // Chưa cho phép thông báo (Android 13+): bỏ qua tin này
        }
    }
}

// Điện thoại khởi động lại hoặc vừa cài bản app mới: chạy lại dịch vụ cảnh báo nếu đang bật
class AlertBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) {
            AlertService.start(context)
        }
    }
}
