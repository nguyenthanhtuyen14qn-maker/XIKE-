package xike.camera

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin

class UpscalerTest {
    private val w = 320
    private val h = 240
    private fun gray() = ByteArray(w * h / 4) { 128.toByte() }

    private fun run(f: Frame, crop: Crop, ow: Int, oh: Int) = IntArray(ow * oh).also { out ->
        Upscaler.render(f, crop, ow, oh) { r, n, px -> px.copyInto(out, r * ow, 0, n * ow) }
    }

    @Test fun `giu dung mau va phu kin anh`() {
        val f = Frame(w, h, ByteArray(w * h) { 82 }, ByteArray(w * h / 4) { 90 }, ByteArray(w * h / 4) { 240.toByte() })
        for (p in run(f, Crop(0, 0, w, h), w * 2, h * 2)) assertEquals(0xFFEF0F0F.toInt(), p)
    }

    @Test fun `dung hinh hoc khi phong va cat`() {
        fun s(x: Double, y: Double) = 128 + 80 * sin(x / 9) * cos(y / 7)
        val f = Frame(w, h, ByteArray(w * h) { s((it % w).toDouble(), (it / w).toDouble()).toInt().toByte() }, gray(), gray())
        val c = Crop(0, 30, 320, 180)
        val out = run(f, c, 960, 540)
        var worst = 0.0
        for (y in 0 until 540) for (x in 0 until 960) {
            val t = s((x + 0.5) / 3 - 0.5, 30 + (y + 0.5) / 3 - 0.5)
            if (x in 6..950) worst = maxOf(worst, abs((out[y * 960 + x] and 255) - t))
        }
        assertTrue("$worst", worst < 5)
    }

    @Test fun `canh sac khong bi vien sang`() {
        val f = Frame(w, h, ByteArray(w * h) { if (it % w < 160) 60 else 180.toByte() }, gray(), gray())
        for (p in run(f, Crop(0, 0, w, h), w * 2, h * 2)) assertTrue("${p and 255}", (p and 255) in 45..195)
    }

    @Test fun `kich thuoc 8K`() {
        assertArrayEquals(intArrayOf(7680, 5760), Upscaler.plan8k(4000, 3000, false).second)
        assertArrayEquals(intArrayOf(7680, 4320), Upscaler.plan8k(4000, 3000, true).second)
        assertArrayEquals(intArrayOf(7680, 4320), Upscaler.plan8k(4032, 3024, true).second)
        assertArrayEquals(intArrayOf(8160, 6120), Upscaler.plan8k(8160, 6120, false).second)
    }
}
