// =====================================================================
// XI KE LAUNCHER - CÁ VOI XANH PHÁT SÁNG
// Một con cá voi lưng gù thân đặc màu xanh, viền sáng, lấm tấm sao,
// nếp gấp dưới họng, vây ngực dài màu xanh nhạt. Bơi chậm khắp màn hình,
// quay đầu khi đổi hướng và thỉnh thoảng phun nước từ lỗ thở.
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

class WhaleLayer(private val ctx: Context) {
    private val body = Path(); private val fin = Path(); private val farFin = Path()
    private val tail = Path(); private val dorsal = Path(); private val lines = Path()

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }

    private var bodyShader: Shader? = null
    private var finShader: Shader? = null
    private var shaderL = -1f

    // Sao lấm tấm trên thân (s dọc thân, v từ bụng -1 tới lưng 1)
    private val spS = FloatArray(SPECKS); private val spV = FloatArray(SPECKS)
    private val spB = FloatArray(SPECKS); private val spBuf = FloatArray(SPECKS * 2)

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
            spS[i] = 0.06f + r.nextFloat() * 0.78f
            spV[i] = r.nextFloat().pow(0.7f) * 1.6f - 0.75f   // nghiêng về phía lưng
            spB[i] = r.nextFloat()
        }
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
    private fun mouthY(s: Float) = -0.006f - 0.022f * sin(min(s / 0.2f, 1f) * PI.toFloat() * 0.85f)

    // ---- Dựng hình trong hệ toạ độ của cá voi: mõm ở +x, lưng ở -y ----
    private var L = 1f; private var tb = 0f
    private fun X(s: Float) = L * (0.45f - s)
    private fun bend(s: Float) =
        0.045f * L * sin(2f * PI.toFloat() * 0.55f * s - tb * 1.25f) * (max(s - 0.35f, 0f) / 0.65f).pow(2)

    private fun build(t: Float) {
        tb = t
        // Thân
        body.rewind()
        val n = 48
        for (i in 0..n) {
            val s = 0.93f * i / n
            val x = X(s); val y = bend(s) - top(s) * L
            if (i == 0) body.moveTo(x, y) else body.lineTo(x, y)
        }
        for (i in n downTo 0) {
            val s = 0.93f * i / n
            body.lineTo(X(s), bend(s) + bot(s) * L)
        }
        body.close()

        // Vây lưng nhỏ
        dorsal.rewind()
        for (i in 0..10) {
            val f = i / 10f; val s = 0.6f + f * 0.1f
            val hump = sin(f * PI.toFloat()).pow(0.8f) * (1f - f * 0.45f) * 0.024f
            val x = X(s); val y = bend(s) - (top(s) + hump) * L + 0.004f * L
            if (i == 0) dorsal.moveTo(x, y) else dorsal.lineTo(x, y)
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
            val m = 16
            for (k in 0..(2 * m + 1)) {
                val lead = k <= m
                val s = if (lead) k / m.toFloat() else (2 * m + 1 - k) / m.toFloat()
                val v = if (lead) 1f else -1f
                val wid = L * (0.038f * (1f - s) + 0.006f) * (if (lead) 1f + 0.16f * max(0f, sin(s * 38f)) else 1f)
                val off = v * wid + sin(s * PI.toFloat()) * L * 0.02f
                val x = bx + ux * s * len + nx * off; val y = by + uy * s * len + ny * off
                if (k == 0) p.moveTo(x, y) else p.lineTo(x, y)
            }
            p.close()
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

        // Nếp gấp dưới họng + đường miệng
        lines.rewind()
        for (j in 0..8) {
            val f = j / 8f
            val sEnd = 0.30f + 0.16f * (1f - f)
            for (i in 0..20) {
                val s = 0.025f + (sEnd - 0.025f) * i / 20f
                val lo = -bot(s) * 0.92f
                val hi = if (s < 0.2f) mouthY(s) - 0.008f else -0.024f + (-bot(s) * 0.3f + 0.024f) * min((s - 0.2f) / 0.1f, 1f)
                val y = bend(s) - (lo + (hi - lo) * f) * L
                if (i == 0) lines.moveTo(X(s), y) else lines.lineTo(X(s), y)
            }
        }
        for (i in 0..16) {
            val s = 0.2f * i / 16f
            val y = bend(s) - mouthY(s) * L
            if (i == 0) lines.moveTo(X(s), y) else lines.lineTo(X(s), y)
        }

        // Sao trên thân
        for (i in 0 until SPECKS) {
            val s = spS[i]; val v = spV[i]
            val h = if (v >= 0f) top(s) else bot(s)
            spBuf[i * 2] = X(s); spBuf[i * 2 + 1] = bend(s) - v * h * L
        }
    }

    /** Vẽ cá voi lên màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        val u = ctx.dp(1f)
        val newL = min(w, h) * 0.78f
        if (newL != shaderL) {
            shaderL = newL
            bodyShader = LinearGradient(0f, -0.1f * newL, 0f, 0.11f * newL,
                intArrayOf(0xFF0A2259.toInt(), 0xFF1A53B5.toInt(), 0xFF3C92EC.toInt()),
                floatArrayOf(0f, 0.55f, 1f), Shader.TileMode.CLAMP)
            finShader = LinearGradient(0f, 0f, 0f, 0.32f * newL,
                0xFF2A80DC.toInt(), 0xFF8EE0FF.toInt(), Shader.TileMode.CLAMP)
        }
        L = newL

        // Đường bơi khắp màn hình (~85 giây một vòng)
        val k = t * 0.075f
        val cx = w * (0.5f + 0.36f * sin(k))
        val cy = h * (0.5f + 0.34f * sin(1.83f * k + 0.7f))
        val dxv = w * 0.36f * cos(k)
        val dyv = h * 0.34f * 1.83f * cos(1.83f * k + 0.7f)
        val sx = tanh(3.5f * cos(k))             // quay đầu: co lại rồi lật hướng
        val sgn = if (sx >= 0f) 1f else -1f
        val tilt = (atan2(dyv * sgn, abs(dxv)).coerceIn(-0.5f, 0.5f)) * abs(sx)

        build(t)

        c.save()
        c.translate(cx, cy); c.rotate(tilt * 180f / PI.toFloat()); c.scale(sx, 1f)

        fun glow(p: Path) {
            line.color = Hud.withAlpha(GLOW, 14); line.strokeWidth = 16f * u; c.drawPath(p, line)
            line.color = Hud.withAlpha(GLOW, 26); line.strokeWidth = 8f * u; c.drawPath(p, line)
            line.color = Hud.withAlpha(GLOW, 50); line.strokeWidth = 3.5f * u; c.drawPath(p, line)
        }
        fun rim(p: Path, a: Int) {
            line.color = Hud.withAlpha(RIM, a); line.strokeWidth = 1.3f * u; c.drawPath(p, line)
        }

        // Vây phía xa (tối hơn)
        glow(farFin)
        fill.shader = finShader; fill.alpha = 120; c.drawPath(farFin, fill)
        // Đuôi + thân + vây lưng
        glow(tail); glow(body)
        fill.shader = finShader; fill.alpha = 225; c.drawPath(tail, fill)
        fill.shader = bodyShader; fill.alpha = 235; c.drawPath(body, fill); c.drawPath(dorsal, fill)
        rim(tail, 200); rim(body, 210); rim(dorsal, 170)
        // Nếp họng, miệng
        line.color = Hud.withAlpha(RIM, 95); line.strokeWidth = 0.8f * u; c.drawPath(lines, line)
        // Sao lấm tấm
        for (i in 0 until SPECKS) {
            val tw = 0.45f + 0.55f * (0.5f + 0.5f * sin(t * (0.8f + spB[i]) + i * 1.7f))
            dot.color = Hud.withAlpha(0xFFFFFFFF.toInt(), (tw * (90 + spB[i] * 150)).toInt())
            dot.strokeWidth = (1f + spB[i] * 1.6f) * u
            c.drawPoint(spBuf[i * 2], spBuf[i * 2 + 1], dot)
        }
        // Mắt
        val ex = X(0.205f); val ey = bend(0.205f) - (mouthY(0.2f) + 0.013f) * L
        dot.color = 0xFF0A1E4C.toInt(); dot.strokeWidth = 0.016f * L; c.drawPoint(ex, ey, dot)
        line.color = Hud.withAlpha(RIM, 230); line.strokeWidth = 1.2f * u
        c.drawCircle(ex, ey, 0.008f * L, line)
        // Vây ngực phía gần
        glow(fin)
        fill.shader = finShader; fill.alpha = 240; c.drawPath(fin, fill)
        rim(fin, 220)
        c.restore()
        fill.shader = null

        // ---- Phun nước ----
        val dt = if (lastT < 0f) 0f else (t - lastT).coerceIn(0f, 0.1f)
        lastT = t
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
                px[next] = hx + (rnd.nextFloat() - 0.5f) * 3f * u
                py[next] = hy
                vx[next] = (plume * (10f + rnd.nextFloat() * 16f) + (rnd.nextFloat() - 0.5f) * 8f) * u
                vy[next] = -(70f + rnd.nextFloat() * 55f) * strength * u
                life[next] = 1f
                next = (next + 1) % SPRAY
            }
        }
        val drag = exp(-1.6f * dt)
        for (i in 0 until SPRAY) {
            if (life[i] <= 0f) continue
            life[i] -= dt / 2.4f
            if (life[i] <= 0f) continue
            vx[i] *= drag; vy[i] = vy[i] * drag + 22f * u * dt
            px[i] += vx[i] * dt; py[i] += vy[i] * dt
            val a = life[i]
            fill.color = Hud.withAlpha(0xFFBFEFFF.toInt(), (a * a * 70).toInt())
            c.drawCircle(px[i], py[i], (1.5f + (1f - a) * 7f) * u, fill)
            dot.color = Hud.withAlpha(0xFFFFFFFF.toInt(), (a * 200).toInt()); dot.strokeWidth = 1.5f * u
            c.drawPoint(px[i], py[i], dot)
        }
    }

    companion object {
        private const val SPECKS = 70
        private const val SPRAY = 220
        private const val SPOUT_EVERY = 14f
        private const val GLOW = 0xFF2FA8FF.toInt()
        private const val RIM = 0xFF8FE3FF.toInt()

        // Bề dày lưng / bụng so với trục thân (theo chiều dài), tỉ lệ cá voi lưng gù
        private val PS = floatArrayOf(0f, .02f, .05f, .09f, .14f, .20f, .28f, .36f, .45f, .55f, .64f, .72f, .79f, .85f, .90f, .94f, 1f)
        private val TOP = floatArrayOf(0f, .028f, .045f, .058f, .068f, .078f, .088f, .093f, .093f, .086f, .074f, .058f, .042f, .028f, .018f, .012f, .008f)
        private val BOT = floatArrayOf(0f, .030f, .052f, .068f, .082f, .094f, .104f, .108f, .104f, .092f, .074f, .054f, .036f, .022f, .014f, .010f, .008f)
    }
}
