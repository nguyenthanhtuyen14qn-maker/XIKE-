// =====================================================================
// XI KE LAUNCHER - CÁC THÀNH PHẦN GIAO DIỆN HUD VIỄN TƯỞNG
// Nền lưới + tia quét, lõi AI phát sáng, thanh chỉ số, khung vát góc,
// chữ đánh máy. Tất cả vẽ bằng Canvas, không cần ảnh hay XML.
// =====================================================================
package xike.launcher

import android.content.Context
import android.graphics.BlurMaskFilter
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.View
import android.widget.TextView
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

// ---------------- Bảng màu + tiện ích ----------------
object Hud {
    /** Màu chủ đạo, đọc từ cài đặt trước khi dựng giao diện. */
    var accent: Int = 0xFF00E5FF.toInt()
    /** Màu phụ cho các vòng cung tương phản. */
    var accent2: Int = 0xFFFF2A3D.toInt()
    const val BG: Int = 0xFF02060C.toInt()
    const val TEXT_DIM: Int = 0xFF7FA9B8.toInt()
    val MONO: Typeface = Typeface.MONOSPACE
    val MONO_BOLD: Typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)

    val THEMES = listOf(
        Triple("Xanh lượng tử", 0xFF00E5FF.toInt(), 0xFFFF2A3D.toInt()),
        Triple("Tím plasma", 0xFFC86BFF.toInt(), 0xFF00E5FF.toInt()),
        Triple("Lục ma trận", 0xFF39FF88.toInt(), 0xFFE8FF3A.toInt()),
        Triple("Cam hồng ngoại", 0xFFFF8A1F.toInt(), 0xFFFF2B4E.toInt()),
        Triple("Đỏ báo động", 0xFFFF3B4E.toInt(), 0xFFFFB13B.toInt())
    )

    fun withAlpha(color: Int, alpha: Int): Int =
        Color.argb(alpha.coerceIn(0, 255), Color.red(color), Color.green(color), Color.blue(color))
}

/** Độ nghiêng máy hiện tại (-1..1), dùng cho hiệu ứng chiều sâu (lớp gần lệch nhiều, lớp xa lệch ít). */
object Parallax {
    var x = 0f
    var y = 0f
}

/** Pha màu về phía trắng (t>0) hoặc đen (t<0). */
fun shade(color: Int, t: Float): Int {
    fun ch(v: Int) = if (t >= 0) (v + (255 - v) * t).toInt() else (v * (1f + t)).toInt()
    return Color.argb(Color.alpha(color), ch(Color.red(color)), ch(Color.green(color)), ch(Color.blue(color)))
}

fun Context.dp(v: Float): Float = v * resources.displayMetrics.density
fun Context.dpi(v: Float): Int = (v * resources.displayMetrics.density + 0.5f).toInt()

/** Chữ phong cách terminal, có quầng sáng. */
fun TextView.hudStyle(sizeSp: Float, color: Int = Hud.accent, bold: Boolean = false, glow: Boolean = true): TextView {
    textSize = sizeSp
    setTextColor(color)
    typeface = if (bold) Hud.MONO_BOLD else Hud.MONO
    if (glow) setShadowLayer(context.dp(6f), 0f, 0f, Hud.withAlpha(color, 200))
    return this
}

// ---------------- Nền động: lưới, hạt sáng, tia quét ----------------
class HudBackground(ctx: Context) : View(ctx) {
    var animating = false
        set(v) { field = v; if (v) postInvalidateOnAnimation() }
    /** 255 = nền đặc; nhỏ hơn thì nhìn xuyên thấy hình nền điện thoại. */
    var bgAlpha = 255
        set(v) { field = v; invalidate() }

