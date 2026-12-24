package com.example.aixike

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.LayerDrawable
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.util.TypedValue
import android.view.Display
import android.view.Gravity
import android.view.View
import android.view.Window
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.net.HttpURLConnection
import java.net.SocketTimeoutException
import java.net.URI
import java.net.URLEncoder
import java.net.UnknownHostException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

// Màu dùng chung với giao diện HTML
private const val BG = "#0F172A"
private const val SURFACE = "#1E293B"
private const val GOLD = "#E8B84A"
private const val MUTED = "#94A3B8"
private const val PICK_IMAGE = 4101
private const val PICK_BACKUP = 4102

// Các app được phép mở từ trang (nút "📲 Mở MT5" của tab AI Cloud)
private val OPENABLE_APPS = setOf("net.metaquotes.metatrader5")

// Một lần chọn file sao lưu: luồng nền chờ ở đây cho tới khi người dùng chọn xong hoặc bấm huỷ
private class PendingPick {
    val latch = CountDownLatch(1)

    @Volatile
    var uri: Uri? = null
}

// ===== Tự cập nhật trang web =====
// Tải bản mới của ai.html (AI Cloud) và index.html (Nhật Ký) từ GitHub (repo công khai của bạn),
// chỉ khi người dùng bấm "Cập nhật". Bản tải về lưu trong bộ nhớ riêng của app, không cần build lại APK.
private const val GH_REPO = "nguyenthanhtuyen14qn-maker/XIKE-"
private const val GH_BRANCH = "claude/new-session-seevus"

class WebPage(val name: String, val path: String, val label: String, val minBytes: Int)

val WEB_PAGES = listOf(
    WebPage("ai.html", "xike-agent-app/web/ai_1.html", "AI Cloud", 100_000),
    WebPage("index.html", "xike-agent-app/web/nhat_ky.html", "Nhật Ký", 20_000)
)

// Bản mới nhất trên GitHub của một trang
class Remote(val sha: String, val date: String, val msg: String, val build: String?)

class WebUpdater(private val dir: File, private val asset: (String) -> String?) {
    private val buildRe = Regex("""<meta name="xike-build" content="([0-9TZ:.-]{10,30})">""")
    private val stateFile = File(dir, "phien_ban.json")

    fun file(name: String) = File(dir, name)

    fun stampOf(html: String?): String? = if (html == null) null else buildRe.find(html.take(4096))?.groupValues?.get(1)

    private fun downloaded(name: String): String? {
        val f = file(name)
        if (!f.isFile || f.length() < 1000) return null
        return try { f.readText(Charsets.UTF_8) } catch (e: Exception) { null }
    }

    // Chọn bản để chạy: bản tải về nếu mới bằng hoặc hơn bản cài sẵn trong APK (so dấu xike-build trong trang)
    fun pick(name: String): Pair<String?, Boolean> {
        val dl = downloaded(name) ?: return Pair(asset(name), false)
        val a = asset(name) ?: return Pair(dl, true)
        val sa = stampOf(a)
        val sd = stampOf(dl)
        return if (sa == null || (sd != null && sd >= sa)) Pair(dl, true) else Pair(a, false)
    }

    private fun state(): JSONObject = try { JSONObject(stateFile.readText(Charsets.UTF_8)) } catch (e: Exception) { JSONObject() }

    fun info(p: WebPage): JSONObject {
        val (html, fromGithub) = pick(p.name)
        val o = JSONObject().put("name", p.name).put("label", p.label)
            .put("src", if (fromGithub) "github" else "apk").put("build", stampOf(html) ?: "")
        if (fromGithub) {
            val st = state().optJSONObject(p.name) ?: JSONObject()
            o.put("sha", st.optString("sha")).put("date", st.optString("date")).put("msg", st.optString("msg"))
        }
        return o
    }

    fun infoAll(): JSONArray {
        val arr = JSONArray()
        for (p in WEB_PAGES) arr.put(info(p))
        return arr
    }

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")

    private fun rawUrl(sha: String, path: String) = "https://raw.githubusercontent.com/$GH_REPO/$sha/$path"

