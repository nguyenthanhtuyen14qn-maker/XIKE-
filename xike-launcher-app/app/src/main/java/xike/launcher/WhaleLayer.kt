// =====================================================================
// XI KE LAUNCHER - CÁ VOI PHUN NƯỚC (theo video mẫu)
// assets/whale.webp: ảnh động 1120×580 (đúng độ nét màn hình 2K) có nền trong suốt cắt từ video cá voi phun nước.
// Nửa đầu cá voi bơi sang trái rồi quay người sang phải, nửa sau là bản lật
// gương, nên vòng lặp liền mạch. Lớp này dời ảnh động qua lại khắp màn hình
// cùng nhịp với hướng mặt cá voi trong từng khung hình.
// =====================================================================
package xike.launcher

import android.content.Context
import android.graphics.Canvas
import android.graphics.ImageDecoder
import android.graphics.drawable.AnimatedImageDrawable
import android.os.Build
import kotlin.math.PI
import kotlin.math.sin

class WhaleLayer(ctx: Context) {
    private val anim: AnimatedImageDrawable? =
        if (Build.VERSION.SDK_INT >= 28) try {
            (ImageDecoder.decodeDrawable(ImageDecoder.createSource(ctx.assets, "whale.webp")) as? AnimatedImageDrawable)
                ?.apply { repeatCount = 0; isFilterBitmap = true }          // chạy một lượt, lớp này tự chạy lại để giữ đúng nhịp
        } catch (e: Exception) { null } else null
    private val fallback: DrawnWhale? = if (anim == null) DrawnWhale(ctx) else null
    private var startT = -1f

    /** Vẽ cá voi lên màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        val a = anim
        if (a == null || Build.VERSION.SDK_INT < 28) { fallback?.draw(c, t, w, h); return }
        if (startT < 0f || t < startT || t - startT >= LOOP) {
            a.stop(); a.start(); startT = t
        }
        val ph = (t - startT) / LOOP
        // Cá voi quay mặt ra trước ở khoảng 22% và 72% vòng lặp: lúc đó đứng yên theo chiều ngang,
        // trước đó bơi sang trái, sau đó bơi sang phải (và ngược lại ở nửa lật gương).
        val ang = 2f * PI.toFloat() * (ph + 0.025f)
        val sw = w * 0.78f
        val sh = sw * SPRITE_H / SPRITE_W
        val cx = w * 0.5f - w * 0.25f * sin(ang)
        val cy = h * (0.5f + 0.30f * sin(t * 2f * PI.toFloat() / (LOOP * 3.7f) + 0.9f))
        a.setBounds((cx - sw / 2).toInt(), (cy - sh / 2).toInt(), (cx + sw / 2).toInt(), (cy + sh / 2).toInt())
        a.alpha = 235
        a.draw(c)
    }

    companion object {
        private const val LOOP = 144 * 0.067f      // 144 khung × 67 ms
        private const val SPRITE_W = 1120f
        private const val SPRITE_H = 580f
    }
}
