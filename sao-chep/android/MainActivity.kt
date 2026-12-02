package com.example.aixike

import android.app.Activity
import android.content.Intent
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
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import java.io.ByteArrayInputStream
import java.io.FileInputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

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

// Dùng Activity gốc của Android, không cần thư viện AndroidX, nên build được với mọi mẫu project
class MainActivity : Activity() {

    private lateinit var journalView: WebView
    private lateinit var aiView: WebView
    private lateinit var tabJournal: TextView
    private lateinit var tabAi: TextView
    private var showingAi = false
    private var fileCallback: ValueCallback<Array<Uri>>? = null

    // Chỉ đọc và ghi trên luồng giao diện
    private var pendingPick: PendingPick? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestWindowFeature(Window.FEATURE_NO_TITLE)
        window.setDecorFitsSystemWindows(false)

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

        val tabBar = LinearLayout(this)
        tabBar.orientation = LinearLayout.HORIZONTAL
        tabJournal = makeTab("📒 Nhật Ký XAUUSD")
        tabAi = makeTab("🧠 AI Cloud")
        tabBar.addView(tabJournal, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f))
        tabBar.addView(tabAi, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f))

        val content = FrameLayout(this)
        journalView = makeWebView()
        aiView = makeWebView()
        content.addView(journalView, FrameLayout.LayoutParams(-1, -1))
        content.addView(aiView, FrameLayout.LayoutParams(-1, -1))

        root.addView(tabBar, LinearLayout.LayoutParams(-1, dp(24)))   // thanh tab gọn: bằng 1/2 bản cũ (48dp)
        root.addView(content, LinearLayout.LayoutParams(-1, 0, 1f))
        setContentView(root)

        // Biểu tượng pin, giờ màu sáng trên nền tối
        window.insetsController?.setSystemBarsAppearance(
            0,
            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
        )

        journalView.addJavascriptInterface(Bridge(this, journalView), "AndroidBridge")
        aiView.addJavascriptInterface(Bridge(this, aiView), "AndroidBridge")
        // Tab Nhật Ký là bảng gấp thếp XIKE GOLD 10 bậc (assets/index.html)
        loadPage(journalView, "index.html")
        loadPage(aiView, "ai.html")

        // Cảnh báo XIKE trên màn hình: chạy dịch vụ nếu đã bật trong thẻ 🔔 Cảnh báo
        AlertService.start(this)

        tabJournal.setOnClickListener { showTab(false) }
        tabAi.setOnClickListener { showTab(true) }
        showTab(savedInstanceState?.getBoolean("showingAi") ?: false)

        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT,
                OnBackInvokedCallback { handleBack() }
            )
        }
    }

    private fun makeTab(label: String): TextView {
        val tab = TextView(this)
        tab.text = label
        tab.gravity = Gravity.CENTER
        tab.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
        tab.includeFontPadding = false          // bỏ khoảng đệm trên/dưới để chữ nằm giữa thanh thấp
        tab.setPadding(0, 0, 0, 0)
        tab.typeface = Typeface.DEFAULT_BOLD
        tab.isClickable = true
        return tab
    }

    private fun styleTab(tab: TextView, active: Boolean) {
        val fill = ColorDrawable(Color.parseColor(if (active) BG else SURFACE))
        val line = ColorDrawable(Color.parseColor(if (active) GOLD else SURFACE))
        val layer = LayerDrawable(arrayOf<Drawable>(fill, line))
        layer.setLayerGravity(1, Gravity.BOTTOM or Gravity.FILL_HORIZONTAL)
        layer.setLayerHeight(1, dp(2))
        tab.background = layer
        tab.setTextColor(Color.parseColor(if (active) GOLD else MUTED))
    }

    private fun showTab(ai: Boolean) {
        showingAi = ai
        journalView.visibility = if (ai) View.GONE else View.VISIBLE
        aiView.visibility = if (ai) View.VISIBLE else View.GONE
        styleTab(tabJournal, !ai)
        styleTab(tabAi, ai)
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
                // Khoá vân tay trước khi gửi lệnh: aixike://auth?id=...&reason=...
                if (url.scheme == "aixike" && url.host == "auth") {
                    askBiometric(view, url.getQueryParameter("id") ?: "", url.getQueryParameter("reason") ?: "")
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
    private fun askBiometric(view: WebView?, id: String, reason: String) {
        val allowed = BiometricManager.Authenticators.BIOMETRIC_STRONG or BiometricManager.Authenticators.DEVICE_CREDENTIAL
        val bm = getSystemService(BiometricManager::class.java)
        if (bm == null || bm.canAuthenticate(allowed) != BiometricManager.BIOMETRIC_SUCCESS) {
            authReply(view, id, "none")
            return
        }
        authReply(view, id, "shown")
        try {
            val prompt = BiometricPrompt.Builder(this)
                .setTitle("XIKE: xác nhận lệnh")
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

    // Đọc trang HTML trong assets rồi nạp với địa chỉ https giả để trang chạy ổn định
    private fun loadPage(view: WebView, name: String) {
        val html = try {
            assets.open(name).bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (e: Exception) {
            "<html><body style='background:#0f172a;color:#fca5a5;font-family:sans-serif;padding:20px'>" +
                "Thiếu file assets/$name. Hãy tạo file này trong thư mục app/src/main/assets/.</body></html>"
        }
        view.loadDataWithBaseURL("https://aixike.local/", html, "text/html", "UTF-8", null)
    }

    // Nút quay lại: đóng ảnh phóng to hoặc hộp nhập trước, sau đó mới thu nhỏ app
    private fun handleBack() {
        val view = if (showingAi) aiView else journalView
        view.evaluateJavascript("(window.onBack && window.onBack()) ? 'yes' : 'no'") { result ->
            if (result != "\"yes\"") moveTaskToBack(true)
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

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean("showingAi", showingAi)
    }

    override fun onDestroy() {
        fileCallback?.onReceiveValue(null)
        fileCallback = null
        pendingPick?.latch?.countDown()
        pendingPick = null
        if (::journalView.isInitialized) journalView.destroy()
        if (::aiView.isInitialized) aiView.destroy()
        super.onDestroy()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density + 0.5f).toInt()
}