    // Tải một địa chỉ; range > 0 thì chỉ lấy ngần ấy byte đầu (đủ để đọc dấu xike-build)
    private fun get(url: String, range: Int = 0): ByteArray {
        val c = URI(url).toURL().openConnection() as HttpURLConnection
        try {
            c.connectTimeout = 15000
            c.readTimeout = 30000
            c.setRequestProperty("User-Agent", "AI-XIKE-app")
            if (url.startsWith("https://api.github.com/")) c.setRequestProperty("Accept", "application/vnd.github+json")
            if (range > 0) c.setRequestProperty("Range", "bytes=0-" + (range - 1))
            val code = c.responseCode
            if (code == 403 || code == 429) throw Exception("GitHub tạm giới hạn lượt kiểm tra, thử lại sau ít phút")
            if (code == 404) throw Exception("Không thấy file trên GitHub")
            if (code != 200 && code != 206) throw Exception("GitHub trả lỗi $code")
            val out = ByteArrayOutputStream()
            c.inputStream.use { inp ->
                val buf = ByteArray(16384)
                while (true) {
                    val n = inp.read(buf)
                    if (n < 0) break
                    out.write(buf, 0, n)
                    if (out.size() > 8_000_000) throw Exception("File quá lớn")
                    if (range > 0 && out.size() >= range) break
                }
            }
            return out.toByteArray()
        } finally {
            c.disconnect()
        }
    }

    fun latest(p: WebPage): Remote {
        val api = "https://api.github.com/repos/$GH_REPO/commits?sha=" + enc(GH_BRANCH) + "&path=" + enc(p.path) + "&per_page=1"
        val arr = JSONArray(String(get(api), Charsets.UTF_8))
        if (arr.length() == 0) throw Exception("Không thấy " + p.label + " trên GitHub")
        val c = arr.getJSONObject(0)
        val sha = c.getString("sha")
        if (!Regex("^[0-9a-f]{40}$").matches(sha)) throw Exception("Mã bản trên GitHub không hợp lệ")
        val commit = c.getJSONObject("commit")
        val msg = commit.optString("message").lineSequence().firstOrNull().orEmpty().take(160)
        val date = commit.optJSONObject("committer")?.optString("date").orEmpty()
        val head = String(get(rawUrl(sha, p.path), 4096), Charsets.UTF_8)
        return Remote(sha, date, msg, stampOf(head))
    }

    fun isNewer(p: WebPage, r: Remote): Boolean {
        val (html, fromGithub) = pick(p.name)
        if (fromGithub && state().optJSONObject(p.name)?.optString("sha") == r.sha) return false
        val cur = stampOf(html)
        if (cur != null && r.build != null) return r.build > cur
        return true
    }

    fun remoteJson(r: Remote): JSONObject =
        JSONObject().put("sha", r.sha).put("date", r.date).put("msg", r.msg).put("build", r.build ?: "")

    // Tải trọn trang, kiểm tra đủ và đúng rồi mới thay bản cũ (ghi file tạm rồi đổi tên)
    fun apply(p: WebPage, r: Remote) {
        val bytes = get(rawUrl(r.sha, p.path))
        val html = String(bytes, Charsets.UTF_8)
        if (bytes.size < p.minBytes || !html.contains("<html") || !html.trimEnd().endsWith("</html>"))
            throw Exception(p.label + ": file tải về chưa đủ, thử lại")
        dir.mkdirs()
        val tmp = File(dir, p.name + ".tmp")
        tmp.writeBytes(bytes)
        val dst = file(p.name)
        if (!tmp.renameTo(dst)) {
            dst.delete()
            if (!tmp.renameTo(dst)) throw Exception("Không lưu được " + p.label)
        }
        val st = state()
        st.put(p.name, remoteJson(r))
        stateFile.writeText(st.toString(), Charsets.UTF_8)
    }

    fun hasDownloaded(): Boolean = WEB_PAGES.any { file(it.name).isFile }

