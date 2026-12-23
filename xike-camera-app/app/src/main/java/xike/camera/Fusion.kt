package xike.camera

import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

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
 * Siêu phân giải đa khung: tay rung làm mỗi khung lệch nhau một phần pixel, nên mỗi khung lấy mẫu
 * cảnh ở vị trí khác nhau. Căn chỉnh rồi gộp các mẫu lên lưới dày hơn cho chi tiết thật và ít nhiễu
 * hơn một khung đơn. Không dùng AI tạo sinh nên không bịa chi tiết.
 *
 * File này không phụ thuộc Android để có thể kiểm thử trên JVM.
 */
object Fusion {
    private const val TILE = 64
    private const val COARSE_TILE = 32
    private const val BLOCK = 8
    private const val NODE = 16
    private const val STRIP = 64
    private const val MARGIN = 3
    private const val KERNEL_SIGMA = 0.42f

    class Stats(val reference: Int, val noise: Float, val used: Float)

    private class Plane(val w: Int, val h: Int, val d: ByteArray)

    /** Trường dịch chuyển theo ô: khung(x+fx, y+fy) khớp với ảnh chuẩn(x, y). */
    private class Flow(val tile: Int, val nx: Int, val ny: Int) {
        val fx = FloatArray(nx * ny)
        val fy = FloatArray(nx * ny)
    }

    private class Aligned(val frame: Frame, val flow: Flow, val conf: FloatArray, val weight: Float)

    fun fuse(
        frames: List<Frame>, crop: Crop, outW: Int, outH: Int,
        threads: Int = Runtime.getRuntime().availableProcessors().coerceIn(1, 8),
        progress: (Float) -> Unit = {}, reference: Int? = null, sink: RowSink
    ): Stats {
        require(frames.isNotEmpty())
        val sharp = frames.map { sharpness(it) }
        val refIdx = reference ?: sharp.indices.maxByOrNull { sharp[it] }!!
        val ref = frames[refIdx]
        require(frames.all { it.w == ref.w && it.h == ref.h })
        val pool = Executors.newFixedThreadPool(threads)
        try {
            val refPyr = pyramid(ref)
            val done = AtomicInteger()
            val others = frames.indices.filter { it != refIdx }
            val flows = pool.runAll(others.map { i ->
                Callable {
                    align(refPyr, pyramid(frames[i])).also {
                        progress(0.35f * done.incrementAndGet() / others.size)
                    }
                }
            })
            val noise = estimateNoise(ref, others.map { frames[it] }, flows)
            val bx = (ref.w + BLOCK - 1) / BLOCK
            val by = (ref.h + BLOCK - 1) / BLOCK
            val aligned = pool.runAll(others.mapIndexed { k, i ->
                Callable {
                    // Khung bị nhoè do rung tay đóng góp ít hơn.
                    val q = min(1f, (sharp[i] / sharp[refIdx]).toFloat())
                    Aligned(frames[i], flows[k], confidence(ref, frames[i], flows[k], noise, bx, by), q * q)
                }
            })
            progress(0.45f)
            val used = 1f + aligned.map { it.conf.average().toFloat() * it.weight }.sum()
            // Ít khung hợp lệ thì còn nhiều nhiễu, nên làm nét nhẹ tay hơn.
            val sharpen = 0.4f + 0.9f * ((used - 1f) / 4f).coerceIn(0f, 1f)
            val cw = ref.w / 2
            val ch = ref.h / 2
            val cb = FloatArray(cw * ch)
            val cr = FloatArray(cw * ch)
            pool.runAll((0 until ch step STRIP).map { y0 ->
                Callable { mergeChroma(ref, aligned, bx, by, cb, cr, y0, min(ch, y0 + STRIP)) }
            })
            progress(0.5f)
            val strips = (0 until outH step STRIP).toList()
            done.set(0)
            pool.runAll(strips.map { y0 ->
                Callable {
                    val n = min(STRIP, outH - y0)
                    sink.rows(y0, n, renderStrip(ref, aligned, bx, by, cb, cr, crop, outW, outH, y0, n, noise, sharpen))
                    progress(0.5f + 0.5f * done.incrementAndGet() / strips.size)
                }
            })
            return Stats(refIdx, noise, used)
        } finally {
            pool.shutdownNow()
        }
    }

