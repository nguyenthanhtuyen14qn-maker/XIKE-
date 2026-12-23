package xike.camera

import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/** Một khung hình YUV 4:2:0 (BT.601 full range). Kích thước luôn chẵn. */
class Frame(val w: Int, val h: Int, val y: ByteArray, val cb: ByteArray, val cr: ByteArray) {
    init {
        require(w % 2 == 0 && h % 2 == 0 && y.size == w * h && cb.size == w * h / 4 && cr.size == cb.size)
    }
}

/** Vùng cắt trên khung gốc. */
class Crop(val x: Int, val y: Int, val w: Int, val h: Int)

/** Nhận từng dải hàng ARGB đã xử lý. Có thể được gọi từ nhiều luồng, theo thứ tự bất kỳ. */
fun interface RowSink {
    fun rows(startRow: Int, count: Int, argb: IntArray)
}

/**
 * Đưa MỘT khung hình lên cỡ 8K: nội suy Catmull–Rom rồi làm nét có chặn nhiễu và chặn viền.
 * Chỉ dùng khi cảm biến không cho ra sẵn ảnh 8K. Không phụ thuộc Android để kiểm thử được trên JVM.
 */
object Upscaler {
    private const val STRIP = 64
    private const val MARGIN = 3
    private const val SHARPEN = 0.8f

    fun render(
        f: Frame, crop: Crop, outW: Int, outH: Int,
        threads: Int = Runtime.getRuntime().availableProcessors().coerceIn(1, 8),
        progress: (Float) -> Unit = {}, sink: RowSink
    ) {
        val noise = noise(f)
        val pool = Executors.newFixedThreadPool(threads)
        try {
            val strips = (0 until outH step STRIP).toList()
            val done = AtomicInteger()
            pool.invokeAll(strips.map { y0 ->
                Callable {
                    val n = min(STRIP, outH - y0)
                    sink.rows(y0, n, strip(f, crop, outW, outH, y0, n, noise))
                    progress(done.incrementAndGet().toFloat() / strips.size)
                }
            }).forEach { it.get() }
        } catch (e: ExecutionException) {
            throw e.cause ?: e // giữ nguyên OutOfMemoryError
        } finally {
            pool.shutdownNow()
        }
    }

    /** Ước lượng nhiễu từ trung vị của đạo hàm bậc hai chéo; cạnh vật thể hầu như không ảnh hưởng. */
    private fun noise(f: Frame): Float {
        val hist = IntArray(1021)
        var n = 0
        for (y in 1 until f.h - 1 step 5) for (x in 1 until f.w - 1 step 5) {
            val i = y * f.w + x
            fun p(k: Int) = f.y[k].toInt() and 255
            hist[abs(p(i) - p(i + 1) - p(i + f.w) + p(i + f.w + 1))]++
            n++
        }
        var c = 0
        var med = 0
        while (med < 1020) { c += hist[med]; if (c * 2 >= n) break; med++ }
        return (med * 0.74f).coerceIn(1f, 20f) // 1,48 / căn(4)
    }

    private fun cubic(t: Float, o: FloatArray) {
        val t2 = t * t
        val t3 = t2 * t
        o[0] = 0.5f * (-t3 + 2 * t2 - t)
        o[1] = 0.5f * (3 * t3 - 5 * t2 + 2)
        o[2] = 0.5f * (-3 * t3 + 4 * t2 + t)
        o[3] = 0.5f * (t3 - t2)
    }

