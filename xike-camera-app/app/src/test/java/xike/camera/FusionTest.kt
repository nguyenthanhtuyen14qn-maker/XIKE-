package xike.camera

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Random
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.log10
import kotlin.math.sin

/** Cảnh giả lập có chi tiết mảnh hơn khả năng của một khung đơn, chụp lại với rung tay + nhiễu. */
class FusionTest {
    private val w = 640
    private val h = 480

    private fun scene(x: Double, y: Double): Double { // toạ độ theo pixel cảm biến
        val star = sin(hypot(x - 200, y - 240) * hypot(x - 200, y - 240) / 160) * 60
        val a = Math.atan2(y - 240, x - 450)
        val spokes = if (sin(a * 60) > 0) 50.0 else -50.0
        val text = if (floor(x / 1.7).toInt() * 7 + floor(y / 2.3).toInt() * 13 and 3 == 0) 40.0 else -20.0
        return (128 + when {
            hypot(x - 200, y - 240) < 110 -> star
            hypot(x - 450, y - 240) < 120 -> spokes
            y < 90 -> text
            else -> 30 * sin(x / 40) * cos(y / 30)
        }).coerceIn(0.0, 255.0)
    }

    /** Lấy tích phân trên diện tích pixel (3×3 mẫu con) với dịch + xoay nhẹ. */
    private fun shot(dx: Double, dy: Double, deg: Double, noise: Double, seed: Long, box: Int? = null): Frame {
        val rnd = Random(seed)
        val y = ByteArray(w * h)
        val c = cos(deg * PI / 180)
        val s = sin(deg * PI / 180)
        for (j in 0 until h) for (i in 0 until w) {
            var v = 0.0
            for (b in -1..1) for (a in -1..1) {
                val px = i + a / 3.0 - w / 2.0
                val py = j + b / 3.0 - h / 2.0
                v += scene(c * px - s * py + w / 2.0 + dx, s * px + c * py + h / 2.0 + dy)
            }
            v /= 9
            if (box != null && i in box until box + 60 && j in 380 until 440) v = 250.0
            y[j * w + i] = (v + rnd.nextGaussian() * noise).coerceIn(0.0, 255.0).toInt().toByte()
        }
        return Frame(w, h, y, ByteArray(w * h / 4) { 128.toByte() }, ByteArray(w * h / 4) { 128.toByte() })
    }

    private fun burst(n: Int, noise: Double, boxes: Boolean = false): List<Frame> {
        val r = Random(5)
        return List(n) {
            if (it == 0) shot(0.0, 0.0, 0.0, noise, 1, if (boxes) 100 else null)
            else shot(r.nextGaussian() * 6, r.nextGaussian() * 6, r.nextGaussian() * 0.15, noise, 10L + it,
                if (boxes) 100 + it * 45 else null)
        }
    }

    private fun run(f: List<Frame>): Pair<IntArray, Fusion.Stats> {
        val out = IntArray(w * h * 4)
        val st = Fusion.fuse(f, Crop(0, 0, w, h), w * 2, h * 2, reference = 0) { r, n, px -> px.copyInto(out, r * w * 2, 0, n * w * 2) }
        return out to st
    }

    private fun psnr(out: IntArray, x0: Int, y0: Int, x1: Int, y1: Int): Double {
        var e = 0.0
        var n = 0
        for (y in y0 * 2 until y1 * 2) for (x in x0 * 2 until x1 * 2) {
            val sx = (x + 0.5) / 2 - 0.5
            val sy = (y + 0.5) / 2 - 0.5
            var t = 0.0
            for (b in -1..1) for (a in -1..1) t += scene(sx + a / 6.0, sy + b / 6.0)
            val d = (out[y * w * 2 + x] and 255) - t / 9
            e += d * d
            n++
        }
        return 10 * log10(255 * 255 / (e / n))
    }

    @Test fun `gop nhieu khung cho chi tiet that hon mot khung`() {
        val f = burst(8, 4.0)
        val (one, _) = run(f.take(1))
        val (many, st) = run(f)
        val names = listOf("vong tron", "nan hoa", "chu nho", "vung phang")
        val rois = listOf(intArrayOf(100, 140, 300, 340), intArrayOf(340, 130, 560, 350),
            intArrayOf(20, 10, 620, 80), intArrayOf(20, 370, 620, 450))
        for ((k, r) in rois.withIndex()) {
            val a = psnr(one, r[0], r[1], r[2], r[3])
            val b = psnr(many, r[0], r[1], r[2], r[3])
            println("%s: 1 khung %.2f dB, 8 khung %.2f dB".format(names[k], a, b))
            assertTrue("${names[k]}: $a -> $b", b > a + 0.5)
        }
        println("nhieu do duoc ${st.noise}, so khung hieu dung ${st.used}")
        assertTrue(st.used > 5)
    }

    @Test fun `vat chuyen dong khong de lai bong ma`() {
        val f = burst(6, 3.0, boxes = true)
        val (out, _) = run(f)
        // Vùng các khung khác có hộp trắng nhưng khung chuẩn thì không.
        var worst = 0.0
        for (y in 385 * 2 until 435 * 2) for (x in 175 * 2 until 390 * 2) {
            val t = scene((x + 0.5) / 2 - 0.5, (y + 0.5) / 2 - 0.5)
            worst += maxOf(0.0, (out[y * w * 2 + x] and 255) - t - 12)
        }
        val mean = worst / (50 * 2 * 215 * 2)
        println("bong ma trung binh $mean")
        assertTrue("$mean", mean < 1.0)
        assertTrue((out[410 * 2 * w * 2 + 130 * 2] and 255) > 235)
    }

    @Test fun `giu dung mau va phu kin anh`() {
        val y = ByteArray(w * h) { 82 }
        val f = Frame(w, h, y, ByteArray(w * h / 4) { 90 }, ByteArray(w * h / 4) { 240.toByte() })
        val (out, _) = run(listOf(f, f, f))
        for (p in out) {
            assertEquals(239, p shr 16 and 255)
            assertEquals(15, p shr 8 and 255)
            assertEquals(15, p and 255)
        }
    }

    @Test fun `kich thuoc 8K`() {
        assertArrayEquals(intArrayOf(7680, 5760), Fusion.plan8k(4000, 3000, false).second)
        assertArrayEquals(intArrayOf(7680, 4320), Fusion.plan8k(4000, 3000, true).second)
        assertArrayEquals(intArrayOf(7680, 4320), Fusion.plan8k(4032, 3024, true).second)
        assertArrayEquals(intArrayOf(8160, 6120), Fusion.plan8k(8160, 6120, false).second)
    }
}
