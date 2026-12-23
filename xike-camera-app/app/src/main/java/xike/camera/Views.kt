package xike.camera

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.view.View
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

object Ui {
    val INK = Color.parseColor("#0B0C0E")
    val PANEL = Color.parseColor("#17191D")
    val TEXT = Color.parseColor("#F2F0EA")
    val DIM = Color.parseColor("#9A9CA3")
    val AMBER = Color.parseColor("#FFB52E")
}

/** Lớp phủ trên khung xem trước: lưới, khung 16:9, thước cân bằng, điểm lấy nét, histogram. */
class OverlayView(c: Context) : View(c) {
    private val dp = resources.displayMetrics.density
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = dp }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val path = Path()

    var grid = true; set(v) { field = v; invalidate() }
    var wide = false; set(v) { field = v; invalidate() }
    var tilt: Float? = null; set(v) { field = v; invalidate() }
    var histogram: IntArray? = null; set(v) { field = v; invalidate() }
    private var fx = 0f
    private var fy = 0f
    private var focus = 0 // 0 ẩn, 1 đang tìm, 2 nét, 3 không nét

    fun focusAt(x: Float, y: Float) { fx = x; fy = y; focus = 1; removeCallbacks(hide); invalidate() }
    fun focusResult(ok: Boolean) {
        if (focus == 0) return
        focus = if (ok) 2 else 3
        invalidate()
        postDelayed(hide, 1500)
    }
    private val hide = Runnable { focus = 0; invalidate() }

    override fun onDraw(c: Canvas) {
        val w = width.toFloat()
        val h = height.toFloat()
        // Máy cầm dọc: cảnh 16:9 của cảm biến hiện thành 9:16, phần bị cắt nằm ở hai bên.
        val inset = if (wide) (w - h * 9 / 16) / 2 else 0f
        if (inset > 0) {
            fill.color = 0xB0000000.toInt()
            c.drawRect(0f, 0f, inset, h, fill)
            c.drawRect(w - inset, 0f, w, h, fill)
        }
        if (grid) {
            line.color = 0x66FFFFFF
            for (i in 1..2) {
                val x = inset + (w - 2 * inset) * i / 3
                c.drawLine(x, 0f, x, h, line)
                c.drawLine(inset, h * i / 3, w - inset, h * i / 3, line)
            }
        }
        tilt?.let { t ->
            val ok = abs(t) < 1f
            line.color = if (ok) Ui.AMBER else 0xCCFFFFFF.toInt()
            line.strokeWidth = 2 * dp
            val r = 44 * dp
            val a = Math.toRadians(t.toDouble())
            val dx = (r * cos(a)).toFloat()
            val dy = (r * sin(a)).toFloat()
            c.drawLine(w / 2 - dx, h / 2 + dy, w / 2 + dx, h / 2 - dy, line)
            line.strokeWidth = dp
        }
        if (focus != 0) {
            line.color = when (focus) { 2 -> Ui.AMBER; 3 -> 0xFFFF6B5E.toInt(); else -> Color.WHITE }
            line.strokeWidth = 1.5f * dp
            c.drawCircle(fx, fy, 34 * dp, line)
            line.strokeWidth = dp
        }
        histogram?.let { hist ->
            val hw = 104 * dp
            val hh = 48 * dp
            val x0 = inset + 10 * dp
            val y0 = 10 * dp
            fill.color = 0x80000000.toInt()
            c.drawRect(x0, y0, x0 + hw, y0 + hh, fill)
            val top = max(1, hist.max()).toFloat()
            path.reset()
            path.moveTo(x0, y0 + hh)
            for (i in hist.indices) {
                path.lineTo(x0 + hw * i / (hist.size - 1), y0 + hh - hh * 0.95f * Math.sqrt((hist[i] / top).toDouble()).toFloat())
            }
            path.lineTo(x0 + hw, y0 + hh)
            path.close()
            fill.color = 0xD0FFFFFF.toInt()
            c.drawPath(path, fill)
        }
    }
}

/** Nút chụp: vòng ngoài hiện tiến độ. */
@SuppressLint("ViewConstructor")
class ShutterView(c: Context) : View(c) {
    private val dp = resources.displayMetrics.density
    private val p = Paint(Paint.ANTI_ALIAS_FLAG)
    private val r = RectF()
    /** null = sẵn sàng; 0..1 = đang xử lý. */
    var progress: Float? = null; set(v) { field = v; invalidate() }

    init { isClickable = true; isFocusable = true; contentDescription = "Chụp" }

    override fun drawableStateChanged() { super.drawableStateChanged(); invalidate() }

    override fun onDraw(c: Canvas) {
        val m = min(width, height) / 2f
        val cx = width / 2f
        val cy = height / 2f
        p.style = Paint.Style.STROKE
        p.strokeWidth = 4 * dp
        p.color = if (progress == null) Ui.TEXT else 0xFF3A3D44.toInt()
        val ring = m - 3 * dp
        c.drawCircle(cx, cy, ring, p)
        progress?.let {
            p.color = Ui.AMBER
            r.set(cx - ring, cy - ring, cx + ring, cy + ring)
            c.drawArc(r, -90f, 360 * it, false, p)
        }
        p.style = Paint.Style.FILL
        p.color = if (progress == null) Ui.TEXT else 0xFF6A6D75.toInt()
        c.drawCircle(cx, cy, ring - (if (isPressed) 10 else 7) * dp, p)
    }
}
