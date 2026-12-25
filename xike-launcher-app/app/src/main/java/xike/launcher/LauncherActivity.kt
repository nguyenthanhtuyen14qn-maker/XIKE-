// =====================================================================
// XI KE LAUNCHER - MÀN HÌNH CHÍNH
// Màn hình chính kiểu HUD: đồng hồ, lõi AI XI KE, chỉ số hệ thống,
// dock ứng dụng ghim. Vuốt lên (hoặc chạm lõi) để mở kho ứng dụng
// với ô lệnh tìm kiếm. Giao diện dựng hoàn toàn bằng code.
// =====================================================================
package xike.launcher

import android.annotation.SuppressLint
import android.app.Activity
import android.app.ActivityManager
import android.app.AlertDialog
import android.appwidget.AppWidgetHost
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProviderInfo
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.LauncherActivityInfo
import android.content.pm.LauncherApps
import android.graphics.Color
import android.graphics.Rect
import android.graphics.drawable.Drawable
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.StatFs
import android.os.UserHandle
import android.os.UserManager
import android.provider.Settings
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.GestureDetector
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.BaseAdapter
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.GridView
import android.widget.LinearLayout
import android.widget.TextClock
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.text.Normalizer
import java.util.Calendar
import java.util.concurrent.Executors
import kotlin.math.abs
import kotlin.math.roundToInt

// ---------------- Dữ liệu ứng dụng ----------------
class AppEntry(val info: LauncherActivityInfo, val key: String) {
    val label: String = info.label?.toString() ?: info.componentName.packageName
    val search: String = fold(label)
    val component: ComponentName get() = info.componentName
    val user: UserHandle get() = info.user
    @Volatile var icon: Drawable? = null

    companion object {
        /** Bỏ dấu tiếng Việt + chữ thường, để gõ "cai dat" vẫn ra "Cài đặt". */
        fun fold(s: String): String =
            Normalizer.normalize(s, Normalizer.Form.NFD)
                .replace(Regex("\\p{Mn}+"), "")
                .replace('đ', 'd').replace('Đ', 'D')
                .lowercase()
    }
}

// ---------------- Lưu cài đặt ----------------
class LauncherPrefs(ctx: Context) {
    private val p = ctx.getSharedPreferences("xike_launcher", Context.MODE_PRIVATE)

    var pinned: List<String>
        get() = (p.getString("pinned", "") ?: "").split('\n').filter { it.isNotBlank() }
        set(v) { p.edit().putString("pinned", v.joinToString("\n")).apply() }
    var hidden: Set<String>
        get() = p.getStringSet("hidden", emptySet())?.toSet() ?: emptySet()
        set(v) { p.edit().putStringSet("hidden", v).apply() }
    var theme: Int
        get() = p.getInt("theme", 0)
        set(v) { p.edit().putInt("theme", v).apply() }
    /** Khung HUD (vòng quay) quanh biểu tượng ứng dụng. */
    var hudIcons: Boolean
        get() = p.getBoolean("hudIcons", true)
        set(v) { p.edit().putBoolean("hudIcons", v).apply() }
    var hologramIcons: Boolean
        get() = p.getBoolean("holo2", true)
        set(v) { p.edit().putBoolean("holo2", v).apply() }
    var animations: Boolean
        get() = p.getBoolean("anim", true)
        set(v) { p.edit().putBoolean("anim", v).apply() }
    var whale: Boolean
        get() = p.getBoolean("whale", true)
        set(v) { p.edit().putBoolean("whale", v).apply() }
    var dragons: Boolean
        get() = p.getBoolean("dragons", true)
        set(v) { p.edit().putBoolean("dragons", v).apply() }
    /** Hiện lõi XI KE hình tròn ở màn hình chính. */
    var showOrb: Boolean
        get() = p.getBoolean("showOrb", true)
        set(v) { p.edit().putBoolean("showOrb", v).apply() }
    var showWallpaper: Boolean
        get() = p.getBoolean("wallpaper", false)
        set(v) { p.edit().putBoolean("wallpaper", v).apply() }
    var commanderName: String
        get() = p.getString("name", "chỉ huy") ?: "chỉ huy"
        set(v) { p.edit().putString("name", v.trim().ifEmpty { "chỉ huy" }).apply() }

    /** Danh sách id tiện ích (widget) trên màn hình chính, theo thứ tự. */
    var widgets: List<Int>
        get() = (p.getString("widgets", "") ?: "").split(',').mapNotNull { it.trim().toIntOrNull() }
        set(v) { p.edit().putString("widgets", v.joinToString(",")).apply() }

    /** Thư mục trên dock: tên -> danh sách khoá ứng dụng. Dock ghi "folder:<tên>". */
    var folders: Map<String, List<String>>
        get() = runCatching {
            val o = JSONObject(p.getString("folders", "{}") ?: "{}")
            o.keys().asSequence().associateWith { k ->
                val a = o.getJSONArray(k); List(a.length()) { a.getString(it) }
            }
        }.getOrDefault(emptyMap())
        set(v) {
            val o = JSONObject(); v.forEach { (k, l) -> o.put(k, JSONArray(l)) }
            p.edit().putString("folders", o.toString()).apply()
        }
    var autoBattery: Boolean
        get() = p.getBoolean("autoBattery", true)
        set(v) { p.edit().putBoolean("autoBattery", v).apply() }
    var lastUpdateCheck: Long
        get() = p.getLong("lastUpdateCheck", 0L)
        set(v) { p.edit().putLong("lastUpdateCheck", v).apply() }
    var notifiedBuild: Int
        get() = p.getInt("notifiedBuild", 0)
        set(v) { p.edit().putInt("notifiedBuild", v).apply() }

    // Trợ lý AI: "off" | "gemini" | "claude". Key không được sao lưu ra file.
    var aiProvider: String
        get() = p.getString("aiProvider", "off") ?: "off"
        set(v) { p.edit().putString("aiProvider", v).apply() }
    var aiKeyGemini: String
        get() = p.getString("aiKeyGemini", "") ?: ""
        set(v) { p.edit().putString("aiKeyGemini", v.trim()).apply() }
    var aiKeyClaude: String
        get() = p.getString("aiKeyClaude", "") ?: ""
        set(v) { p.edit().putString("aiKeyClaude", v.trim()).apply() }
    var aiModelGemini: String
        get() = p.getString("aiModelGemini", XikeAgent.DEFAULT_GEMINI) ?: XikeAgent.DEFAULT_GEMINI
        set(v) { p.edit().putString("aiModelGemini", v.trim().ifEmpty { XikeAgent.DEFAULT_GEMINI }).apply() }
    var aiModelClaude: String
        get() = p.getString("aiModelClaude", XikeAgent.DEFAULT_CLAUDE) ?: XikeAgent.DEFAULT_CLAUDE
        set(v) { p.edit().putString("aiModelClaude", v.trim().ifEmpty { XikeAgent.DEFAULT_CLAUDE }).apply() }
    /** Tên gọi trợ lý Gemini của máy. */
    var geminiName: String
        get() = p.getString("geminiName", "SOPHIA") ?: "SOPHIA"
        set(v) { p.edit().putString("geminiName", v.trim().ifEmpty { "SOPHIA" }).apply() }
    /** Gọi tên rảnh tay: ở màn hình chính, gọi tên là tự mở Gemini. */
    var wakeWord: Boolean
        get() = p.getBoolean("wakeWord", false)
        set(v) { p.edit().putBoolean("wakeWord", v).apply() }
    /** Nhấn giữ lõi mở thẳng trợ lý Gemini của máy thay cho XI KE nghe lệnh. */
    var holdGemini: Boolean
        get() = p.getBoolean("holdGemini", false)
        set(v) { p.edit().putBoolean("holdGemini", v).apply() }
    var aiSpeak: Boolean
        get() = p.getBoolean("aiSpeak", true)
        set(v) { p.edit().putBoolean("aiSpeak", v).apply() }

    /** Sao lưu toàn bộ cài đặt (trừ tiện ích và thông tin cập nhật) ra JSON. */
    fun exportJson(): String {
        val o = JSONObject()
        for ((k, v) in p.all) {
            if (k in NO_BACKUP) continue
            val e = JSONObject()
            when (v) {
                is String -> e.put("t", "s").put("v", v)
                is Int -> e.put("t", "i").put("v", v)
                is Long -> e.put("t", "l").put("v", v)
                is Boolean -> e.put("t", "b").put("v", v)
                is Float -> e.put("t", "f").put("v", v.toDouble())
                is Set<*> -> e.put("t", "set").put("v", JSONArray(v.map { it.toString() }))
                else -> continue
            }
            o.put(k, e)
        }
        return JSONObject().put("app", "xike-launcher").put("v", 1).put("prefs", o).toString(2)
    }

    /** Nạp lại cài đặt từ file sao lưu. Trả về số mục đã nạp. */
    fun importJson(text: String): Int {
        val root = JSONObject(text)
        require(root.optString("app") == "xike-launcher") { "Không phải file sao lưu XI KE" }
        val o = root.getJSONObject("prefs")
        val ed = p.edit(); var n = 0
        for (k in o.keys()) {
            if (k in NO_BACKUP) continue
            val e = o.getJSONObject(k)
            when (e.getString("t")) {
                "s" -> ed.putString(k, e.getString("v"))
                "i" -> ed.putInt(k, e.getInt("v"))
                "l" -> ed.putLong(k, e.getLong("v"))
                "b" -> ed.putBoolean(k, e.getBoolean("v"))
                "f" -> ed.putFloat(k, e.getDouble("v").toFloat())
                "set" -> { val a = e.getJSONArray("v"); ed.putStringSet(k, (0 until a.length()).map { a.getString(it) }.toSet()) }
                else -> continue
            }
            n++
        }
        ed.apply()
        return n
    }

    companion object {
        const val MAX_DOCK = 5
        const val FOLDER = "folder:"
        private val NO_BACKUP = setOf("widgets", "lastUpdateCheck", "notifiedBuild", "aiKeyGemini", "aiKeyClaude")
    }
}

// ---------------- Màn hình chính ----------------
class LauncherActivity : Activity() {
    private lateinit var prefs: LauncherPrefs
    private lateinit var launcherApps: LauncherApps
    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()

    private var allApps: List<AppEntry> = emptyList()
    private var visibleApps: List<AppEntry> = emptyList()

    private lateinit var root: FrameLayout
    private lateinit var hudBg: HudBackground
    private lateinit var home: LinearLayout
    private lateinit var orb: CoreOrb
    private lateinit var console: TypewriterView
    private lateinit var dock: LinearLayout
    private lateinit var batteryBar: SegmentBar
    private lateinit var batteryText: TextView
    private lateinit var ramBar: SegmentBar
    private lateinit var ramText: TextView
    private lateinit var diskBar: SegmentBar
    private lateinit var diskText: TextView

    private lateinit var drawer: LinearLayout
    private lateinit var drawerTitle: TextView
    private lateinit var search: EditText
    private lateinit var grid: GridView
    private val adapter = AppAdapter()
    private var drawerOpen = false
    private var booted = false

    private lateinit var widgetManager: AppWidgetManager
    private lateinit var widgetHost: AppWidgetHost
    private lateinit var widgetBox: LinearLayout
    private var pendingWidget = -1

    private lateinit var gestures: GestureDetector
    // Launcher đang hiện trên màn hình từ lúc nào (để nhận ra cử chỉ "về màn hình chính" khi đã ở sẵn đây)
    private var started = false
    private var startedAt = 0L
    private var claudeRun: Runnable? = null
    /** Đang dùng hình nền động XI KE: hình nền vẽ nền, cá voi và lõi; launcher chỉ vẽ phần trên. */
    private var wallpaperMode = false

    private val holoFilter by lazy { hologramFilter(Hud.accent) }
    private var lowPower = false
    private var update: Updater.Release? = null
    private var updating = false

    // ---------- Vòng đời ----------
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = LauncherPrefs(this)
        launcherApps = getSystemService(LauncherApps::class.java)!!
        applySavedTheme(this)