    private val start = SystemClock.uptimeMillis()
    private val gridPaint = Paint().apply { color = Hud.withAlpha(Hud.accent, 22); strokeWidth = 1f }
    private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val scanPaint = Paint()
    private val vignette = Paint()
    private val bgPaint = Paint()
    private val cornerPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeWidth = ctx.dp(2f); color = Hud.withAlpha(Hud.accent, 170)
    }
    private val particles = List(46) { floatArrayOf(Random.nextFloat(), Random.nextFloat(), 0.2f + Random.nextFloat(), Random.nextFloat() * 6.28f) }
    private var scanH = 1f

    override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
        val cx = w / 2f; val cy = h * 0.42f
        bgPaint.shader = RadialGradient(cx, cy, maxOf(w, h) * 0.75f,
            intArrayOf(0xFF0A1A2A.toInt(), 0xFF050C16.toInt(), Hud.BG), floatArrayOf(0f, 0.55f, 1f), Shader.TileMode.CLAMP)
        vignette.shader = RadialGradient(cx, h / 2f, maxOf(w, h) * 0.8f,
            intArrayOf(Color.TRANSPARENT, 0x99000000.toInt()), floatArrayOf(0.55f, 1f), Shader.TileMode.CLAMP)
        scanH = context.dp(120f)
        scanPaint.shader = LinearGradient(0f, 0f, 0f, scanH,
            intArrayOf(Color.TRANSPARENT, Hud.withAlpha(Hud.accent, 28), Hud.withAlpha(Hud.accent, 70)),
            floatArrayOf(0f, 0.85f, 1f), Shader.TileMode.CLAMP)
    }

    override fun onDraw(c: Canvas) {
        val w = width.toFloat(); val h = height.toFloat()
        val t = (SystemClock.uptimeMillis() - start) / 1000f

        bgPaint.alpha = bgAlpha
        c.drawRect(0f, 0f, w, h, bgPaint)

        // Lưới (lớp xa nhất: lệch rất ít khi nghiêng máy)
        val px = Parallax.x * context.dp(3f); val py0 = Parallax.y * context.dp(3f)
        c.save(); c.translate(px, py0)
        val step = context.dp(34f)
        val drift = (t * context.dp(6f)) % step
        var x = (w / 2f) % step
        while (x < w) { c.drawLine(x, 0f, x, h, gridPaint); x += step }
        var y = drift
        while (y < h) { c.drawLine(0f, y, w, y, gridPaint); y += step }
        c.restore()

        // Hạt sáng bay lên: hạt gần to, sáng, nhanh và lệch nhiều khi nghiêng; hạt xa nhỏ, mờ
        for (p in particles) {
            val z = (p[2] - 0.2f)                       // 0 = xa .. 1 = gần
            val py = ((p[1] - t * 0.012f * p[2]) % 1f + 1f) % 1f
            val tw = 0.5f + 0.5f * sin(t * 1.7f * p[2] + p[3])
            dotPaint.color = Hud.withAlpha(Hud.accent, ((40 + 150 * tw) * (0.35f + 0.65f * z)).toInt())
            val off = context.dp(4f + 14f * z)
            c.drawCircle(p[0] * w + Parallax.x * off, py * h + Parallax.y * off, context.dp(0.6f + 2f * z * z + 0.4f), dotPaint)
        }

        // Tia quét chạy từ trên xuống
        val period = 7f
        val sy = ((t % period) / period) * (h + scanH) - scanH
        c.save(); c.translate(0f, sy); c.drawRect(0f, 0f, w, scanH, scanPaint); c.restore()

        c.drawRect(0f, 0f, w, h, vignette)

        // Ngoặc 4 góc màn hình
        val m = context.dp(10f); val l = context.dp(26f)
        c.drawLines(floatArrayOf(
            m, m, m + l, m, m, m, m, m + l,
            w - m, m, w - m - l, m, w - m, m, w - m, m + l,
            m, h - m, m + l, h - m, m, h - m, m, h - m - l,
            w - m, h - m, w - m - l, h - m, w - m, h - m, w - m, h - m - l
        ), cornerPaint)

        if (animating) postInvalidateOnAnimation()
    }
}

// ---------------- Lõi AI XI KE ----------------
class CoreOrb(ctx: Context) : View(ctx) {
    var animating = false
        set(v) { field = v; if (v) postInvalidateOnAnimation() }
    /** Khi đang "nghe lệnh": quay nhanh hơn, sáng hơn. */
    var active = false

