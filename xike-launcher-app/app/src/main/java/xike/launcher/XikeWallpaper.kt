// =====================================================================
// XI KE LAUNCHER - HÌNH NỀN XI KE
// Hình nền động (WallpaperService) cho màn hình khóa / màn hình chính,
// và ảnh nền tĩnh vẽ cùng một cảnh: nền HUD + lõi AI XI KE.
// =====================================================================
package xike.launcher

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Handler
import android.os.Looper
import android.service.wallpaper.WallpaperService
import android.view.Choreographer
import android.view.SurfaceHolder
import android.view.View
import kotlin.math.min

/** Đọc màu giao diện đang chọn trong launcher. */
fun applySavedTheme(ctx: Context) {
    val th = Hud.THEMES.getOrElse(LauncherPrefs(ctx).theme) { Hud.THEMES[0] }
    Hud.accent = th.second; Hud.accent2 = th.third
}

/**
 * Trạng thái dùng chung giữa launcher và hình nền động (cùng một tiến trình).
 * Khi đang dùng hình nền động XI KE, hình nền vẽ nền + cá voi + lõi đúng vị trí lõi trên launcher,
 * launcher chỉ vẽ chữ/nút phía trên. Nhờ vậy lúc vuốt về màn hình chính (hệ thống hiện hình nền
 * trước rồi mới hiện launcher) lõi và cá voi không bị nhảy chỗ.
 */
object SharedHud {
    /** Tâm và kích thước lõi trên launcher (toạ độ màn hình, px). size <= 0: chưa biết. */
    @Volatile var orbCx = 0f
    @Volatile var orbCy = 0f
    @Volatile var orbSize = 0f
    /** Launcher yêu cầu lõi quay nhanh (chạm lõi để mở Claude). */
    @Volatile var spin = false
    /** Cá voi đang bơi trên hình nền (để launcher chuyển lượt chạm tới). */
    @Volatile var whale: WhaleLayer? = null
    /** Rồng đôi đang bay trên hình nền. */
    @Volatile var dragons: DragonPair? = null
    /** Hình nền động đang chạy (đã vẽ ít nhất một khung). */
    @Volatile var engineDrawing = false

    fun loadOrb(ctx: Context) {
        if (orbSize > 0f) return
        val p = ctx.getSharedPreferences("xike_launcher", Context.MODE_PRIVATE)
        orbCx = p.getFloat("orbCx", 0f); orbCy = p.getFloat("orbCy", 0f); orbSize = p.getFloat("orbSize", 0f)
    }

    fun saveOrb(ctx: Context, cx: Float, cy: Float, size: Float) {
        if (cx == orbCx && cy == orbCy && size == orbSize) return
        orbCx = cx; orbCy = cy; orbSize = size
        ctx.getSharedPreferences("xike_launcher", Context.MODE_PRIVATE).edit()
            .putFloat("orbCx", cx).putFloat("orbCy", cy).putFloat("orbSize", size).apply()
    }
}

/** Cảnh XI KE: nền lưới + cá voi + lõi AI, vẽ được lên bất kỳ Canvas nào. */
class XikeScene(private val ctx: Context, private val w: Int, private val h: Int) {
    private val bg = HudBackground(ctx)
    private val orb = CoreOrb(ctx)
    private val base = (min(w, h) * 0.8f).toInt()
    // Vị trí lõi hiện tại (lướt mềm giữa vị trí màn hình khoá và vị trí trên launcher)
    private var cx = w / 2f
    private var cy = h * 0.56f
    private var size = base.toFloat()
    private var placed = false
    /** Độ lệch của bề mặt hình nền so với màn hình (khi bề mặt rộng hơn màn hình). */
    var offX = 0f
    var offY = 0f

    init {
        val ex = View.MeasureSpec.EXACTLY
        bg.measure(View.MeasureSpec.makeMeasureSpec(w, ex), View.MeasureSpec.makeMeasureSpec(h, ex))
        bg.layout(0, 0, w, h)
        orb.measure(View.MeasureSpec.makeMeasureSpec(base, ex), View.MeasureSpec.makeMeasureSpec(base, ex))
        orb.layout(0, 0, base, base)
        syncWhale()
        syncBattery()
    }

