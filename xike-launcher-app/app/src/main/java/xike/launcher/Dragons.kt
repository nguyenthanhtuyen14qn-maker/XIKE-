// =====================================================================
// XI KE LAUNCHER - RỒNG ĐÔI
// Hai con rồng vẽ bằng code bay đuổi theo nhau khắp màn hình:
// Bạch Long (màu kem ngà) bay trước, Hắc Long (đen tuyền, viền kem ngược sáng) đuổi theo — màu theo ảnh mẫu.
// Mỗi con bay như chim thật: có hướng bay, tốc độ, không quẹo gắt hơn bán kính R_MIN (thân không bị cuộn).
// Con trước bay qua các điểm ngẫu nhiên, con sau bám đúng vệt bay của con trước.
// Thân uốn theo vệt bay, cánh dơi vỗ (lúc vỗ lúc lượn), nghiêng cánh khi rẽ, tia sáng ở đầu cánh.
// Chạm vào một con: nó phun lửa và lao lên. Chạm chỗ trống: cả hai bay về phía đó.
// Bản iPhone dùng cùng thuật toán: xike-ios/dragons.js
// =====================================================================
package xike.launcher

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import kotlin.math.PI
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.random.Random

class DragonPair {
    private class Style(
        val fill: Int, val hi: Int, val mem: Int, val rim: Int, val rib: Int, val spike: Int,
        val eye: Int, val fireA: Int, val fireB: Int, val spark: Int, val scale: Float,
    )

    private class Dragon {
        var px = 0f; var py = 0f; var h = 0f
        var boost = 0f; var flap = Random.nextFloat() * 6f; var fire = -1f
        var lb = 1f; var seg = 1f
        val hx = FloatArray(HN); val hy = FloatArray(HN); var hi = 0
        val x = FloatArray(N); val y = FloatArray(N); val tx = FloatArray(N); val ty = FloatArray(N)
    }

    private val d = arrayOf(Dragon(), Dragon())
    private var wx = 0f; private var wy = 0f; private var wUntil = 0f
    private var lastT = -1f
    private var scrW = 0f; private var scrH = 0f
    private var ready = false

    // Hạt sáng: tia đầu cánh và lửa
    private val ppx = FloatArray(PARTS); private val ppy = FloatArray(PARTS)
    private val pvx = FloatArray(PARTS); private val pvy = FloatArray(PARTS)
    private val pl = FloatArray(PARTS); private val pk = FloatArray(PARTS); private val pr = FloatArray(PARTS)
    private val pc = IntArray(PARTS); private val pkind = BooleanArray(PARTS)
    private var pn = 0
    private val rnd = Random(11)

    private val fillP = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val strokeP = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val path = Path()
    private val pts = FloatArray((HEAD.size * 2 + N * 2 + 4) * 2)
    private val tmp = FloatArray(2)
    private val wp = Array(WING.size) { FloatArray(2) }
    private val sh = FloatArray(2); private val rear = FloatArray(2); private val lead = FloatArray(2); private val lt = FloatArray(2)
    private val a1 = FloatArray(2); private val a2 = FloatArray(2); private val a3 = FloatArray(2); private val a4 = FloatArray(2)

    private fun prof(s: Float): Float {
        for (i in 1 until WIDTH.size) if (s <= WIDTH[i][0]) {
            val s0 = WIDTH[i - 1][0]; val w0 = WIDTH[i - 1][1]; val s1 = WIDTH[i][0]; val w1 = WIDTH[i][1]
            var f = (s - s0) / (s1 - s0); f = f * f * (3f - 2f * f)
            return w0 + (w1 - w0) * f
        }
        return WIDTH[WIDTH.size - 1][1]
    }
    private fun idx(s: Float) = (s * (N - 1)).roundToInt()

    private fun place(w: Float, h: Float, lb: Float) {
        val hd = -1.0f; val cx = cos(hd); val cy = sin(hd)
        for (i in 0..1) {
            val g = d[i]
            g.lb = lb * STYLES[i].scale; g.seg = g.lb / (N - 1) / 2f; g.h = hd
            val back = i * lb * (FOLLOW + GAP)
            g.px = w * 0.45f - cx * back; g.py = h * 0.55f - cy * back
            for (k in 0 until HN) { g.hx[k] = g.px - cx * g.seg * (HN - 1 - k); g.hy[k] = g.py - cy * g.seg * (HN - 1 - k) }
            g.hi = HN - 1
        }
        wx = w * 0.7f; wy = h * 0.2f; ready = true
    }