    private val start = SystemClock.uptimeMillis()
    private var energy = 0f
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val core = Paint(Paint.ANTI_ALIAS_FLAG)
    private val sphere = Paint(Paint.ANTI_ALIAS_FLAG)
    private val rim = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val bar = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }
    private val title = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Hud.MONO_BOLD; textAlign = Paint.Align.CENTER }
    private val sub = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Hud.MONO; textAlign = Paint.Align.CENTER }
    private val oval = RectF()
    private var r = 1f

    init { setLayerType(LAYER_TYPE_HARDWARE, null) }

    override fun onMeasure(wSpec: Int, hSpec: Int) {
        val maxS = context.dpi(280f)
        val w = MeasureSpec.getSize(wSpec); val h = MeasureSpec.getSize(hSpec)
        val hm = MeasureSpec.getMode(hSpec)
        val s = if (hm == MeasureSpec.UNSPECIFIED) min(w, maxS) else min(min(w, h), maxS)
        setMeasuredDimension(w, if (hm == MeasureSpec.EXACTLY) h else s)
    }

    override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
        r = min(w, h) / 2f * 0.92f
        // Quầng sáng quanh khối cầu
        core.shader = RadialGradient(0f, 0f, r * 0.5f,
            intArrayOf(Hud.withAlpha(Hud.accent, 200), Hud.withAlpha(Hud.accent, 70), Color.TRANSPARENT),
            floatArrayOf(0.45f, 0.7f, 1f), Shader.TileMode.CLAMP)
        // Khối cầu: nguồn sáng ở trên-trái, viền tối dần
        val sr = r * 0.34f
        sphere.shader = RadialGradient(-sr * 0.32f, -sr * 0.38f, sr * 1.45f,
            intArrayOf(Color.WHITE, shade(Hud.accent, 0.55f), Hud.accent, shade(Hud.accent, -0.55f), shade(Hud.accent, -0.85f)),
            floatArrayOf(0f, 0.16f, 0.42f, 0.78f, 1f), Shader.TileMode.CLAMP)
        glow.maskFilter = BlurMaskFilter(context.dp(8f), BlurMaskFilter.Blur.NORMAL)
        title.textSize = r * 0.2f
        sub.textSize = r * 0.075f
    }

    private fun arc(c: Canvas, radius: Float, startDeg: Float, sweep: Float, color: Int, stroke: Float, withGlow: Boolean) {
        oval.set(-radius, -radius, radius, radius)
        if (withGlow) {
            glow.color = color; glow.strokeWidth = stroke * 2.5f
            c.drawArc(oval, startDeg, sweep, false, glow)
        }
        ring.color = color; ring.strokeWidth = stroke
        c.drawArc(oval, startDeg, sweep, false, ring)
    }

    override fun onDraw(c: Canvas) {
        if (width == 0) return
        val t = (SystemClock.uptimeMillis() - start) / 1000f
        energy += ((if (active) 1f else 0f) - energy) * 0.06f
        val speed = 1f + energy * 2.5f
        val a = Hud.accent; val b = Hud.accent2

        c.save()
        c.translate(width / 2f, height / 2f)
        val u = context.dp(1f)
        // Mỗi lớp lệch theo độ nghiêng máy: lớp càng gần càng lệch nhiều
        fun layer(depth: Float) { c.save(); c.translate(Parallax.x * depth * u, Parallax.y * depth * u) }

        // Vòng chia vạch ngoài cùng (lớp xa, quay chậm)
        layer(2f); c.rotate(t * 6f * speed)
        ring.color = Hud.withAlpha(a, 80); ring.strokeWidth = context.dp(1f)
        c.drawCircle(0f, 0f, r, ring)
        for (i in 0 until 72) {
            val ang = i * 5f * (PI / 180f).toFloat()
            val len = if (i % 6 == 0) r * 0.07f else r * 0.03f
            ring.color = Hud.withAlpha(a, if (i % 6 == 0) 200 else 95)
            c.drawLine(cos(ang) * r, sin(ang) * r, cos(ang) * (r - len), sin(ang) * (r - len), ring)
        }
        c.restore()

        // Các cung xoay ngược chiều nhau (lớp giữa)
        val s = context.dp(1f)
        layer(3.5f)
        arc(c, r * 0.70f, t * 25f * speed + 90f, 200f, Hud.withAlpha(a, 60), 6f * s, false)
        c.restore()
        layer(5f)
        arc(c, r * 0.86f, t * 40f * speed, 70f, a, 3f * s, true)
        arc(c, r * 0.86f, t * 40f * speed + 180f, 40f, a, 3f * s, true)
        c.restore()
        layer(6.5f)
        arc(c, r * 0.78f, -t * 65f * speed, 110f, Hud.withAlpha(b, 230), 2f * s, true)
        arc(c, r * 0.78f, -t * 65f * speed + 200f, 25f, Hud.withAlpha(b, 230), 2f * s, false)
        c.restore()

        // Sóng âm thanh vòng tròn
        layer(8f)
        val n = 64
        bar.strokeWidth = r * 0.018f
        for (i in 0 until n) {
            val ang = (i.toFloat() / n) * 2f * PI.toFloat()
            val amp = 0.5f + 0.5f * sin(t * 3.1f * speed + i * 0.55f) * sin(t * 1.3f + i * 0.21f)
            val inner = r * 0.48f
            val outer = inner + r * (0.04f + 0.11f * amp * (0.4f + energy * 0.9f))
            bar.color = Hud.withAlpha(if (i % 8 == 0) b else a, (110 + 130 * amp).toInt())
            c.drawLine(cos(ang) * inner, sin(ang) * inner, cos(ang) * outer, sin(ang) * outer, bar)
        }
        c.restore()

        // Khối cầu phát sáng (lớp gần nhất), đập như nhịp tim
        layer(10f)
        val pulse = 1f + 0.05f * sin(t * 2.4f * speed) + energy * 0.08f
        c.save(); c.scale(pulse, pulse)
        c.drawCircle(0f, 0f, r * 0.5f, core)
        c.drawCircle(0f, 0f, r * 0.34f, sphere)
        // Viền phản quang ở mép dưới khối cầu
        rim.color = Hud.withAlpha(shade(a, 0.4f), 150); rim.strokeWidth = context.dp(1.2f)
        oval.set(-r * 0.33f, -r * 0.33f, r * 0.33f, r * 0.33f)
        c.drawArc(oval, 25f, 130f, false, rim)
        c.restore()

        // Chữ ở tâm: bóng tối đổ xuống dưới rồi mới đến chữ sáng
        val ty = title.textSize * 0.35f
        title.clearShadowLayer()
        title.color = 0x99001018.toInt()
        c.drawText("XI KE", 0f, ty + context.dp(2.5f), title)
        title.color = Color.WHITE
        title.setShadowLayer(context.dp(10f), 0f, 0f, a)
        c.drawText("XI KE", 0f, ty, title)
        sub.color = Hud.withAlpha(Color.WHITE, 225)
        sub.setShadowLayer(context.dp(2f), 0f, context.dp(1f), 0xCC001018.toInt())
        c.drawText(if (active) "ĐANG NGHE LỆNH" else "AI CORE • ONLINE", 0f, ty + sub.textSize * 2f, sub)
        c.restore()

        c.restore()
        if (animating || energy > 0.01f) postInvalidateOnAnimation()
    }
}