    /** Bật/tắt cá voi theo cài đặt của launcher. */
    fun syncWhale() {
        val p = LauncherPrefs(ctx)
        val want = p.whale
        if (want != (bg.whale != null)) bg.whale = if (want) WhaleLayer(ctx) else null
        if (p.dragons != (bg.dragons != null)) bg.dragons = if (p.dragons) DragonPair() else null
        showOrb = p.showOrb
    }

    /** Lõi đổi màu theo pin (đọc lại mỗi lần gọi). */
    fun syncBattery() { runCatching { orb.readBattery() } }

    /** Cá voi của cảnh này (để nhận chạm từ launcher). */
    val whale: WhaleLayer? get() = bg.whale
    val dragons: DragonPair? get() = bg.dragons

    /** Chế độ tiết kiệm pin: ẩn cá voi. */
    var lowPower: Boolean
        get() = bg.lowPower
        set(v) { bg.lowPower = v; orb.lowPower = v }

    /**
     * homeLayout = true: đặt lõi đúng chỗ lõi trên launcher (màn hình chính).
     * false: lõi ở giữa, hơi thấp (màn hình khoá, ảnh nền tĩnh).
     */
    /** Lõi XI KE hình tròn có được vẽ không (theo cài đặt của launcher). */
    var showOrb = true

    fun draw(c: Canvas, homeLayout: Boolean = false) {
        var tx = w / 2f; var ty = h * 0.56f; var ts = base.toFloat()
        if (homeLayout && SharedHud.orbSize > 0f) { tx = SharedHud.orbCx - offX; ty = SharedHud.orbCy - offY; ts = SharedHud.orbSize }
        if (!placed) { cx = tx; cy = ty; size = ts; placed = true }
        else { cx += (tx - cx) * 0.12f; cy += (ty - cy) * 0.12f; size += (ts - size) * 0.12f }
        orb.spin = homeLayout && SharedHud.spin

        bg.draw(c)
        if (!showOrb) return
        c.save()
        c.translate(cx, cy)
        val k = size / base
        c.scale(k, k)
        c.translate(-base / 2f, -base / 2f)
        orb.draw(c)
        c.restore()
    }

    companion object {
        fun bitmap(ctx: Context, w: Int, h: Int): Bitmap {
            val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            XikeScene(ctx, w, h).draw(Canvas(bmp))
            return bmp
        }
    }
}

/** Hình nền động XI KE: chỉ chạy khi đang hiện trên màn hình (theo tần số quét của màn hình, 90/120 Hz) để tiết kiệm pin. */
class XikeWallpaperService : WallpaperService() {
    override fun onCreateEngine(): Engine = XikeEngine()