    fun clear() {
        dir.listFiles()?.forEach { it.delete() }
    }
}

// Dùng Activity gốc của Android, không cần thư viện AndroidX, nên build được với mọi mẫu project
class MainActivity : Activity() {

    // 🗣️ Giọng nói (Voice.kt): chỉ tạo khi bấm 🎤 hoặc 🔊 lần đầu
    private val voiceBox = lazy {
        VoiceBox(this) { o ->
            if (::aiView.isInitialized) aiView.evaluateJavascript("window.__xkVoice && window.__xkVoice(" + JSONObject.quote(o.toString()) + ")", null)
        }
    }
    val voice: VoiceBox get() = voiceBox.value

    private lateinit var journalView: WebView
    private lateinit var aiView: WebView
    private var showingAi = true
    private var fileCallback: ValueCallback<Array<Uri>>? = null

    // Chỉ đọc và ghi trên luồng giao diện
    private var pendingPick: PendingPick? = null

    private val updBusy = AtomicBoolean(false)
    private val updater by lazy {
        WebUpdater(File(filesDir, "web")) { name ->
            try { assets.open(name).bufferedReader(Charsets.UTF_8).use { it.readText() } } catch (e: Exception) { null }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestWindowFeature(Window.FEATURE_NO_TITLE)
        window.setDecorFitsSystemWindows(false)
        useFastestScreen()

        val root = LinearLayout(this)
        root.orientation = LinearLayout.VERTICAL
        root.setBackgroundColor(Color.parseColor(BG))
        // Android 15 vẽ tràn màn hình: chừa chỗ cho thanh trạng thái, thanh điều hướng và bàn phím
        root.setOnApplyWindowInsetsListener { v, insets ->
            val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            val ime = insets.getInsets(WindowInsets.Type.ime())
            v.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
            WindowInsets.CONSUMED
        }

        val content = FrameLayout(this)
        journalView = makeWebView()
        aiView = makeWebView()
        aiView.requestedFrameRate = View.REQUESTED_FRAME_RATE_CATEGORY_HIGH
        content.addView(journalView, FrameLayout.LayoutParams(-1, -1))
        content.addView(aiView, FrameLayout.LayoutParams(-1, -1))

        // Bỏ thanh tab trên cùng: mở app vào AI Cloud (màn hình Hệ thống), sang Nhật Ký bằng ô "Nhật ký XAUUSD"
        // (trang gọi aixike://tab?name=journal), về lại bằng nút quay lại hoặc nút 🧠 AI Cloud trong Nhật Ký
        root.addView(content, LinearLayout.LayoutParams(-1, 0, 1f))
        setContentView(root)

        // Biểu tượng pin, giờ màu sáng trên nền tối
        window.insetsController?.setSystemBarsAppearance(
            0,
            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
        )

        journalView.addJavascriptInterface(Bridge(this, journalView), "AndroidBridge")
        aiView.addJavascriptInterface(Bridge(this, aiView), "AndroidBridge")
        // Nhật Ký (bảng gấp thếp XIKE GOLD 10 bậc) đã gộp vào trang AI Cloud: không nạp trang riêng nữa,
        // để hai nơi không cùng ghi một file dữ liệu
        loadPage(aiView, "ai.html")

        // Cảnh báo XIKE trên màn hình: chạy dịch vụ nếu đã bật trong thẻ 🔔 Cảnh báo
        AlertService.start(this)

        showTab(savedInstanceState?.getBoolean("showingAi") ?: true)

        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT,
                OnBackInvokedCallback { handleBack() }
            )
        }
    }

    private fun showTab(ai: Boolean) {
        showingAi = ai
        journalView.visibility = if (ai) View.GONE else View.VISIBLE
        aiView.visibility = if (ai) View.VISIBLE else View.GONE
    }

    private fun makeWebView(): WebView {
        val web = WebView(this)
        web.setBackgroundColor(Color.parseColor(BG))
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.allowFileAccess = false
        web.settings.allowContentAccess = true

        web.webViewClient = object : WebViewClient() {
            // Không cho trang lạ mở bên trong app (bảo vệ khoá); link ngoài mở bằng trình duyệt
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val url = request?.url ?: return true
                // Nút "📲 Mở MT5": aixike://open-app?package=...&fallback=...
                if (url.scheme == "aixike" && url.host == "open-app") {
                    openOtherApp(url.getQueryParameter("package") ?: "", url.getQueryParameter("fallback") ?: "")
                    return true
                }
                // Chuyển trang (thay cho thanh tab cũ): aixike://tab?name=journal|ai
                // Nhấn giữ thanh tab cũ để xem phiên bản nay là aixike://tab?name=version
                if (url.scheme == "aixike" && url.host == "tab") {
                    when (url.getQueryParameter("name")) {
                        "journal" -> { showTab(true); aiView.evaluateJavascript("window.show && show('journal')", null) }
                        "ai" -> showTab(true)
                        "version" -> showVersionDialog()
                    }
                    return true
                }
                // Khoá vân tay (gửi lệnh, mở app, đổi cài đặt): aixike://auth?id=...&reason=...&title=...
                if (url.scheme == "aixike" && url.host == "auth") {
                    askBiometric(view, url.getQueryParameter("id") ?: "", url.getQueryParameter("reason") ?: "", url.getQueryParameter("title") ?: "")
                    return true
                }
                // Cập nhật trang từ GitHub: aixike://update?do=info|check|apply|reset&id=...
                if (url.scheme == "aixike" && url.host == "update") {
                    handleUpdate(view, url.getQueryParameter("do") ?: "", url.getQueryParameter("id") ?: "")
                    return true
                }
                // Ô "Hiện thông báo ngay trong app XIKE": aixike://alerts?on=1&topic=...&server=...
                if (url.scheme == "aixike" && url.host == "alerts") {
                    AlertService.configure(
                        this@MainActivity,
                        url.getQueryParameter("on") == "1",
                        url.getQueryParameter("topic") ?: "",
                        url.getQueryParameter("server") ?: "https://ntfy.sh"
                    )
                    return true
                }
                // 📱 Widget màn hình chính: aixike://widget?base=...&token=...&hide=0|1 (trang gửi địa chỉ VPS và token)
                if (url.scheme == "aixike" && url.host == "widget") {
                    val n = XikeWidget.configure(
                        this@MainActivity,
                        url.getQueryParameter("base") ?: "",
                        url.getQueryParameter("token") ?: "",
                        url.getQueryParameter("hide") == "1"
                    )
                    (view ?: aiView).evaluateJavascript("window.__xkWidget && window.__xkWidget($n)", null)
                    return true
                }
                if (url.scheme == "http" || url.scheme == "https") {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, url))
                    } catch (e: Exception) {
                        // Máy không có trình duyệt thì bỏ qua
                    }
                }
                return true
            }

            // Ảnh chụp lệnh của nhật ký: trang xin https://aixike.local/img/<tên>, app đọc file trong bộ nhớ riêng
            override fun shouldInterceptRequest(view: WebView?, request: WebResourceRequest?): WebResourceResponse? {
                val url = request?.url ?: return null
                if (url.host != "aixike.local") return null
                val path = url.path ?: ""
                if (path.startsWith("/img/")) {
                    val file = ImageStore.fileOrNull(applicationContext, path.removePrefix("/img/"))
                    if (file != null && file.exists()) {
                        return try {
                            WebResourceResponse("image/jpeg", null, FileInputStream(file))
                        } catch (e: Exception) {
                            notFound()
                        }
                    }
                }
                return notFound()
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                params: FileChooserParams?
            ): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                val pick = Intent(Intent.ACTION_GET_CONTENT)
                pick.type = "image/*"
                pick.addCategory(Intent.CATEGORY_OPENABLE)
                return try {
                    startActivityForResult(Intent.createChooser(pick, "Chọn ảnh"), PICK_IMAGE)
                    true
                } catch (e: Exception) {
                    fileCallback = null
                    false
                }
            }
        }
        return web
    }

    // Báo kết quả xác thực về trang: "shown" (đã hiện bảng), "ok", "fail" (huỷ/sai), "none" (máy chưa cài khoá)
    private fun authReply(view: WebView?, id: String, state: String) {
        val safeId = id.replace(Regex("[^A-Za-z0-9_-]"), "").take(40)
        runOnUiThread {
            (view ?: aiView).evaluateJavascript("window.__xkAuth && window.__xkAuth('$safeId','$state')", null)
        }
    }

    // Hiện bảng quét vân tay (hoặc mã khoá màn hình) của Android trước khi gửi lệnh
    private fun askBiometric(view: WebView?, id: String, reason: String, title: String = "") {
        val allowed = BiometricManager.Authenticators.BIOMETRIC_STRONG or BiometricManager.Authenticators.DEVICE_CREDENTIAL
        val bm = getSystemService(BiometricManager::class.java)
        if (bm == null || bm.canAuthenticate(allowed) != BiometricManager.BIOMETRIC_SUCCESS) {
            authReply(view, id, "none")
            return
        }
        authReply(view, id, "shown")
        try {
            val prompt = BiometricPrompt.Builder(this)
                .setTitle(title.ifEmpty { "XIKE: xác nhận lệnh" }.take(40))
                .setSubtitle(reason.ifEmpty { "Gửi lệnh tới MT5" }.take(80))
                .setAllowedAuthenticators(allowed)
                .build()
            prompt.authenticate(CancellationSignal(), mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult?) {
                    authReply(view, id, "ok")
                }

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence?) {
                    authReply(view, id, "fail")
                }
            })
        } catch (e: Exception) {
            authReply(view, id, "fail")
        }
    }

    // Mở app khác (chỉ các app trong OPENABLE_APPS, vd MetaTrader 5). Chưa cài thì mở trang cài trên CH Play.
    private fun openOtherApp(pkg: String, fallback: String) {
        if (pkg !in OPENABLE_APPS) return
        try {
            val launch = packageManager.getLaunchIntentForPackage(pkg)
            if (launch != null) {
                startActivity(launch)
            } else if (fallback.startsWith("https://play.google.com/")) {
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(fallback)))
            }
        } catch (e: Exception) {
            // Không mở được thì trang tự hiện lệnh điền sẵn để chép
        }
    }

    private fun notFound(): WebResourceResponse =
        WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", emptyMap<String, String>(), ByteArrayInputStream(ByteArray(0)))

    // Mở trình chọn file để khôi phục nhật ký. Gọi từ luồng nền của Bridge, chờ người dùng chọn xong.
    fun pickBackupFile(): Uri? {
        val pick = PendingPick()
        runOnUiThread {
            pendingPick?.latch?.countDown()
            pendingPick = pick
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.type = "*/*"
            try {
                startActivityForResult(intent, PICK_BACKUP)
            } catch (e: Exception) {
                pendingPick = null
                pick.latch.countDown()
            }
        }
        pick.latch.await(15, TimeUnit.MINUTES)
        return pick.uri
    }

    // Nạp trang với địa chỉ https giả để trang chạy ổn định: bản tải từ GitHub nếu mới hơn, không thì bản trong assets
    private fun loadPage(view: WebView, name: String) {
        val html = updater.pick(name).first
            ?: ("<html><body style='background:#0f172a;color:#fca5a5;font-family:sans-serif;padding:20px'>" +
                "Thiếu file assets/$name. Hãy tạo file này trong thư mục app/src/main/assets/.</body></html>")
        view.loadDataWithBaseURL("https://aixike.local/", html, "text/html", "UTF-8", null)
    }

    private fun reloadPages(names: Collection<String>) {
        if ("index.html" in names) loadPage(journalView, "index.html")
        if ("ai.html" in names) loadPage(aiView, "ai.html")
    }

    // Trang hỏi qua link aixike://update; app trả lời bằng window.__xkUpd({ id, state, ... }).
    // state: started (đang làm), done, error. Mạng chạy ở luồng nền.
    private fun handleUpdate(view: WebView?, act: String, id: String) {
        val safeId = id.replace(Regex("[^A-Za-z0-9_-]"), "").take(40)
        val target = view ?: aiView
        fun reply(o: JSONObject) {
            o.put("id", safeId)
            val json = o.toString().replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
            runOnUiThread { target.evaluateJavascript("window.__xkUpd && window.__xkUpd($json)", null) }
        }
        if (act == "info") {
            reply(JSONObject().put("state", "done").put("pages", updater.infoAll()))
            return
        }
        if (act != "check" && act != "apply" && act != "reset") return
        if (!updBusy.compareAndSet(false, true)) {
            reply(JSONObject().put("state", "error").put("err", "Đang cập nhật, chờ một chút"))
            return
        }
        reply(JSONObject().put("state", "started"))
        Thread {
            try {
                when (act) {
                    "check" -> {
                        val arr = JSONArray()
                        for (p in WEB_PAGES) {
                            val r = updater.latest(p)
                            arr.put(updater.info(p).put("new", updater.isNewer(p, r)).put("latest", updater.remoteJson(r)))
                        }
                        reply(JSONObject().put("state", "done").put("pages", arr))
                    }
                    "apply" -> {
                        val done = applyAll()
                        reply(JSONObject().put("state", "done").put("updated", JSONArray(done.map { it.label }))
                            .put("pages", updater.infoAll()))
                        if (done.isNotEmpty()) runOnUiThread { aiView.postDelayed({ reloadPages(done.map { it.name }) }, 1500) }
                    }
                    "reset" -> {
                        updater.clear()
                        reply(JSONObject().put("state", "done").put("pages", updater.infoAll()))
                        runOnUiThread { aiView.postDelayed({ reloadPages(WEB_PAGES.map { it.name }) }, 1200) }
                    }
                }
            } catch (e: Exception) {
                reply(JSONObject().put("state", "error").put("err", errText(e)))
            } finally {
                updBusy.set(false)
            }
        }.start()
    }

    // Tải mọi trang có bản mới hơn trên GitHub (chạy ở luồng nền); trả về các trang đã thay
    private fun applyAll(): List<WebPage> {
        val done = ArrayList<WebPage>()
        for (p in WEB_PAGES) {
            val r = updater.latest(p)
            if (updater.isNewer(p, r)) {
                updater.apply(p, r)
                done.add(p)
            }
        }
        return done
    }

    private fun errText(e: Exception): String = when (e) {
        is UnknownHostException, is SocketTimeoutException -> "Không vào được GitHub, kiểm tra mạng rồi thử lại"
        is org.json.JSONException -> "GitHub trả dữ liệu lạ, thử lại sau"
        else -> e.message ?: "Lỗi mạng"
    }.take(200)

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_LONG).show()

    // Nút "Cập nhật từ GitHub" trong bảng phiên bản: không cần trang web, dùng được cả khi trang đang lỗi
    private fun nativeUpdate() {
        if (!updBusy.compareAndSet(false, true)) {
            toast("Đang cập nhật, chờ một chút")
            return
        }
        toast("Đang tải bản mới từ GitHub…")
        Thread {
            try {
                val done = applyAll()
                runOnUiThread {
                    if (done.isEmpty()) {
                        toast("Bạn đang dùng bản mới nhất")
                    } else {
                        toast("Đã cập nhật " + done.joinToString(", ") { it.label })
                        reloadPages(done.map { it.name })
                    }
                }
            } catch (e: Exception) {
                val msg = errText(e)
                runOnUiThread { toast(msg) }
            } finally {
                updBusy.set(false)
            }
        }.start()
    }

    // Nhấn giữ thanh tab: bảng phiên bản, kèm nút quay về bản cài sẵn trong APK (khi bản tải về bị lỗi)
    private fun showVersionDialog() {
        val text = WEB_PAGES.joinToString("\n\n") { p ->
            val i = updater.info(p)
            val build = i.optString("build").replace('T', ' ').removeSuffix("Z").take(16)
            p.label + ": " + (if (i.optString("src") == "github") "bản tải từ GitHub " + i.optString("sha").take(7) else "bản cài sẵn trong APK") +
                (if (build.isNotEmpty()) "\nbuild $build UTC" else "")
        }
        val b = AlertDialog.Builder(this).setTitle("Phiên bản trang XIKE").setMessage(text).setNegativeButton("Đóng", null)
            .setNeutralButton("Cập nhật từ GitHub") { _, _ -> nativeUpdate() }
        if (updater.hasDownloaded()) {
            b.setPositiveButton("Quay về bản cài sẵn") { _, _ ->
                updater.clear()
                reloadPages(WEB_PAGES.map { it.name })
            }
        }
        b.show()
    }

    // Nút quay lại: đóng ảnh phóng to hoặc hộp nhập trước, sau đó mới thu nhỏ app
    private fun handleBack() {
        val view = if (showingAi) aiView else journalView
        view.evaluateJavascript("(window.onBack && window.onBack()) ? 'yes' : 'no'") { result ->
            if (result == "\"yes\"") return@evaluateJavascript
            if (!showingAi) showTab(true)
            else moveTaskToBack(true)
        }
    }

    @Deprecated("Giữ cho máy chưa bật cử chỉ quay lại kiểu mới")
    override fun onBackPressed() {
        handleBack()
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == PICK_IMAGE) {
            fileCallback?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data))
            fileCallback = null
        } else if (requestCode == PICK_BACKUP) {
            val pick = pendingPick
            pendingPick = null
            if (pick != null) {
                pick.uri = if (resultCode == RESULT_OK) data?.data else null
                pick.latch.countDown()
            }
        }
    }

    // 🔒 Khoá app: báo hai trang biết app ra nền / quay lại để tính thời gian rời app.
    // APK cũ không có đoạn này thì trang tự dựa vào sự kiện ẩn/hiện của WebView.
    override fun onPause() {
        super.onPause()
        if (voiceBox.isInitialized()) voice.onPause()
        pageHook("__xkAway")
    }

    // Các chế độ của màn hình ở đúng độ phân giải đang dùng, chỉ khác tần số quét
    private fun fastestMode(): Display.Mode? {
        val d = display ?: return null
        val cur = d.mode
        return d.supportedModes
            .filter { it.physicalWidth == cur.physicalWidth && it.physicalHeight == cur.physicalHeight }
            .maxByOrNull { it.refreshRate }
    }

    // Khi app đang mở: xin màn hình chạy tần số quét cao nhất (OnePlus 13: 120 Hz). Chỉ áp dụng cho cửa sổ của app này
    private fun useFastestScreen() {
        val best = fastestMode() ?: return
        val lp = window.attributes
        lp.preferredDisplayModeId = best.modeId
        window.attributes = lp
    }

    // Báo cho trang (Cài đặt → 🔍 Kiểm tra): độ phân giải, tần số quét đang chạy và cao nhất
    fun screenInfo(): JSONObject? {
        val m = display?.mode ?: return null
        return JSONObject().put("w", m.physicalWidth).put("h", m.physicalHeight)
            .put("hz", m.refreshRate.toDouble()).put("max", (fastestMode() ?: m).refreshRate.toDouble())
    }

    override fun onResume() {
        super.onResume()
        pageHook("__xkBack")
    }

    private fun pageHook(fn: String) {
        val js = "window.$fn && window.$fn()"
        if (::journalView.isInitialized) journalView.evaluateJavascript(js, null)
        if (::aiView.isInitialized) aiView.evaluateJavascript(js, null)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_MIC && voiceBox.isInitialized()) {
            voice.onPermission(grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean("showingAi", showingAi)
    }

    override fun onDestroy() {
        fileCallback?.onReceiveValue(null)
        fileCallback = null
        pendingPick?.latch?.countDown()
        pendingPick = null
        if (voiceBox.isInitialized()) voice.close()
        if (::journalView.isInitialized) journalView.destroy()
        if (::aiView.isInitialized) aiView.destroy()
        super.onDestroy()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density + 0.5f).toInt()
}