    private fun record(g: Dragon) {
        repeat(40) {
            val lx = g.hx[g.hi]; val ly = g.hy[g.hi]; val dist = hypot(g.px - lx, g.py - ly)
            if (dist < g.seg) return
            val f = g.seg / dist; g.hi = (g.hi + 1) % HN
            g.hx[g.hi] = lx + (g.px - lx) * f; g.hy[g.hi] = ly + (g.py - ly) * f
        }
    }

    private fun steer(g: Dragon, tx: Float, ty: Float, v: Float, dt: Float) {
        var diff = atan2(ty - g.py, tx - g.px) - g.h
        diff = atan2(sin(diff), cos(diff))
        val wmax = v / (R_MIN * g.lb)
        g.h += (diff * 2.2f).coerceIn(-wmax, wmax) * dt
        g.px += cos(g.h) * v * dt; g.py += sin(g.h) * v * dt
        record(g)
    }

    /** Điểm trên vệt bay cách đầu một quãng dist. */
    private fun trail(g: Dragon, dist: Float, o: FloatArray): FloatArray {
        var px = g.px; var py = g.py; var acc = 0f; var k = g.hi
        for (n in 0 until HN - 1) {
            val qx = g.hx[k]; val qy = g.hy[k]; val seg = hypot(qx - px, qy - py)
            if (acc + seg >= dist && seg > 0f) {
                val f = (dist - acc) / seg; o[0] = px + (qx - px) * f; o[1] = py + (qy - py) * f; return o
            }
            acc += seg; px = qx; py = qy; k = (k - 1 + HN) % HN
        }
        o[0] = px; o[1] = py; return o
    }

    private fun tangents(g: Dragon) {
        for (i in 0 until N) {
            val a = maxOf(i - 1, 0); val b = min(i + 1, N - 1)
            val dx = g.x[a] - g.x[b]; val dy = g.y[a] - g.y[b]
            val l = hypot(dx, dy).let { if (it == 0f) 1f else it }
            g.tx[i] = dx / l; g.ty[i] = dy / l
        }
    }

    private fun buildSpine(g: Dragon, t: Float, seed: Float) {
        val step = g.lb / (N - 1)
        var px = g.px; var py = g.py; var acc = 0f; var j = 1; var k = g.hi
        g.x[0] = px; g.y[0] = py
        var n = 0
        while (n < HN - 1 && j < N) {
            val qx = g.hx[k]; val qy = g.hy[k]; val seg = hypot(qx - px, qy - py)
            while (j < N && acc + seg >= j * step) {
                val f = if (seg > 0f) (j * step - acc) / seg else 0f
                g.x[j] = px + (qx - px) * f; g.y[j] = py + (qy - py) * f; j++
            }
            acc += seg; px = qx; py = qy; k = (k - 1 + HN) % HN; n++
        }
        while (j < N) { g.x[j] = px; g.y[j] = py; j++ }
        tangents(g)
        // thân uốn lượn nhẹ như rắn, mạnh dần về đuôi
        for (i in 0 until N) {
            val s = i / (N - 1f)
            val a = g.lb * 0.022f * sin(7f * s - 3.2f * t + seed) * min(1f, s * 2.2f)
            g.x[i] += -g.ty[i] * a; g.y[i] += g.tx[i] * a
        }
        tangents(g)
    }

    /** Điểm (a tới trước, b sang trái) quanh điểm sống lưng i, theo đơn vị chiều dài thân. */
    private fun local(g: Dragon, i: Int, a: Float, b: Float, o: FloatArray): FloatArray {
        val lb = g.lb
        o[0] = g.x[i] + g.tx[i] * a * lb - g.ty[i] * b * lb
        o[1] = g.y[i] + g.ty[i] * a * lb + g.tx[i] * b * lb
        return o
    }

    private fun smooth(p: Path, xy: FloatArray, n: Int) {
        p.moveTo(xy[0], xy[1])
        for (i in 1 until n - 1) {
            p.quadTo(xy[2 * i], xy[2 * i + 1], (xy[2 * i] + xy[2 * i + 2]) / 2f, (xy[2 * i + 1] + xy[2 * i + 3]) / 2f)
        }
        p.lineTo(xy[2 * n - 2], xy[2 * n - 1])
        p.close()
    }

