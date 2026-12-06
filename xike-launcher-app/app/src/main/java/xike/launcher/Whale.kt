// =====================================================================
// XI KE LAUNCHER - CÁ VOI XANH PHÁT SÁNG
// Một con cá voi thân xanh: lưng sáng, bụng xanh thẫm, viền phát sáng,
// lấm tấm sao, nhiều nếp gấp mảnh dưới họng, mắt sáng ngay trên khoé miệng,
// vây lưng nhỏ móc ra sau, vây ngực sáng màu có các vòng sáng quanh gốc.
// Bơi chậm khắp màn hình, quay đầu khi đổi hướng, thỉnh thoảng phun nước.
// Dùng khi máy chạy Android 8.x (không phát được ảnh động WebP).
// Bản xem trước trên web dùng cùng thuật toán: preview/whale3.js
// =====================================================================
package xike.launcher

import android.content.Context
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Shader
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.tanh
import kotlin.random.Random

class DrawnWhale(private val ctx: Context) {
    private val body = Path(); private val back = Path(); private val fin = Path(); private val farFin = Path()
    private val tail = Path(); private val dorsal = Path(); private val grooves = Path(); private val mouth = Path()

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }

    private var bodyShader: Shader? = null
    private var finShader: Shader? = null
    private var tailShader: Shader? = null
    private var shaderL = -1f

    // Sao trên thân (s dọc thân, v từ bụng -1 tới lưng 1) và trên vây ngực
    private val spS = FloatArray(SPECKS); private val spV = FloatArray(SPECKS)
    private val spB = FloatArray(SPECKS); private val spBuf = FloatArray(SPECKS * 2)
    private val fsS = FloatArray(FIN_SPECKS); private val fsV = FloatArray(FIN_SPECKS)
    private val fsBuf = FloatArray(FIN_SPECKS * 2)
    private var finBx = 0f; private var finBy = 0f

    // Tia nước phun
    private val px = FloatArray(SPRAY); private val py = FloatArray(SPRAY)
    private val vx = FloatArray(SPRAY); private val vy = FloatArray(SPRAY)
    private val life = FloatArray(SPRAY)
    private var next = 0
    private val rnd = Random(5)
    private var lastT = -1f

    init {
        val r = Random(21)
        for (i in 0 until SPECKS) {
            spS[i] = 0.05f + r.nextFloat() * 0.82f
            spV[i] = r.nextFloat().pow(0.6f) * 1.7f - 0.8f   // phần lớn ở nửa lưng
            spB[i] = r.nextFloat()
        }
        for (i in 0 until FIN_SPECKS) { fsS[i] = 0.1f + r.nextFloat() * 0.8f; fsV[i] = r.nextFloat() * 1.4f - 0.7f }
    }

    private fun lerp(arr: FloatArray, s: Float): Float {
        if (s <= 0f) return arr[0]
        for (i in 1 until PS.size) if (s <= PS[i]) {
            val f = (s - PS[i - 1]) / (PS[i] - PS[i - 1])
            val g = f * f * (3f - 2f * f)
            return arr[i - 1] + (arr[i] - arr[i - 1]) * g
        }
        return arr[arr.size - 1]
    }
    private fun top(s: Float) = lerp(TOP, s)
    private fun bot(s: Float) = lerp(BOT, s)
    // đường miệng dài từ mõm tới dưới mắt
    private fun mouthY(s: Float) = -0.004f - 0.024f * sin(min(s / 0.22f, 1f) * PI.toFloat() * 0.85f)

    // ---- Dựng hình trong hệ toạ độ của cá voi: mõm ở +x, lưng ở -y ----
    private var L = 1f; private var tb = 0f
    private fun X(s: Float) = L * (0.45f - s)
    private fun bend(s: Float) =
        0.045f * L * sin(2f * PI.toFloat() * 0.55f * s - tb * 1.25f) * (max(s - 0.35f, 0f) / 0.65f).pow(2)

    private fun build(t: Float) {
        tb = t
        // Thân + đường lưng
        body.rewind(); back.rewind()
        val n = 56
        for (i in 0..n) {
            val s = 0.93f * i / n
            val x = X(s); val y = bend(s) - top(s) * L
            if (i == 0) { body.moveTo(x, y); back.moveTo(x, y) } else { body.lineTo(x, y); back.lineTo(x, y) }
        }
        for (i in n downTo 0) {
            val s = 0.93f * i / n
            body.lineTo(X(s), bend(s) + bot(s) * L)
        }
        body.close()

        // Vây lưng nhỏ, móc ra sau
        dorsal.rewind()
        for (j in DORSAL.indices step 2) {
            val s = DORSAL[j]; val hgt = DORSAL[j + 1]
            val x = X(s); val y = bend(s) - (top(s) + hgt) * L + 0.003f * L
            if (j == 0) dorsal.moveTo(x, y) else dorsal.lineTo(x, y)
        }
        dorsal.close()

        // Vây ngực
        fun pectoral(p: Path, far: Boolean) {
            p.rewind()
            val s0 = 0.26f
            val bx = X(s0) - (if (far) L * 0.02f else 0f)
            val by = bend(s0) + bot(s0) * L * (if (far) 0.35f else 0.7f)
            val ang = (if (far) 2.25f else 2.45f) + sin(tb * 0.9f + (if (far) 1.4f else 0f)) * 0.08f
            val len = L * (if (far) 0.22f else 0.3f)
            val ux = cos(ang); val uy = sin(ang); val nx = -uy; val ny = ux
            fun wid(s: Float, v: Float) =
                L * (0.04f * (1f - s).pow(0.8f) + 0.006f) * (1f + (if (v > 0f) 0.16f else 0.08f) * max(0f, sin(s * 36f + (if (v > 0f) 0f else 1.5f))))
            val m = 20
            for (k in 0..(2 * m + 1)) {
                val lead = k <= m
                val s = if (lead) k / m.toFloat() else (2 * m + 1 - k) / m.toFloat()
                val v = if (lead) 1f else -1f
                val off = v * wid(s, v) + sin(s * PI.toFloat()) * L * 0.02f
                val x = bx + ux * s * len + nx * off; val y = by + uy * s * len + ny * off
                if (k == 0) p.moveTo(x, y) else p.lineTo(x, y)
            }
            p.close()
            if (!far) {
                finBx = bx; finBy = by
                for (i in 0 until FIN_SPECKS) {
                    val s = fsS[i]; val off = fsV[i] * wid(s, 1f) + sin(s * PI.toFloat()) * L * 0.02f
                    fsBuf[i * 2] = bx + ux * s * len + nx * off; fsBuf[i * 2 + 1] = by + uy * s * len + ny * off
                }
            }
        }
        pectoral(fin, false); pectoral(farFin, true)

        // Đuôi hai thuỳ
        tail.rewind()
        val sT = 0.93f
        val tang = atan2(bend(sT) - bend(sT - 0.01f), X(sT) - X(sT - 0.01f))
        val flap = cos(2f * PI.toFloat() * 0.55f * sT - tb * 1.25f)
        val rx = X(sT); val ry = bend(sT)
        for (lobe in intArrayOf(-1, 1)) {
            val dir = tang + lobe * (1.05f + 0.15f * flap * lobe) + flap * 0.14f
            val ux = cos(dir); val uy = sin(dir); val bx = cos(tang); val by = sin(tang)
            val m = 14
            for (k in 0..(2 * m + 1)) {
                val lead = k <= m
                val s = if (lead) k / m.toFloat() else (2 * m + 1 - k) / m.toFloat()
                val v = if (lead) 1f else -1f
                val wid = L * (0.034f * sin(min(s, 0.999f) * PI.toFloat()).pow(0.6f) * (1f - 0.55f * s) + 0.004f)
                val along = s * L * 0.16f; val sweep = s * s * L * 0.06f
                val x = rx + ux * along + bx * sweep - uy * v * wid
                val y = ry + uy * along + by * sweep + ux * v * wid
                if (k == 0) tail.moveTo(x, y) else tail.lineTo(x, y)
            }
            tail.close()
        }

        // Nếp gấp mảnh dưới họng: chạy song song từ cằm về phía bụng, nếp dưới dài hơn
        grooves.rewind()
        for (j in 0 until GROOVES) {
            val f = (j + 1f) / GROOVES
            val sStart = 0.015f + 0.025f * f
            val sEnd = 0.27f + 0.3f * f.pow(0.7f)
            for (i in 0..24) {
                val s = sStart + (sEnd - sStart) * i / 24f
                val lo = -bot(s) * 0.94f
                val hi = if (s < 0.22f) mouthY(s) - 0.006f
                         else mouthY(0.22f) - 0.006f + (-bot(s) * 0.22f - mouthY(0.22f) + 0.006f) * min((s - 0.22f) / 0.12f, 1f)
                val y = bend(s) - (hi + (lo - hi) * f) * L
                if (i == 0) grooves.moveTo(X(s), y) else grooves.lineTo(X(s), y)
            }
        }
        mouth.rewind()
        for (i in 0..18) {
            val s = 0.22f * i / 18f
            val y = bend(s) - mouthY(s) * L
            if (i == 0) mouth.moveTo(X(s), y) else mouth.lineTo(X(s), y)
        }

        // Sao trên thân
        for (i in 0 until SPECKS) {
            val s = spS[i]; val v = spV[i]
            val h = if (v >= 0f) top(s) else bot(s)
            spBuf[i * 2] = X(s); spBuf[i * 2 + 1] = bend(s) - v * h * L * 0.9f
        }
    }

    /** Vẽ cá voi lên màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        val u = ctx.dp(1f)
        val newL = min(w, h) * 0.5f
        if (newL != shaderL) {
            shaderL = newL
            L = newL
            bodyShader = LinearGradient(0f, -0.095f * newL, 0f, 0.11f * newL,
                intArrayOf(0xFF3E92F2.toInt(), 0xFF1C5CC8.toInt(), 0xFF0C2F80.toInt(), 0xFF081C50.toInt()),
                floatArrayOf(0f, 0.3f, 0.62f, 1f), Shader.TileMode.CLAMP)
            // vây ngực: sáng dần từ gốc ra mút
            val bx = X(0.26f); val by = bot(0.26f) * newL * 0.7f
            finShader = LinearGradient(bx, by, bx + cos(2.45f) * 0.3f * newL, by + sin(2.45f) * 0.3f * newL,
                intArrayOf(0xFF2F8EF0.toInt(), 0xFF5CC0FF.toInt(), 0xFF9AE6FF.toInt()), floatArrayOf(0f, 0.5f, 1f), Shader.TileMode.CLAMP)
            tailShader = LinearGradient(X(0.9f), 0f, X(1.05f), 0f,
                0xFF2A78DC.toInt(), 0xFF6CCBFF.toInt(), Shader.TileMode.CLAMP)
        }
        L = newL

        // Đường bơi khắp màn hình (~85 giây một vòng)
        val k = t * 0.075f
        val cx = w * (0.5f + 0.34f * sin(k))
        val cy = h * (0.5f + 0.36f * sin(1.83f * k + 0.7f))
        val dxv = w * 0.34f * cos(k)
        val dyv = h * 0.36f * 1.83f * cos(1.83f * k + 0.7f)
        val sx = tanh(3.5f * cos(k))             // quay đầu: co lại rồi lật hướng
        val sgn = if (sx >= 0f) 1f else -1f
        val tilt = (atan2(dyv * sgn, abs(dxv)).coerceIn(-0.5f, 0.5f)) * abs(sx)

        build(t)

        c.save()
        c.translate(cx, cy); c.rotate(tilt * 180f / PI.toFloat()); c.scale(sx, 1f)

        fun glow(p: Path, k: Float = 1f) {
            line.color = Hud.withAlpha(GLOW, (16 * k).toInt()); line.strokeWidth = 0.06f * L; c.drawPath(p, line)
            line.color = Hud.withAlpha(GLOW, (28 * k).toInt()); line.strokeWidth = 0.028f * L; c.drawPath(p, line)
            line.color = Hud.withAlpha(GLOW, (60 * k).toInt()); line.strokeWidth = 0.011f * L; c.drawPath(p, line)
        }
        fun rim(p: Path, a: Int, wd: Float = 1.1f) {
            line.color = Hud.withAlpha(RIM, a); line.strokeWidth = wd * u; c.drawPath(p, line)
        }

        // Vây phía xa (tối hơn)
        glow(farFin, 0.6f)
        fill.shader = finShader; fill.alpha = 110; c.drawPath(farFin, fill)
        // Đuôi + thân + vây lưng
        glow(tail); glow(body)
        fill.shader = tailShader; fill.alpha = 235; c.drawPath(tail, fill)
        fill.shader = bodyShader; fill.alpha = 245; c.drawPath(body, fill); c.drawPath(dorsal, fill)
        rim(tail, 210); rim(body, 150); rim(dorsal, 200)
        // đường lưng sáng hơn
        line.color = Hud.withAlpha(RIM, 60); line.strokeWidth = 3.2f * u; c.drawPath(back, line)
        rim(back, 235, 1.5f)
        // Nếp họng + miệng
        line.color = Hud.withAlpha(RIM, 105); line.strokeWidth = 0.7f * u; c.drawPath(grooves, line)
        line.color = Hud.withAlpha(RIM, 50); line.strokeWidth = 2.6f * u; c.drawPath(mouth, line)
        rim(mouth, 230, 1.2f)
        // Sao lấm tấm
        for (i in 0 until SPECKS) {
            val b = spB[i]
            val tw = 0.5f + 0.5f * (0.5f + 0.5f * sin(t * (0.8f + b) + i * 1.7f))
            if (b > 0.88f) {
                dot.color = Hud.withAlpha(0xFFBFEFFF.toInt(), (tw * 60).toInt()); dot.strokeWidth = 4.5f * u
                c.drawPoint(spBuf[i * 2], spBuf[i * 2 + 1], dot)
            }
            dot.color = Hud.withAlpha(0xFFFFFFFF.toInt(), (tw * (110 + b * 145)).toInt())
            dot.strokeWidth = (0.9f + b * 1.4f) * u
            c.drawPoint(spBuf[i * 2], spBuf[i * 2 + 1], dot)
        }
        // Mắt: tròng tối, viền sáng hình chữ C
        val ex = X(0.226f); val ey = bend(0.226f) - (mouthY(0.22f) + 0.016f) * L
        dot.color = 0xFF06143A.toInt(); dot.strokeWidth = 0.017f * L; c.drawPoint(ex, ey, dot)
        line.color = Hud.withAlpha(RIM, 70); line.strokeWidth = 3f * u
        c.drawArc(ex - 0.0085f * L, ey - 0.0065f * L, ex + 0.0085f * L, ey + 0.0065f * L, 200f, 250f, false, line)
        line.color = Hud.withAlpha(0xFFBFF3FF.toInt(), 250); line.strokeWidth = 1.3f * u
        c.drawArc(ex - 0.0085f * L, ey - 0.0065f * L, ex + 0.0085f * L, ey + 0.0065f * L, 200f, 250f, false, line)
        // Vòng sáng quanh gốc vây ngực
        for (i in 0..2) {
            val rx = 0.026f * L * (1f + 0.4f * i); val ry = 0.02f * L * (1f + 0.4f * i)
            line.color = Hud.withAlpha(RIM, 120 - i * 35); line.strokeWidth = 0.8f * u
            c.drawOval(finBx - rx, finBy - ry - 0.01f * L, finBx + rx, finBy + ry - 0.01f * L, line)
        }
        // Vây ngực phía gần
        glow(fin, 1.3f)
        fill.shader = finShader; fill.alpha = 245; c.drawPath(fin, fill)
        rim(fin, 240, 1.3f)
        for (i in 0 until FIN_SPECKS) {
            dot.color = Hud.withAlpha(0xFFFFFFFF.toInt(), 150 + (i * 37) % 100); dot.strokeWidth = (1f + (i % 3) * 0.5f) * u
            c.drawPoint(fsBuf[i * 2], fsBuf[i * 2 + 1], dot)
        }
        c.restore()
        fill.shader = null

        // ---- Phun nước ----
        val dt = if (lastT < 0f) 0f else (t - lastT).coerceIn(0f, 0.1f)
        lastT = t
        val q = L / 200f            // đơn vị theo kích thước cá voi
        val ph = t % SPOUT_EVERY
        if (ph < 1.7f && abs(sx) > 0.5f) {
            // lỗ thở trên đỉnh đầu (s ≈ 0.25), đổi sang toạ độ màn hình
            val lx = X(0.25f) * sx; val ly = bend(0.25f) - top(0.25f) * L
            val ct = cos(tilt); val st = sin(tilt)
            val hx = cx + lx * ct - ly * st; val hy = cy + lx * st + ly * ct
            val strength = if (ph < 0.3f) ph / 0.3f else 1f - (ph - 0.3f) / 1.4f * 0.6f
            val emit = (dt * 70f).toInt() + 1
            repeat(emit) {
                val plume = if (rnd.nextBoolean()) 1f else -1f
                px[next] = hx + (rnd.nextFloat() - 0.5f) * 2f * q
                py[next] = hy
                vx[next] = (plume * (7f + rnd.nextFloat() * 12f) + (rnd.nextFloat() - 0.5f) * 6f) * q
                vy[next] = -(50f + rnd.nextFloat() * 40f) * strength * q
                life[next] = 1f
                next = (next + 1) % SPRAY
            }
        }
        val drag = exp(-1.6f * dt)
        for (i in 0 until SPRAY) {
            if (life[i] <= 0f) continue
            life[i] -= dt / 2.4f
            if (life[i] <= 0f) continue
            vx[i] *= drag; vy[i] = vy[i] * drag + 16f * q * dt
            px[i] += vx[i] * dt; py[i] += vy[i] * dt
            val a = life[i]
            fill.color = Hud.withAlpha(0xFFBFEFFF.toInt(), (a * a * 70).toInt())
            c.drawCircle(px[i], py[i], (1f + (1f - a) * 5f) * q, fill)
            dot.color = Hud.withAlpha(0xFFFFFFFF.toInt(), (a * 200).toInt()); dot.strokeWidth = 1.2f * u
            c.drawPoint(px[i], py[i], dot)
        }
    }

    companion object {
        private const val SPECKS = 110
        private const val FIN_SPECKS = 12
        private const val GROOVES = 15
        private const val SPRAY = 220
        private const val SPOUT_EVERY = 14f
        private const val GLOW = 0xFF2FA8FF.toInt()
        private const val RIM = 0xFF8FE3FF.toInt()

        // Vây lưng: cặp (s, độ cao trên lưng), đỉnh móc ra sau
        private val DORSAL = floatArrayOf(
            0.585f, 0f, 0.615f, 0.006f, 0.64f, 0.015f, 0.66f, 0.025f, 0.672f, 0.031f,
            0.678f, 0.029f, 0.675f, 0.02f, 0.68f, 0.01f, 0.695f, 0.003f, 0.71f, 0f
        )
        // Bề dày lưng / bụng so với trục thân (theo chiều dài), tỉ lệ cá voi lưng gù
        private val PS = floatArrayOf(0f, .02f, .05f, .09f, .14f, .20f, .28f, .36f, .45f, .55f, .64f, .72f, .79f, .85f, .90f, .94f, 1f)
        private val TOP = floatArrayOf(0f, .028f, .045f, .058f, .068f, .078f, .088f, .093f, .093f, .086f, .074f, .058f, .042f, .028f, .018f, .012f, .008f)
        private val BOT = floatArrayOf(0f, .030f, .052f, .068f, .082f, .094f, .104f, .108f, .104f, .092f, .074f, .054f, .036f, .022f, .014f, .010f, .008f)
    }
}
