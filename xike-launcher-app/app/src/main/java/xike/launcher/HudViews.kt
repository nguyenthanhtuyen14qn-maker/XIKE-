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
    var accent2: Int = 0xFFFF2BD6.toInt()
    const val BG: Int = 0xFF02060C.toInt()
    const val TEXT_DIM: Int = 0xFF7FA9B8.toInt()
    val MONO: Typeface = Typeface.MONOSPACE
    val MONO_BOLD: Typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)

    val THEMES = listOf(
        Triple("Xanh lượng tử", 0xFF00E5FF.toInt(), 0xFFFF2BD6.toInt()),
        Triple("Tím plasma", 0xFFC86BFF.toInt(), 0xFF00E5FF.toInt()),
        Triple("Lục ma trận", 0xFF39FF88.toInt(), 0xFFE8FF3A.toInt()),
        Triple("Cam hồng ngoại", 0xFFFF8A1F.toInt(), 0xFFFF2B4E.toInt()),
        Triple("Đỏ báo động", 0xFFFF3B4E.toInt(), 0xFFFFB13B.toInt())
    )

    fun withAlpha(color: Int, alpha: Int): Int =
        Color.argb(alpha.coerceIn(0, 255), Color.red(color), Color.green(color), Color.blue(color))

    /** Hệ số làm mượt theo thời gian thật: rate là mức đổi mỗi khung ở 60 Hz,
     *  nên ở 90/120 Hz hiệu ứng vẫn nhanh chậm như nhau. */
    fun ease(rate: Float, dt: Float): Float = 1f - Math.pow((1f - rate).toDouble(), (dt * 60f).toDouble()).toFloat()

    /** Số hình mỗi giây launcher đang vẽ thật (đo ở lớp nền). */
    @Volatile var fps = 0

    /** Android 15+: xin vẽ ở tần số quét cao nhất cho view hoạt hình (máy tự hạ khi cần). */
    fun wantHighRate(v: View) {
        if (android.os.Build.VERSION.SDK_INT < 35) return
        runCatching {
            View::class.java.getMethod("setRequestedFrameRate", Float::class.javaPrimitiveType).invoke(v, -4f)  // REQUESTED_FRAME_RATE_CATEGORY_HIGH
        }
    }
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
    /** Cá voi ánh sao bơi ở lớp nền (null = tắt). */
    var whale: WhaleLayer? = null
        set(v) { field = v; invalidate() }
    /** Rồng đôi bay đuổi nhau ở lớp nền (null = tắt). */
    var dragons: DragonPair? = null
        set(v) { field = v; invalidate() }
    /** Chế độ tiết kiệm pin: ẩn cá voi, vẽ thưa hơn (~15 hình/giây). */
    var lowPower = false
        set(v) { field = v; invalidate() }

    private val start = SystemClock.uptimeMillis()
    private val gridPaint = Paint().apply { color = Hud.withAlpha(Hud.accent, 22); strokeWidth = 1f }
    private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val scanPaint = Paint()
    private val vignette = Paint()
    private val bgPaint = Paint()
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

    private var fpsFrames = 0
    private var fpsStart = 0L

    override fun onDraw(c: Canvas) {
        val w = width.toFloat(); val h = height.toFloat()
        val now = SystemClock.uptimeMillis()
        val t = (now - start) / 1000f
        // Đo số hình mỗi giây thật
        fpsFrames++
        if (fpsStart == 0L || now - fpsStart > 3000) { fpsStart = now; fpsFrames = 0 }
        else if (now - fpsStart >= 1000) { Hud.fps = (fpsFrames * 1000 / (now - fpsStart)).toInt(); fpsStart = now; fpsFrames = 0 }

        bgPaint.alpha = bgAlpha
        c.drawRect(0f, 0f, w, h, bgPaint)

        // Lưới phối cảnh nhẹ
        val step = context.dp(34f)
        val drift = (t * context.dp(6f)) % step
        var x = (w / 2f) % step
        while (x < w) { c.drawLine(x, 0f, x, h, gridPaint); x += step }
        var y = drift
        while (y < h) { c.drawLine(0f, y, w, y, gridPaint); y += step }

        // Hạt sáng bay lên
        for (p in particles) {
            val py = ((p[1] - t * 0.012f * p[2]) % 1f + 1f) % 1f
            val tw = 0.5f + 0.5f * sin(t * 1.7f * p[2] + p[3])
            dotPaint.color = Hud.withAlpha(Hud.accent, (40 + 150 * tw).toInt())
            c.drawCircle(p[0] * w, py * h, context.dp(0.8f + 1.4f * p[2]), dotPaint)
        }

        // Cá voi ánh sao (lớp nền, phía sau lõi)
        if (!lowPower) whale?.draw(c, t, w, h)
        if (!lowPower) dragons?.draw(c, t, w, h)

        // Tia quét chạy từ trên xuống
        val period = 7f
        val sy = ((t % period) / period) * (h + scanH) - scanH
        c.save(); c.translate(0f, sy); c.drawRect(0f, 0f, w, scanH, scanPaint); c.restore()

        c.drawRect(0f, 0f, w, h, vignette)

        if (animating) { if (lowPower) postInvalidateDelayed(66) else postInvalidateOnAnimation() }
    }
}