    private fun rim(c: Canvas, p: Path, col: Int, q: Float, glow: Float) {
        strokeP.color = Hud.withAlpha(col, (255 * 0.16f * glow).toInt()); strokeP.strokeWidth = 7f * q; c.drawPath(p, strokeP)
        strokeP.color = Hud.withAlpha(col, (255 * 0.35f * glow).toInt()); strokeP.strokeWidth = 3f * q; c.drawPath(p, strokeP)
        strokeP.color = Hud.withAlpha(col, 242); strokeP.strokeWidth = 1.2f * q; c.drawPath(p, strokeP)
    }

    private fun drawDragon(c: Canvas, g: Dragon, sty: Style, t: Float) {
        val q = g.lb / 215f
        val accent = Hud.accent
        val rimC = if (sty.rim != 0) sty.rim else accent
        val ribC = if (sty.rib != 0) sty.rib else Hud.withAlpha(accent, 140)

        // Rẽ: so hướng cổ với hướng hông
        val iN = idx(0.1f); val iH = idx(0.4f)
        val turn = ((g.tx[iN] * g.ty[iH] - g.ty[iN] * g.tx[iH]) * 4f).coerceIn(-1f, 1f)

        // Cánh
        val glide = 0.5f + 0.5f * sin(t * 0.21f + g.flap * 3f)
        val amp = (0.25f + 0.75f * min(1f, glide * 1.6f)) * (0.9f + 0.5f * min(g.boost, 1f))
        val ph = g.flap; val theta = amp * 1.05f * sin(ph)
        val iS = idx(S_SHOULDER); val iR = idx(S_REAR)
        for (side in SIDES) {
            val bank = 1f - 0.28f * side * turn
            val wS = prof(S_SHOULDER) * 0.6f
            local(g, iS, 0f, side * wS, sh)
            for (k in WING.indices) {
                val a = WING[k][0]; val b = WING[k][1]
                val span = cos(theta * (0.55f + 0.45f * b / 0.53f)) * bank
                val aa = a + 0.05f * cos(ph) * (b / 0.53f) - (if (k > 0) 0.02f * sin(ph) else 0f)
                local(g, iS, aa, side * (wS + (b - wS) * span), wp[k])
            }
            local(g, iR, 0f, side * prof(S_REAR) * 0.7f, rear)
            val wr = wp[0]
            local(g, iS, 0.1f, side * 0.12f, lead)
            local(g, iS, 0.08f, side * 0.42f * cos(theta) * bank, lt)
            // Màng cánh
            path.rewind()
            path.moveTo(sh[0], sh[1])
            path.quadTo(lead[0], lead[1], wr[0], wr[1])
            path.quadTo((lt[0] + wr[0] + wp[1][0]) / 3f + (lt[0] - wr[0]) * 0.2f, (lt[1] + wr[1] + wp[1][1]) / 3f + (lt[1] - wr[1]) * 0.2f, wp[1][0], wp[1][1])
            for (k in 2 until wp.size) scallop(wp[k - 1], wp[k], wr, 0.3f)
            scallop(wp[wp.size - 1], rear, wr, 0.32f)
            path.close()
            fillP.color = sty.mem; c.drawPath(path, fillP)
            rim(c, path, rimC, q * 0.8f, 0.8f)
            // Xương cánh
            strokeP.color = ribC
            strokeP.strokeWidth = 3.2f * q
            path.rewind(); path.moveTo(sh[0], sh[1]); path.quadTo(lead[0], lead[1], wr[0], wr[1]); c.drawPath(path, strokeP)
            strokeP.strokeWidth = 1.5f * q
            for (k in 1 until wp.size) c.drawLine(wr[0], wr[1], wp[k][0], wp[k][1], strokeP)
            fillP.color = Hud.withAlpha(rimC, 230); c.drawCircle(wr[0], wr[1], 1.8f * q, fillP)
            // Tia sáng đầu cánh
            if (rnd.nextBoolean()) emit(wp[1][0], wp[1][1], (rnd.nextFloat() - 0.5f) * 8f * q, (rnd.nextFloat() - 0.5f) * 8f * q,
                0.9f, 1.6f * q, if (sty.spark != 0) sty.spark else accent, false)
        }

        // Chân sau thu gọn
        val iL = idx(S_LEG)
        for (side in SIDES) {
            val w = prof(S_LEG)
            local(g, iL, 0.01f, side * w * 0.8f, a1); local(g, iL, -0.015f, side * (w + 0.028f), a2); local(g, iL, -0.07f, side * (w + 0.018f), a3)
            path.rewind(); path.moveTo(a1[0], a1[1]); path.lineTo(a2[0], a2[1]); path.lineTo(a3[0], a3[1])
            strokeP.strokeWidth = 6f * q; strokeP.color = Hud.withAlpha(rimC, 128); c.drawPath(path, strokeP)
            strokeP.strokeWidth = 4f * q; strokeP.color = sty.fill; c.drawPath(path, strokeP)
        }

        // Vây đuôi
        val iF = idx(S_FIN); val iE = idx(0.98f)
        for (side in SIDES) {
            local(g, iF, 0.01f, side * prof(S_FIN), a1); local(g, iF, 0f, side * 0.07f, a2)
            local(g, iF, -0.075f, side * 0.065f, a3); local(g, iF, -0.07f, side * 0.022f, a4)
            path.rewind(); path.moveTo(a1[0], a1[1]); path.quadTo(a2[0], a2[1], a3[0], a3[1]); path.quadTo(a4[0], a4[1], g.x[iE], g.y[iE]); path.close()
            fillP.color = sty.mem; c.drawPath(path, fillP); rim(c, path, rimC, q * 0.8f, 0.8f)
        }

        // Thân + đầu thành một hình liền
        var n = 0
        fun add(o: FloatArray) { pts[2 * n] = o[0]; pts[2 * n + 1] = o[1]; n++ }
        for (k in HEAD.indices) add(local(g, 0, HEAD[k][0], HEAD[k][1], tmp))
        for (i in idx(0.05f) until N) add(local(g, i, 0f, prof(i / (N - 1f)), tmp))
        for (i in N - 2 downTo idx(0.05f)) add(local(g, i, 0f, -prof(i / (N - 1f)), tmp))
        for (k in HEAD.indices.reversed()) add(local(g, 0, HEAD[k][0], -HEAD[k][1], tmp))
        path.rewind(); smooth(path, pts, n)
        fillP.color = sty.fill; c.drawPath(path, fillP)
        rim(c, path, rimC, q, 1f)

        // Vệt sáng dọc lưng
        if (sty.hi != 0) {
            n = 0
            for (i in idx(0.06f) until idx(0.8f)) add(local(g, i, 0f, prof(i / (N - 1f)) * 0.4f, tmp))
            for (i in idx(0.8f) - 1 downTo idx(0.06f)) add(local(g, i, 0f, -prof(i / (N - 1f)) * 0.1f, tmp))
            path.rewind(); smooth(path, pts, n)
            fillP.color = sty.hi; c.drawPath(path, fillP)
        }

        // Gai lưng
        fillP.color = if (sty.spike != 0) sty.spike else Hud.withAlpha(rimC, 217)
        path.rewind()
        var i = idx(0.07f)
        while (i < idx(0.86f)) {
            val s = i / (N - 1f); val z = 0.013f * (1f - 0.55f * s)
            local(g, i, 0f, z * 0.55f, a1); local(g, i, 0f, -z * 0.55f, a2); local(g, i, -z * 1.9f, 0f, a3)
            path.moveTo(a1[0], a1[1]); path.lineTo(a3[0], a3[1]); path.lineTo(a2[0], a2[1]); path.close()
            i += 2
        }
        c.drawPath(path, fillP)

        // Sừng
        for (side in SIDES) {
            local(g, 0, -0.006f, side * 0.036f, a1); local(g, 0, -0.03f, side * 0.038f, a2)
            local(g, 0, -0.06f, side * 0.066f, a3); local(g, 0, -0.11f, side * 0.07f, a4)
            path.rewind(); path.moveTo(a1[0], a1[1]); path.quadTo(a3[0], a3[1], a4[0], a4[1])
            path.quadTo(a3[0] - (a1[0] - a2[0]), a3[1] - (a1[1] - a2[1]), a2[0], a2[1]); path.close()
            fillP.color = sty.fill; c.drawPath(path, fillP); rim(c, path, rimC, q * 0.7f, 0.7f)
        }
        // Mắt
        for (side in SIDES) {
            local(g, 0, 0.042f, side * 0.026f, a1)
            fillP.color = Hud.withAlpha(sty.eye, 64); c.drawCircle(a1[0], a1[1], 5f * q, fillP)
            fillP.color = sty.eye; c.drawCircle(a1[0], a1[1], 1.9f * q, fillP)
        }

        // Phun lửa
        if (t < g.fire) {
            local(g, 0, 0.12f, 0f, a1)
            val fa = if (sty.fireA != 0) sty.fireA else 0xFFEBFFFF.toInt()
            val fb = if (sty.fireB != 0) sty.fireB else accent
            for (k in 0 until 4) {
                val sp = (2.4f + rnd.nextFloat() * 1.4f) * g.lb; val sd = (rnd.nextFloat() - 0.5f) * 0.5f
                emit(a1[0], a1[1], (g.tx[0] - g.ty[0] * sd) * sp, (g.ty[0] + g.tx[0] * sd) * sp, 0.75f,
                    (2f + rnd.nextFloat() * 2f) * q, if (k % 2 == 0) fa else fb, true)
            }
        }
    }