// ---------------- Thanh chỉ số chia đoạn ----------------
class SegmentBar(ctx: Context) : View(ctx) {
    var value = 0f
        set(v) { field = v.coerceIn(0f, 1f); invalidate() }
    var color = Hud.accent
    private val p = Paint(Paint.ANTI_ALIAS_FLAG)
    private val segments = 24

    override fun onMeasure(wSpec: Int, hSpec: Int) {
        setMeasuredDimension(MeasureSpec.getSize(wSpec), context.dpi(8f))
    }

    override fun onDraw(c: Canvas) {
        val gap = context.dp(2f)
        val sw = (width - gap * (segments - 1)) / segments
        val lit = (value * segments + 0.5f).toInt()
        val hh = height.toFloat()
        val lift = LinearGradient(0f, 0f, 0f, hh, intArrayOf(shade(color, 0.6f), color, shade(color, -0.45f)),
            floatArrayOf(0f, 0.45f, 1f), Shader.TileMode.CLAMP)
        for (i in 0 until segments) {
            val x = i * (sw + gap)
            if (i < lit) { p.shader = lift; p.color = Color.WHITE } else { p.shader = null; p.color = Hud.withAlpha(color, 35) }
            c.drawRect(x, 0f, x + sw, hh, p)
        }
        p.shader = null
    }
}