    private fun strip(f: Frame, crop: Crop, outW: Int, outH: Int, y0: Int, count: Int, noise: Float): IntArray {
        val stepX = crop.w.toFloat() / outW
        val stepY = crop.h.toFloat() / outH
        val rows = count + 2 * MARGIN
        val lum = FloatArray(rows * outW)
        val xs = FloatArray(outW) { crop.x + (it + 0.5f) * stepX - 0.5f }
        val hx = IntArray(outW) { floor(xs[it]).toInt() }
        val hc = FloatArray(outW * 4)
        val c = FloatArray(4)
        for (x in 0 until outW) { cubic(xs[x] - hx[x], c); c.copyInto(hc, x * 4) }
        val pad = FloatArray(f.w + 5) // lệch 2 ô về trái
        for (r in 0 until rows) {
            val oy = (y0 - MARGIN + r).coerceIn(0, outH - 1)
            val sy = crop.y + (oy + 0.5f) * stepY - 0.5f
            val iy = floor(sy).toInt()
            cubic(sy - iy, c)
            val r0 = (iy - 1).coerceIn(0, f.h - 1) * f.w
            val r1 = iy.coerceIn(0, f.h - 1) * f.w
            val r2 = (iy + 1).coerceIn(0, f.h - 1) * f.w
            val r3 = (iy + 2).coerceIn(0, f.h - 1) * f.w
            for (x in 0 until f.w) {
                pad[x + 2] = (f.y[r0 + x].toInt() and 255) * c[0] + (f.y[r1 + x].toInt() and 255) * c[1] +
                    (f.y[r2 + x].toInt() and 255) * c[2] + (f.y[r3 + x].toInt() and 255) * c[3]
            }
            pad[0] = pad[2]; pad[1] = pad[2]
            for (k in 2..4) pad[f.w + k] = pad[f.w + 1]
            val o = r * outW
            for (x in 0 until outW) {
                val i = hx[x] + 1
                val k = x * 4
                lum[o + x] = pad[i] * hc[k] + pad[i + 1] * hc[k + 1] + pad[i + 2] * hc[k + 2] + pad[i + 3] * hc[k + 3]
            }
        }
        val blur = FloatArray(rows * outW)
        for (r in 0 until rows) {
            val o = r * outW
            for (x in 0 until outW) {
                blur[o + x] = 0.30f * lum[o + x] +
                    0.23f * (lum[o + max(0, x - 1)] + lum[o + min(outW - 1, x + 1)]) +
                    0.09f * (lum[o + max(0, x - 2)] + lum[o + min(outW - 1, x + 2)]) +
                    0.03f * (lum[o + max(0, x - 3)] + lum[o + min(outW - 1, x + 3)])
            }
        }
        val out = IntArray(count * outW)
        val cw = f.w / 2
        val ch = f.h / 2
        val core = 0.5f * noise // dưới ngưỡng này coi là nhiễu, không làm nét
        for (r in 0 until count) {
            val o = (r + MARGIN) * outW
            val sy = crop.y + (y0 + r + 0.5f) * stepY - 0.5f
            val cy = ((sy + 0.5f) / 2 - 0.5f).coerceIn(0f, ch - 1f)
            val ciy = min(cy.toInt(), ch - 2)
            val v = cy - ciy
            for (x in 0 until outW) {
                val i = o + x
                val b = 0.30f * blur[i] + 0.23f * (blur[i - outW] + blur[i + outW]) +
                    0.09f * (blur[i - 2 * outW] + blur[i + 2 * outW]) +
                    0.03f * (blur[i - 3 * outW] + blur[i + 3 * outW])
                val l = lum[i]
                var d = l - b
                d = if (d > core) d - core else if (d < -core) d + core else 0f
                val le = lum[if (x > 0) i - 1 else i]
                val ri = lum[if (x < outW - 1) i + 1 else i]
                val up = lum[i - outW]
                val dn = lum[i + outW]
                val lo = min(l, min(min(le, ri), min(up, dn))) - 3f
                val hi = max(l, max(max(le, ri), max(up, dn))) + 3f
                val yy = (l + SHARPEN * d).coerceIn(lo, hi)
                val cx = ((xs[x] + 0.5f) / 2 - 0.5f).coerceIn(0f, cw - 1f)
                val cix = min(cx.toInt(), cw - 2)
                val u = cx - cix
                val q = ciy * cw + cix
                val pb = chroma(f.cb, q, cw, u, v)
                val pr = chroma(f.cr, q, cw, u, v)
                out[r * outW + x] = (255 shl 24) or (clamp8(yy + 1.402f * pr) shl 16) or
                    (clamp8(yy - 0.344136f * pb - 0.714136f * pr) shl 8) or clamp8(yy + 1.772f * pb)
            }
        }
        return out
    }

    private fun chroma(d: ByteArray, q: Int, w: Int, u: Float, v: Float) =
        ((d[q].toInt() and 255) * (1 - u) + (d[q + 1].toInt() and 255) * u) * (1 - v) +
            ((d[q + w].toInt() and 255) * (1 - u) + (d[q + w + 1].toInt() and 255) * u) * v - 128f

    private fun clamp8(v: Float): Int = if (v <= 0f) 0 else if (v >= 255f) 255 else (v + 0.5f).toInt()

    /** Kích thước ảnh ra: cạnh dài 7680 px. Khung lớn hơn 8K thì giữ nguyên, không thu nhỏ. */
    fun plan8k(w: Int, h: Int, wide: Boolean, longSide: Int = 7680): Pair<Crop, IntArray> {
        val cropH = if (wide) min(h, (w * 9 / 16) and 1.inv()) else h
        val cropW = if (wide) min(w, (h * 16 / 9) and 1.inv()) else w
        val s = max(1f, longSide.toFloat() / max(cropW, cropH))
        fun even(v: Float) = ceil(v / 2 - 0.01f).toInt() * 2
        return Crop((w - cropW) / 2, (h - cropH) / 2, cropW, cropH) to intArrayOf(even(cropW * s), even(cropH * s))
    }
}