    /** Mép sau màng cánh: cong lõm vào phía cổ tay giữa hai đầu ngón. */
    private fun scallop(p1: FloatArray, p2: FloatArray, wr: FloatArray, pull: Float) {
        val mx = (p1[0] + p2[0]) / 2f; val my = (p1[1] + p2[1]) / 2f
        path.quadTo(mx + (wr[0] - mx) * pull, my + (wr[1] - my) * pull, p2[0], p2[1])
    }

    private fun emit(x: Float, y: Float, vx: Float, vy: Float, life: Float, r: Float, col: Int, fire: Boolean) {
        val i = pn; pn = (pn + 1) % PARTS
        ppx[i] = x; ppy[i] = y; pvx[i] = vx; pvy[i] = vy; pl[i] = 1f; pk[i] = 1f / life; pr[i] = r; pc[i] = col; pkind[i] = fire
    }

    private fun drawParts(c: Canvas, dt: Float) {
        val drag = exp(-2.2f * dt)
        for (i in 0 until PARTS) {
            if (pl[i] <= 0f) continue
            pl[i] -= dt * pk[i]; if (pl[i] <= 0f) continue
            pvx[i] *= drag; pvy[i] *= drag; ppx[i] += pvx[i] * dt; ppy[i] += pvy[i] * dt
            val grow = if (pkind[i]) 1f + (1f - pl[i]) * 4f else 1f
            fillP.color = Hud.withAlpha(pc[i], (255 * pl[i] * (if (pkind[i]) 0.35f else 0.8f)).toInt())
            c.drawCircle(ppx[i], ppy[i], pr[i] * grow, fillP)
        }
    }

