// =====================================================================
// XI KE LAUNCHER - ĐÀN CÁ VOI LƯNG GÙ ÁNH SAO
// Cá voi dựng từ hạt sáng theo tỉ lệ cá voi lưng gù thật (nhìn nghiêng):
// đầu dẹt, đường miệng, mắt, nếp gấp dưới họng, vây lưng nhỏ, vây ngực dài
// mép gồ ghề, đuôi hai thuỳ có khía. Bơi bằng cách quẫy đuôi chậm.
// Đàn 3 con: cá voi mẹ, con non bơi sát mẹ, một con ở xa (nhỏ và mờ hơn).
// Bản xem trước trên web dùng cùng thuật toán: preview/whale2.js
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
import kotlin.random.Random

class WhaleLayer(private val ctx: Context) {
    // Mỗi hạt: loại, thuỳ đuôi, s, v, mức sáng
    // loại: 0 thân, 1 vây ngực gần, 2 vây ngực xa, 3 đuôi, 4 đường miệng, 5 nếp họng, 6 vây lưng
    private val kind: IntArray
    private val lobe: IntArray
    private val ps: FloatArray
    private val pv: FloatArray
    private val tier: IntArray
    private val n: Int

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
        val r = Random(9)
        val k = ArrayList<Int>(); val lb = ArrayList<Int>()
        val s = ArrayList<Float>(); val v = ArrayList<Float>(); val b = ArrayList<Int>()
        fun add(kk: Int, l: Int, ss: Float, vv: Float, bb: Int) { k += kk; lb += l; s += ss; v += vv; b += bb }
        // Thân: dày ở viền và phía lưng
        repeat(1500) {
            val ss = r.nextFloat().pow(1.05f) * 0.93f
            val m = r.nextFloat()
            val vv = when {
                m < 0.34f -> 0.9f + r.nextFloat() * 0.1f
                m < 0.56f -> -(0.9f + r.nextFloat() * 0.1f)
                else -> r.nextFloat().pow(0.8f) * 2f - 1f
            }
            val bb = if (r.nextFloat() < 0.045f) 3 else if (abs(vv) > 0.88f) 2 else if (vv > 0.2f) 1 else 0
            add(0, 0, ss, vv, bb)
        }
        repeat(70) { add(4, 0, r.nextFloat() * 0.2f, 0f, 2) }
        for (j in 0 until 7) repeat(26) { add(5, 0, 0.04f + r.nextFloat() * 0.4f, j / 6f, if (r.nextFloat() < 0.5f) 1 else 0) }
        repeat(40) { add(6, 0, r.nextFloat(), r.nextFloat(), if (r.nextFloat() < 0.3f) 2 else 1) }
        for (side in 0..1) repeat(150) {
            val a = r.nextFloat().pow(0.85f); val c = r.nextFloat() * 2f - 1f
            add(1 + side, 0, a, c, if (r.nextFloat() < 0.05f) 3 else if (abs(c) > 0.78f) 2 else 0)
        }
        for (l in intArrayOf(-1, 1)) repeat(170) {
            val a = r.nextFloat(); val c = r.nextFloat() * 2f - 1f
            add(3, l, a, c, if (r.nextFloat() < 0.05f) 3 else if (abs(c) > 0.75f) 2 else 0)
        }
        n = k.size
        kind = k.toIntArray(); lobe = lb.toIntArray(); ps = s.toFloatArray(); pv = v.toFloatArray(); tier = b.toIntArray()
        for (i in 0 until TIERS) buf[i] = FloatArray((n + 2) * 2)
    }

    // ---- Dáng thân theo tỉ lệ cá voi lưng gù ----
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

    /** Tính toạ độ một con (mõm ở phía heading, tâm cx,cy, dài L) vào bộ đệm theo mức sáng. */
    private fun shape(t: Float, cx: Float, cy: Float, L: Float, heading: Float, stride: Int) {
        val ch = cos(heading); val sh = sin(heading)
        val twoPi = 2f * PI.toFloat()
        fun bend(s: Float) = 0.045f * L * sin(twoPi * 0.55f * s - t * 1.25f) * (max(s - 0.35f, 0f) / 0.65f).pow(2)
        fun X(s: Float) = L * (0.45f - s)
        fun put(ti: Int, lx: Float, ly: Float) {
            val i = cnt[ti]
            buf[ti][i] = cx + lx * ch - ly * sh
            buf[ti][i + 1] = cy + lx * sh + ly * ch
            cnt[ti] = i + 2
        }
        val sT = 0.93f
        val tang = atan2(bend(sT) - bend(sT - 0.01f), X(sT) - X(sT - 0.01f))
        val flap = cos(twoPi * 0.55f * sT - t * 1.25f)
        val rootX = X(sT); val rootY = bend(sT)

        for (i in 0 until n step stride) {
            val s = ps[i]; val v = pv[i]
            var lx: Float; var ly: Float
            when (kind[i]) {
                0 -> {
                    val hh = if (v >= 0f) top(s) else bot(s)
                    lx = X(s); ly = bend(s) - v * hh * L
                }
                4 -> { lx = X(s); ly = bend(s) - mouthY(s) * L }
                5 -> {
                    val lo = -bot(s) * 0.95f
                    val hi = if (s < 0.2f) mouthY(s) - 0.006f else -bot(s) * 0.35f
                    lx = X(s); ly = bend(s) - (lo + (hi - lo) * v) * L
                }
                6 -> {
                    val sd = 0.62f + s * 0.07f
                    val hump = sin(s * PI.toFloat()) * (1f - s * 0.4f) * 0.022f * v
                    lx = X(sd); ly = bend(sd) - (top(sd) + hump) * L
                }
                1, 2 -> {
                    val far = kind[i] == 2
                    val s0 = 0.26f
                    val bx = X(s0) - (if (far) L * 0.02f else 0f)
                    val by = bend(s0) + bot(s0) * L * (if (far) 0.35f else 0.7f)
                    val ang = (if (far) 2.25f else 2.45f) + sin(t * 0.9f + (if (far) 1.4f else 0f)) * 0.08f
                    val len = L * (if (far) 0.22f else 0.3f)
                    val along = s * len
                    val wid = L * (0.038f * (1f - s) + 0.007f) * (if (v > 0f) 1f + 0.18f * max(0f, sin(s * 38f)) else 1f)
                    val bendF = sin(s * PI.toFloat()) * L * 0.02f
                    val ux = cos(ang); val uy = sin(ang); val nx = -uy; val ny = ux
                    lx = bx + ux * along + nx * (v * wid + bendF)
                    ly = by + uy * along + ny * (v * wid + bendF)
                }
                else -> {
                    val lb = lobe[i].toFloat()
                    val pitch = flap * 0.35f
                    val dir = tang + lb * (1.05f + 0.15f * flap * lb) + pitch * 0.4f
                    val along = s * L * 0.16f
                    val sweep = s * s * L * 0.06f
                    val wid = L * (0.034f * sin(min(s, 0.999f) * PI.toFloat()).pow(0.6f) * (1f - 0.55f * s) + 0.003f)
                    val ux = cos(dir); val uy = sin(dir); val bx2 = cos(tang); val by2 = sin(tang)
                    val jag = if (v < 0f) 1f + 0.12f * sin(s * 30f) else 1f
                    lx = rootX + ux * along + bx2 * sweep - uy * v * wid * jag
                    ly = rootY + uy * along + by2 * sweep + ux * v * wid * jag
                }
            }
            // Vây phía xa mờ hơn
            val ti = if (kind[i] == 2) max(tier[i] - 1, 0) else tier[i]
            put(ti, lx, ly)
        }
        // Mắt ngay trên khoé miệng
        put(4, X(0.205f), bend(0.205f) - (mouthY(0.2f) + 0.012f) * L)
    }

    /** Vẽ cả đàn lên màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        // Đường bơi của cá voi mẹ: một vòng chậm qua màn hình (~2 phút)
        fun path(tt: Float, out: FloatArray) {
            val k = tt * 0.045f
            out[0] = w * (0.5f + 0.30f * sin(k)); out[1] = h * (0.47f + 0.20f * sin(k * 1.37f + 1.2f))
        }
        val p0 = FloatArray(2); val p1 = FloatArray(2)
        path(t, p0); path(t + 0.5f, p1)
        val hd = atan2(p1[1] - p0[1], p1[0] - p0[0])
        val ch = cos(hd); val sh = sin(hd)
        val L0 = min(w, h) * 0.7f
        val u = ctx.dp(1f)
        val blue = 0xFF3CAFFF.toInt(); val spark = 0xFFAAF0FF.toInt()

        // Con xa vẽ trước, cá voi mẹ vẽ sau cùng
        for (i in POD.indices.reversed()) {
            val m = POD[i]
            val sc = m[0]; val fade = m[3]
            val bx = (m[1] + sin(t * 0.23f + i * 2.1f) * 0.05f) * L0
            val sy = (m[2] + sin(t * 0.31f + i * 1.7f) * 0.06f) * L0
            val cx = p0[0] + bx * ch - sy * sh
            val cy = p0[1] + bx * sh + sy * ch
            cnt.fill(0)
            shape(t + m[4], cx, cy, L0 * sc, hd + sin(t * 0.4f + i) * 0.06f, if (sc < 0.5f) 2 else 1)
            val sizeK = 0.7f + 0.3f * sc
            for (ti in 0 until TIERS) {
                if (cnt[ti] == 0) continue
                paint.color = Hud.withAlpha(if (ti >= 3) spark else blue, (ALPHA[ti] * fade * 255).toInt())
                paint.strokeWidth = SIZE[ti] * u * sizeK
                c.drawPoints(buf[ti], 0, cnt[ti], paint)
            }
            // Quầng sáng nhẹ cho hạt sáng nhất
            paint.color = Hud.withAlpha(spark, (0.12f * fade * 255).toInt()); paint.strokeWidth = 5f * u * sizeK
            c.drawPoints(buf[3], 0, cnt[3], paint)
            if (cnt[2] > 0 && rnd.nextFloat() < 0.27f) spawnDust(cnt[2], u)
        }

        // Bụi sao rơi lại phía sau
        val dt = if (lastT < 0f) 0f else (t - lastT).coerceIn(0f, 0.1f)
        lastT = t
        for (i in 0 until DUST) {
            if (dl[i] <= 0f) continue
            dl[i] -= dt / 4f
            dx[i] += dvx[i] * dt; dy[i] += dvy[i] * dt
            if (dl[i] <= 0f) continue
            paint.color = Hud.withAlpha(0xFF8CE1FF.toInt(), (dl[i] * 0.6f * 0.55f * 255).toInt())
            paint.strokeWidth = 1.8f * u
            c.drawPoint(dx[i], dy[i], paint)
        }
    }

    private fun spawnDust(count: Int, u: Float) {
        val j = rnd.nextInt(count / 2) * 2
        dx[dNext] = buf[2][j]; dy[dNext] = buf[2][j + 1]
        dvx[dNext] = (rnd.nextFloat() - 0.5f) * 6f * u; dvy[dNext] = (-4f - rnd.nextFloat() * 8f) * u
        dl[dNext] = 1f
        dNext = (dNext + 1) % DUST
    }

    companion object {
        private const val TIERS = 5
        private const val DUST = 240
        private val ALPHA = floatArrayOf(0.32f, 0.5f, 0.75f, 1f, 1f)
        private val SIZE = floatArrayOf(1.4f, 1.8f, 2.2f, 3.4f, 4.4f)

        // Bề dày lưng / bụng so với trục thân (theo chiều dài), tỉ lệ cá voi lưng gù
        private val PS = floatArrayOf(0f, .02f, .05f, .09f, .14f, .20f, .28f, .36f, .45f, .55f, .64f, .72f, .79f, .85f, .90f, .94f, 1f)
        private val TOP = floatArrayOf(0f, .028f, .045f, .058f, .068f, .078f, .088f, .093f, .093f, .086f, .074f, .058f, .042f, .028f, .018f, .012f, .008f)
        private val BOT = floatArrayOf(0f, .030f, .052f, .068f, .082f, .094f, .104f, .108f, .104f, .092f, .074f, .054f, .036f, .022f, .014f, .010f, .008f)

        // Đàn: tỉ lệ kích thước, lùi sau cá voi mẹ, lệch ngang, độ mờ, lệch nhịp quẫy đuôi
        private val POD = arrayOf(
            floatArrayOf(1.00f, 0.00f, 0.00f, 0.55f, 0.0f),   // cá voi mẹ
            floatArrayOf(0.42f, -0.05f, 0.20f, 0.50f, 1.1f),  // con non bơi sát mẹ
            floatArrayOf(0.72f, -0.75f, -0.42f, 0.36f, 2.3f)  // con khác ở xa
        )
    }
}