// ---------------- Lõi AI XI KE ----------------
class CoreOrb(ctx: Context) : View(ctx) {
    var animating = false
        set(v) { field = v; if (v) postInvalidateOnAnimation() }
    /** Khi đang "nghe lệnh": quay nhanh hơn, sáng hơn. */
    var active = false
    /** Không tự vẽ (hình nền động XI KE đang vẽ lõi đúng chỗ này), chỉ giữ chỗ và nhận chạm. */
    var ghost = false
        set(v) { field = v; invalidate() }
    /** Quay thật nhanh (trước khi mở Claude). */
    var spin = false
        set(v) { field = v; invalidate() }
    private var spinE = 0f
    private var ph = 0f          // thời gian đã nhân tốc độ quay, để đổi tốc độ không bị giật
    private var lastMs = 0L
    /** Chế độ tiết kiệm pin: vẽ thưa hơn. */
    var lowPower = false
    /** Pin (%) và đang sạc: lõi đỏ khi pin yếu, có tia năng lượng chạy vào khi sạc. */
    var battery = 100
        set(v) { if (field != v) { field = v; invalidate() } }
    var charging = false
        set(v) { if (field != v) { field = v; invalidate() } }
    /** Âm lượng giọng nói đang nghe (0..1): sóng quanh lõi nhảy theo tiếng nói. */
    var voice = 0f
        set(v) { field = v.coerceIn(0f, 1f); invalidate() }
    private var voiceE = 0f
    private var lowE = 0f        // 0..1: mức chuyển sang màu đỏ
    private var chargeE = 0f     // 0..1: mức hiện tia sạc
    private val coreRed = Paint(Paint.ANTI_ALIAS_FLAG)
    private val streak = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }

    /** Đọc trạng thái pin hiện tại của máy. */
    fun readBattery() {
        val i = context.registerReceiver(null, android.content.IntentFilter(android.content.Intent.ACTION_BATTERY_CHANGED)) ?: return
        val level = i.getIntExtra(android.os.BatteryManager.EXTRA_LEVEL, -1)
        val scale = i.getIntExtra(android.os.BatteryManager.EXTRA_SCALE, 100)
        if (level < 0) return
        val st = i.getIntExtra(android.os.BatteryManager.EXTRA_STATUS, -1)
        battery = level * 100 / maxOf(scale, 1)
        charging = st == android.os.BatteryManager.BATTERY_STATUS_CHARGING || st == android.os.BatteryManager.BATTERY_STATUS_FULL
    }

    private val start = SystemClock.uptimeMillis()
    private var energy = 0f
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val core = Paint(Paint.ANTI_ALIAS_FLAG)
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

    /** Điểm (toạ độ trong view) có nằm trong vùng lõi sáng "XI KE" ở giữa không. */
    fun isInCore(x: Float, y: Float): Boolean {
        val dx = x - width / 2f; val dy = y - height / 2f
        val cr = r * 0.5f
        return dx * dx + dy * dy <= cr * cr
    }

    @android.annotation.SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: android.view.MotionEvent): Boolean {
        // Chỉ nhận chạm ở lõi sáng; chạm vào các vòng bên ngoài thì bỏ qua (không mở Claude)
        if (e.actionMasked == android.view.MotionEvent.ACTION_DOWN && !isInCore(e.x, e.y)) return false
        return super.onTouchEvent(e)
    }

    override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
        r = min(w, h) / 2f * 0.92f
        core.shader = RadialGradient(0f, 0f, r * 0.42f,
            intArrayOf(Color.WHITE, Hud.withAlpha(Hud.accent, 230), Hud.withAlpha(Hud.accent, 60), Color.TRANSPARENT),
            floatArrayOf(0f, 0.25f, 0.7f, 1f), Shader.TileMode.CLAMP)
        coreRed.shader = RadialGradient(0f, 0f, r * 0.42f,
            intArrayOf(0xFFFFE0E0.toInt(), Hud.withAlpha(RED, 235), Hud.withAlpha(RED, 70), Color.TRANSPARENT),
            floatArrayOf(0f, 0.25f, 0.7f, 1f), Shader.TileMode.CLAMP)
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
        if (width == 0 || ghost) return
        val nowMs = SystemClock.uptimeMillis()
        val t = (nowMs - start) / 1000f
        val dt = if (lastMs == 0L) 1f / 60f else ((nowMs - lastMs) / 1000f).coerceIn(0f, 0.1f)
        lastMs = nowMs
        energy += ((if (active || spin) 1f else 0f) - energy) * Hud.ease(0.06f, dt)
        spinE += ((if (spin) 1f else 0f) - spinE) * Hud.ease(if (spin) 0.07f else 0.08f, dt)
        val speed = 1f + energy * 2.5f + spinE * 26f
        ph += dt * speed
        voiceE += (voice - voiceE) * Hud.ease(0.25f, dt)
        val low = battery <= 15 && !charging
        lowE += ((if (low) 1f else 0f) - lowE) * Hud.ease(0.05f, dt)
        chargeE += ((if (charging) 1f else 0f) - chargeE) * Hud.ease(0.05f, dt)
        // Pin yếu: cả lõi chuyển dần sang đỏ và nhấp nháy chậm như báo động
        val alarm = if (lowE > 0.01f) lowE * (0.75f + 0.25f * sin(t * 3.2f)) else 0f
        val a = mix(Hud.accent, RED, alarm); val b = mix(Hud.accent2, 0xFFFF8A3B.toInt(), alarm)

        c.save()
        c.translate(width / 2f, height / 2f)

        // Vòng chia vạch ngoài cùng (quay chậm)
        c.save(); c.rotate(ph * 6f)
        ring.color = Hud.withAlpha(a, 90); ring.strokeWidth = context.dp(1f)
        c.drawCircle(0f, 0f, r, ring)
        for (i in 0 until 72) {
            val ang = i * 5f * (PI / 180f).toFloat()
            val len = if (i % 6 == 0) r * 0.07f else r * 0.03f
            ring.color = Hud.withAlpha(a, if (i % 6 == 0) 220 else 110)
            c.drawLine(cos(ang) * r, sin(ang) * r, cos(ang) * (r - len), sin(ang) * (r - len), ring)
        }
        c.restore()

        // Các cung xoay ngược chiều nhau
        val s = context.dp(1f)
        arc(c, r * 0.86f, ph * 40f, 70f, a, 3f * s, true)
        arc(c, r * 0.86f, ph * 40f + 180f, 40f, a, 3f * s, true)
        arc(c, r * 0.78f, -ph * 65f, 110f, Hud.withAlpha(b, 230), 2f * s, true)
        arc(c, r * 0.78f, -ph * 65f + 200f, 25f, Hud.withAlpha(b, 230), 2f * s, false)
        arc(c, r * 0.70f, ph * 25f + 90f, 200f, Hud.withAlpha(a, 70), 6f * s, false)

        // Sóng âm thanh vòng tròn
        val n = 64
        bar.strokeWidth = r * 0.018f
        for (i in 0 until n) {
            val ang = (i.toFloat() / n) * 2f * PI.toFloat()
            val amp = 0.5f + 0.5f * sin(ph * 3.1f + i * 0.55f) * sin(t * 1.3f + i * 0.21f)
            val inner = r * 0.48f
            val outer = inner + r * (0.04f + 0.11f * amp * (0.4f + energy * 0.9f + voiceE * 1.6f))
            bar.color = Hud.withAlpha(if (i % 8 == 0) b else a, (110 + 130 * amp).toInt())
            c.drawLine(cos(ang) * inner, sin(ang) * inner, cos(ang) * outer, sin(ang) * outer, bar)
        }

        // Đang sạc: các tia năng lượng từ ngoài chạy vào lõi
        if (chargeE > 0.01f) drawCharge(c, t, b)

        // Lõi phát sáng đập như nhịp tim
        val pulse = 1f + 0.06f * sin(ph * 2.4f) + energy * 0.08f + chargeE * 0.03f * sin(t * 6f)
        c.save(); c.scale(pulse, pulse)
        core.alpha = (255 * (1f - alarm)).toInt()
        c.drawCircle(0f, 0f, r * 0.42f, core)
        if (alarm > 0.01f) { coreRed.alpha = (255 * alarm).toInt(); c.drawCircle(0f, 0f, r * 0.42f, coreRed) }
        c.restore()

        // Chữ ở tâm
        title.color = Color.WHITE
        title.setShadowLayer(context.dp(10f), 0f, 0f, a)
        c.drawText("XI KE", 0f, title.textSize * 0.35f, title)
        sub.color = Hud.withAlpha(Color.WHITE, 210)
        val status = when {
            active -> "ĐANG NGHE LỆNH"
            charging -> "ĐANG SẠC • $battery%"
            battery <= 15 -> "PIN YẾU • $battery%"
            else -> "AI CORE • ONLINE"
        }
        c.drawText(status, 0f, title.textSize * 0.35f + sub.textSize * 2f, sub)

        c.restore()
        if (animating || energy > 0.01f || spinE > 0.01f || abs(lowE - (if (battery <= 15 && !charging) 1f else 0f)) > 0.01f ||
            abs(chargeE - (if (charging) 1f else 0f)) > 0.01f) { if (lowPower && energy <= 0.01f) postInvalidateDelayed(66) else postInvalidateOnAnimation() }
    }

    /** Tia năng lượng: mỗi tia chạy từ vòng ngoài vào lõi, sáng dần rồi tan vào lõi. */
    private fun drawCharge(c: Canvas, t: Float, color: Int) {
        val n = 14
        for (i in 0 until n) {
            val cyc = t * 0.55f + i * 0.618f
            val p = cyc - kotlin.math.floor(cyc)                 // 0 = ở ngoài, 1 = chạm lõi
            val k = kotlin.math.floor(cyc).toInt()
            val ang = ((i * 360f / n) + ((k * 37 + i * 11) % 23) - 11f) * (PI / 180f).toFloat()
            val ease = p * p
            val head = r * (1.08f - 0.62f * ease)
            val tail = head + r * (0.06f + 0.16f * ease)
            val fade = sin(p * PI.toFloat()) * chargeE
            val ca = cos(ang); val sa = sin(ang)
            streak.strokeWidth = r * 0.03f
            streak.color = Hud.withAlpha(color, (90 * fade).toInt())
            streak.maskFilter = glow.maskFilter
            c.drawLine(ca * tail, sa * tail, ca * head, sa * head, streak)
            streak.maskFilter = null
            streak.strokeWidth = r * 0.011f
            streak.color = Hud.withAlpha(Color.WHITE, (235 * fade).toInt())
            c.drawLine(ca * tail, sa * tail, ca * head, sa * head, streak)
            bar.color = Hud.withAlpha(Color.WHITE, (255 * fade).toInt())
            c.drawCircle(ca * head, sa * head, r * 0.012f, bar)
        }
        // Vòng sáng nhẹ quanh lõi khi đang nạp
        ring.color = Hud.withAlpha(color, (60 + 50 * sin(t * 4f)).toInt().coerceIn(0, 255).let { (it * chargeE).toInt() })
        ring.strokeWidth = r * 0.02f
        c.drawCircle(0f, 0f, r * 0.45f, ring)
    }

    private fun mix(x: Int, y: Int, k: Float): Int {
        if (k <= 0f) return x
        val kk = k.coerceIn(0f, 1f)
        fun ch(sh: Int) = ((x shr sh and 255) + ((y shr sh and 255) - (x shr sh and 255)) * kk).toInt()
        return (0xFF shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
    }

    companion object { private const val RED = 0xFFFF3B4E.toInt() }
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
        for (i in 0 until segments) {
            p.color = if (i < lit) color else Hud.withAlpha(color, 35)
            val x = i * (sw + gap)
            c.drawRect(x, 0f, x + sw, height.toFloat(), p)
        }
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
    var highlight = false
        set(v) { field = v; invalidateSelf() }

    override fun draw(c: Canvas) {
        val b = bounds
        val h = sp.strokeWidth
        val l = b.left + h; val t = b.top + h; val r = b.right - h; val bt = b.bottom - h
        val cut = ctx.dp(cutDp)
        path.reset()
        path.moveTo(l + cut, t); path.lineTo(r, t); path.lineTo(r, bt - cut)
        path.lineTo(r - cut, bt); path.lineTo(l, bt); path.lineTo(l, t + cut); path.close()
        fp.color = if (highlight) Hud.withAlpha(Hud.accent, 70) else fill
        c.drawPath(path, fp)
        sp.color = stroke
        c.drawPath(path, sp)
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
    /** Tắt khung HUD: chỉ vẽ biểu tượng gốc của ứng dụng, to hơn, không vòng quay. */
    var plain = false
        set(v) { if (field != v) { field = v; invalidate() } }
    /** Số thông báo chưa đọc (0 = không hiện chấm). */
    var badge = 0
        set(v) { if (field != v) { field = v; invalidate() } }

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
    private val badgeText = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE; textAlign = Paint.Align.CENTER; typeface = Hud.MONO_BOLD
    }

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
        speed += (target - speed) * Hud.ease(0.15f, if (dt > 0f) dt else 1f / 60f)
        if (animating) { p1 += dt * s1 * speed; p2 -= dt * s2 * speed; p3 += dt * 6f }

        val u = min(width, height) / 56f
        val a = Hud.accent
        if (plain) {
            icon?.let { d ->
                val h = (23f * u * (if (isPressed) 0.92f else 1f)).toInt()
                c.save(); c.translate(width / 2f, height / 2f)
                d.setBounds(-h, -h, h, h); d.colorFilter = iconFilter; d.draw(c)
                c.restore()
            }
            if (abs(speed - target) > 0.01f && isShown) postInvalidateOnAnimation()
            return
        }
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

        // Chấm thông báo chưa đọc (góc trên bên phải)
        if (badge > 0) {
            val bx = 17.5f * u; val by = -17.5f * u; val br = 6.2f * u
            fill.color = Hud.withAlpha(Hud.accent2, 70); c.drawCircle(bx, by, br * 1.6f, fill)
            fill.color = Hud.accent2; c.drawCircle(bx, by, br, fill)
            line.color = Color.WHITE; line.strokeWidth = 0.8f * u; c.drawCircle(bx, by, br, line)
            badgeText.textSize = 7.5f * u
            c.drawText(if (badge > 9) "9+" else badge.toString(), bx, by + 2.7f * u, badgeText)
        }

        c.restore()
        if ((animating || abs(speed - target) > 0.01f) && isShown) postInvalidateOnAnimation()
    }
}