// ---------------- Khung vát góc (dùng làm nền ô ứng dụng, ô lệnh) ----------------
class ChamferDrawable(
    private val ctx: Context,
    private val stroke: Int = Hud.withAlpha(Hud.accent, 170),
    private val fill: Int = Hud.withAlpha(Hud.accent, 18),
    private val cutDp: Float = 10f
) : Drawable() {
    private val sp = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = ctx.dp(1.2f) }
    private val fp = Paint(Paint.ANTI_ALIAS_FLAG)
    private val tick = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeWidth = ctx.dp(2.5f) }
    private val path = Path()
    private val hl = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = ctx.dp(1f) }
    var highlight = false
        set(v) { field = v; invalidateSelf() }

    override fun onBoundsChange(b: android.graphics.Rect) {
        super.onBoundsChange(b)
        val h = sp.strokeWidth
        val l = b.left + h; val t = b.top + h; val r = b.right - h; val bt = b.bottom - h
        val cut = ctx.dp(cutDp)
        path.reset()
        path.moveTo(l + cut, t); path.lineTo(r, t); path.lineTo(r, bt - cut)
        path.lineTo(r - cut, bt); path.lineTo(l, bt); path.lineTo(l, t + cut); path.close()
        // Mặt khung sáng ở trên, tối dần xuống dưới: trông như một tấm nổi
        val fa = Color.alpha(fill)
        fp.shader = if (fa == 0) null else LinearGradient(0f, b.top.toFloat(), 0f, b.bottom.toFloat(),
            intArrayOf(Hud.withAlpha(fill, minOf(255, fa * 3)), Hud.withAlpha(fill, fa), Hud.withAlpha(Color.BLACK, 70)),
            floatArrayOf(0f, 0.45f, 1f), Shader.TileMode.CLAMP)
    }

    override fun getOutline(outline: android.graphics.Outline) {
        // Hình bóng đổ theo đúng khung vát góc
        if (android.os.Build.VERSION.SDK_INT >= 30) outline.setPath(path)
        else @Suppress("DEPRECATION") outline.setConvexPath(path)
    }

    override fun draw(c: Canvas) {
        val b = bounds
        val h = sp.strokeWidth
        val l = b.left + h; val t = b.top + h; val r = b.right - h
        val cut = ctx.dp(cutDp)
        if (highlight) {
            val sh = fp.shader; fp.shader = null
            fp.color = Hud.withAlpha(Hud.accent, 70); c.drawPath(path, fp)
            fp.shader = sh
        } else {
            fp.color = if (fp.shader != null) Color.WHITE else fill
            c.drawPath(path, fp)
        }
        sp.color = stroke
        c.drawPath(path, sp)
        // Mép sáng phía trên (ánh sáng chiếu từ trên xuống)
        hl.color = Hud.withAlpha(Color.WHITE, 55)
        c.drawLine(l + cut + ctx.dp(1f), t + ctx.dp(1.5f), r - ctx.dp(1.5f), t + ctx.dp(1.5f), hl)
        tick.color = Hud.accent2
        c.drawLine(l + cut, t, l + cut + ctx.dp(12f), t, tick)
    }

    override fun onStateChange(state: IntArray): Boolean {
        val pressed = state.contains(android.R.attr.state_pressed) || state.contains(android.R.attr.state_focused)
        if (pressed != highlight) { highlight = pressed; return true }
        return false
    }

    override fun isStateful() = true
    override fun setAlpha(alpha: Int) { sp.alpha = alpha; fp.alpha = alpha }
    override fun setColorFilter(cf: ColorFilter?) { sp.colorFilter = cf; fp.colorFilter = cf }
    @Deprecated("Deprecated in Java")
    override fun getOpacity() = PixelFormat.TRANSLUCENT
}

// ---------------- Chữ đánh máy từng ký tự ----------------
class TypewriterView(ctx: Context) : TextView(ctx) {
    private val h = Handler(Looper.getMainLooper())
    private val queue = ArrayDeque<String>()
    private val done = StringBuilder()
    private var current = ""
    private var idx = 0
    private var cursorOn = true
    private var keepLines = 3

