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

/** Cảnh XI KE: nền lưới + lõi AI ở giữa, vẽ được lên bất kỳ Canvas nào. */
class XikeScene(ctx: Context, private val w: Int, private val h: Int) {
    private val bg = HudBackground(ctx).apply { if (LauncherPrefs(ctx).whale) whale = WhaleLayer(ctx) }
    private val orb = CoreOrb(ctx)
    private val size = (min(w, h) * 0.8f).toInt()

    init {
        val ex = View.MeasureSpec.EXACTLY
        bg.measure(View.MeasureSpec.makeMeasureSpec(w, ex), View.MeasureSpec.makeMeasureSpec(h, ex))
        bg.layout(0, 0, w, h)
        orb.measure(View.MeasureSpec.makeMeasureSpec(size, ex), View.MeasureSpec.makeMeasureSpec(size, ex))
        orb.layout(0, 0, size, size)
    }

    /** Chế độ tiết kiệm pin: ẩn cá voi. */
    var lowPower: Boolean
        get() = bg.lowPower
        set(v) { bg.lowPower = v; orb.lowPower = v }

    fun draw(c: Canvas) {
        bg.draw(c)
        c.save()
        c.translate((w - size) / 2f, h * 0.56f - size / 2f)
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
        // Vẽ theo nhịp làm tươi của màn hình (90/120 Hz trên máy hỗ trợ)
        private val frame = object : Choreographer.FrameCallback {
            override fun doFrame(frameTimeNanos: Long) {
                // Máy đang tiết kiệm pin: ẩn cá voi và chỉ vẽ 1/4 số khung hình
                val saver = power?.isPowerSaveMode == true && LauncherPrefs(this@XikeWallpaperService).autoBattery
                scene?.lowPower = saver
                if (!saver || frameNo++ % 4 == 0) drawFrame()
                if (visible) choreo.postFrameCallback(this)
            }
        }

        private fun rebuild() {
            if (w <= 0 || h <= 0) return
            theme = LauncherPrefs(this@XikeWallpaperService).theme
            applySavedTheme(this@XikeWallpaperService)
            scene = XikeScene(this@XikeWallpaperService, w, h)
        }

        override fun onSurfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
            super.onSurfaceChanged(holder, format, width, height)
            w = width; h = height
            rebuild()
            drawFrame()
        }

        override fun onVisibilityChanged(v: Boolean) {
            visible = v
            choreo.removeFrameCallback(frame)
            if (v) {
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
            super.onDestroy()
        }

        private fun drawFrame() {
            val s = scene ?: return
            val holder = surfaceHolder
            val c = runCatching { holder.lockHardwareCanvas() }.getOrNull()
                ?: runCatching { holder.lockCanvas() }.getOrNull()
                ?: return
            try { s.draw(c) } finally { runCatching { holder.unlockCanvasAndPost(c) } }
        }
    }
}