    private fun <T> java.util.concurrent.ExecutorService.runAll(jobs: List<Callable<T>>): List<T> = try {
        invokeAll(jobs).map { it.get() }
    } catch (e: ExecutionException) {
        throw e.cause ?: e // giữ nguyên OutOfMemoryError để bên gọi xử lý
    }

    private fun sharpness(f: Frame): Double {
        var s = 0L
        var n = 0L
        var y = 2
        while (y < f.h - 2) {
            var i = y * f.w + 2
            val end = y * f.w + f.w - 2
            while (i < end) {
                val v = f.y[i].toInt() and 255
                val a = (f.y[i + 2].toInt() and 255) - v
                val b = (f.y[i + 2 * f.w].toInt() and 255) - v
                s += (a * a + b * b).toLong()
                n++
                i += 3
            }
            y += 4
        }
        return s.toDouble() / max(1L, n) + 1e-3
    }

    private fun pyramid(f: Frame): List<Plane> {
        val out = arrayListOf(Plane(f.w, f.h, f.y))
        while (min(out.last().w, out.last().h) >= 128 && out.size < 7) {
            val p = out.last()
            val w = p.w / 2
            val h = p.h / 2
            val d = ByteArray(w * h)
            for (y in 0 until h) {
                var a = 2 * y * p.w
                var b = a + p.w
                for (x in 0 until w) {
                    d[y * w + x] = (((p.d[a].toInt() and 255) + (p.d[a + 1].toInt() and 255) +
                        (p.d[b].toInt() and 255) + (p.d[b + 1].toInt() and 255) + 2) shr 2).toByte()
                    a += 2
                    b += 2
                }
            }
            out.add(Plane(w, h, d))
        }
        return out
    }

    // ---- Căn chỉnh -------------------------------------------------------------------------

    private fun align(ref: List<Plane>, img: List<Plane>): Flow {
        val top = ref.size - 1
        var gx = 0
        var gy = 0
        var best = Float.MAX_VALUE
        val r = ref[top]
        for (dy in -8..8) for (dx in -8..8) {
            val s = sad(r, img[top], 0, 0, r.w, r.h, dx, dy, 1) + 0.02f * (abs(dx) + abs(dy))
            if (s < best) { best = s; gx = dx; gy = dy }
        }
        var prev: Flow? = null
        for (l in top downTo 0) {
            val a = ref[l]
            val b = img[l]
            val t = if (l == 0) TILE else COARSE_TILE
            val cur = Flow(t, (a.w + t - 1) / t, (a.h + t - 1) / t)
            for (ty in 0 until cur.ny) for (tx in 0 until cur.nx) {
                // Ô ở mép được kéo vào trong để luôn đủ diện tích.
                val x0 = max(0, min(tx * t, a.w - t))
                val y0 = max(0, min(ty * t, a.h - t))
                val tw = min(t, a.w)
                val th = min(t, a.h)
                var px = gx
                var py = gy
                prev?.let {
                    val k = min(it.ny - 1, (y0 + t / 2) / 2 / it.tile) * it.nx +
                        min(it.nx - 1, (x0 + t / 2) / 2 / it.tile)
                    px = (it.fx[k] * 2).roundToInt()
                    py = (it.fy[k] * 2).roundToInt()
                }
                var bx = px
                var by = py
                var bs = Float.MAX_VALUE
                val step = if (l == 0) 2 else 1
                for (dy in -2..2) for (dx in -2..2) {
                    val s = sad(a, b, x0, y0, tw, th, px + dx, py + dy, step) + 0.05f * (abs(dx) + abs(dy))
                    if (s < bs) { bs = s; bx = px + dx; by = py + dy }
                }
                val k = ty * cur.nx + tx
                cur.fx[k] = bx.toFloat()
                cur.fy[k] = by.toFloat()
                if (l == 0) subpixel(a, b, x0, y0, tw, th, cur, k)
            }
            prev = cur
        }
        return prev!!
    }

    /** Sai khác tuyệt đối trung bình; phần nằm ngoài khung bị bỏ qua. */
    private fun sad(a: Plane, b: Plane, x0: Int, y0: Int, w: Int, h: Int, dx: Int, dy: Int, step: Int): Float {
        val xs = max(x0, -dx)
        val xe = min(x0 + w, b.w - dx)
        val ys = max(y0, -dy)
        val ye = min(y0 + h, b.h - dy)
        if (xe - xs < w / 2 || ye - ys < h / 2) return 1e6f
        var s = 0
        var n = 0
        var y = ys
        while (y < ye) {
            val ia = y * a.w
            val ib = (y + dy) * b.w + dx
            var x = xs
            while (x < xe) {
                s += abs((a.d[ia + x].toInt() and 255) - (b.d[ib + x].toInt() and 255))
                n++
                x += step
            }
            y += step
        }
        return s.toFloat() / n
    }