    private val tickRun = object : Runnable {
        override fun run() {
            if (idx < current.length) {
                idx++
                render()
                h.postDelayed(this, if (current.getOrNull(idx - 1) == '.') 120L else 28L)
            } else if (queue.isNotEmpty()) {
                commitLine()
                current = queue.removeFirst(); idx = 0
                h.postDelayed(this, 260L)
            } else {
                h.postDelayed(blinkRun, 500L)
            }
        }
    }
    private val blinkRun = object : Runnable {
        override fun run() { cursorOn = !cursorOn; render(); h.postDelayed(this, 530L) }
    }

    fun setMaxVisibleLines(n: Int) { keepLines = n }

    /** Xoá hết rồi gõ lần lượt các dòng. */
    fun play(vararg lines: String) {
        h.removeCallbacksAndMessages(null)
        queue.clear(); done.clear()
        queue.addAll(lines.toList())
        current = if (queue.isEmpty()) "" else queue.removeFirst()
        idx = 0
        h.post(tickRun)
    }

    /** Gõ thêm một dòng sau những dòng đang có. */
    fun append(line: String) {
        val idle = idx >= current.length && queue.isEmpty()
        queue.addLast(line)
        if (idle) { h.removeCallbacksAndMessages(null); h.post(tickRun) }
    }

    private fun commitLine() {
        if (current.isNotEmpty()) done.append("> ").append(current).append('\n')
        val lines = done.lines().filter { it.isNotEmpty() }
        if (lines.size >= keepLines) {
            done.clear(); lines.takeLast(keepLines - 1).forEach { done.append(it).append('\n') }
        }
    }

    private fun render() {
        text = done.toString() + "> " + current.substring(0, idx) + if (cursorOn) "▌" else " "
    }

    override fun onDetachedFromWindow() { super.onDetachedFromWindow(); h.removeCallbacksAndMessages(null) }
}

// ---------------- Bộ lọc nhuộm biểu tượng theo màu giao diện ----------------
/** Chuyển biểu tượng sang đơn sắc theo màu chủ đạo, giữ độ sáng tối để vẫn nhận ra hình. */
fun hologramFilter(accent: Int): ColorFilter {
    val r = Color.red(accent) / 255f; val g = Color.green(accent) / 255f; val b = Color.blue(accent) / 255f
    val k = 0.95f; val base = 0.16f * 255f
    fun row(c: Float) = floatArrayOf(c * k * 0.299f, c * k * 0.587f, c * k * 0.114f, 0f, c * base)
    return android.graphics.ColorMatrixColorFilter(android.graphics.ColorMatrix(
        row(r) + row(g) + row(b) + floatArrayOf(0f, 0f, 0f, 1f, 0f)
    ))
}

// ---------------- Biểu tượng tròn kiểu lõi XI KE thu nhỏ ----------------
class OrbitIconView(ctx: Context, private val sizeDp: Float = 56f) : View(ctx) {
    var icon: Drawable? = null
        set(v) { field = v; invalidate() }
    var iconFilter: ColorFilter? = null
        set(v) { field = v; invalidate() }
    var animating = true
        set(v) { field = v; invalidate() }

