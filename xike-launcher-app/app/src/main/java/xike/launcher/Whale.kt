// =====================================================================
// XI KE LAUNCHER - CÁ VOI ÁNH SAO
// Con cá voi dựng từ ~1.800 hạt sáng, bơi chậm ở lớp nền (phía sau lõi XI KE).
// Thân uốn lượn, đuôi quẫy, vây đập nhẹ, rơi lại vệt bụi sao phía sau.
// Bản xem trước trên web dùng cùng thuật toán: preview/whale.js
// =====================================================================
package xike.launcher

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

class WhaleLayer(private val ctx: Context) {
    // Mỗi hạt: loại (0 thân, 1 vây gần, 2 vây xa, 3 đuôi), thuỳ đuôi, s, v, độ sáng
    private val kind: IntArray
    private val lobe: IntArray
    private val ps: FloatArray
    private val pv: FloatArray
    private val tier: IntArray
    private val n: Int

    // Bộ đệm toạ độ theo từng mức sáng để vẽ một lần (drawPoints)
    private val buf = Array(TIERS) { FloatArray(0) }
    private val cnt = IntArray(TIERS)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }

    // Bụi sao rơi lại phía sau
    private val dx = FloatArray(DUST); private val dy = FloatArray(DUST)
    private val dvx = FloatArray(DUST); private val dvy = FloatArray(DUST)
    private val dl = FloatArray(DUST)
    private var dNext = 0
    private val rnd = Random(11)
    private var lastT = -1f

    init {
        val r = Random(7)
        val k = ArrayList<Int>(); val lb = ArrayList<Int>()
        val s = ArrayList<Float>(); val v = ArrayList<Float>(); val b = ArrayList<Int>()
        fun add(kk: Int, l: Int, ss: Float, vv: Float, bb: Int) { k += kk; lb += l; s += ss; v += vv; b += bb }
        repeat(1100) {
            val ss = r.nextFloat().pow(0.9f) * 0.92f
            val edge = r.nextFloat() < 0.5f
            val vv = if (edge) (0.85f + r.nextFloat() * 0.15f) * (if (r.nextFloat() < 0.5f) -1f else 1f)
                     else (r.nextFloat() * 2f - 1f) * 0.95f
            val bb = if (r.nextFloat() < 0.05f) 3 else if (edge) 2 else if (r.nextFloat() < 0.4f) 1 else 0
            add(0, 0, ss, vv, bb)
        }
        for (side in 0..1) repeat(110) {
            val a = sqrt(r.nextFloat()); val c = r.nextFloat() * 2f - 1f
            add(1 + side, 0, a, c, if (r.nextFloat() < 0.05f) 3 else if (abs(c) > 0.75f) 2 else 0)
        }
        for (l in intArrayOf(-1, 1)) repeat(190) {
            val a = r.nextFloat(); val c = r.nextFloat() * 2f - 1f
            add(3, l, a, c, if (r.nextFloat() < 0.05f) 3 else if (abs(c) > 0.7f) 2 else 0)
        }
        n = k.size
        kind = k.toIntArray(); lobe = lb.toIntArray(); ps = s.toFloatArray(); pv = v.toFloatArray(); tier = b.toIntArray()
        for (i in 0 until TIERS) buf[i] = FloatArray((n + 2) * 2)
    }

    private fun width(s: Float): Float {
        val head = if (s < 0.26f) sin(s / 0.26f * PI.toFloat() / 2f).pow(0.75f) else 1f
        val tail = if (s > 0.3f) 1f - 0.9f * ((s - 0.3f) / 0.62f).pow(1.1f) else 1f
        return 0.115f * max(head, 0.12f) * max(tail, 0.08f)
    }

    /** Vẽ cá voi lên toàn màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        // Đường bơi: một vòng chậm qua màn hình (~2 phút)
        fun path(tt: Float, out: FloatArray) {
            val k = tt * 0.045f
            out[0] = w * (0.5f + 0.30f * sin(k)); out[1] = h * (0.47f + 0.20f * sin(k * 1.37f + 1.2f))
        }
        val p0 = FloatArray(2); val p1 = FloatArray(2)
        path(t, p0); path(t + 0.5f, p1)
        val heading = atan2(p1[1] - p0[1], p1[0] - p0[0])
        val L = min(w, h) * 0.95f
        val cx = p0[0]; val cy = p0[1]
        val ch = cos(heading); val sh = sin(heading)
        val twoPi = 2f * PI.toFloat()

        fun bend(s: Float) = 0.07f * L * sin(twoPi * 0.75f * s - t * 1.9f) * s * s
        fun spx(s: Float) = L * (0.42f - s)

        cnt.fill(0)
        fun put(tierIdx: Int, lx: Float, ly: Float) {
            val i = cnt[tierIdx]
            buf[tierIdx][i] = cx + lx * ch - ly * sh
            buf[tierIdx][i + 1] = cy + lx * sh + ly * ch
            cnt[tierIdx] = i + 2
        }

        val sTail = 0.92f; val ds = 0.01f
        val tailAng = atan2(bend(sTail) - bend(sTail - ds), spx(sTail) - spx(sTail - ds))
        val flap = sin(-t * 1.9f + twoPi * 0.75f * sTail) * 0.25f
        val back = tailAng + PI.toFloat()
        val rootX = spx(sTail); val rootY = bend(sTail)
        val finBaseX = spx(0.27f); val finBaseY = bend(0.27f); val finBw = width(0.27f) * L * 0.82f

        for (i in 0 until n) {
            var lx: Float; var ly: Float
            val s = ps[i]; val v = pv[i]
            when (kind[i]) {
                0 -> {
                    val ww = width(s) * L * (if (v < 0) 0.82f else 1f)
                    lx = spx(s); ly = bend(s) - v * ww
                }
                1, 2 -> {
                    val far = kind[i] == 2
                    val ang = (if (far) 2.35f else 2.05f) + sin(t * 1.3f + (if (far) 1f else 0f)) * 0.12f
                    val len = L * (if (far) 0.2f else 0.27f)
                    val along = s * len; val wd = (1f - s) * L * 0.045f + L * 0.006f
                    val bx = finBaseX - (if (far) L * 0.03f else 0f)
                    val by = finBaseY + finBw * (if (far) 0.4f else 0.9f)
                    val ddx = cos(ang); val ddy = sin(ang)
                    val curve = sin(s * PI.toFloat()) * L * 0.02f
                    lx = bx + ddx * along - ddy * (v * wd + curve)
                    ly = by + ddy * along + ddx * (v * wd + curve)
                }
                else -> {
                    val lb = lobe[i].toFloat()
                    val spread = lb * (1f + flap * lb)
                    val dir = back - spread
                    val along = s * L * 0.25f
                    val sweep = -s * s * L * 0.11f
                    val wd = sin(min(s, 0.999f) * PI.toFloat()).pow(0.7f) * L * 0.062f * (1f - s * 0.6f) + L * 0.004f
                    val ux = cos(dir); val uy = sin(dir)
                    val bx = cos(back); val by = sin(back)
                    lx = rootX + ux * along - bx * sweep - uy * v * wd
                    ly = rootY + uy * along - by * sweep + ux * v * wd
                }
            }
            // Vây phía xa mờ hơn: dồn xuống mức sáng thấp
            val tIdx = if (kind[i] == 2) max(tier[i] - 1, 0) else tier[i]
            put(tIdx, lx, ly)
        }
        // Mắt
        put(4, spx(0.09f), bend(0.09f) - width(0.09f) * L * 0.25f)

        // Vẽ: ở lớp nền nên mờ hơn lõi
        val u = ctx.dp(1f)
        val blue = 0xFF3CAFFF.toInt(); val spark = 0xFFAAF0FF.toInt()
        for (ti in 0 until TIERS) {
            if (cnt[ti] == 0) continue
            paint.color = Hud.withAlpha(if (ti >= 3) spark else blue, (ALPHA[ti] * FADE * 255).toInt())
            paint.strokeWidth = SIZE[ti] * u
            c.drawPoints(buf[ti], 0, cnt[ti], paint)
        }
        // Quầng sáng nhẹ cho hạt sáng nhất
        paint.color = Hud.withAlpha(spark, (0.12f * FADE * 255).toInt()); paint.strokeWidth = 5f * u
        c.drawPoints(buf[3], 0, cnt[3], paint)

        // Bụi sao rơi lại phía sau
        val dt = if (lastT < 0f) 0f else (t - lastT).coerceIn(0f, 0.1f)
        lastT = t
        if (cnt[2] > 0 && rnd.nextFloat() < 0.6f) {
            val j = (rnd.nextInt(cnt[2] / 2)) * 2
            dx[dNext] = buf[2][j]; dy[dNext] = buf[2][j + 1]
            dvx[dNext] = (rnd.nextFloat() - 0.5f) * 6f * u; dvy[dNext] = (-4f - rnd.nextFloat() * 8f) * u
            dl[dNext] = 1f
            dNext = (dNext + 1) % DUST
        }
        for (i in 0 until DUST) {
            if (dl[i] <= 0f) continue
            dl[i] -= dt / 4f
            dx[i] += dvx[i] * dt; dy[i] += dvy[i] * dt
            if (dl[i] <= 0f) continue
            paint.color = Hud.withAlpha(0xFF8CE1FF.toInt(), (dl[i] * 0.6f * FADE * 255).toInt())
            paint.strokeWidth = 1.8f * u
            c.drawPoint(dx[i], dy[i], paint)
        }
    }

    companion object {
        private const val TIERS = 5
        private const val DUST = 240
        private const val FADE = 0.55f
        private val ALPHA = floatArrayOf(0.32f, 0.5f, 0.75f, 1f, 1f)
        private val SIZE = floatArrayOf(1.4f, 1.8f, 2.2f, 3.4f, 4.4f)
    }
}