    private fun newWaypoint(t: Float) {
        val a = d[0]
        for (n in 0 until 12) {
            wx = scrW * (0.25f + 0.5f * rnd.nextFloat()); wy = scrH * (0.16f + 0.62f * rnd.nextFloat())
            if (hypot(wx - a.px, wy - a.py) > hypot(scrW, scrH) * 0.35f) break
        }
        wUntil = t + 9f
    }

    /** Vẽ hai con rồng lên màn hình rộng w, cao h tại thời điểm t (giây). */
    fun draw(c: Canvas, t: Float, w: Float, h: Float) {
        val dt = if (lastT < 0f) 0f else (t - lastT).coerceIn(0f, 0.1f)
        lastT = t
        val lb = min(w * 0.6f, h * 0.32f)
        if (!ready || w != scrW || h != scrH) { scrW = w; scrH = h; place(w, h, lb) }
        val a = d[0]; val b = d[1]
        for (g in d) { g.boost *= exp(-dt / 0.9f); g.flap += dt * 2f * PI.toFloat() * 0.85f * (1f + 0.8f * g.boost) }
        // Con trước: bay tới điểm hẹn, tới nơi (hoặc hết giờ) thì chọn điểm mới
        if (hypot(wx - a.px, wy - a.py) < lb * 0.7f || t > wUntil) newWaypoint(t)
        val v = lb * SPEED
        steer(a, wx, wy, v * (1f + a.boost), dt)
        // Con sau: nhắm vào vệt bay ngay sau đuôi con trước, tăng tốc khi bị bỏ xa
        val aim = trail(a, a.lb * FOLLOW, tmp)
        val ax = aim[0]; val ay = aim[1]
        val gap = hypot(ax - b.px, ay - b.py)
        val catchUp = ((gap - lb * GAP) / lb * 1.5f).coerceIn(-0.5f, 0.9f)
        steer(b, ax, ay, v * (1f + b.boost + catchUp), dt)

        buildSpine(a, t, 0f); buildSpine(b, t, 2.1f)
        drawParts(c, dt)
        drawDragon(c, b, STYLES[1], t)      // con đuổi theo vẽ trước (ở dưới)
        drawDragon(c, a, STYLES[0], t)
    }