    /** Lucas–Kanade lặp để tìm phần lẻ của độ lệch, giới hạn ±1,5 px quanh nghiệm nguyên. */
    private fun subpixel(a: Plane, b: Plane, x0: Int, y0: Int, w: Int, h: Int, f: Flow, k: Int) {
        val ox = f.fx[k]
        val oy = f.fy[k]
        var fx = ox
        var fy = oy
        for (iter in 0 until 5) {
            var xx = 0f; var xy = 0f; var yy = 0f; var ex = 0f; var ey = 0f
            val ix = floor(fx).toInt()
            val iy = floor(fy).toInt()
            val u = fx - ix
            val v = fy - iy
            for (y in max(y0, max(1, -iy)) until min(y0 + h, min(a.h - 1, b.h - 1 - iy))) {
                for (x in max(x0, max(1, -ix)) until min(x0 + w, min(a.w - 1, b.w - 1 - ix))) {
                    val i = y * a.w + x
                    val g = ((a.d[i + 1].toInt() and 255) - (a.d[i - 1].toInt() and 255)) * 0.5f
                    val q = ((a.d[i + a.w].toInt() and 255) - (a.d[i - a.w].toInt() and 255)) * 0.5f
                    val e = (a.d[i].toInt() and 255) - bilinear(b.d, b.w, x + ix, y + iy, u, v)
                    xx += g * g; xy += g * q; yy += q * q
                    ex += g * e; ey += q * e
                }
            }
            val reg = 0.5f * w * h // vùng phẳng: gần như giữ nguyên nghiệm nguyên
            xx += reg
            yy += reg
            val det = xx * yy - xy * xy
            if (det <= 0f) break
            val sx = (yy * ex - xy * ey) / det
            val sy = (xx * ey - xy * ex) / det
            fx = (fx + sx).coerceIn(ox - 1.5f, ox + 1.5f)
            fy = (fy + sy).coerceIn(oy - 1.5f, oy + 1.5f)
            if (abs(sx) + abs(sy) < 0.01f) break
        }
        f.fx[k] = fx
        f.fy[k] = fy
    }

    private fun bilinear(d: ByteArray, w: Int, x: Int, y: Int, u: Float, v: Float): Float {
        val i = y * w + x
        val p = (d[i].toInt() and 255) * (1 - u) + (d[i + 1].toInt() and 255) * u
        val q = (d[i + w].toInt() and 255) * (1 - u) + (d[i + w + 1].toInt() and 255) * u
        return p * (1 - v) + q * v
    }

    private fun lerpGrid(g: FloatArray, nx: Int, ny: Int, cell: Int, x: Float, y: Float): Float {
        val gx = ((x + 0.5f) / cell - 0.5f).coerceIn(0f, nx - 1f)
        val gy = ((y + 0.5f) / cell - 0.5f).coerceIn(0f, ny - 1f)
        val ix = min(gx.toInt(), max(0, nx - 2))
        val iy = min(gy.toInt(), max(0, ny - 2))
        val jx = min(ix + 1, nx - 1)
        val jy = min(iy + 1, ny - 1)
        val u = gx - ix
        val v = gy - iy
        return (g[iy * nx + ix] * (1 - u) + g[iy * nx + jx] * u) * (1 - v) +
            (g[jy * nx + ix] * (1 - u) + g[jy * nx + jx] * u) * v
    }

    /** Lấy mẫu có kẹp biên; NaN khi điểm nằm ngoài khung. */
    private fun sample(d: ByteArray, w: Int, h: Int, x: Float, y: Float): Float {
        if (x < 0f || y < 0f || x > w - 1f || y > h - 1f) return Float.NaN
        val ix = min(x.toInt(), w - 2)
        val iy = min(y.toInt(), h - 2)
        return bilinear(d, w, ix, iy, x - ix, y - iy)
    }

