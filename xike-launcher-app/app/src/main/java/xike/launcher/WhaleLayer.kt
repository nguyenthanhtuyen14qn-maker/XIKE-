// =====================================================================
// XI KE LAUNCHER - CÁ VOI PHUN NƯỚC (theo video mẫu)
// assets/whale.webp: ảnh động 1120×580 (đúng độ nét màn hình 2K) có nền trong suốt
// cắt từ video cá voi phun nước. Nửa đầu cá voi bơi sang trái rồi quay người sang phải,
// nửa sau là bản lật gương, nên vòng lặp liền mạch. Lớp này dời ảnh động qua lại khắp
// màn hình cùng nhịp với hướng mặt cá voi trong từng khung hình.
// Chạm vào cá voi: nó phun nước. Chạm chỗ trống: nó bơi về phía chỗ chạm.
// =====================================================================
package xike.launcher

import android.content.Context
import android.graphics.Canvas
import android.graphics.ImageDecoder
import android.graphics.Paint
import android.graphics.drawable.AnimatedImageDrawable
import android.os.Build
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

class WhaleLayer(private val ctx: Context) {
    private val anim: AnimatedImageDrawable? =
        if (Build.VERSION.SDK_INT >= 28) try {
            (ImageDecoder.decodeDrawable(ImageDecoder.createSource(ctx.assets, "whale.webp")) as? AnimatedImageDrawable)
                ?.apply { repeatCount = 0; isFilterBitmap = true }          // chạy một lượt, lớp này tự chạy lại để giữ đúng nhịp
        } catch (e: Exception) { null } else null
    private val fallback: DrawnWhale? = if (anim == null) DrawnWhale(ctx) else null
    private var startT = -1f

    // Vị trí lần vẽ gần nhất (để biết chạm trúng cá voi không)
    private var lastT = -1f
    private var cx = 0f; private var cy = 0f; private var sw = 0f; private var sh = 0f
    private var baseX = 0f; private var baseY = 0f; private var head = 0f
    private var scrW = 1f; private var scrH = 1f

    // Lệch khỏi đường bơi khi được gọi tới chỗ chạm
    private var offX = 0f; private var offY = 0f
    private var tgtX = 0f; private var tgtY = 0f

    // Tia nước khi chạm vào cá voi
    private var spoutUntil = -1f
    private val px = FloatArray(SPRAY); private val py = FloatArray(SPRAY)
    private val vx = FloatArray(SPRAY); private val vy = FloatArray(SPRAY)
    private val life = FloatArray(SPRAY)
    private var next = 0
    private val rnd = Random(3)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)

    /** Chạm tại (x, y). Trả về true nếu chạm trúng cá voi. */
    fun onTap(x: Float, y: Float): Boolean {
        if (anim == null || lastT < 0f) return false
        val dx = (x - cx) / (sw * 0.36f); val dy = (y - cy) / (sh * 0.30f)
        if (dx * dx + dy * dy <= 1f) {
            spoutUntil = lastT + 1.6f
            tgtY = offY - scrH * 0.04f          // nhún nhẹ lên khi phun
            return true
        }
        // Bơi về phía chỗ chạm: theo chiều dọc hẳn, chiều ngang một nửa (giữ hướng bơi tự nhiên)
        tgtX = ((x - baseX) * 0.5f).coerceIn(-scrW * 0.3f, scrW * 0.3f)
        tgtY = (y - baseY).coerceIn(-scrH * 0.45f, scrH * 0.45f)
        return false
    }

    /** Vẽ cá voi lên màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        val a = anim
        if (a == null || Build.VERSION.SDK_INT < 28) { fallback?.draw(c, t, w, h); return }
        val dt = if (lastT < 0f) 0f else (t - lastT).coerceIn(0f, 0.1f)
        lastT = t; scrW = w; scrH = h
        if (startT < 0f || t < startT || t - startT >= LOOP) {
            a.stop(); a.start(); startT = t
        }
        val ph = (t - startT) / LOOP
        // Cá voi quay mặt ra trước ở khoảng 22% và 72% vòng lặp: lúc đó đứng yên theo chiều ngang,
        // trước đó bơi sang trái, sau đó bơi sang phải (và ngược lại ở nửa lật gương).
        val ang = 2f * PI.toFloat() * (ph + 0.025f)
        sw = w * 0.78f
        sh = sw * SPRITE_H / SPRITE_W
        baseX = w * 0.5f - w * 0.25f * sin(ang)
        baseY = h * (0.5f + 0.30f * sin(t * 2f * PI.toFloat() / (LOOP * 3.7f) + 0.9f))
        head = -cos(ang)                       // >0: đầu quay sang phải

        // Lướt mềm tới chỗ được gọi, rồi từ từ quay về đường bơi
        offX += (tgtX - offX) * (1f - exp(-1.2f * dt))
        offY += (tgtY - offY) * (1f - exp(-1.2f * dt))
        val back = exp(-dt / 7f); tgtX *= back; tgtY *= back

        cx = (baseX + offX).coerceIn(w * 0.1f, w * 0.9f)
        cy = (baseY + offY).coerceIn(h * 0.08f, h * 0.92f)
        a.setBounds((cx - sw / 2).toInt(), (cy - sh / 2).toInt(), (cx + sw / 2).toInt(), (cy + sh / 2).toInt())
        a.alpha = 235
        a.draw(c)

        drawSpray(c, t, dt)
    }

    private fun drawSpray(c: Canvas, t: Float, dt: Float) {
        val q = sw / 400f
        if (t < spoutUntil) {
            // lỗ thở trên đỉnh đầu, lệch về phía đầu cá voi
            val hx = cx + head * sw * 0.2f
            val hy = cy - sh * 0.13f
            val left = spoutUntil - t
            val strength = if (left > 1.3f) (1.6f - left) / 0.3f else 0.4f + 0.6f * left / 1.3f
            repeat((dt * 80f).toInt() + 1) {
                val plume = if (rnd.nextBoolean()) 1f else -1f
                px[next] = hx + (rnd.nextFloat() - 0.5f) * 2f * q; py[next] = hy
                vx[next] = (plume * (7f + rnd.nextFloat() * 12f) + (rnd.nextFloat() - 0.5f) * 6f) * q
                vy[next] = -(55f + rnd.nextFloat() * 45f) * strength * q
                life[next] = 1f
                next = (next + 1) % SPRAY
            }
        }
        val drag = exp(-1.6f * dt)
        for (i in 0 until SPRAY) {
            if (life[i] <= 0f) continue
            life[i] -= dt / 2.2f
            if (life[i] <= 0f) continue
            vx[i] *= drag; vy[i] = vy[i] * drag + 16f * q * dt
            px[i] += vx[i] * dt; py[i] += vy[i] * dt
            val l = life[i]
            paint.color = Hud.withAlpha(0xFFBFEFFF.toInt(), (l * l * 80).toInt())
            c.drawCircle(px[i], py[i], (1f + (1f - l) * 5f) * q, paint)
            paint.color = Hud.withAlpha(0xFFFFFFFF.toInt(), (l * 200).toInt())
            c.drawCircle(px[i], py[i], 0.8f * q, paint)
        }
    }

    companion object {
        private const val LOOP = 144 * 0.067f      // 144 khung × 67 ms
        private const val SPRITE_W = 1120f
        private const val SPRITE_H = 580f
        private const val SPRAY = 200
    }
}