    // Mỗi ô lệch nhịp nhau cho tự nhiên
    private var p1 = Random.nextFloat() * 360f
    private var p2 = Random.nextFloat() * 360f
    private var p3 = Random.nextFloat() * 360f
    private val s1 = 360f / (14f + Random.nextFloat() * 4f)   // cung xanh ~14–18 giây/vòng
    private val s2 = 360f / (7f + Random.nextFloat() * 2f)    // 3 tia sáng ~7–9 giây/vòng
    private var last = 0L
    private var speed = 1f

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND }
    private val oval = RectF()
    private val clip = Path()

    init { isDuplicateParentStateEnabled = true }

    companion object { private const val COMET = 0xFFCFFBFF.toInt() }

    override fun onMeasure(wSpec: Int, hSpec: Int) {
        val s = context.dpi(sizeDp)
        setMeasuredDimension(s, s)
    }

    override fun onVisibilityAggregated(isVisible: Boolean) {
        super.onVisibilityAggregated(isVisible)
        if (isVisible) { last = 0L; invalidate() }
    }

    private fun arc(c: Canvas, r: Float, start: Float, sweep: Float, color: Int, w: Float) {
        oval.set(-r, -r, r, r)
        line.color = Hud.withAlpha(color, 45); line.strokeWidth = w * 3f   // quầng sáng nhẹ
        c.drawArc(oval, start, sweep, false, line)
        line.color = color; line.strokeWidth = w
        c.drawArc(oval, start, sweep, false, line)
    }

    override fun onDraw(c: Canvas) {
        val now = SystemClock.uptimeMillis()
        val dt = if (last == 0L) 0f else ((now - last) / 1000f).coerceIn(0f, 0.1f)
        last = now
        val target = if (isPressed) 4f else 1f
        speed += (target - speed) * 0.15f
        if (animating) { p1 += dt * s1 * speed; p2 -= dt * s2 * speed; p3 += dt * 6f }

        val u = min(width, height) / 56f
        val a = Hud.accent
        c.save()
        c.translate(width / 2f, height / 2f)

        // Nền tròn
        fill.color = Hud.withAlpha(a, if (isPressed) 40 else 14)
        c.drawCircle(0f, 0f, 20.5f * u, fill)
        line.color = Hud.withAlpha(a, 56); line.strokeWidth = 0.8f * u
        c.drawCircle(0f, 0f, 20.5f * u, line)

        // Vòng vạch chia (trôi rất chậm)
        c.save(); c.rotate(p3)
        line.color = Hud.withAlpha(a, 90); line.strokeWidth = 0.6f * u
        c.drawCircle(0f, 0f, 27f * u, line)
        for (i in 0 until 48) {
            val big = i % 6 == 0
            val ang = Math.toRadians(i * 7.5).toFloat()
            val r0 = (if (big) 24.4f else 25.4f) * u; val r1 = 26.8f * u
            line.color = Hud.withAlpha(a, if (big) 190 else 100)
            line.strokeWidth = (if (big) 1.3f else 0.6f) * u
            c.drawLine(cos(ang) * r0, sin(ang) * r0, cos(ang) * r1, sin(ang) * r1, line)
        }
        c.restore()

        // Cung xanh quay thuận, cung hồng quay ngược
        arc(c, 23.4f * u, p1, 72f, a, 1.5f * u)
        arc(c, 23.4f * u, p1 + 180f, 40f, a, 1.5f * u)
        // 3 tia sáng chạy đuổi nhau (ngược chiều kim đồng hồ), đuôi mờ dần
        val cr = 22f * u
        oval.set(-cr, -cr, cr, cr)
        line.strokeCap = Paint.Cap.BUTT
        for (k in 0 until 3) {
            val head = p2 + k * 120f
            for (j in 0 until 10) {
                val f = 1f - j / 10f
                line.color = Hud.withAlpha(COMET, (255 * f * f).toInt())
                line.strokeWidth = (1.7f - j * 0.09f) * u
                c.drawArc(oval, head + j * 4.5f, 4.8f, false, line)
            }
            val hr = Math.toRadians(head.toDouble())
            fill.color = Hud.withAlpha(COMET, 110)
            c.drawCircle(cos(hr).toFloat() * cr, sin(hr).toFloat() * cr, 1.7f * u, fill)
        }
        line.strokeCap = Paint.Cap.ROUND

        // Biểu tượng cắt tròn
        val ir = 15.5f * u
        icon?.let { d ->
            c.save()
            clip.reset(); clip.addCircle(0f, 0f, ir, Path.Direction.CW)
            c.clipPath(clip)
            val h = (ir * 1.06f).toInt()
            d.setBounds(-h, -h, h, h)
            d.colorFilter = iconFilter
            d.draw(c)
            c.restore()
        }
        line.color = Hud.withAlpha(a, 120); line.strokeWidth = 0.8f * u
        c.drawCircle(0f, 0f, ir, line)

        c.restore()
        if ((animating || abs(speed - target) > 0.01f) && isShown) postInvalidateOnAnimation()
    }
}