    private fun estimateNoise(ref: Frame, fs: List<Frame>, flows: List<Flow>): Float {
        if (fs.isEmpty()) return 2f
        val hist = IntArray(256)
        var n = 0
        val f = fs[0]
        val fl = flows[0]
        for (y in 8 until ref.h - 8 step 7) for (x in 8 until ref.w - 8 step 7) {
            // Tại điểm nguyên gần nhất để nội suy không làm giảm nhiễu đo được.
            val px = (x + lerpGrid(fl.fx, fl.nx, fl.ny, fl.tile, x.toFloat(), y.toFloat())).roundToInt()
            val py = (y + lerpGrid(fl.fy, fl.nx, fl.ny, fl.tile, x.toFloat(), y.toFloat())).roundToInt()
            if (px < 0 || py < 0 || px >= f.w || py >= f.h) continue
            hist[abs((ref.y[y * ref.w + x].toInt() and 255) - (f.y[py * f.w + px].toInt() and 255))]++
            n++
        }
        var c = 0
        var med = 0
        while (med < 255) { c += hist[med]; if (c * 2 >= n) break; med++ }
        return (med * 1.05f).coerceIn(1f, 20f)
    }

    /** Độ tin cậy 0..1 theo khối 8×8: vật chuyển động hoặc căn sai sẽ bị loại để tránh bóng ma. */
    private fun confidence(ref: Frame, f: Frame, fl: Flow, noise: Float, bx: Int, by: Int): FloatArray {
        val raw = FloatArray(bx * by)
        for (j in 0 until by) for (i in 0 until bx) {
            val cx = i * BLOCK + BLOCK / 2f
            val cy = j * BLOCK + BLOCK / 2f
            val fx = lerpGrid(fl.fx, fl.nx, fl.ny, fl.tile, cx, cy)
            val fy = lerpGrid(fl.fy, fl.nx, fl.ny, fl.tile, cx, cy)
            var s = 0f; var ss = 0f; var d = 0f; var dm = 0f
            var n = 0
            for (y in j * BLOCK until min(ref.h, (j + 1) * BLOCK)) {
                for (x in i * BLOCK until min(ref.w, (i + 1) * BLOCK)) {
                    val b = sample(f.y, f.w, f.h, x + fx, y + fy)
                    if (b.isNaN()) continue
                    val a = (ref.y[y * ref.w + x].toInt() and 255).toFloat()
                    s += a; ss += a * a; d += abs(a - b); dm += a - b
                    n++
                }
            }
            if (n < BLOCK * BLOCK / 2) continue
            val std = sqrt(max(0f, ss / n - (s / n) * (s / n)))
            val ratio = max(d / n / (1.6f * noise + 0.3f * std), abs(dm / n) / (0.8f * noise + 0.12f * std + 1f))
            raw[j * bx + i] = ((1f - ratio) * 2.5f).coerceIn(0f, 1f)
        }
        // Mở rộng vùng bị loại ra một khối.
        val out = FloatArray(bx * by)
        for (j in 0 until by) for (i in 0 until bx) {
            var m = 1f
            for (y in max(0, j - 1)..min(by - 1, j + 1)) for (x in max(0, i - 1)..min(bx - 1, i + 1)) {
                m = min(m, raw[y * bx + x])
            }
            out[j * bx + i] = 0.5f * (m + raw[j * bx + i]) * (if (raw[j * bx + i] == 0f) 0f else 1f)
        }
        return out
    }

    // ---- Gộp -------------------------------------------------------------------------------

    private fun mergeChroma(
        ref: Frame, al: List<Aligned>, bx: Int, by: Int, cb: FloatArray, cr: FloatArray, y0: Int, y1: Int
    ) {
        val w = ref.w / 2
        val h = ref.h / 2
        for (y in y0 until y1) for (x in 0 until w) {
            val i = y * w + x
            var u = (ref.cb[i].toInt() and 255).toFloat()
            var v = (ref.cr[i].toInt() and 255).toFloat()
            var n = 1f
            val lx = x * 2 + 0.5f
            val ly = y * 2 + 0.5f
            for (a in al) {
                val c = lerpGrid(a.conf, bx, by, BLOCK, lx, ly) * a.weight
                if (c < 0.02f) continue
                val px = x + lerpGrid(a.flow.fx, a.flow.nx, a.flow.ny, a.flow.tile, lx, ly) / 2
                val py = y + lerpGrid(a.flow.fy, a.flow.nx, a.flow.ny, a.flow.tile, lx, ly) / 2
                val p = sample(a.frame.cb, w, h, px, py)
                if (p.isNaN()) continue
                u += c * p
                v += c * sample(a.frame.cr, w, h, px, py)
                n += c
            }
            cb[i] = u / n
            cr[i] = v / n
        }
    }