    inner class XikeEngine : Engine() {
        private val handler = Handler(Looper.getMainLooper())
        private var scene: XikeScene? = null
        private var w = 0
        private var h = 0
        private var visible = false
        private var theme = -1

        private val choreo by lazy { Choreographer.getInstance() }
        private val power by lazy { getSystemService(android.os.PowerManager::class.java) }
        private var frameNo = 0
        private val keyguard by lazy { getSystemService(android.app.KeyguardManager::class.java) }
        @Volatile private var locked = true
        private val lockReceiver = object : android.content.BroadcastReceiver() {
            override fun onReceive(c: Context, i: android.content.Intent) {
                locked = i.action != android.content.Intent.ACTION_USER_PRESENT
            }
        }

        override fun onCreate(surfaceHolder: SurfaceHolder) {
            super.onCreate(surfaceHolder)
            SharedHud.loadOrb(this@XikeWallpaperService)
            runCatching {
                registerReceiver(lockReceiver, android.content.IntentFilter().apply {
                    addAction(android.content.Intent.ACTION_SCREEN_OFF)
                    addAction(android.content.Intent.ACTION_USER_PRESENT)
                })
            }
        }
        // Vẽ theo nhịp làm tươi của màn hình (90/120 Hz trên máy hỗ trợ)
        private val frame = object : Choreographer.FrameCallback {
            override fun doFrame(frameTimeNanos: Long) {
                // Máy đang tiết kiệm pin: ẩn cá voi và chỉ vẽ 1/4 số khung hình
                val saver = power?.isPowerSaveMode == true && LauncherPrefs(this@XikeWallpaperService).autoBattery
                val sc = scene
                if (sc != null) {
                    sc.lowPower = saver
                    // Đổi màu / bật tắt cá voi trong launcher thì hình nền theo ngay
                    val prefs = LauncherPrefs(this@XikeWallpaperService)
                    if (theme != prefs.theme) rebuild() else if (frameNo % 30 == 0) { sc.syncWhale(); sc.syncBattery() }
                    if (!isPreview) { SharedHud.whale = scene?.whale; SharedHud.dragons = scene?.dragons }
                }
                frameNo++
                if (!saver || frameNo % 4 == 0) drawFrame()
                if (visible) choreo.postFrameCallback(this)
            }
        }

        private fun rebuild() {
            if (w <= 0 || h <= 0) return
            theme = LauncherPrefs(this@XikeWallpaperService).theme
            applySavedTheme(this@XikeWallpaperService)
            scene = XikeScene(this@XikeWallpaperService, w, h).also { it.offX = pxOff; it.offY = pyOff }
        }

        override fun onSurfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
            super.onSurfaceChanged(holder, format, width, height)
            w = width; h = height
            // Hình nền động cũng xin tần số quét cao nhất của màn hình
            if (android.os.Build.VERSION.SDK_INT >= 30) runCatching {
                val wm = getSystemService(android.view.WindowManager::class.java)
                @Suppress("DEPRECATION") val d = wm.defaultDisplay
                val best = d.supportedModes.filter { it.physicalWidth == d.mode.physicalWidth && it.physicalHeight == d.mode.physicalHeight }
                    .maxOfOrNull { it.refreshRate }
                if (best != null) holder.surface.setFrameRate(best, android.view.Surface.FRAME_RATE_COMPATIBILITY_DEFAULT)
            }
            rebuild()
            drawFrame()
        }

        private var pxOff = 0f
        private var pyOff = 0f
        override fun onOffsetsChanged(xOffset: Float, yOffset: Float, xStep: Float, yStep: Float, xPixels: Int, yPixels: Int) {
            pxOff = xPixels.toFloat(); pyOff = yPixels.toFloat()
            scene?.offX = pxOff; scene?.offY = pyOff
        }

        override fun onVisibilityChanged(v: Boolean) {
            visible = v
            choreo.removeFrameCallback(frame)
            if (v) {
                locked = runCatching { keyguard.isKeyguardLocked }.getOrDefault(false)
                // Đổi màu giao diện trong launcher thì hình nền đổi theo
                if (theme != LauncherPrefs(this@XikeWallpaperService).theme) rebuild()
                choreo.postFrameCallback(frame)
            }
        }

        override fun onSurfaceDestroyed(holder: SurfaceHolder) {
            visible = false
            choreo.removeFrameCallback(frame)
            super.onSurfaceDestroyed(holder)
        }

        override fun onDestroy() {
            visible = false
            choreo.removeFrameCallback(frame)
            runCatching { unregisterReceiver(lockReceiver) }
            if (!isPreview) { SharedHud.engineDrawing = false; SharedHud.whale = null; SharedHud.dragons = null }
            super.onDestroy()
        }

        private fun drawFrame() {
            val s = scene ?: return
            val holder = surfaceHolder
            val c = runCatching { holder.lockHardwareCanvas() }.getOrNull()
                ?: runCatching { holder.lockCanvas() }.getOrNull()
                ?: return
            try { s.draw(c, homeLayout = !isPreview && !locked) } finally { runCatching { holder.unlockCanvasAndPost(c) } }
            if (!isPreview) SharedHud.engineDrawing = true
        }
    }
}