        widgetManager = AppWidgetManager.getInstance(this)
        widgetHost = AppWidgetHost(this, WIDGET_HOST_ID)
        setupWindow()
        buildUi()
        restoreWidgets()
        launcherApps.registerCallback(appsCallback, main)
        reloadApps()
    }

    override fun onStart() {
        super.onStart()
        started = true; startedAt = android.os.SystemClock.uptimeMillis()
        runCatching { widgetHost.startListening() }
    }

    override fun onStop() {
        super.onStop()
        started = false
        runCatching { widgetHost.stopListening() }
    }

    override fun onResume() {
        super.onResume()
        resumedNow = true
        useHighestRefreshRate()
        main.postDelayed(wakeRun, 900)
        setAnimating(prefs.animations)
        registerReceiver(batteryReceiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        registerReceiver(powerReceiver, IntentFilter(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED))
        applyWallpaperMode()
        applyPowerMode()
        updateStats()
        main.postDelayed(statsRun, 5000)
        autoCheckUpdate()
    }

    override fun onPause() {
        super.onPause()
        setAnimating(false)
        runCatching { unregisterReceiver(batteryReceiver) }
        runCatching { unregisterReceiver(powerReceiver) }
        main.removeCallbacks(statsRun)
        if (listening) stopVoice(null)
        resumedNow = false
        stopWake()
        // Rời màn hình chính giữa chừng thì huỷ lượt mở Claude đang chờ
        claudeRun?.let { main.removeCallbacks(it); claudeRun = null; orb.spin = false; SharedHud.spin = false }
    }

    override fun onDestroy() {
        super.onDestroy()
        runCatching { launcherApps.unregisterCallback(appsCallback) }
        recognizer?.let { runCatching { it.destroy() } }; recognizer = null
        tts?.let { runCatching { it.shutdown() } }; tts = null
        aiExec.shutdownNow()
        io.shutdownNow()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // Cử chỉ "về màn hình chính" (vuốt sát mép dưới / nút Home) khi đang ở sẵn launcher:
        // kho ứng dụng đang mở thì đóng, đang đóng thì mở. Quay về từ ứng dụng khác thì không mở.
        val alreadyHome = started && android.os.SystemClock.uptimeMillis() - startedAt > 500
        if (drawerOpen) closeDrawer()
        else if (alreadyHome && intent.action == Intent.ACTION_MAIN) openDrawer(focusSearch = false)
    }

    @Deprecated("Deprecated in Java")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (drawerOpen) closeDrawer()
        // Ở màn hình chính thì nút Back không làm gì (launcher không được thoát)
    }

    private var edgeTouch = false

    override fun dispatchTouchEvent(ev: MotionEvent): Boolean {
        // Chạm/vuốt sát mép trái phải (cử chỉ Back của máy) ở màn hình chính: bỏ qua,
        // để không vô tình bấm dòng hội thoại (mở kho + bàn phím) hay ô bên cạnh
        if (ev.actionMasked == MotionEvent.ACTION_DOWN) {
            val edge = dp(22f)
            edgeTouch = !drawerOpen && (ev.rawX < edge || ev.rawX > window.decorView.width - edge)
        }
        if (edgeTouch) {
            if (ev.actionMasked == MotionEvent.ACTION_UP || ev.actionMasked == MotionEvent.ACTION_CANCEL) edgeTouch = false
            return true
        }
        gestures.onTouchEvent(ev)
        return super.dispatchTouchEvent(ev)
    }

    private fun setAnimating(on: Boolean) {
        hudBg.animating = on && prefs.animations && !wallpaperMode
        orb.animating = on && prefs.animations && !wallpaperMode
        hudBg.lowPower = lowPower; orb.lowPower = lowPower
        if (!on) { hudBg.invalidate(); orb.invalidate() }
    }

    @Suppress("DEPRECATION")
    private fun setupWindow() {
        window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS)
        window.statusBarColor = Color.TRANSPARENT
        useHighestRefreshRate()
        window.navigationBarColor = Color.TRANSPARENT
        window.decorView.systemUiVisibility = (View.SYSTEM_UI_FLAG_LAYOUT_STABLE
            or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
            or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION)
    }

    // ---------- Dựng giao diện ----------
    @SuppressLint("ClickableViewAccessibility")
    private fun buildUi() {
        root = FrameLayout(this)
        hudBg = HudBackground(this).apply {
            bgAlpha = if (prefs.showWallpaper) 150 else 255
            if (prefs.whale) whale = WhaleLayer(this@LauncherActivity)
            if (prefs.dragons) dragons = DragonPair()
        }
        root.addView(hudBg, FrameLayout.LayoutParams(-1, -1))

        home = buildHome()
        root.addView(home, FrameLayout.LayoutParams(-1, -1))

        drawer = buildDrawer()
        drawer.visibility = View.GONE
        root.addView(drawer, FrameLayout.LayoutParams(-1, -1))

        @Suppress("DEPRECATION")
        root.setOnApplyWindowInsetsListener { _, insets ->
            val pad = dpi(14f)
            home.setPadding(pad + insets.systemWindowInsetLeft, insets.systemWindowInsetTop + dpi(8f),
                pad + insets.systemWindowInsetRight, insets.systemWindowInsetBottom + dpi(6f))
            drawer.setPadding(pad + insets.systemWindowInsetLeft, insets.systemWindowInsetTop + dpi(10f),
                pad + insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            insets
        }
        setContentView(root)
        // Vẽ ở tần số quét cao nhất của máy (OnePlus 13: 120 Hz)
        Hud.wantHighRate(hudBg); Hud.wantHighRate(orb)

        gestures = GestureDetector(this, object : GestureDetector.SimpleOnGestureListener() {
            override fun onSingleTapUp(e: MotionEvent): Boolean {
                // Chạm vùng trống ở màn hình chính: gọi cá voi / chạm cá voi để nó phun nước
                if (drawerOpen || lowPower || isOnControl(home, e.rawX, e.rawY)) return false
                if (wallpaperMode) {
                    if (SharedHud.dragons?.onTap(e.rawX, e.rawY) != true) SharedHud.whale?.onTap(e.rawX, e.rawY)
                    return false
                }
                val loc = IntArray(2).also { hudBg.getLocationOnScreen(it) }
                val x = e.rawX - loc[0]; val y = e.rawY - loc[1]
                if (hudBg.dragons?.onTap(x, y) != true) hudBg.whale?.onTap(x, y)
                return false
            }
            override fun onFling(e1: MotionEvent?, e2: MotionEvent, vx: Float, vy: Float): Boolean {
                val start = e1 ?: return false
                val dy = e2.y - start.y
                if (abs(dy) < dp(80f) || abs(vy) < abs(vx)) return false
                // Kho ứng dụng chỉ mở khi vuốt lên từ phần dưới màn hình
                if (!drawerOpen && dy < 0) {
                    if (start.rawY < window.decorView.height * 0.72f) return false
                    openDrawer(focusSearch = false); return true
                }
                if (!drawerOpen && dy > 0) { expandNotifications(); return true }
                if (drawerOpen && dy > 0 && !grid.canScrollVertically(-1)) { closeDrawer(); return true }
                return false
            }
        })
    }

    /** Điểm chạm có nằm trên một nút/ô bấm được (không tính nền màn hình chính) không. */
    private fun isOnControl(v: View, x: Float, y: Float): Boolean {
        if (v.visibility != View.VISIBLE) return false
        val loc = IntArray(2).also { v.getLocationOnScreen(it) }
        if (x < loc[0] || y < loc[1] || x > loc[0] + v.width || y > loc[1] + v.height) return false
        if (v === orb) return orb.isInCore(x - loc[0], y - loc[1])
        if (v !== home && (v.isClickable || v.isLongClickable)) return true
        if (v is ViewGroup) for (i in 0 until v.childCount) if (isOnControl(v.getChildAt(i), x, y)) return true
        return false
    }

    private fun label(text: String, size: Float, color: Int = Hud.accent, bold: Boolean = false, glow: Boolean = true) =
        TextView(this).apply { this.text = text; hudStyle(size, color, bold, glow) }

    private fun buildHome(): LinearLayout {
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            // Nhấn giữ vùng trống: mở bảng cấu hình
            isLongClickable = true
            setOnLongClickListener { showSettings(); true }
        }

        // Thanh trạng thái trên cùng
        val top = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        top.addView(label("XI KE // OS v1.0", 11f, Hud.TEXT_DIM, glow = false), LinearLayout.LayoutParams(0, -2, 1f))
        val online = label("● TRỰC TUYẾN", 11f, Hud.accent)
        online.animate().alpha(0.35f).setDuration(900).withEndAction(object : Runnable {
            override fun run() { online.animate().alpha(if (online.alpha < 0.5f) 1f else 0.35f).setDuration(900).withEndAction(this) }
        })
        top.addView(online)
        col.addView(top)

        // Đồng hồ
        val clock = TextClock(this).apply {
            format24Hour = "HH:mm"; format12Hour = "hh:mm"
            hudStyle(64f, Color.WHITE, bold = true)
            setShadowLayer(dp(18f), 0f, 0f, Hud.accent)
            gravity = Gravity.CENTER_HORIZONTAL
            letterSpacing = 0.06f
            setOnClickListener { openPackageFor(Intent("android.intent.action.SHOW_ALARMS")) }
        }
        col.addView(clock, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(10f) })
        val date = TextClock(this).apply {
            format24Hour = "EEEE  •  dd.MM.yyyy"; format12Hour = format24Hour
            hudStyle(13f, Hud.accent)
            isAllCaps = true
            gravity = Gravity.CENTER_HORIZONTAL
            letterSpacing = 0.15f
        }
        col.addView(date)

        // Lõi AI
        orb = CoreOrb(this).apply {
            setOnClickListener { openClaude() }
            setOnLongClickListener { if (prefs.holdGemini) openGemini() else startVoice(); true }
            contentDescription = "Lõi XI KE – chạm để mở Claude, nhấn giữ để ra lệnh bằng giọng nói"
            addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> publishOrb() }
        }
        col.addView(orb, LinearLayout.LayoutParams(-1, 0, 1f).apply { topMargin = dpi(6f); bottomMargin = dpi(6f) })
        // Tắt lõi: vẫn giữ chỗ trống (cá voi, rồng bay qua), chỉ không vẽ và không nhận chạm
        if (!prefs.showOrb) orb.visibility = View.INVISIBLE

        // Dòng hội thoại của AI
        console = TypewriterView(this).apply {
            hudStyle(12.5f, Hud.accent, glow = true)
            setMaxVisibleLines(3)
            minLines = 3
            setLineSpacing(0f, 1.15f)
        }
        col.addView(console, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dpi(10f) })

        // Khu vực tiện ích (widget), ví dụ tiện ích của AI XI KE
        widgetBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(widgetBox, LinearLayout.LayoutParams(-1, -2))

        // Bảng chỉ số hệ thống
        val stats = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = ChamferDrawable(this@LauncherActivity, cutDp = 12f)
            setPadding(dpi(14f), dpi(10f), dpi(14f), dpi(10f))
        }
        fun statRow(name: String): Pair<SegmentBar, TextView> {
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
            row.addView(label(name, 10.5f, Hud.TEXT_DIM, glow = false), LinearLayout.LayoutParams(dpi(92f), -2))
            val bar = SegmentBar(this)
            row.addView(bar, LinearLayout.LayoutParams(0, -2, 1f))
            val v = label("--%", 10.5f, Hud.accent).apply { gravity = Gravity.END }
            row.addView(v, LinearLayout.LayoutParams(dpi(48f), -2))
            stats.addView(row, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(3f); bottomMargin = dpi(3f) })
            return bar to v
        }
        statRow("NĂNG LƯỢNG").let { batteryBar = it.first; batteryText = it.second }
        statRow("BỘ NHỚ RAM").let { ramBar = it.first; ramText = it.second }
        statRow("LƯU TRỮ").let { diskBar = it.first; diskText = it.second }
        col.addView(stats, LinearLayout.LayoutParams(-1, -2))

        // Dock ứng dụng ghim
        dock = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        col.addView(dock, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(12f) })

        val hint = label("︿  VUỐT LÊN ĐỂ MỞ KHO ỨNG DỤNG  ︿", 10f, Hud.TEXT_DIM, glow = false).apply {
            gravity = Gravity.CENTER; letterSpacing = 0.1f
            setPadding(0, dpi(8f), 0, dpi(6f))
        }
        col.addView(hint, LinearLayout.LayoutParams(-1, -2))
        return col
    }

    private fun buildDrawer(): LinearLayout {
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Hud.withAlpha(Hud.BG, 236))
            isClickable = true // chặn chạm xuyên xuống màn hình chính
        }
        drawerTitle = label("// KHO ỨNG DỤNG", 12f, Hud.TEXT_DIM, glow = false).apply { letterSpacing = 0.12f }
        // Hàng tiêu đề: tên kho bên trái, nút tuỳ chọn giao diện bên phải
        val head = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        head.addView(drawerTitle, LinearLayout.LayoutParams(0, -2, 1f))
        head.addView(label("◐ GIAO DIỆN", 11f, Hud.accent, glow = false).apply {
            letterSpacing = 0.1f
            setPadding(dpi(12f), dpi(6f), dpi(12f), dpi(6f))
            background = android.graphics.drawable.GradientDrawable().apply {
                cornerRadius = dp(100f)
                setColor(Hud.withAlpha(Hud.accent, 18))
                setStroke(dpi(1f), Hud.withAlpha(Hud.accent, 110))
            }
            setOnClickListener { showLookSettings() }
        })
        col.addView(head, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dpi(8f) })

        // Ô lệnh
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            background = android.graphics.drawable.GradientDrawable().apply {
                cornerRadius = dp(100f)
                setColor(Hud.withAlpha(Hud.accent, 13))
                setStroke(dpi(1f), Hud.withAlpha(Hud.accent, 90))
            }
            setPadding(dpi(12f), 0, dpi(4f), 0)
        }
        bar.addView(label(">", 13f, Hud.accent, bold = true, glow = false))
        search = EditText(this).apply {
            hudStyle(13f, Color.WHITE, glow = false)
            hint = "nhập lệnh hoặc tên ứng dụng…"
            setHintTextColor(Hud.TEXT_DIM)
            background = null
            isSingleLine = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            imeOptions = EditorInfo.IME_ACTION_GO
            setPadding(dpi(8f), dpi(6f), dpi(6f), dpi(6f))
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                override fun afterTextChanged(s: Editable?) { applyFilter() }
            })
            setOnEditorActionListener { _, actionId, ev ->
                if (actionId == EditorInfo.IME_ACTION_GO || ev?.keyCode == KeyEvent.KEYCODE_ENTER) { runCommand(text.toString()); true } else false
            }
        }
        bar.addView(search, LinearLayout.LayoutParams(0, -2, 1f))
        val clear = label("✕", 12f, Hud.TEXT_DIM, glow = false).apply {
            setPadding(dpi(8f), dpi(4f), dpi(8f), dpi(4f))
            setOnClickListener { if (search.text.isEmpty()) closeDrawer() else search.setText("") }
        }
        bar.addView(clear)
        col.addView(bar, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dpi(12f) })

        grid = GridView(this).apply {
            numColumns = 5
            verticalSpacing = dpi(8f)
            horizontalSpacing = dpi(2f)
            stretchMode = GridView.STRETCH_COLUMN_WIDTH
            selector = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
            isVerticalScrollBarEnabled = false
            overScrollMode = View.OVER_SCROLL_NEVER
            clipToPadding = false
            setPadding(0, 0, 0, dpi(16f))
            adapter = this@LauncherActivity.adapter
            setOnItemClickListener { _, v, pos, _ -> launch(visibleApps[pos], v) }
            setOnItemLongClickListener { _, _, pos, _ -> showAppMenu(visibleApps[pos]); true }
        }
        col.addView(grid, LinearLayout.LayoutParams(-1, 0, 1f))
        return col
    }

    // ---------- Ra lệnh bằng giọng nói ----------
    private var listening = false

    private var recognizer: android.speech.SpeechRecognizer? = null

    /**
     * Nhấn giữ lõi: launcher tự nghe bằng dịch vụ nhận giọng nói của máy (không mở trợ lý Gemini).
     * Lần đầu sẽ xin quyền micro.
     */
    private fun startVoice() {
        if (listening) { stopVoice("Đã huỷ nghe lệnh."); return }
        stopWake()
        orb.performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS)
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            console.append("Cho phép XI KE dùng micro để nghe lệnh nhé.")
            requestPermissions(arrayOf(android.Manifest.permission.RECORD_AUDIO), REQ_MIC)
            return
        }
        if (!android.speech.SpeechRecognizer.isRecognitionAvailable(this)) {
            console.append("Máy chưa có dịch vụ nhận giọng nói. Cài hoặc cập nhật ứng dụng Google để dùng.")
            Toast.makeText(this, "Máy chưa có dịch vụ nhận giọng nói (cần ứng dụng Google)", Toast.LENGTH_LONG).show()
            return
        }
        // Giữ sẵn một bộ nhận giọng nói (đỡ mất thời gian kết nối lại mỗi lần)
        val sr = recognizer ?: android.speech.SpeechRecognizer.createSpeechRecognizer(this).also { recognizer = it }
        voiceDone = false
        sr.setRecognitionListener(object : android.speech.RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) { console.append("Đang nghe... hãy nói, vd: \"mở Zalo\"") }
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) { orb.voice = ((rmsdB + 2f) / 12f) }
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() { orb.voice = 0f }
            override fun onError(error: Int) {
                val msg = when (error) {
                    android.speech.SpeechRecognizer.ERROR_NO_MATCH,
                    android.speech.SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Không nghe rõ. Nhấn giữ lõi rồi nói lại nhé."
                    android.speech.SpeechRecognizer.ERROR_NETWORK,
                    android.speech.SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> "Mất mạng, chưa nhận được giọng nói."
                    android.speech.SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Chưa có quyền micro."
                    android.speech.SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "Bộ nhận giọng nói đang bận, thử lại sau giây lát."
                    else -> "Không nhận được giọng nói (lỗi $error)."
                }
                if (error == android.speech.SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == android.speech.SpeechRecognizer.ERROR_CLIENT ||
                    error == android.speech.SpeechRecognizer.ERROR_SERVER) {
                    recognizer?.let { runCatching { it.destroy() } }; recognizer = null
                }
                if (voiceDone) return
                voiceDone = true
                stopVoice(msg)
            }
            override fun onResults(results: Bundle?) {
                if (voiceDone) return
                voiceDone = true
                val heard = results?.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION)
                stopVoice(null)
                if (heard.isNullOrEmpty()) console.append("Không nghe rõ. Nhấn giữ lõi rồi nói lại nhé.") else runVoice(heard)
            }
            override fun onPartialResults(partialResults: Bundle?) {
                // Vừa nghe ra đúng tên một ứng dụng là mở luôn, không chờ bạn ngừng nói
                if (voiceDone) return
                val part = partialResults?.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION) ?: return
                for (p in part) {
                    if (isGeminiCmd(p)) { voiceDone = true; stopVoice(null); openGemini(); return }
                    val app = quickApp(p) ?: continue
                    voiceDone = true
                    stopVoice(null)
                    closeDrawer(); launch(app, null)
                    return
                }
            }
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        val i = Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE, "vi-VN")
            .putExtra(android.speech.RecognizerIntent.EXTRA_MAX_RESULTS, 5)
            .putExtra(android.speech.RecognizerIntent.EXTRA_CALLING_PACKAGE, packageName)
            .putExtra(android.speech.RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            // Ngừng nghe sớm hơn sau khi bạn nói xong
            .putExtra(android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 600L)
            .putExtra(android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 450L)
        listening = true
        orb.active = true; orb.invalidate()
        try { sr.startListening(i) } catch (e: Exception) { stopVoice("Không bật được micro: ${e.message}") }
    }

    private var voiceDone = false

    /** Khớp nhanh trên kết quả tạm: chỉ nhận khi câu (sau chữ "mở") trùng đúng tên ứng dụng. */
    private fun quickApp(text: String): AppEntry? {
        var q = norm(text).removePrefix("xi ke ").removePrefix("xike ").trim()
        listOf("mo ung dung ", "mo app ", "mo giup ", "mo cho toi ", "mo ", "bat ", "chay ", "vao ", "open ")
            .firstOrNull { q.startsWith(it) }?.let { q = q.removePrefix(it).trim() }
        val nq = q.replace(" ", "")
        if (nq.length < 3 || nq == "claude" || isGeminiCmd(text) || nq == "caidat" || nq == "cauhinh" || nq == "ungdung") return null
        val hidden = prefs.hidden
        val hits = allApps.filter { it.key !in hidden && norm(it.label).replace(" ", "") == nq }
        return hits.singleOrNull()
    }

    /** Dừng nghe; msg != null thì báo lên dòng hội thoại. */
    private fun stopVoice(msg: String?) {
        recognizer?.let { runCatching { it.cancel() } }
        val was = listening
        listening = false
        orb.voice = 0f
        if (!drawerOpen) { orb.active = false; orb.invalidate() }
        if (was && msg != null) console.append(msg)
        if (resumedNow) { main.removeCallbacks(wakeRun); main.postDelayed(wakeRun, 1200) }
    }

    // ---------- Gọi tên rảnh tay ----------
    private var resumedNow = false
    private var wakeRec: android.speech.SpeechRecognizer? = null
    private var wakeOnDevice = true          // ưu tiên nhận giọng ngay trên máy (không kêu "bíp", không cần mạng)
    private val wakeRun = Runnable { startWake() }

    /** Nghe liên tục để bắt tiếng gọi tên trợ lý (chỉ khi đang ở màn hình chính). */
    private fun startWake() {
        main.removeCallbacks(wakeRun)
        if (!prefs.wakeWord || !resumedNow || listening || aiBusy || lowPower || wakeRec != null) return
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED) return
        val onDevice = wakeOnDevice && Build.VERSION.SDK_INT >= 31 &&
            runCatching { android.speech.SpeechRecognizer.isOnDeviceRecognitionAvailable(this) }.getOrDefault(false)
        if (!onDevice && !android.speech.SpeechRecognizer.isRecognitionAvailable(this)) return
        val rec = runCatching {
            if (onDevice) android.speech.SpeechRecognizer.createOnDeviceSpeechRecognizer(this)
            else android.speech.SpeechRecognizer.createSpeechRecognizer(this)
        }.getOrNull() ?: return
        wakeRec = rec
        fun check(b: Bundle?): Boolean {
            val l = b?.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION) ?: return false
            if (l.any { hasName(it) || isGeminiCmd(it) }) {
                stopWake()
                orb.performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS)
                openGemini()
                return true
            }
            return false
        }
        rec.setRecognitionListener(object : android.speech.RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onPartialResults(partialResults: Bundle?) { check(partialResults) }
            override fun onEvent(eventType: Int, params: Bundle?) {}
            override fun onResults(results: Bundle?) { if (!check(results)) restartWake(250) }
            override fun onError(error: Int) {
                when (error) {
                    android.speech.SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> { stopWake(); return }
                    12, 13 -> wakeOnDevice = false       // máy chưa có gói tiếng Việt ngoại tuyến: dùng bộ nhận qua mạng
                }
                restartWake(if (error == android.speech.SpeechRecognizer.ERROR_RECOGNIZER_BUSY ||
                    error == android.speech.SpeechRecognizer.ERROR_NETWORK) 3000 else 400)
            }
        })
        val i = Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE, "vi-VN")
            .putExtra(android.speech.RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(android.speech.RecognizerIntent.EXTRA_MAX_RESULTS, 5)
            .putExtra(android.speech.RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            .putExtra(android.speech.RecognizerIntent.EXTRA_CALLING_PACKAGE, packageName)
        try { rec.startListening(i) } catch (_: Exception) { restartWake(3000) }
    }

    private fun restartWake(delay: Long) {
        wakeRec?.let { runCatching { it.destroy() } }
        wakeRec = null
        if (resumedNow && prefs.wakeWord) { main.removeCallbacks(wakeRun); main.postDelayed(wakeRun, delay) }
    }

    private fun stopWake() {
        main.removeCallbacks(wakeRun)
        wakeRec?.let { runCatching { it.cancel() }; runCatching { it.destroy() } }
        wakeRec = null
    }

    @Deprecated("Deprecated in Java")
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        @Suppress("DEPRECATION") super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_WAKE) {
            if (grantResults.firstOrNull() == android.content.pm.PackageManager.PERMISSION_GRANTED) startWake()
            else { prefs.wakeWord = false; console.append("Chưa có quyền micro nên chưa bật được gọi tên rảnh tay.") }
            return
        }
        if (requestCode == REQ_CONTACTS) {
            console.append(if (grantResults.firstOrNull() == android.content.pm.PackageManager.PERMISSION_GRANTED)
                "Đã có quyền danh bạ. Nói lại yêu cầu gọi/nhắn tin nhé." else "Chưa có quyền danh bạ nên chưa tìm được số theo tên.")
            return
        }
        if (requestCode != REQ_MIC) return
        if (grantResults.firstOrNull() == android.content.pm.PackageManager.PERMISSION_GRANTED) startVoice()
        else console.append("Chưa có quyền micro nên chưa nghe lệnh được. Có thể bật lại trong Cài đặt > Ứng dụng > XI KE Launcher > Quyền.")
    }

    /** Bỏ dấu, bỏ dấu câu ("Mở Zalo." -> "mo zalo"), gộp khoảng trắng. */
    private fun norm(s: String): String =
        AppEntry.fold(s).replace(Regex("[^a-z0-9]+"), " ").trim()

    /** Độ giống nhau 0..1 giữa hai chuỗi (khoảng cách sửa chữ). */
    private fun similar(a: String, b: String): Float {
        if (a.isEmpty() || b.isEmpty()) return 0f
        var prev = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            val cur = IntArray(b.length + 1); cur[0] = i
            for (j in 1..b.length) {
                cur[j] = minOf(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + if (a[i - 1] == b[j - 1]) 0 else 1)
            }
            prev = cur
        }
        return 1f - prev[b.length].toFloat() / maxOf(a.length, b.length)
    }

    /** Ứng dụng khớp tên nhất với câu nói (đã bỏ dấu). Khớp cả tên gói, ví dụ com.zing.zalo. */
    private fun bestApp(q0: String): AppEntry? {
        val q = norm(q0)
        if (q.isEmpty()) return null
        val hidden = prefs.hidden
        val base = allApps.filter { it.key !in hidden }
        val nq = q.replace(" ", "")
        fun name(a: AppEntry) = norm(a.label)
        fun flat(a: AppEntry) = name(a).replace(" ", "")
        fun pkg(a: AppEntry) = a.component.packageName.lowercase().split('.').filter { it.length >= 3 && it !in PKG_NOISE }
        base.firstOrNull { flat(it) == nq }?.let { return it }
        base.firstOrNull { flat(it).startsWith(nq) }?.let { return it }
        base.firstOrNull { name(it).split(' ').any { w -> w.isNotEmpty() && (w == nq || w.startsWith(q)) } }?.let { return it }
        base.firstOrNull { nq.length >= 3 && flat(it).contains(nq) }?.let { return it }
        base.firstOrNull { pkg(it).any { p -> p == nq } }?.let { return it }
        // Gần đúng: nhận giọng nói hay nghe sai một vài chữ ("da lo" -> "zalo")
        var best: AppEntry? = null; var score = 0f
        for (a in base) {
            val cands = listOf(flat(a)) + name(a).split(' ').filter { it.length >= 3 } + pkg(a)
            for (c in cands) {
                val sc = similar(nq, c)
                if (sc > score) { score = sc; best = a }
            }
        }
        return best?.takeIf { score >= (if (nq.length <= 4) 0.74f else 0.6f) }
    }

    /** Xử lý câu nói: "mở Zalo", "Zalo", "tìm thời tiết", "cài đặt", "hỏi Claude"... */
    private fun runVoice(heard: List<String>) {
        val said = heard[0].trim()
        if (heard.any { isGeminiCmd(it) }) { openGemini(); return }
        if (aiConfig() != null) {
            // Có trợ lý AI: mở thẳng nếu câu nói đúng tên ứng dụng, còn lại để AI hiểu và làm
            heard.firstNotNullOfOrNull { quickApp(it) }?.let { closeDrawer(); launch(it, null); return }
            askAgent(said); return
        }
        console.append("Bạn nói: \"$said\"")
        val prefixes = listOf("mo ung dung ", "mo app ", "mo giup ", "mo cho toi ", "mo ", "bat ", "chay ", "vao ", "khoi dong ", "open ")
        var wantedOpen = false
        var target = ""
        for (h in heard) {
            val full = norm(h)
            val xk = if (full.startsWith("xi ke ")) 2 else if (full.startsWith("xike ")) 1 else 0
            var q = full.removePrefix("xi ke ").removePrefix("xike ").trim()
            when {
                q == "cai dat" || q == "cau hinh" || q == "cai dat xike" -> { closeDrawer(); showSettings(); return }
                q == "ung dung" || q == "kho ung dung" || q == "mo kho ung dung" -> { openDrawer(focusSearch = false); return }
                q == "claude" || q == "mo claude" || q.startsWith("hoi claude") || q == "tro ly" -> { openClaude(); return }
            }
            val sp = listOf("tim kiem ", "tim ", "tra cuu ", "google ").firstOrNull { q.startsWith(it) }
            if (sp != null) {
                val drop = sp.trim().split(' ').size + xk
                webSearch(h.trim().split(Regex("\\s+")).drop(drop).joinToString(" ")); return
            }
            prefixes.firstOrNull { q.startsWith(it) }?.let { q = q.removePrefix(it).trim(); wantedOpen = true }
            q = q.removeSuffix(" di").removeSuffix(" len").removeSuffix(" nhe").removeSuffix(" giup toi").trim()
            if (target.isEmpty()) target = q
            val app = bestApp(q)
            if (app != null) {
                closeDrawer(); launch(app, null); return
            }
        }
        if (wantedOpen || said.split(Regex("\\s+")).size <= 2) {
            // Muốn mở ứng dụng nhưng không tìm thấy: mở kho với từ khoá để chọn tay
            console.append("Không tìm thấy ứng dụng \"$target\". Chọn trong kho nhé.")
            Toast.makeText(this, "Không tìm thấy ứng dụng \"$target\"", Toast.LENGTH_SHORT).show()
            openDrawer(focusSearch = false)
            search.setText(target)
            return
        }
        // Câu dài không phải lệnh mở: tìm trên mạng
        webSearch(said)
    }

    private fun webSearch(text: String) {
        if (text.isEmpty()) return
        val web = Intent(Intent.ACTION_WEB_SEARCH).putExtra("query", text)
        val fallback = Intent(Intent.ACTION_VIEW, Uri.parse("https://www.google.com/search?q=" + Uri.encode(text)))
        try { startActivity(web) } catch (_: Exception) { runCatching { startActivity(fallback) } }
        console.append("Đang tìm trên mạng: \"$text\"")
        closeDrawer()
    }

    // ---------- Trợ lý AI ----------
    private val aiExec = Executors.newSingleThreadExecutor()
    private var tts: android.speech.tts.TextToSpeech? = null
    private var ttsReady = false
    private var aiBusy = false
    private val agent by lazy { XikeAgent(hands) }

    private fun aiConfig(): XikeAgent.Config? = when (prefs.aiProvider) {
        "gemini" -> prefs.aiKeyGemini.takeIf { it.isNotBlank() }?.let {
            XikeAgent.Config(XikeAgent.Provider.GEMINI, it, prefs.aiModelGemini, prefs.commanderName) }
        "claude" -> prefs.aiKeyClaude.takeIf { it.isNotBlank() }?.let {
            XikeAgent.Config(XikeAgent.Provider.CLAUDE, it, prefs.aiModelClaude, prefs.commanderName) }
        else -> null
    }

    private fun aiLabel() = when (prefs.aiProvider) {
        "gemini" -> if (prefs.aiKeyGemini.isBlank()) "Gemini (chưa nhập key)" else "Gemini"
        "claude" -> if (prefs.aiKeyClaude.isBlank()) "Claude (chưa nhập key)" else "Claude"
        else -> "TẮT"
    }

    /** Câu gõ trông giống một yêu cầu (từ 3 chữ) thì để AI xử lý thay vì mở ứng dụng khớp tên. */
    private fun looksLikeRequest(q: String) = q.trim().split(Regex("\\s+")).size >= 3

    private fun askAgent(text: String) {
        val cfg = aiConfig() ?: return
        if (aiBusy) { console.append("XI KE đang xử lý yêu cầu trước, chờ chút nhé."); return }
        aiBusy = true
        stopWake()
        tts?.stop()
        console.append("Bạn: \"$text\"")
        console.append("XI KE đang suy nghĩ...")
        orb.active = true; orb.invalidate()
        val now = java.text.SimpleDateFormat("HH:mm, EEEE dd/MM/yyyy", java.util.Locale("vi", "VN")).format(java.util.Date())
        aiExec.execute {
            val answer = try {
                agent.ask(cfg, text, "Bây giờ: $now") { tool -> main.post { console.append(TOOL_NAMES[tool] ?: "Đang làm...") } }
            } catch (e: XikeAgent.AgentError) { e.message ?: "Lỗi trợ lý AI." }
            catch (e: Exception) { "Lỗi trợ lý AI: ${e.message}" }
            main.post {
                aiBusy = false
                main.postDelayed(wakeRun, 1500)
                if (!drawerOpen) { orb.active = false; orb.invalidate() }
                val clean = answer.replace(Regex("[*#_`>]+"), "").replace(Regex("\\s+"), " ").trim()
                console.append(clean)
                if (prefs.aiSpeak) speak(clean)
            }
        }
    }

    private fun speak(text: String) {
        val t = tts
        if (t != null && ttsReady) { t.speak(text, android.speech.tts.TextToSpeech.QUEUE_FLUSH, null, "xike"); return }
        if (t != null) return
        tts = android.speech.tts.TextToSpeech(this) { status ->
            if (status == android.speech.tts.TextToSpeech.SUCCESS) {
                tts?.language = java.util.Locale("vi", "VN")
                ttsReady = true
                tts?.speak(text, android.speech.tts.TextToSpeech.QUEUE_FLUSH, null, "xike")
            }
        }
    }

    /** Chạy trên luồng giao diện và chờ kết quả (gọi từ luồng của trợ lý AI). */
    private fun <T> onMain(block: () -> T): T {
        val latch = java.util.concurrent.CountDownLatch(1)
        var r: Result<T>? = null
        main.post { r = runCatching(block); latch.countDown() }
        latch.await(10, java.util.concurrent.TimeUnit.SECONDS)
        return (r ?: Result.failure(IllegalStateException("hết thời gian"))).getOrThrow()
    }

    private fun startOrFail(i: Intent): Boolean = try {
        startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true
    } catch (_: Exception) { false }

    private val hands = object : AgentHands {
        override fun run(tool: String, args: JSONObject): String = onMain { doTool(tool, args) }
    }

    private fun doTool(tool: String, a: JSONObject): String {
        fun s(k: String) = a.optString(k).trim()
        return when (tool) {
            "open_app" -> {
                val app = quickApp(s("name")) ?: bestApp(s("name"))
                if (app == null) "Không tìm thấy ứng dụng \"${s("name")}\". Hãy gọi list_apps để xem tên đúng."
                else { closeDrawer(); launch(app, null); "Đã mở ${app.label}." }
            }
            "list_apps" -> allApps.filter { it.key !in prefs.hidden }.joinToString(", ") { it.label }
            "web_search" -> { webSearch(s("query")); "Đã mở kết quả tìm kiếm trong trình duyệt." }
            "open_url" -> {
                val u = s("url").let { if (it.startsWith("http")) it else "https://$it" }
                if (startOrFail(Intent(Intent.ACTION_VIEW, Uri.parse(u)))) "Đã mở $u." else "Không mở được địa chỉ này."
            }
            "set_timer" -> {
                val sec = a.optInt("seconds", 0)
                if (sec <= 0) "Số giây không hợp lệ." else {
                    val i = Intent(android.provider.AlarmClock.ACTION_SET_TIMER)
                        .putExtra(android.provider.AlarmClock.EXTRA_LENGTH, sec)
                        .putExtra(android.provider.AlarmClock.EXTRA_SKIP_UI, true)
                    if (s("label").isNotEmpty()) i.putExtra(android.provider.AlarmClock.EXTRA_MESSAGE, s("label"))
                    if (startOrFail(i)) "Đã đặt hẹn giờ ${sec / 60} phút ${sec % 60} giây." else "Ứng dụng đồng hồ không nhận hẹn giờ."
                }
            }
            "set_alarm" -> {
                val h = a.optInt("hour").coerceIn(0, 23); val m = a.optInt("minute").coerceIn(0, 59)
                val i = Intent(android.provider.AlarmClock.ACTION_SET_ALARM)
                    .putExtra(android.provider.AlarmClock.EXTRA_HOUR, h)
                    .putExtra(android.provider.AlarmClock.EXTRA_MINUTES, m)
                    .putExtra(android.provider.AlarmClock.EXTRA_SKIP_UI, true)
                if (s("label").isNotEmpty()) i.putExtra(android.provider.AlarmClock.EXTRA_MESSAGE, s("label"))
                if (startOrFail(i)) "Đã đặt báo thức $h:${"%02d".format(m)}." else "Ứng dụng đồng hồ không nhận báo thức."
            }
            "find_contact" -> findContact(s("name"))
            "dial" -> if (startOrFail(Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(s("number"))))))
                "Đã mở trình gọi với số ${s("number")}, người dùng tự bấm gọi." else "Không mở được trình gọi điện."
            "compose_sms" -> if (startOrFail(Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + Uri.encode(s("number")))).putExtra("sms_body", s("text"))))
                "Đã soạn sẵn tin nhắn, người dùng tự bấm gửi." else "Không mở được ứng dụng tin nhắn."
            "navigate" -> {
                val d = Uri.encode(s("destination"))
                if (startOrFail(Intent(Intent.ACTION_VIEW, Uri.parse("google.navigation:q=$d"))) ||
                    startOrFail(Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=$d"))))
                    "Đã mở chỉ đường tới ${s("destination")}." else "Không có ứng dụng bản đồ."
            }
            "flashlight" -> {
                val cm = getSystemService(android.hardware.camera2.CameraManager::class.java)
                val id = cm?.cameraIdList?.firstOrNull {
                    cm.getCameraCharacteristics(it).get(android.hardware.camera2.CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
                }
                if (cm == null || id == null) "Máy không có đèn pin." else {
                    val on = a.optBoolean("on", true)
                    cm.setTorchMode(id, on); if (on) "Đã bật đèn pin." else "Đã tắt đèn pin."
                }
            }
            "open_settings" -> {
                val act = when (s("page").lowercase()) {
                    "wifi" -> Settings.ACTION_WIFI_SETTINGS
                    "bluetooth" -> Settings.ACTION_BLUETOOTH_SETTINGS
                    "display" -> Settings.ACTION_DISPLAY_SETTINGS
                    "sound" -> Settings.ACTION_SOUND_SETTINGS
                    "battery" -> Intent.ACTION_POWER_USAGE_SUMMARY
                    "location" -> Settings.ACTION_LOCATION_SOURCE_SETTINGS
                    "apps" -> Settings.ACTION_APPLICATION_SETTINGS
                    "data" -> Settings.ACTION_DATA_USAGE_SETTINGS
                    "notifications" -> "android.settings.NOTIFICATION_SETTINGS"
                    else -> Settings.ACTION_SETTINGS
                }
                if (startOrFail(Intent(act)) || startOrFail(Intent(Settings.ACTION_SETTINGS))) "Đã mở cài đặt." else "Không mở được cài đặt."
            }
            "play_media" -> {
                val q = s("query")
                val yt = Intent(Intent.ACTION_SEARCH).setPackage("com.google.android.youtube").putExtra("query", q)
                val play = Intent(android.provider.MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).putExtra(android.app.SearchManager.QUERY, q)
                when {
                    startOrFail(yt) -> "Đã tìm \"$q\" trên YouTube."
                    startOrFail(play) -> "Đã phát \"$q\"."
                    startOrFail(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + Uri.encode(q)))) -> "Đã mở YouTube tìm \"$q\"."
                    else -> "Không có ứng dụng phát nhạc hay video."
                }
            }
            "device_status" -> {
                val mi = ActivityManager.MemoryInfo().also { getSystemService(ActivityManager::class.java)!!.getMemoryInfo(it) }
                val st = StatFs(Environment.getDataDirectory().path)
                "Pin ${orb.battery}%${if (orb.charging) ", đang sạc" else ""}. RAM đang dùng ${((1f - mi.availMem.toFloat() / mi.totalMem) * 100).toInt()}%. " +
                    "Bộ nhớ trống ${st.availableBytes / 1_000_000_000} GB trên ${st.totalBytes / 1_000_000_000} GB."
            }
            "launcher_action" -> when (s("action")) {
                "open_drawer" -> { openDrawer(focusSearch = false); "Đã mở kho ứng dụng." }
                "settings" -> { showSettings(); "Đã mở bảng cấu hình XI KE." }
                "open_claude" -> { openClaude(); "Đang mở Claude." }
                "open_gemini" -> { openGemini(); "Đã mở trợ lý Gemini của máy." }
                else -> "Thao tác không hợp lệ."
            }
            else -> "Công cụ không tồn tại."
        }
    }

    /** Tìm trong danh bạ (bỏ dấu, khớp gần đúng). Lần đầu sẽ xin quyền đọc danh bạ. */
    private fun findContact(name: String): String {
        if (checkSelfPermission(android.Manifest.permission.READ_CONTACTS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(android.Manifest.permission.READ_CONTACTS), REQ_CONTACTS)
            return "Chưa có quyền đọc danh bạ. Máy đang hỏi quyền: nhờ người dùng bấm Cho phép rồi nói lại yêu cầu."
        }
        val q = norm(name).removePrefix("cho ").trim()
        if (q.isEmpty()) return "Thiếu tên cần tìm."
        val nq = q.replace(" ", "")
        val found = LinkedHashMap<String, MutableSet<String>>()
        val proj = arrayOf(android.provider.ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            android.provider.ContactsContract.CommonDataKinds.Phone.NUMBER)
        contentResolver.query(android.provider.ContactsContract.CommonDataKinds.Phone.CONTENT_URI, proj, null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val n = c.getString(0) ?: continue
                val num = c.getString(1)?.replace(Regex("[^0-9+]"), "") ?: continue
                found.getOrPut(n) { linkedSetOf() }.add(num)
            }
        }
        if (found.isEmpty()) return "Danh bạ trống hoặc không đọc được."
        val scored = found.entries.map { (n, nums) ->
            val nn = norm(n); val flat = nn.replace(" ", "")
            val sc = when {
                nn == q -> 1f
                nn.split(' ').any { it == q } || flat == nq -> 0.95f
                nn.contains(q) || flat.contains(nq) -> 0.85f
                else -> maxOf(similar(nq, flat), nn.split(' ').maxOfOrNull { similar(nq, it) } ?: 0f) * 0.8f
            }
            Triple(n, nums, sc)
        }.filter { it.third >= 0.5f }.sortedByDescending { it.third }.take(5)
        if (scored.isEmpty()) return "Không thấy ai tên \"$name\" trong danh bạ."
        return scored.joinToString("; ") { (n, nums, _) -> "$n: ${nums.joinToString(", ")}" }
    }

    private fun showAiSettings() {
        fun mask(k: String) = if (k.isBlank()) "chưa nhập" else "••••" + k.takeLast(4)
        val items = listOf<Pair<String, () -> Unit>>(
            "Bộ não AI: ${aiLabel()}" to {
                val opts = arrayOf("Tắt (chỉ mở ứng dụng theo tên)", "Gemini", "Claude")
                val cur = when (prefs.aiProvider) { "gemini" -> 1; "claude" -> 2; else -> 0 }
                dialog().setTitle("Bộ não AI").setSingleChoiceItems(opts, cur) { d, i ->
                    d.dismiss()
                    prefs.aiProvider = arrayOf("off", "gemini", "claude")[i]
                    agent.forget()
                    if (i > 0 && aiConfig() == null) askSecret(if (i == 1) "Gemini API key" else "Claude API key", i == 1)
                    else showAiSettings()
                }.show()
            },
            "Gemini API key: ${mask(prefs.aiKeyGemini)}" to { askSecret("Gemini API key", true) },
            "Mô hình Gemini: ${prefs.aiModelGemini}" to {
                askLong("Mô hình Gemini", prefs.aiModelGemini) { prefs.aiModelGemini = it; showAiSettings() } },
            "Claude API key: ${mask(prefs.aiKeyClaude)}" to { askSecret("Claude API key", false) },
            "Mô hình Claude: ${prefs.aiModelClaude}" to {
                askLong("Mô hình Claude", prefs.aiModelClaude) { prefs.aiModelClaude = it; showAiSettings() } },
            "Tên trợ lý Gemini: ${prefs.geminiName}" to {
                askLong("Tên gọi trợ lý Gemini", prefs.geminiName) { prefs.geminiName = it.uppercase(); showAiSettings() } },
            "Gọi ${prefs.geminiName} rảnh tay ở màn hình chính: ${if (prefs.wakeWord) "BẬT" else "TẮT"}" to {
                prefs.wakeWord = !prefs.wakeWord
                if (prefs.wakeWord) {
                    if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED)
                        requestPermissions(arrayOf(android.Manifest.permission.RECORD_AUDIO), REQ_WAKE)
                    else startWake()
                    console.append("Cứ gọi \"${prefs.geminiName}\" khi đang ở màn hình chính là mở Gemini.")
                } else stopWake()
                showAiSettings()
            },
            "Nhấn giữ lõi: ${if (prefs.holdGemini) "mở ${prefs.geminiName} (Gemini)" else "XI KE nghe lệnh"}" to {
                prefs.holdGemini = !prefs.holdGemini; showAiSettings() },
            "Đọc to câu trả lời: ${if (prefs.aiSpeak) "BẬT" else "TẮT"}" to { prefs.aiSpeak = !prefs.aiSpeak; showAiSettings() },
            "Xoá trí nhớ hội thoại" to { agent.forget(); console.append("Đã xoá trí nhớ hội thoại.") },
        )
        dialog().setTitle("🤖  TRỢ LÝ AI XI KE")
            .setItems(items.map { it.first }.toTypedArray()) { _, i -> items[i].second() }
            .setNegativeButton("Đóng", null).show()
    }

    private fun askSecret(title: String, gemini: Boolean) {
        val input = EditText(this).apply {
            isSingleLine = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            hint = if (gemini) "Dán key từ aistudio.google.com" else "Dán key từ console.anthropic.com"
        }
        val wrap = FrameLayout(this).apply { setPadding(dpi(20f), dpi(8f), dpi(20f), 0); addView(input) }
        dialog().setTitle(title).setView(wrap)
            .setPositiveButton("Lưu") { _, _ ->
                val k = input.text.toString().trim()
                if (k.isNotEmpty()) {
                    if (gemini) prefs.aiKeyGemini = k else prefs.aiKeyClaude = k
                    agent.forget()
                    console.append("Đã lưu $title. Nhấn giữ lõi XI KE rồi nói yêu cầu.")
                }
                showAiSettings()
            }
            .setNegativeButton("Huỷ") { _, _ -> showAiSettings() }.show()
    }

    private fun askLong(title: String, initial: String, onOk: (String) -> Unit) {
        val input = EditText(this).apply { setText(initial); setSelection(text.length); isSingleLine = true }
        val wrap = FrameLayout(this).apply { setPadding(dpi(20f), dpi(8f), dpi(20f), 0); addView(input) }
        dialog().setTitle(title).setView(wrap)
            .setPositiveButton("OK") { _, _ -> onOk(input.text.toString().trim()); agent.forget() }
            .setNegativeButton("Huỷ", null).show()
    }

    // ---------- Kho ứng dụng ----------
    private fun openDrawer(focusSearch: Boolean) {
        if (drawerOpen) return
        drawerOpen = true
        orb.active = true; orb.invalidate()
        drawer.visibility = View.VISIBLE
        drawer.alpha = 0f
        drawer.translationY = dp(60f)
        drawer.animate().alpha(1f).translationY(0f).setDuration(220).start()
        home.animate().alpha(0f).scaleX(0.94f).scaleY(0.94f).setDuration(220).start()
        if (focusSearch) {
            search.requestFocus()
            main.postDelayed({
                getSystemService(InputMethodManager::class.java)!!.showSoftInput(search, InputMethodManager.SHOW_IMPLICIT)
            }, 120)
        }
    }

    private fun closeDrawer() {
        if (!drawerOpen) return
        drawerOpen = false
        orb.active = false; orb.invalidate()
        getSystemService(InputMethodManager::class.java)!!.hideSoftInputFromWindow(search.windowToken, 0)
        search.clearFocus()
        drawer.animate().alpha(0f).translationY(dp(60f)).setDuration(180).withEndAction {
            drawer.visibility = View.GONE
            if (search.text.isNotEmpty()) search.setText("")
            grid.setSelection(0)
        }.start()
        home.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(220).start()
    }

    private fun applyFilter() {
        val q = AppEntry.fold(search.text.toString().trim()).removePrefix("mo ").trim()
        val hidden = prefs.hidden
        val base = allApps.filter { it.key !in hidden }
        visibleApps = if (q.isEmpty()) base else {
            // Ưu tiên tên bắt đầu bằng từ khoá, sau đó tên có chứa từ khoá, rồi chữ cái đầu mỗi từ
            val starts = base.filter { it.search.startsWith(q) }
            val words = base.filter { it !in starts && it.search.split(' ').any { w -> w.startsWith(q) } }
            val contains = base.filter { it !in starts && it !in words && it.search.contains(q) }
            val initials = base.filter {
                it !in starts && it !in words && it !in contains &&
                    it.search.split(' ').filter { w -> w.isNotEmpty() }.joinToString("") { w -> w.take(1) }.startsWith(q)
            }
            starts + words + contains + initials
        }
        drawerTitle.text = if (q.isEmpty()) "// KHO ỨNG DỤNG [${base.size}]"
        else "// KẾT QUẢ QUÉT: ${visibleApps.size}" + if (visibleApps.isEmpty()) "  •  ENTER = TÌM TRÊN WEB" else "  •  ENTER = MỞ"
        adapter.notifyDataSetChanged()
    }

    /** Xử lý Enter trong ô lệnh. */
    private fun runCommand(raw: String) {
        val text = raw.trim()
        if (text.isEmpty()) return
        val q = AppEntry.fold(text)
        when {
            q == "cai dat" || q == "settings" || q == "cau hinh xike" -> { closeDrawer(); showSettings() }
            isGeminiCmd(text) -> openGemini()
            q == "an" || q == "ung dung an" -> { closeDrawer(); showHiddenApps() }
            q == "tien ich" || q == "widget" -> { closeDrawer(); pickWidget() }
            visibleApps.isNotEmpty() && !(aiConfig() != null && looksLikeRequest(q)) -> launch(visibleApps[0], null)
            aiConfig() != null -> { closeDrawer(); askAgent(text) }
            else -> webSearch(text)
        }
    }

    private inner class AppAdapter : BaseAdapter() {
        override fun getCount() = visibleApps.size
        override fun getItem(position: Int) = visibleApps[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
            val tile = (convertView as? AppTile) ?: AppTile(this@LauncherActivity)
            tile.bind(visibleApps[position], prefs.hologramIcons)
            return tile
        }
    }

    /** Ô ứng dụng: biểu tượng tròn kiểu lõi XI KE thu nhỏ + tên kiểu terminal. */
    private inner class AppTile(ctx: Context, small: Boolean = false) : LinearLayout(ctx) {
        val icon = OrbitIconView(ctx, if (small) 52f else 56f)
        val name = TextView(ctx).hudStyle(9f, 0xFFC9D6DC.toInt(), glow = false)

        init {
            orientation = VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            addView(icon)
            name.apply {
                maxLines = 1; isSingleLine = true
                ellipsize = android.text.TextUtils.TruncateAt.END
                gravity = Gravity.CENTER
                setPadding(0, dpi(2f), 0, 0)
            }
            addView(name, LayoutParams(-1, -2))
        }

        fun bind(app: AppEntry, holo: Boolean) {
            name.text = app.label
            icon.icon = app.icon
            icon.iconFilter = if (holo) holoFilter else null
            icon.animating = prefs.animations && !lowPower && prefs.hudIcons
            icon.plain = !prefs.hudIcons
            contentDescription = app.label
        }

        fun bindFolder(name: String, apps: List<AppEntry>, holo: Boolean) {
            this.name.text = name
            icon.icon = FolderIcon(apps.map { it.icon })
            icon.iconFilter = if (holo) holoFilter else null
            icon.animating = prefs.animations && !lowPower && prefs.hudIcons
            icon.plain = !prefs.hudIcons
            contentDescription = "Thư mục $name"
        }
    }

    // ---------- Dock ----------
    private fun renderDock() {
        dock.removeAllViews()
        val byKey = allApps.associateBy { it.key }
        val folders = prefs.folders
        val items = prefs.pinned.filter { it.startsWith(LauncherPrefs.FOLDER) && folders.containsKey(it.removePrefix(LauncherPrefs.FOLDER)) || byKey.containsKey(it) }
            .take(LauncherPrefs.MAX_DOCK)
        if (items.isEmpty()) {
            dock.addView(label("[ DOCK TRỐNG — NHẤN GIỮ ỨNG DỤNG TRONG KHO ĐỂ GHIM ]", 9.5f, Hud.TEXT_DIM, glow = false).apply {
                gravity = Gravity.CENTER; setPadding(0, dpi(10f), 0, dpi(10f))
            }, LinearLayout.LayoutParams(-1, -2))
            return
        }
        for (key in items) {
            val tile = AppTile(this, small = true)
            tile.isClickable = true
            if (key.startsWith(LauncherPrefs.FOLDER)) {
                val fname = key.removePrefix(LauncherPrefs.FOLDER)
                val members = folders[fname].orEmpty().mapNotNull { byKey[it] }
                tile.bindFolder(fname, members, prefs.hologramIcons)
                tile.setOnClickListener { showFolder(fname) }
                tile.setOnLongClickListener { showFolderMenu(fname); true }
            } else {
                val app = byKey.getValue(key)
                tile.bind(app, prefs.hologramIcons)
                tile.setOnClickListener { launch(app, it) }
                tile.setOnLongClickListener { showAppMenu(app); true }
            }
            dock.addView(tile, LinearLayout.LayoutParams(0, -2, 1f).apply { leftMargin = dpi(3f); rightMargin = dpi(3f) })
        }
    }

    // ---------- Thư mục ----------
    private fun showFolder(name: String) {
        val byKey = allApps.associateBy { it.key }
        val apps = prefs.folders[name].orEmpty().mapNotNull { byKey[it] }
        if (apps.isEmpty()) { Toast.makeText(this, "Thư mục trống", Toast.LENGTH_SHORT).show(); return }
        var dlg: AlertDialog? = null
        val g = GridView(this).apply {
            numColumns = 4
            verticalSpacing = dpi(10f)
            setPadding(dpi(10f), dpi(14f), dpi(10f), dpi(6f))
            adapter = object : BaseAdapter() {
                override fun getCount() = apps.size
                override fun getItem(i: Int) = apps[i]
                override fun getItemId(i: Int) = i.toLong()
                override fun getView(i: Int, cv: View?, parent: ViewGroup): View =
                    ((cv as? AppTile) ?: AppTile(this@LauncherActivity)).also { it.bind(apps[i], prefs.hologramIcons) }
            }
            setOnItemClickListener { _, v, i, _ -> dlg?.dismiss(); launch(apps[i], v) }
            setOnItemLongClickListener { _, _, i, _ ->
                dlg?.dismiss()
                dialog().setTitle(apps[i].label)
                    .setItems(arrayOf("▶  Mở", "⇱  Bỏ khỏi thư mục $name")) { _, which ->
                        if (which == 0) launch(apps[i], null) else removeFromFolder(name, apps[i].key)
                    }.show()
                true
            }
        }
        dlg = dialog().setTitle("▦  $name").setView(g).setNegativeButton("Đóng", null).show()
    }

    private fun showFolderMenu(name: String) {
        val key = LauncherPrefs.FOLDER + name
        val items = mutableListOf<Pair<String, () -> Unit>>()
        items += "▦  Mở thư mục" to { showFolder(name) }
        items += "✎  Đổi tên" to {
            askText("Tên thư mục", name) { nn ->
                if (nn == name) return@askText
                if (prefs.folders.containsKey(nn)) { Toast.makeText(this, "Đã có thư mục $nn", Toast.LENGTH_SHORT).show(); return@askText }
                prefs.folders = prefs.folders.mapKeys { if (it.key == name) nn else it.key }
                prefs.pinned = prefs.pinned.map { if (it == key) LauncherPrefs.FOLDER + nn else it }
                renderDock()
            }
        }
        if (prefs.pinned.indexOf(key) > 0) items += "◀  Dời sang trái trong dock" to {
            val l = prefs.pinned.toMutableList(); val i = l.indexOf(key)
            l.removeAt(i); l.add(i - 1, key); prefs.pinned = l; renderDock()
        }
        items += "✕  Xoá thư mục (ứng dụng vẫn còn trong kho)" to {
            prefs.folders = prefs.folders - name
            prefs.pinned = prefs.pinned - key
            renderDock()
        }
        dialog().setTitle("Thư mục $name")
            .setItems(items.map { it.first }.toTypedArray()) { _, i -> items[i].second() }
            .show()
    }

    private fun addToFolder(app: AppEntry) {
        val names = prefs.folders.keys.toList()
        val labels = names.map { "▦  $it" } + "＋  Thư mục mới…"
        dialog().setTitle("Thêm ${app.label} vào thư mục")
            .setItems(labels.toTypedArray()) { _, i ->
                if (i < names.size) putInFolder(names[i], app)
                else askText("Tên thư mục mới", "") { n -> putInFolder(n, app) }
            }.show()
    }

    private fun putInFolder(name: String, app: AppEntry) {
        val f = prefs.folders.toMutableMap()
        val list = f[name].orEmpty()
        if (app.key !in list) f[name] = list + app.key
        prefs.folders = f
        // Ứng dụng đã vào thư mục thì bỏ ô riêng trên dock; thư mục mới thì ghim vào dock
        var pinned = prefs.pinned - app.key
        val key = LauncherPrefs.FOLDER + name
        if (key !in pinned) {
            if (pinned.size >= LauncherPrefs.MAX_DOCK) Toast.makeText(this, "Dock đã đầy, bỏ ghim bớt để hiện thư mục $name", Toast.LENGTH_LONG).show()
            else pinned = pinned + key
        }
        prefs.pinned = pinned
        renderDock()
        console.append("Đã cho ${app.label} vào thư mục $name.")
    }

    private fun removeFromFolder(name: String, appKey: String) {
        val f = prefs.folders.toMutableMap()
        val rest = f[name].orEmpty() - appKey
        if (rest.isEmpty()) { f.remove(name); prefs.pinned = prefs.pinned - (LauncherPrefs.FOLDER + name) } else f[name] = rest
        prefs.folders = f
        renderDock()
    }

    private fun askText(title: String, initial: String, onOk: (String) -> Unit) {
        val input = EditText(this).apply { setText(initial); setSelection(text.length); isSingleLine = true }
        val wrap = FrameLayout(this).apply { setPadding(dpi(20f), dpi(8f), dpi(20f), 0); addView(input) }
        dialog().setTitle(title).setView(wrap)
            .setPositiveButton("OK") { _, _ ->
                val v = input.text.toString().trim().replace("\n", " ")
                if (v.isNotEmpty()) onOk(v.take(24))
            }
            .setNegativeButton("Huỷ", null).show()
    }

    // ---------- Nạp danh sách ứng dụng ----------
    private val appsCallback = object : LauncherApps.Callback() {
        override fun onPackageRemoved(packageName: String, user: UserHandle) = reloadApps()
        override fun onPackageAdded(packageName: String, user: UserHandle) = reloadApps()
        override fun onPackageChanged(packageName: String, user: UserHandle) = reloadApps()
        override fun onPackagesAvailable(packageNames: Array<out String>, user: UserHandle, replacing: Boolean) = reloadApps()
        override fun onPackagesUnavailable(packageNames: Array<out String>, user: UserHandle, replacing: Boolean) = reloadApps()
    }

    private fun reloadApps() {
        io.execute {
            val um = getSystemService(UserManager::class.java)!!
            val density = resources.displayMetrics.densityDpi
            val list = um.userProfiles.flatMap { user ->
                val serial = um.getSerialNumberForUser(user)
                runCatching { launcherApps.getActivityList(null, user) }.getOrDefault(emptyList())
                    .filter { it.componentName.packageName != packageName }
                    .map { AppEntry(it, it.componentName.flattenToShortString() + "#" + serial) }
            }.sortedBy { it.search }
            // Hiện danh sách ngay, biểu tượng nạp dần
            main.post { onAppsLoaded(list) }
            for (app in list) {
                app.icon = runCatching { app.info.getBadgedIcon(maxOf(density, android.util.DisplayMetrics.DENSITY_XXXHIGH)) }.getOrNull()
            }
            main.post { adapter.notifyDataSetChanged(); renderDock() }
        }
    }

    private fun onAppsLoaded(list: List<AppEntry>) {
        val old = allApps
        // Giữ lại biểu tượng đã nạp để khỏi nhấp nháy
        val oldIcons = old.associate { it.key to it.icon }
        list.forEach { if (it.icon == null) it.icon = oldIcons[it.key] }
        allApps = list
        // Dọn các ứng dụng đã gỡ khỏi dock
        val keys = list.map { it.key }.toSet()
        val pinned = prefs.pinned
        if (list.isNotEmpty()) {
            val folders = prefs.folders
            val clean = folders.mapValues { (_, l) -> l.filter { it in keys } }.filterValues { it.isNotEmpty() }
            if (clean != folders) prefs.folders = clean
            val okPinned = pinned.filter { it in keys || it.startsWith(LauncherPrefs.FOLDER) && clean.containsKey(it.removePrefix(LauncherPrefs.FOLDER)) }
            if (okPinned != pinned) prefs.pinned = okPinned
        }
        applyFilter()
        renderDock()
        if (!booted) { booted = true; bootSequence(list.size) }
    }

    private fun bootSequence(appCount: Int) {
        val h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        val name = prefs.commanderName
        val greet = when (h) {
            in 5..10 -> "Chào buổi sáng, $name."
            in 11..13 -> "Chào buổi trưa, $name."
            in 14..17 -> "Chào buổi chiều, $name."
            in 18..21 -> "Chào buổi tối, $name."
            else -> "Đã khuya rồi, $name. Nhớ nghỉ ngơi."
        }
        console.play(
            "Khởi động lõi XI KE... OK",
            "Đồng bộ $appCount ứng dụng... OK",
            if (prefs.showOrb) "$greet Chạm lõi để gặp Claude." else greet
        )
    }

    // ---------- Mở ứng dụng ----------
    private fun launch(app: AppEntry, from: View?) {
        startApp(app, from)
    }

    private fun startApp(app: AppEntry, from: View?) {
        val bounds = from?.let { v -> IntArray(2).also { v.getLocationOnScreen(it) }.let { Rect(it[0], it[1], it[0] + v.width, it[1] + v.height) } }
        val opts = from?.let { android.app.ActivityOptions.makeScaleUpAnimation(it, 0, 0, it.width, it.height).toBundle() }
        try {
            launcherApps.startMainActivity(app.component, app.user, bounds, opts)
            console.append("Đã mở ${app.label}.")
        } catch (e: Exception) {
            Toast.makeText(this, "Không mở được ${app.label}", Toast.LENGTH_SHORT).show()
        }
        if (drawerOpen) main.postDelayed({ closeDrawer() }, 350)
    }

    private fun openPackageFor(intent: Intent) {
        runCatching { startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    }

    @SuppressLint("WrongConstant")
    private fun expandNotifications() {
        // Vuốt xuống ở màn hình chính: kéo thanh thông báo (cần quyền EXPAND_STATUS_BAR)
        runCatching {
            val sb = getSystemService("statusbar")
            Class.forName("android.app.StatusBarManager").getMethod("expandNotificationsPanel").invoke(sb)
        }
    }

    // ---------- Menu ứng dụng ----------
    private fun dialog() = AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)

    private fun showAppMenu(app: AppEntry) {
        val pinned = prefs.pinned
        val isPinned = app.key in pinned
        val items = mutableListOf<Pair<String, () -> Unit>>()
        items += "▶  Mở" to { launch(app, null) }
        if (isPinned) items += "◇  Bỏ ghim khỏi dock" to { prefs.pinned = pinned - app.key; renderDock() }
        else items += "◆  Ghim vào dock" to {
            if (pinned.size >= LauncherPrefs.MAX_DOCK) Toast.makeText(this, "Dock tối đa ${LauncherPrefs.MAX_DOCK} ứng dụng", Toast.LENGTH_SHORT).show()
            else { prefs.pinned = pinned + app.key; renderDock(); console.append("Đã ghim ${app.label} vào dock.") }
        }
        if (isPinned && pinned.indexOf(app.key) > 0) items += "◀  Dời sang trái trong dock" to {
            val l = pinned.toMutableList(); val i = l.indexOf(app.key)
            l.removeAt(i); l.add(i - 1, app.key); prefs.pinned = l; renderDock()
        }
        items += "▦  Thêm vào thư mục…" to { addToFolder(app) }
        prefs.folders.filterValues { app.key in it }.keys.forEach { f ->
            items += "⇱  Bỏ khỏi thư mục $f" to { removeFromFolder(f, app.key) }
        }
        items += "⊘  Ẩn khỏi kho ứng dụng" to {
            prefs.hidden = prefs.hidden + app.key
            prefs.pinned = prefs.pinned - app.key
            applyFilter(); renderDock()
            console.append("Đã ẩn ${app.label}. Gõ \"an\" để xem lại.")
        }
        items += "ⓘ  Thông tin ứng dụng" to {
            runCatching { launcherApps.startAppDetailsActivity(app.component, app.user, null, null) }
        }
        items += "✕  Gỡ cài đặt" to {
            runCatching {
                @Suppress("DEPRECATION")
                startActivity(Intent(Intent.ACTION_UNINSTALL_PACKAGE, Uri.parse("package:" + app.component.packageName))
                    .putExtra(Intent.EXTRA_USER, app.user))
            }
        }
        dialog().setTitle(app.label)
            .setItems(items.map { it.first }.toTypedArray()) { _, i -> items[i].second() }
            .show()
    }

    // ---------- Bảng cấu hình ----------
    private fun showSettings() {
        fun onOff(b: Boolean) = if (b) "BẬT" else "TẮT"
        val themeName = Hud.THEMES.getOrElse(prefs.theme) { Hud.THEMES[0] }.first
        val items = mutableListOf<Pair<String, () -> Unit>>()
        update?.let { u -> items += "⬆  CẬP NHẬT LÊN BẢN 1.0.${u.build}" to { startUpdate(u) } }
        items += listOf<Pair<String, () -> Unit>>(
            "Đặt XI KE làm màn hình chính mặc định" to {
                runCatching { startActivity(Intent(Settings.ACTION_HOME_SETTINGS)) }
                    .onFailure { runCatching { startActivity(Intent(Settings.ACTION_SETTINGS)) } }
            },
            "Màu giao diện: $themeName" to { pickTheme() },
            "Nhuộm biểu tượng theo màu giao diện: ${onOff(prefs.hologramIcons)}" to {
                prefs.hologramIcons = !prefs.hologramIcons; adapter.notifyDataSetChanged(); renderDock()
            },
            "Hiệu ứng chuyển động: ${onOff(prefs.animations)}" to {
                prefs.animations = !prefs.animations; setAnimating(true); adapter.notifyDataSetChanged(); renderDock()
            },
            "Tự tiết kiệm pin khi máy bật chế độ tiết kiệm: ${onOff(prefs.autoBattery)}" to {
                prefs.autoBattery = !prefs.autoBattery; applyPowerMode()
            },
            "Lõi XI KE hình tròn: ${onOff(prefs.showOrb)}" to { toggleOrb() },
            "Cá voi ánh sao: ${onOff(prefs.whale)}" to {
                prefs.whale = !prefs.whale
                if (!wallpaperMode) hudBg.whale = if (prefs.whale) WhaleLayer(this) else null
            },
            "Rồng đôi bay đuổi nhau: ${onOff(prefs.dragons)}" to {
                prefs.dragons = !prefs.dragons
                if (!wallpaperMode) hudBg.dragons = if (prefs.dragons) DragonPair() else null
            },
            "Nhìn xuyên hình nền điện thoại: ${onOff(prefs.showWallpaper)}" to {
                prefs.showWallpaper = !prefs.showWallpaper
                hudBg.bgAlpha = if (prefs.showWallpaper) 150 else 255
            },
            "◉ Hình nền động XI KE (màn hình khóa)" to { setLiveWallpaper() },
            "▣ Ảnh nền XI KE cho cả máy (màn hình chính + khóa)" to { confirmStaticWallpaper() },
            "Đổi hình nền điện thoại" to {
                runCatching { startActivity(Intent.createChooser(Intent(Intent.ACTION_SET_WALLPAPER), "Chọn hình nền")) }
            },
            "🤖 Trợ lý AI: ${aiLabel()}" to { showAiSettings() },
            "Tên gọi của bạn: ${prefs.commanderName}" to { askName() },
            "＋ Thêm tiện ích (widget)" to { pickWidget() },
            "－ Gỡ tiện ích (${prefs.widgets.size})" to { showRemoveWidgets() },
            "Ứng dụng đã ẩn (${prefs.hidden.size})" to { showHiddenApps() },
            "⤓  Sao lưu cài đặt ra file" to { backupPrefs() },
            "⤒  Khôi phục cài đặt từ file" to { restorePrefs() },
            "🖥  Màn hình: ${screenLine()}" to { showScreenInfo() },
            "⟳  Kiểm tra cập nhật (đang dùng bản 1.0.${Updater.currentBuild(this)})" to { checkUpdate(manual = true) },
            "Cài đặt Android" to { runCatching { startActivity(Intent(Settings.ACTION_SETTINGS)) } }
        )
        dialog().setTitle("⚙  CẤU HÌNH XI KE")
            .setItems(items.map { it.first }.toTypedArray()) { _, i -> items[i].second() }
            .setNegativeButton("Đóng", null)
            .show()
    }

    /** Tuỳ chọn bật/tắt giao diện (mở từ nút "GIAO DIỆN" trong kho ứng dụng). */
    private fun showLookSettings() {
        fun onOff(b: Boolean) = if (b) "BẬT" else "TẮT"
        val themeName = Hud.THEMES.getOrElse(prefs.theme) { Hud.THEMES[0] }.first
        val items = listOf<Pair<String, () -> Unit>>(
            "Khung HUD quanh biểu tượng: ${onOff(prefs.hudIcons)}" to {
                prefs.hudIcons = !prefs.hudIcons; adapter.notifyDataSetChanged(); renderDock() },
            "Nhuộm biểu tượng theo màu giao diện: ${onOff(prefs.hologramIcons)}" to {
                prefs.hologramIcons = !prefs.hologramIcons; adapter.notifyDataSetChanged(); renderDock() },
            "Hiệu ứng chuyển động: ${onOff(prefs.animations)}" to {
                prefs.animations = !prefs.animations; setAnimating(true); adapter.notifyDataSetChanged(); renderDock() },
            "Lõi XI KE hình tròn: ${onOff(prefs.showOrb)}" to { toggleOrb() },
            "Cá voi ánh sao: ${onOff(prefs.whale)}" to {
                prefs.whale = !prefs.whale
                if (!wallpaperMode) hudBg.whale = if (prefs.whale) WhaleLayer(this) else null },
            "Rồng đôi bay đuổi nhau: ${onOff(prefs.dragons)}" to {
                prefs.dragons = !prefs.dragons
                if (!wallpaperMode) hudBg.dragons = if (prefs.dragons) DragonPair() else null },
            "Nhìn xuyên hình nền điện thoại: ${onOff(prefs.showWallpaper)}" to {
                prefs.showWallpaper = !prefs.showWallpaper
                hudBg.bgAlpha = if (prefs.showWallpaper) 150 else 255 },
        )
        dialog().setTitle("◐  GIAO DIỆN")
            .setItems((items.map { it.first } + "Màu giao diện: $themeName").toTypedArray()) { _, i ->
                if (i == items.size) pickTheme() else { items[i].second(); showLookSettings() }
            }
            .setNegativeButton("Đóng", null).show()
    }

    private fun pickTheme() {
        dialog().setTitle("Màu giao diện")
            .setSingleChoiceItems(Hud.THEMES.map { it.first }.toTypedArray(), prefs.theme) { d, i ->
                d.dismiss()
                if (i != prefs.theme) { prefs.theme = i; recreate() }
            }
            .show()
    }

    private fun askName() {
        val input = EditText(this).apply {
            setText(prefs.commanderName); setSelection(text.length)
            isSingleLine = true
        }
        val wrap = FrameLayout(this).apply { setPadding(dpi(20f), dpi(8f), dpi(20f), 0); addView(input) }
        dialog().setTitle("XI KE nên gọi bạn là gì?")
            .setView(wrap)
            .setPositiveButton("Lưu") { _, _ ->
                prefs.commanderName = input.text.toString()
                console.append("Đã ghi nhớ. Xin chào, ${prefs.commanderName}.")
            }
            .setNegativeButton("Huỷ", null)
            .show()
    }

    private fun showHiddenApps() {
        val hidden = prefs.hidden
        val apps = allApps.filter { it.key in hidden }
        if (apps.isEmpty()) { Toast.makeText(this, "Không có ứng dụng nào bị ẩn", Toast.LENGTH_SHORT).show(); return }
        val checked = BooleanArray(apps.size) { true }
        dialog().setTitle("Bỏ chọn để hiện lại")
            .setMultiChoiceItems(apps.map { it.label }.toTypedArray(), checked) { _, i, v -> checked[i] = v }
            .setPositiveButton("Lưu") { _, _ ->
                val unhide = apps.filterIndexed { i, _ -> !checked[i] }.map { it.key }.toSet()
                prefs.hidden = hidden - unhide
                applyFilter()
            }
            .setNegativeButton("Huỷ", null)
            .show()
    }

    // ---------- Chạm lõi: mở Claude ----------
    private fun openClaude() {
        // Vòng lõi quay thật nhanh trong 3 giây rồi mới mở Claude
        if (listening) { stopVoice("Đã huỷ nghe lệnh."); return }   // chạm lõi khi đang nghe = huỷ
        if (claudeRun != null) return
        orb.spin = true; SharedHud.spin = true
        console.append("Đang kết nối Claude...")
        val run = Runnable {
            claudeRun = null
            orb.spin = false; SharedHud.spin = false
            openClaudeNow()
        }
        claudeRun = run
        main.postDelayed(run, 3000)
    }

    /** Câu lệnh gọi trợ lý Gemini của máy: "Gemini", "mở Gemini", "nói chuyện với Gemini"... */
    private fun isGeminiCmd(text: String): Boolean {
        val q = norm(text).removePrefix("xi ke ").removePrefix("xike ").trim()
        if (q.matches(Regex("(mo |goi |bat |hey |ok |noi chuyen (voi )?|chat (voi )?|tro ly )?(gemini|gem mi ni|gemi ni|je mi ni|ge mi ni)( live| di| oi)?"))) return true
        // Gọi tên riêng (mặc định SOPHIA): "Sophia", "Sophia ơi", "hey Sophia", "nói chuyện với Sophia"
        val rest = q.replace(Regex("^(mo |goi |bat |hey |ok |e |noi chuyen (voi )?|chat (voi )?)+"), "")
            .replace(Regex("( oi| di| a| nhe)+$"), "").trim()
        return rest.isNotEmpty() && rest.split(' ').size <= 3 && nameLike(rest)
    }

    /** So tên đã gọi với tên trợ lý, chấp nhận nhận dạng sai kiểu "Xô phi a", "Sofia". */
    private fun canon(s: String) = norm(s).replace(" ", "").replace("ph", "f").replace('x', 's').replace('y', 'i').replace("ia", "a")
    private fun nameLike(t: String): Boolean {
        val n = canon(prefs.geminiName); val c = canon(t)
        if (n.length < 2 || c.isEmpty()) return false
        return c == n || similar(c, n) >= (if (n.length <= 4) 0.8f else 0.7f)
    }

    /** Trong một câu dài, có tiếng gọi tên trợ lý không (xét từng cụm 1-3 chữ). */
    private fun hasName(text: String): Boolean {
        val w = norm(text).split(' ').filter { it.isNotEmpty() }
        for (i in w.indices) for (k in 1..3) {
            if (i + k > w.size) break
            if (nameLike(w.subList(i, i + k).joinToString(" "))) return true
        }
        return false
    }

    /** Mở trợ lý Gemini của máy (giống nhấn giữ nút nguồn), để nói chuyện trực tiếp với Gemini. */
    private fun openGemini() {
        if (listening) stopVoice(null)
        closeDrawer()
        stopWake()
        console.append("Đang gọi ${prefs.geminiName}...")
        // Gọi thẳng Gemini (nằm trong ứng dụng Google) để không hiện bảng "Mở bằng" chọn Claude/ChatGPT/Grok...
        val google = "com.google.android.googlequicksearchbox"
        val ok = startOrFail(Intent(Intent.ACTION_ASSIST).setPackage(google)) ||
            startOrFail(Intent(Intent.ACTION_VOICE_COMMAND).setPackage(google)) ||
            (packageManager.getLaunchIntentForPackage("com.google.android.apps.bard")?.let { startOrFail(it) } ?: false) ||
            startOrFail(Intent(Intent.ACTION_ASSIST)) ||
            (packageManager.getLaunchIntentForPackage("com.google.android.apps.bard")?.let { startOrFail(it) } ?: false) ||
            startOrFail(Intent(Intent.ACTION_VIEW, Uri.parse("https://gemini.google.com/app")))
        if (!ok) console.append("Máy chưa có trợ lý Gemini.")
    }

    private fun openClaudeNow() {
        val app = allApps.firstOrNull { it.component.packageName == CLAUDE_PACKAGE }
            ?: allApps.firstOrNull { AppEntry.fold(it.label) == "claude" }
        if (app != null) { launch(app, orb); return }
        // Chưa cài app Claude: mở bản web
        runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://claude.ai/new"))) }
            .onSuccess { console.append("Đang mở Claude trên web...") }
            .onFailure { Toast.makeText(this, "Không mở được Claude", Toast.LENGTH_SHORT).show() }
    }

    // ---------- Hình nền XI KE ----------
    private fun setLiveWallpaper() {
        val direct = Intent(android.app.WallpaperManager.ACTION_CHANGE_LIVE_WALLPAPER)
            .putExtra(android.app.WallpaperManager.EXTRA_LIVE_WALLPAPER_COMPONENT,
                ComponentName(this, XikeWallpaperService::class.java))
        try { startActivity(direct) }
        catch (_: Exception) {
            runCatching { startActivity(Intent(android.app.WallpaperManager.ACTION_LIVE_WALLPAPER_CHOOSER)) }
                .onFailure { Toast.makeText(this, "Máy không hỗ trợ hình nền động", Toast.LENGTH_LONG).show() }
        }
    }

    private fun confirmStaticWallpaper() {
        dialog().setTitle("Đặt ảnh nền XI KE?")
            .setMessage("Ảnh nền hiện tại của màn hình chính và màn hình khóa sẽ được thay bằng ảnh XI KE. " +
                "Sau đó vào Cài đặt → Hình nền và kiểu để lấy màu xanh từ hình nền cho toàn hệ thống.")
            .setPositiveButton("Đặt") { _, _ -> setStaticWallpaper() }
            .setNegativeButton("Huỷ", null)
            .show()
    }

    /** Chạy ở tần số quét cao nhất của màn hình (vd 120 Hz), giữ nguyên độ phân giải hiện tại. */
    @Suppress("DEPRECATION")
    private fun useHighestRefreshRate() {
        runCatching {
            val d = windowManager.defaultDisplay
            val cur = d.mode
            val best = d.supportedModes
                .filter { it.physicalWidth == cur.physicalWidth && it.physicalHeight == cur.physicalHeight }
                .maxByOrNull { it.refreshRate } ?: return
            window.attributes = window.attributes.apply { preferredDisplayModeId = best.modeId }
        }
    }

    /** Bật/tắt lõi XI KE hình tròn (cả trên hình nền động). */
    private fun toggleOrb() {
        prefs.showOrb = !prefs.showOrb
        orb.visibility = if (prefs.showOrb) View.VISIBLE else View.INVISIBLE
        console.append(if (prefs.showOrb) "Lõi XI KE đã bật." else "Đã tắt lõi. Gõ lệnh ở ô tìm trong kho ứng dụng.")
    }

    // Các chế độ màn hình: độ phân giải đang dùng, cao nhất, tần số quét đang chạy và cao nhất
    @Suppress("DEPRECATION")
    private fun screenModes(): Triple<android.view.Display.Mode, android.view.Display.Mode, android.view.Display.Mode>? = runCatching {
        val d = windowManager.defaultDisplay
        val cur = d.mode
        val fastest = d.supportedModes.filter { it.physicalWidth == cur.physicalWidth && it.physicalHeight == cur.physicalHeight }
            .maxByOrNull { it.refreshRate } ?: cur
        val sharpest = d.supportedModes.maxByOrNull { it.physicalWidth.toLong() * it.physicalHeight } ?: cur
        Triple(cur, fastest, sharpest)
    }.getOrNull()

    private fun screenLine(): String {
        val (cur, fast, _) = screenModes() ?: return "không đọc được"
        val fps = if (Hud.fps > 0) " • vẽ ${Hud.fps} hình/giây" else ""
        return "${cur.physicalWidth}×${cur.physicalHeight} • ${cur.refreshRate.roundToInt()}/${fast.refreshRate.roundToInt()} Hz$fps"
    }

    /** Cấu hình → Màn hình: XI KE đang vẽ ở độ nét và tần số quét nào. */
    private fun showScreenInfo() {
        val m = screenModes()
        val msg = StringBuilder()
        if (m == null) msg.append("Không đọc được thông tin màn hình.")
        else {
            val (cur, fast, sharp) = m
            msg.append("Độ phân giải đang dùng: ${cur.physicalWidth} × ${cur.physicalHeight} điểm ảnh\n")
            msg.append("Tần số quét: ${cur.refreshRate.roundToInt()} Hz (cao nhất ${fast.refreshRate.roundToInt()} Hz)\n")
            msg.append("XI KE đang vẽ: ${if (Hud.fps > 0) "${Hud.fps} hình/giây" else "đang đo…"}\n")
            msg.append("Mật độ điểm ảnh: ${resources.displayMetrics.densityDpi} dpi\n\n")
            msg.append("XI KE luôn xin màn hình chạy tần số quét cao nhất khi đang mở, vẽ đủ điểm ảnh của màn hình, " +
                "và mọi hiệu ứng chạy cùng tốc độ dù máy ở 60, 90 hay 120 Hz.")
            if (sharp.physicalWidth.toLong() * sharp.physicalHeight > cur.physicalWidth.toLong() * cur.physicalHeight)
                msg.append("\n\n⚠ Màn hình hỗ trợ độ nét cao hơn: ${sharp.physicalWidth} × ${sharp.physicalHeight} (QHD+). " +
                    "Muốn nét nhất, vào Cài đặt → Màn hình → Độ phân giải màn hình → chọn QHD+ (tốn pin hơn một chút).")
            if (lowPower) msg.append("\n\nMáy đang tiết kiệm pin nên XI KE vẽ thưa hơn để đỡ hao pin.")
        }
        dialog().setTitle("🖥  MÀN HÌNH").setMessage(msg.toString())
            .setPositiveButton("Cài đặt màn hình") { _, _ -> runCatching { startActivity(Intent(Settings.ACTION_DISPLAY_SETTINGS)) } }
            .setNegativeButton("Đóng", null).show()
    }

    @Suppress("DEPRECATION")
    private fun setStaticWallpaper() {
        val dm = android.util.DisplayMetrics()
        windowManager.defaultDisplay.getRealMetrics(dm)
        val w = dm.widthPixels; val h = dm.heightPixels
        console.append("Đang tạo ảnh nền XI KE...")
        io.execute {
            val ok = runCatching {
                val bmp = XikeScene.bitmap(this, w, h)
                val wm = android.app.WallpaperManager.getInstance(this)
                wm.setBitmap(bmp, null, true,
                    android.app.WallpaperManager.FLAG_SYSTEM or android.app.WallpaperManager.FLAG_LOCK)
                bmp.recycle()
            }.isSuccess
            main.post {
                if (ok) console.append("Đã đặt ảnh nền XI KE cho cả máy.")
                else Toast.makeText(this, "Không đặt được ảnh nền", Toast.LENGTH_LONG).show()
            }
        }
    }

    // ---------- Tiện ích (widget) ----------
    private fun widgetLabel(info: AppWidgetProviderInfo): String {
        val app = runCatching {
            packageManager.getApplicationLabel(packageManager.getApplicationInfo(info.provider.packageName, 0)).toString()
        }.getOrDefault(info.provider.packageName)
        val name = runCatching { info.loadLabel(packageManager) }.getOrNull() ?: ""
        return if (name.isBlank() || name == app) app else "$app — $name"
    }

    /** Bảng chọn tiện ích. Tiện ích của XI KE được xếp lên đầu. */
    private fun pickWidget() {
        val um = getSystemService(UserManager::class.java)!!
        val list = um.userProfiles
            .flatMap { runCatching { widgetManager.getInstalledProvidersForProfile(it) }.getOrDefault(emptyList()) }
            .map { it to widgetLabel(it) }
            .sortedWith(compareBy({ !AppEntry.fold(it.second + it.first.provider.packageName).contains("xike") }, { AppEntry.fold(it.second) }))
        if (list.isEmpty()) { Toast.makeText(this, "Máy chưa có ứng dụng nào cung cấp tiện ích", Toast.LENGTH_LONG).show(); return }
        dialog().setTitle("Chọn tiện ích")
            .setItems(list.map { it.second }.toTypedArray()) { _, i -> addWidget(list[i].first) }
            .setNegativeButton("Huỷ", null)
            .show()
    }

    private fun addWidget(info: AppWidgetProviderInfo) {
        val id = widgetHost.allocateAppWidgetId()
        pendingWidget = id
        val ok = runCatching { widgetManager.bindAppWidgetIdIfAllowed(id, info.profile, info.provider, null) }.getOrDefault(false)
        if (ok) { configureWidget(id, info); return }
        // Lần đầu: Android hỏi bạn có cho phép XI KE đặt tiện ích không
        val ask = Intent(AppWidgetManager.ACTION_APPWIDGET_BIND)
            .putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id)
            .putExtra(AppWidgetManager.EXTRA_APPWIDGET_PROVIDER, info.provider)
            .putExtra(AppWidgetManager.EXTRA_APPWIDGET_PROVIDER_PROFILE, info.profile)
        try {
            @Suppress("DEPRECATION") startActivityForResult(ask, REQ_BIND_WIDGET)
        } catch (e: Exception) {
            widgetHost.deleteAppWidgetId(id)
            Toast.makeText(this, "Máy không cho phép đặt tiện ích này", Toast.LENGTH_LONG).show()
        }
    }

    private fun configureWidget(id: Int, info: AppWidgetProviderInfo) {
        if (info.configure != null) {
            try {
                widgetHost.startAppWidgetConfigureActivityForResult(this, id, 0, REQ_CONFIG_WIDGET, null)
                return
            } catch (_: Exception) { /* không mở được màn hình thiết lập: đặt luôn */ }
        }
        finishWidget(id)
    }

    @Deprecated("Deprecated in Java")
    @Suppress("DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_BACKUP || requestCode == REQ_RESTORE) {
            val uri = data?.data
            if (resultCode == RESULT_OK && uri != null) {
                if (requestCode == REQ_BACKUP) writeBackup(uri) else readBackup(uri)
            }
            return
        }
        val id = data?.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, pendingWidget) ?: pendingWidget
        if (id == -1) return
        when (requestCode) {
            REQ_BIND_WIDGET -> {
                val info = widgetManager.getAppWidgetInfo(id)
                if (resultCode == RESULT_OK && info != null) configureWidget(id, info)
                else widgetHost.deleteAppWidgetId(id)
            }
            REQ_CONFIG_WIDGET -> {
                if (resultCode == RESULT_OK) finishWidget(id) else widgetHost.deleteAppWidgetId(id)
            }
        }
    }

    private fun finishWidget(id: Int) {
        pendingWidget = -1
        if (id in prefs.widgets) return
        prefs.widgets = prefs.widgets + id
        attachWidget(id)?.let { console.append("Đã đặt tiện ích ${it}.") }
    }

    private fun restoreWidgets() {
        widgetBox.removeAllViews()
        val ok = prefs.widgets.filter { attachWidget(it) != null }
        if (ok.size != prefs.widgets.size) prefs.widgets = ok
    }

    /** Thêm khung hiển thị tiện ích vào màn hình chính. Trả về tên, hoặc null nếu tiện ích không còn. */
    private fun attachWidget(id: Int): String? {
        val info = widgetManager.getAppWidgetInfo(id) ?: run { widgetHost.deleteAppWidgetId(id); return null }
        val view = widgetHost.createView(applicationContext, id, info)
        view.setAppWidget(id, info)
        val maxH = (resources.displayMetrics.heightPixels * 0.35f).toInt()
        val h = maxOf(info.minHeight, dpi(56f)).coerceAtMost(maxH)
        view.setPadding(0, 0, 0, 0)
        widgetBox.addView(view, LinearLayout.LayoutParams(-1, h).apply { bottomMargin = dpi(8f) })
        // Báo cho tiện ích biết khung hiển thị rộng/cao bao nhiêu (đơn vị dp)
        val d = resources.displayMetrics.density
        val wDp = ((resources.displayMetrics.widthPixels - dpi(28f)) / d).toInt()
        val hDp = (h / d).toInt()
        @Suppress("DEPRECATION")
        runCatching { view.updateAppWidgetSize(null, wDp, hDp, wDp, hDp) }
        return widgetLabel(info)
    }

    private fun showRemoveWidgets() {
        val ids = prefs.widgets
        if (ids.isEmpty()) { Toast.makeText(this, "Chưa có tiện ích nào", Toast.LENGTH_SHORT).show(); return }
        val names = ids.map { id -> widgetManager.getAppWidgetInfo(id)?.let { widgetLabel(it) } ?: "Tiện ích #$id" }
        dialog().setTitle("Gỡ tiện ích nào?")
            .setItems(names.toTypedArray()) { _, i ->
                widgetHost.deleteAppWidgetId(ids[i])
                prefs.widgets = ids - ids[i]
                restoreWidgets()
            }
            .setNegativeButton("Huỷ", null)
            .show()
    }

    companion object {
        private const val WIDGET_HOST_ID = 0x58494B45
        private const val CLAUDE_PACKAGE = "com.anthropic.claude"
        private const val REQ_BIND_WIDGET = 101
        private const val REQ_CONFIG_WIDGET = 102
        private const val REQ_BACKUP = 103
        private const val REQ_RESTORE = 104
        private const val REQ_MIC = 105
        private const val REQ_CONTACTS = 106
        private const val REQ_WAKE = 107
        private val TOOL_NAMES = mapOf(
            "open_app" to "Đang mở ứng dụng...", "list_apps" to "Đang xem danh sách ứng dụng...",
            "web_search" to "Đang tìm trên mạng...", "open_url" to "Đang mở trang web...",
            "set_timer" to "Đang đặt hẹn giờ...", "set_alarm" to "Đang đặt báo thức...",
            "dial" to "Đang mở trình gọi điện...", "find_contact" to "Đang tìm trong danh bạ...", "compose_sms" to "Đang soạn tin nhắn...",
            "navigate" to "Đang mở chỉ đường...", "flashlight" to "Đang chỉnh đèn pin...",
            "open_settings" to "Đang mở cài đặt...", "play_media" to "Đang tìm nhạc/video...",
            "device_status" to "Đang kiểm tra máy...", "launcher_action" to "Đang thao tác trên XI KE...",
        )
        private val PKG_NOISE = setOf("com", "android", "app", "apps", "mobile", "google", "vn", "org", "net", "client", "launcher", "main")
    }

    // ---------- Đồng bộ với hình nền động XI KE ----------
    /** Báo vị trí lõi cho hình nền động để nó vẽ lõi đúng chỗ. */
    private fun publishOrb() {
        if (orb.width == 0) return
        val loc = IntArray(2).also { orb.getLocationOnScreen(it) }
        SharedHud.saveOrb(this, loc[0] + orb.width / 2f, loc[1] + orb.height / 2f, minOf(orb.width, orb.height).toFloat())
    }

    private fun applyWallpaperMode() {
        val mode = runCatching {
            android.app.WallpaperManager.getInstance(this).wallpaperInfo?.packageName == packageName
        }.getOrDefault(false)
        val changed = mode != wallpaperMode
        wallpaperMode = mode
        orb.ghost = mode
        hudBg.visibility = if (mode) View.INVISIBLE else View.VISIBLE
        // Cá voi do hình nền vẽ thì launcher không vẽ thêm con nữa
        if (mode) { hudBg.whale = null; hudBg.dragons = null }
        else {
            if (prefs.whale && hudBg.whale == null) hudBg.whale = WhaleLayer(this)
            if (prefs.dragons && hudBg.dragons == null) hudBg.dragons = DragonPair()
        }
        if (changed) setAnimating(true)
        orb.post { publishOrb() }
    }

    // ---------- Sao lưu / khôi phục ----------
    @Suppress("DEPRECATION")
    private fun backupPrefs() {
        val day = java.text.SimpleDateFormat("yyyyMMdd", java.util.Locale.US).format(java.util.Date())
        runCatching {
            startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("application/json").putExtra(Intent.EXTRA_TITLE, "xike-launcher-$day.json"), REQ_BACKUP)
        }.onFailure { Toast.makeText(this, "Máy không mở được trình chọn file", Toast.LENGTH_SHORT).show() }
    }

    @Suppress("DEPRECATION")
    private fun restorePrefs() {
        runCatching {
            startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*"), REQ_RESTORE)
        }.onFailure { Toast.makeText(this, "Máy không mở được trình chọn file", Toast.LENGTH_SHORT).show() }
    }

    private fun writeBackup(uri: Uri) {
        val ok = runCatching {
            contentResolver.openOutputStream(uri, "wt")!!.use { it.write(prefs.exportJson().toByteArray()) }
        }.isSuccess
        if (ok) console.append("Đã sao lưu cài đặt XI KE.")
        else Toast.makeText(this, "Không ghi được file sao lưu", Toast.LENGTH_LONG).show()
    }

    private fun readBackup(uri: Uri) {
        runCatching {
            val text = contentResolver.openInputStream(uri)!!.use { it.readBytes().toString(Charsets.UTF_8) }
            prefs.importJson(text)
        }.onSuccess {
            Toast.makeText(this, "Đã khôi phục cài đặt XI KE", Toast.LENGTH_SHORT).show()
            recreate()
        }.onFailure {
            Toast.makeText(this, "File không hợp lệ: ${it.message ?: ""}", Toast.LENGTH_LONG).show()
        }
    }

    // ---------- Cập nhật ----------
    private fun autoCheckUpdate() {
        // Tự kiểm tra tối đa 6 giờ một lần
        if (System.currentTimeMillis() - prefs.lastUpdateCheck < 6 * 3600_000L) return
        checkUpdate(manual = false)
    }

    private fun checkUpdate(manual: Boolean) {
        if (manual) console.append("Đang kiểm tra bản mới...")
        Thread {
            val rel = runCatching { Updater.findNewer(this) }
            main.post {
                if (isFinishing || isDestroyed) return@post
                if (rel.isFailure) {
                    if (manual) Toast.makeText(this, "Không kết nối được máy chủ cập nhật", Toast.LENGTH_SHORT).show()
                    return@post
                }
                prefs.lastUpdateCheck = System.currentTimeMillis()
                val r = rel.getOrNull()
                update = r
                if (r == null) { if (manual) console.append("Bạn đang dùng bản mới nhất."); return@post }
                console.append("Có bản XI KE mới: 1.0.${r.build}. Nhấn giữ màn hình để cập nhật.")
                if (manual || prefs.notifiedBuild < r.build) {
                    prefs.notifiedBuild = r.build
                    dialog().setTitle("⬆  Có bản XI KE mới")
                        .setMessage("Bản 1.0.${r.build} (${r.size / 1048576} MB) đã sẵn sàng. Cập nhật sẽ giữ nguyên ứng dụng ghim, thư mục, tiện ích và cài đặt.")
                        .setPositiveButton("Cập nhật") { _, _ -> startUpdate(r) }
                        .setNegativeButton("Để sau", null).show()
                }
            }
        }.start()
    }

    private fun startUpdate(r: Updater.Release) {
        if (updating) return
        if (!Updater.ensureInstallAllowed(this)) return
        updating = true
        console.append("Đang tải bản 1.0.${r.build}...")
        Thread {
            val res = runCatching {
                Updater.downloadAndInstall(this, r) { pct -> main.post { console.append("Đang tải bản mới: $pct%") } }
            }
            main.post {
                updating = false
                if (res.isSuccess) console.append("Đang cài bản 1.0.${r.build}. XI KE sẽ khởi động lại.")
                else Toast.makeText(this, "Tải bản mới không thành công. Thử lại sau.", Toast.LENGTH_LONG).show()
            }
        }.start()
    }

    // ---------- Tiết kiệm pin ----------
    private val powerReceiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) = applyPowerMode()
    }

    private fun applyPowerMode() {
        val saver = getSystemService(PowerManager::class.java)?.isPowerSaveMode == true
        val lp = prefs.autoBattery && saver
        if (lp == lowPower) return
        lowPower = lp
        hudBg.lowPower = lp; orb.lowPower = lp
        adapter.notifyDataSetChanged(); renderDock()
        console.append(if (lp) "Chế độ tiết kiệm pin: tạm ẩn cá voi, giảm hiệu ứng." else "Đã tắt tiết kiệm pin: hiệu ứng chạy lại đầy đủ.")
    }

    // ---------- Chỉ số hệ thống ----------
    private val batteryReceiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
            if (level < 0) return
            val pct = level * 100 / maxOf(scale, 1)
            val status = i.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
            val charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
            batteryBar.color = when {
                charging -> Hud.accent
                pct <= 15 -> 0xFFFF3B4E.toInt()
                pct <= 30 -> 0xFFFFB13B.toInt()
                else -> Hud.accent
            }
            batteryBar.value = pct / 100f
            orb.battery = pct; orb.charging = charging
            batteryText.text = if (charging) "⚡$pct%" else "$pct%"
        }
    }

    private val statsRun = object : Runnable {
        override fun run() { updateStats(); main.postDelayed(this, 5000) }
    }

    private fun updateStats() {
        runCatching {
            val mi = ActivityManager.MemoryInfo()
            getSystemService(ActivityManager::class.java)!!.getMemoryInfo(mi)
            val used = 1f - mi.availMem.toFloat() / mi.totalMem
            ramBar.value = used; ramText.text = "${(used * 100).toInt()}%"
        }
        runCatching {
            val st = StatFs(Environment.getDataDirectory().path)
            val used = 1f - st.availableBytes.toFloat() / st.totalBytes
            diskBar.value = used; diskText.text = "${(used * 100).toInt()}%"
        }
    }
}