    private val KERNEL = FloatArray(1025) { exp(-(it / 1024f) * (it / 1024f) / (2 * KERNEL_SIGMA * KERNEL_SIGMA)) }

    private fun cubic(t: Float, o: FloatArray) { // Catmull–Rom
        val t2 = t * t
        val t3 = t2 * t
        o[0] = 0.5f * (-t3 + 2 * t2 - t)
        o[1] = 0.5f * (3 * t3 - 5 * t2 + 2)
        o[2] = 0.5f * (-3 * t3 + 4 * t2 + t)
        o[3] = 0.5f * (t3 - t2)
    }

    private fun renderStrip(
        ref: Frame, al: List<Aligned>, bx: Int, by: Int, cb: FloatArray, cr: FloatArray,
        crop: Crop, outW: Int, outH: Int, y0: Int, count: Int, noise: Float, sharpen: Float
    ): IntArray {
        val stepX = crop.w.toFloat() / outW
        val stepY = crop.h.toFloat() / outH
        val rows = count + 2 * MARGIN
        val lum = FloatArray(rows * outW)
        val xs = FloatArray(outW) { crop.x + (it + 0.5f) * stepX - 0.5f }
        // Hệ số nội suy ngang của khung chuẩn chỉ phụ thuộc cột.
        val hx = IntArray(outW) { floor(xs[it]).toInt() }
        val hc = FloatArray(outW * 4)
        val c4 = FloatArray(4)
        for (x in 0 until outW) { cubic(xs[x] - hx[x], c4); c4.copyInto(hc, x * 4) }
        val tmp = FloatArray(ref.w + 4) // lệch 1 ô về trái, 2 ô về phải
        val acc = FloatArray(outW)
        val wgt = FloatArray(outW)
        val oth = FloatArray(outW)

        for (r in 0 until rows) {
            val oy = (y0 - MARGIN + r).coerceIn(0, outH - 1)
            val sy = crop.y + (oy + 0.5f) * stepY - 0.5f
            val iy = floor(sy).toInt()
            cubic(sy - iy, c4)
            val r0 = (iy - 1).coerceIn(0, ref.h - 1) * ref.w
            val r1 = iy.coerceIn(0, ref.h - 1) * ref.w
            val r2 = (iy + 1).coerceIn(0, ref.h - 1) * ref.w
            val r3 = (iy + 2).coerceIn(0, ref.h - 1) * ref.w
            for (x in 0 until ref.w) {
                tmp[x + 2] = (ref.y[r0 + x].toInt() and 255) * c4[0] + (ref.y[r1 + x].toInt() and 255) * c4[1] +
                    (ref.y[r2 + x].toInt() and 255) * c4[2] + (ref.y[r3 + x].toInt() and 255) * c4[3]
            }
            tmp[0] = tmp[2]; tmp[1] = tmp[2]
            tmp[ref.w + 2] = tmp[ref.w + 1]; tmp[ref.w + 3] = tmp[ref.w + 1]

            acc.fill(0f); wgt.fill(0f)
            splat(ref, null, bx, by, xs, stepX, sy, acc, wgt)
            for (x in 0 until outW) oth[x] = -wgt[x]
            for (a in al) splat(a.frame, a, bx, by, xs, stepX, sy, acc, wgt)

            val o = r * outW
            for (x in 0 until outW) {
                val i = hx[x] + 1
                val k = x * 4
                val base = tmp[i] * hc[k] + tmp[i + 1] * hc[k + 1] + tmp[min(i + 2, ref.w + 3)] * hc[k + 2] +
                    tmp[min(i + 3, ref.w + 3)] * hc[k + 3]
                // Càng nhiều khung khác đóng góp thì càng tin kết quả gộp; nếu không, dùng nội suy khung chuẩn.
                val t = min(1f, (oth[x] + wgt[x]) * 0.8f)
                lum[o + x] = if (t < 0.01f) base else base + (acc[x] / wgt[x] - base) * t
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
        val cw = ref.w / 2
        val ch = ref.h / 2
        val core = 0.35f * noise // dưới ngưỡng này coi là nhiễu, không làm nét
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
                val yy = (l + sharpen * d).coerceIn(lo, hi)

                val cx = ((xs[x] + 0.5f) / 2 - 0.5f).coerceIn(0f, cw - 1f)
                val cix = min(cx.toInt(), cw - 2)
                val u = cx - cix
                val q = ciy * cw + cix
                val pb = (cb[q] * (1 - u) + cb[q + 1] * u) * (1 - v) + (cb[q + cw] * (1 - u) + cb[q + cw + 1] * u) * v - 128f
                val pr = (cr[q] * (1 - u) + cr[q + 1] * u) * (1 - v) + (cr[q + cw] * (1 - u) + cr[q + cw + 1] * u) * v - 128f
                out[r * outW + x] = (255 shl 24) or (clamp8(yy + 1.402f * pr) shl 16) or
                    (clamp8(yy - 0.344136f * pb - 0.714136f * pr) shl 8) or clamp8(yy + 1.772f * pb)
            }
        }
        return out
    }