    /** Chạm tại (x, y). Trả về true nếu chạm trúng một con rồng. */
    fun onTap(x: Float, y: Float): Boolean {
        if (lastT < 0f || !ready) return false
        for (g in d) {
            var i = 0
            while (i < N) {
                val r = (prof(i / (N - 1f)) + 0.05f) * g.lb
                val dx = x - g.x[i]; val dy = y - g.y[i]
                if (dx * dx + dy * dy <= r * r) { g.fire = lastT + 1.1f; g.boost = 1.4f; return true }
                i += 2
            }
        }
        wx = x.coerceIn(scrW * 0.1f, scrW * 0.9f); wy = y.coerceIn(scrH * 0.08f, scrH * 0.9f)
        wUntil = lastT + 6f
        return false
    }

    companion object {
        private const val N = 44                  // số điểm sống lưng từ đầu (0) tới chóp đuôi (1)
        private const val HN = 160                // số điểm vệt bay lưu lại
        private const val PARTS = 260
        private const val R_MIN = 0.42f
        private const val SPEED = 0.6f
        private const val FOLLOW = 0.9f
        private const val GAP = 0.35f
        private const val S_SHOULDER = 0.24f
        private const val S_REAR = 0.41f
        private const val S_LEG = 0.47f
        private const val S_FIN = 0.88f
        private val SIDES = floatArrayOf(1f, -1f)
        private val WIDTH = arrayOf(
            floatArrayOf(0f, 0.03f), floatArrayOf(0.05f, 0.03f), floatArrayOf(0.13f, 0.036f), floatArrayOf(0.24f, 0.066f),
            floatArrayOf(0.34f, 0.068f), floatArrayOf(0.44f, 0.054f), floatArrayOf(0.52f, 0.04f), floatArrayOf(0.7f, 0.021f),
            floatArrayOf(0.9f, 0.009f), floatArrayOf(1f, 0.002f))
        private val HEAD = arrayOf(
            floatArrayOf(0.115f, 0f), floatArrayOf(0.11f, 0.016f), floatArrayOf(0.086f, 0.024f), floatArrayOf(0.056f, 0.03f),
            floatArrayOf(0.03f, 0.043f), floatArrayOf(0.004f, 0.046f), floatArrayOf(-0.022f, 0.04f), floatArrayOf(-0.045f, 0.03f))
        private val WING = arrayOf(      // cổ tay, 4 đầu ngón
            floatArrayOf(0.07f, 0.25f), floatArrayOf(0f, 0.53f), floatArrayOf(-0.15f, 0.46f),
            floatArrayOf(-0.25f, 0.33f), floatArrayOf(-0.3f, 0.19f))
        // Màu giữ đúng theo ảnh mẫu: rồng đen tuyền viền kem (ngược sáng), rồng trắng màu kem ngà
        private val STYLES = arrayOf(
            Style( // Bạch Long
                fill = 0xFFEADFC8.toInt(), hi = 0x80FFFAEE.toInt(), mem = 0xD9D9C7A3.toInt(), rim = 0xFFF6ECD6.toInt(),
                rib = 0xD9A08A66.toInt(), spike = 0xFF9C8664.toInt(), eye = 0xFF2B2118.toInt(),
                fireA = 0xFFFFF6E1.toInt(), fireB = 0xFFECD6AA.toInt(), spark = 0xFFF6ECD6.toInt(), scale = 1f),
            Style( // Hắc Long
                fill = 0xFF0B0B0D.toInt(), hi = 0, mem = 0xF00E0D0F.toInt(), rim = 0xFFE6D6B4.toInt(),
                rib = 0xE64A4238.toInt(), spike = 0xFF1A1816.toInt(), eye = 0xFFF2E6CC.toInt(),
                fireA = 0xFFFFF4DC.toInt(), fireB = 0xFFE9D6B0.toInt(), spark = 0xFFE6D6B4.toInt(), scale = 0.94f),
        )
    }
}