    private fun clamp8(v: Float): Int = if (v <= 0f) 0 else if (v >= 255f) 255 else (v + 0.5f).toInt()

    /** Cộng dồn các mẫu gần nhất của một khung vào một hàng ảnh ra, trọng số Gauss theo khoảng cách. */
    private fun splat(
        f: Frame, a: Aligned?, bx: Int, by: Int, xs: FloatArray, stepX: Float, sy: Float,
        acc: FloatArray, wgt: FloatArray
    ) {
        val n = xs.size
        var x = 0
        val d = f.y
        while (x < n) {
            val end = min(n, x + NODE)
            var fx = 0f; var fy = 0f; var c = 1f
            var gx = 0f; var gy = 0f; var gc = 0f
            if (a != null) {
                // Độ lệch và độ tin cậy biến thiên chậm nên chỉ tính tại nút rồi nội suy tuyến tính.
                val p = xs[x]
                val q = p + NODE * stepX
                val fl = a.flow
                fx = lerpGrid(fl.fx, fl.nx, fl.ny, fl.tile, p, sy)
                fy = lerpGrid(fl.fy, fl.nx, fl.ny, fl.tile, p, sy)
                c = lerpGrid(a.conf, bx, by, BLOCK, p, sy) * a.weight
                gx = (lerpGrid(fl.fx, fl.nx, fl.ny, fl.tile, q, sy) - fx) / NODE
                gy = (lerpGrid(fl.fy, fl.nx, fl.ny, fl.tile, q, sy) - fy) / NODE
                gc = (lerpGrid(a.conf, bx, by, BLOCK, q, sy) * a.weight - c) / NODE
                if (c < 0.01f && c + gc * NODE < 0.01f) { x = end; continue }
            }
            for (i in x until end) {
                val px = xs[i] + fx
                val py = sy + fy
                if (px >= 0f && py >= 0f && px < f.w - 1 && py < f.h - 1) {
                    val ix = px.toInt()
                    val iy = py.toInt()
                    val u = ((px - ix) * 1024f).toInt()
                    val v = ((py - iy) * 1024f).toInt()
                    val k = iy * f.w + ix
                    val u0 = KERNEL[u]; val u1 = KERNEL[1024 - u]
                    val v0 = KERNEL[v]; val v1 = KERNEL[1024 - v]
                    acc[i] += c * (v0 * (u0 * (d[k].toInt() and 255) + u1 * (d[k + 1].toInt() and 255)) +
                        v1 * (u0 * (d[k + f.w].toInt() and 255) + u1 * (d[k + f.w + 1].toInt() and 255)))
                    wgt[i] += c * (u0 + u1) * (v0 + v1)
                }
                fx += gx; fy += gy; c += gc
            }
            x = end
        }
    }

    /** Kích thước ảnh ra: cạnh dài 7680 px. Cảm biến lớn hơn 8K thì giữ nguyên, không thu nhỏ. */
    fun plan8k(w: Int, h: Int, wide: Boolean, longSide: Int = 7680): Pair<Crop, IntArray> {
        val cropH = if (wide) min(h, (w * 9 / 16) and 1.inv()) else h
        val cropW = if (wide) min(w, (h * 16 / 9) and 1.inv()) else w
        val s = max(1f, longSide.toFloat() / max(cropW, cropH))
        fun even(v: Float) = ceil(v / 2 - 0.01f).toInt() * 2
        return Crop((w - cropW) / 2, (h - cropH) / 2, cropW, cropH) to intArrayOf(even(cropW * s), even(cropH * s))
    }
}
