package xike.camera

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.MediaActionSound
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.Log
import android.util.Size
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.OrientationEventListener
import android.view.PixelCopy
import android.view.ScaleGestureDetector
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.TextView
import android.widget.Toast
import java.util.concurrent.Executors
import kotlin.math.abs
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt

@SuppressLint("SetTextI18n", "ClickableViewAccessibility")
class MainActivity : Activity(), CameraEngine.Listener, SurfaceHolder.Callback {
    private enum class Dial(val label: String) { ISO("ISO"), SHUTTER("TỐC ĐỘ"), EV("EV"), FOCUS("NÉT"), WB("WB") }

    private val ui = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private lateinit var engine: CameraEngine
    private lateinit var store: PhotoStore
    private val sound = MediaActionSound()

    private var cams = emptyList<CameraCaps>()
    private var camIdx = 0
    private var mode = Mode.ULTRA
    private var s = Settings()
    private var dial: Dial? = null
    private var timer = 0
    private var wide = false
    private var busy = false
    private var ready = false
    private var resumed = false
    private var surfaceSize: Size? = null
    private var deviceAngle = 0
    private var lastUri: Uri? = null
    private var meter: Triple<Int?, Long?, Float?> = Triple(null, null, null)

    private lateinit var surface: SurfaceView
    private lateinit var overlay: OverlayView
    private lateinit var status: TextView
    private lateinit var count: TextView
    private lateinit var shutter: ShutterView
    private lateinit var thumb: ImageView
    private lateinit var modeRow: LinearLayout
    private lateinit var dialRow: LinearLayout
    private lateinit var zoomRow: LinearLayout
    private lateinit var dialPanel: LinearLayout
    private lateinit var dialValue: TextView
    private lateinit var seek: SeekBar
    private lateinit var bTorch: TextView
    private lateinit var bTimer: TextView
    private lateinit var bRatio: TextView
    private lateinit var bGrid: TextView
    private lateinit var bFlip: TextView

    private val cap get() = cams.getOrNull(camIdx)
    private fun dp(v: Int) = (v * resources.displayMetrics.density).roundToInt()

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        engine = CameraEngine(this, this)
        store = PhotoStore(applicationContext)
        sound.load(MediaActionSound.SHUTTER_CLICK)
        val p = getPreferences(MODE_PRIVATE)
        wide = p.getBoolean("wide", false)
        timer = p.getInt("timer", 0)
        setContentView(layout())
        overlay.grid = p.getBoolean("grid", true)
        cams = runCatching { CameraCaps.load(getSystemService(CameraManager::class.java)!!) }.getOrDefault(emptyList())
        if (cams.isEmpty()) status.text = "Không tìm thấy camera"
        refresh()
        if (!granted()) requestPermissions(arrayOf(Manifest.permission.CAMERA), 1)
    }

    private fun granted() = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    override fun onRequestPermissionsResult(code: Int, p: Array<out String>, r: IntArray) {
        if (granted()) start() else status.text = "Cần quyền Camera. Mở Cài đặt > Ứng dụng > XI KE Camera > Quyền để cho phép."
    }

    override fun onResume() {
        super.onResume()
        resumed = true
        if (orientation.canDetectOrientation()) orientation.enable()
        ui.post(histogramLoop)
        start()
    }

    override fun onPause() {
        resumed = false
        ready = false
        orientation.disable()
        ui.removeCallbacks(histogramLoop)
        ui.removeCallbacks(countdown)
        count.text = ""
        // Ảnh đang xử lý vẫn được làm tiếp ở luồng nền; lần chụp dở dang sẽ báo lỗi và mở khoá nút.
        engine.close()
        super.onPause()
    }

    override fun onDestroy() {
        engine.release()
        worker.shutdown()
        sound.release()
        super.onDestroy()
    }

    // ---- Khởi động camera ------------------------------------------------------------------

    private fun start() {
        val c = cap ?: return
        if (!resumed || !granted()) return
        ready = false
        val want = c.preview
        surface.holder.setFixedSize(want.width, want.height)
        if (surfaceSize == want && surface.holder.surface.isValid) engine.open(c, mode, surface.holder.surface, s)
    }

    override fun surfaceCreated(h: SurfaceHolder) = Unit
    override fun surfaceChanged(h: SurfaceHolder, f: Int, w: Int, hh: Int) {
        surfaceSize = Size(w, hh)
        if (surfaceSize == cap?.preview) start()
    }
    override fun surfaceDestroyed(h: SurfaceHolder) { surfaceSize = null; ready = false; engine.close() }

    override fun onReady() = onUi { ready = true; describe() }
    override fun onError(message: String) = onUi { ready = false; status.text = message }
    override fun onFocus(ok: Boolean) = onUi { overlay.focusResult(ok) }
    override fun onMeter(iso: Int?, exposureNs: Long?, focus: Float?) = onUi {
        meter = Triple(iso, exposureNs, focus)
        dialLabels()
    }

    private fun onUi(b: () -> Unit) { ui.post { if (!isDestroyed) b() } }

    // ---- Chụp ------------------------------------------------------------------------------

    private var left = 0
    private val countdown = object : Runnable {
        override fun run() {
            if (left == 0) { count.text = ""; shoot(); return }
            count.text = "$left"
            left--
            ui.postDelayed(this, 1000)
        }
    }

    private fun press() {
        if (count.text.isNotEmpty()) { ui.removeCallbacks(countdown); count.text = ""; return }
        if (busy || !ready) return
        if (timer > 0) { left = timer; countdown.run() } else shoot()
    }

    private fun shoot() {
        val c = cap ?: return
        if (busy || !ready) return
        busy = true
        shutter.progress = 0f
        shutter.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
        sound.play(MediaActionSound.SHUTTER_CLICK)
        status.text = "Giữ yên máy"
        val rot = if (c.front) (c.sensorRotation - deviceAngle + 360) % 360 else (c.sensorRotation + deviceAngle) % 360
        val crop = wide
        engine.shoot(rot) { r ->
            r.fold({ shot -> develop(shot, crop) }, { e -> onUi { idle("Chụp lỗi: ${e.message}") } })
        }
    }

    private fun develop(shot: Shot, crop: Boolean) {
        onUi { status.text = if (shot is Shot.Single) "Đang tạo ảnh 8K" else "Đang lưu" }
        val t0 = System.currentTimeMillis()
        worker.execute {
            val r = try {
                Result.success(store.save(shot, crop) { p -> onUi { if (busy) shutter.progress = p } })
            } catch (e: Throwable) {
                Log.e("XiKeCamera", "save", e)
                Result.failure(e)
            }
            onUi {
                r.fold({
                    val mp = it.w.toLong() * it.h / 1e6
                    idle("Đã lưu ${it.w}×${it.h} · ${mp.roundToInt()} MP · ${it.note} · %.1f giây"
                        .format((System.currentTimeMillis() - t0) / 1000f))
                    lastUri = it.uri
                    loadThumb(it.uri)
                }, { e -> idle("Lưu ảnh lỗi: ${e.message}") })
            }
        }
    }

    private fun idle(msg: String) {
        busy = false
        shutter.progress = null
        status.text = msg
        Log.i("XiKeCamera", msg)
    }

    private fun loadThumb(uri: Uri) = worker.execute {
        val b = runCatching { contentResolver.loadThumbnail(uri, Size(dp(52), dp(52)), null) }.getOrNull()
        onUi { thumb.setImageBitmap(b) }
    }

    /** Chạm vào dòng trạng thái để xem và sao chép thông số camera. */
    private fun showReport() = worker.execute {
        val t = runCatching { CameraCaps.report(getSystemService(CameraManager::class.java)!!) }.getOrElse { "Không đọc được: $it" }
        onUi {
            android.app.AlertDialog.Builder(this).setTitle("Thông số camera").setMessage(t)
                .setPositiveButton("Sao chép") { _, _ ->
                    getSystemService(android.content.ClipboardManager::class.java)!!
                        .setPrimaryClip(android.content.ClipData.newPlainText("Thông số camera", t))
                }
                .setNegativeButton("Đóng", null).show()
        }
    }

    private fun openLast() {
        val i = lastUri?.let { Intent(Intent.ACTION_VIEW).setDataAndType(it, "image/jpeg").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION) }
            ?: Intent(Intent.ACTION_VIEW, MediaStore.Images.Media.EXTERNAL_CONTENT_URI)
        runCatching { startActivity(i) }.onFailure { Toast.makeText(this, "Không có ứng dụng xem ảnh", Toast.LENGTH_SHORT).show() }
    }

    override fun onKeyDown(k: Int, e: KeyEvent): Boolean {
        if (k == KeyEvent.KEYCODE_VOLUME_DOWN || k == KeyEvent.KEYCODE_VOLUME_UP || k == KeyEvent.KEYCODE_CAMERA) {
            if (e.repeatCount == 0) press()
            return true
        }
        return super.onKeyDown(k, e)
    }

    // ---- Hướng máy và histogram ------------------------------------------------------------

    private val orientation by lazy {
        object : OrientationEventListener(this) {
            override fun onOrientationChanged(a: Int) {
                if (a == ORIENTATION_UNKNOWN) { overlay.tilt = null; return }
                val near = ((a + 45) / 90 % 4) * 90
                val off = ((a - near + 540) % 360) - 180
                // Vùng đệm để ảnh không nhảy hướng khi cầm máy chéo.
                if (abs(off) < 35) deviceAngle = near
                overlay.tilt = if (abs(off) <= 20) off.toFloat() else null
            }
        }
    }

    private val histBmp = Bitmap.createBitmap(90, 120, Bitmap.Config.ARGB_8888)
    private val histPx = IntArray(90 * 120)
    private val histogramLoop = object : Runnable {
        override fun run() {
            if (!resumed) return
            if (ready && !busy && surface.holder.surface.isValid) {
                runCatching {
                    PixelCopy.request(surface, histBmp, { r ->
                        if (r == PixelCopy.SUCCESS) {
                            histBmp.getPixels(histPx, 0, 90, 0, 0, 90, 120)
                            val h = IntArray(64)
                            for (p in histPx) h[((p shr 16 and 255) * 77 + (p shr 8 and 255) * 150 + (p and 255) * 29) shr 10]++
                            overlay.histogram = h
                        }
                    }, ui)
                }
            }
            ui.postDelayed(this, 250)
        }
    }

    // ---- Thông số --------------------------------------------------------------------------

    private fun apply(n: Settings) { s = n; engine.update(n); dialLabels(); zoomChips() }

    private fun setMode(m: Mode) { if (busy || m == mode) return; mode = m; refresh(); start() }

    private fun flip() {
        if (busy || cams.size < 2) return
        camIdx = (camIdx + 1) % cams.size
        s = Settings()
        dial = null
        if (mode !in cap!!.modes) mode = Mode.ULTRA
        meter = Triple(null, null, null)
        refresh()
        start()
    }

    private fun describe() {
        val c = cap ?: return
        status.text = when (mode) {
            Mode.ULTRA -> if (c.native8k != null) {
                val z = c.native8k.size
                "8K gốc ${z.width}×${z.height} · ${mp(z)} MP từ cảm biến"
            } else {
                val f = c.yuv ?: c.jpeg
                val o = Upscaler.plan8k(f.width, f.height, wide).second
                "${o[0]}×${o[1]} · một ảnh, phóng từ ${mp(f)} MP"
            }
            Mode.PHOTO -> "${c.jpeg.width}×${c.jpeg.height} · ${mp(c.jpeg)} MP · chụp nhanh"
            Mode.RAW -> "DNG ${c.raw!!.width}×${c.raw.height} + JPEG"
            Mode.SENSOR -> c.full!!.size.let { "${it.width}×${it.height} · ${mp(it)} MP từ cảm biến" }
        }
    }

    private fun mp(z: Size) = (z.width.toLong() * z.height / 1e6).roundToInt()

    private fun shutterText(ns: Long) = if (ns >= 300_000_000L) "%.1fs".format(ns / 1e9) else "1/${(1e9 / ns).roundToInt()}"
    private fun evText() = "%+.1f".format(s.ev * (cap?.evStep ?: 0f))
    private fun focusText(d: Float) = if (d < 0.05f) "∞" else if (d > 1f) "${(100 / d).roundToInt()}cm" else "%.1fm".format(1 / d)

    private val wbNames = linkedMapOf(
        CaptureRequest.CONTROL_AWB_MODE_AUTO to "Tự động",
        CaptureRequest.CONTROL_AWB_MODE_INCANDESCENT to "Đèn sợi đốt",
        CaptureRequest.CONTROL_AWB_MODE_WARM_FLUORESCENT to "Đèn vàng",
        CaptureRequest.CONTROL_AWB_MODE_FLUORESCENT to "Huỳnh quang",
        CaptureRequest.CONTROL_AWB_MODE_DAYLIGHT to "Nắng",
        CaptureRequest.CONTROL_AWB_MODE_CLOUDY_DAYLIGHT to "Nhiều mây",
        CaptureRequest.CONTROL_AWB_MODE_SHADE to "Bóng râm"
    )
    private fun wbList() = wbNames.keys.filter { it in (cap?.awbModes ?: IntArray(0)) }

    private fun dials(c: CameraCaps) = Dial.entries.filter {
        when (it) {
            Dial.ISO, Dial.SHUTTER -> c.isoRange != null && c.exposureRange != null
            Dial.EV -> (c.evRange?.upper ?: 0) > 0
            Dial.FOCUS -> c.manualFocus
            Dial.WB -> wbList().size > 1
        }
    }

    private fun isAuto(d: Dial) = when (d) {
        Dial.ISO -> s.iso == null
        Dial.SHUTTER -> s.exposureNs == null
        Dial.EV -> s.ev == 0
        Dial.FOCUS -> s.focus == null
        Dial.WB -> s.awb == CaptureRequest.CONTROL_AWB_MODE_AUTO
    }

    private fun valueText(d: Dial): String = when (d) {
        Dial.ISO -> (s.iso ?: meter.first)?.toString() ?: "–"
        Dial.SHUTTER -> (s.exposureNs ?: meter.second)?.let(::shutterText) ?: "–"
        Dial.EV -> if (s.manualExposure) "–" else evText()
        Dial.FOCUS -> s.focus?.let(::focusText) ?: "AF"
        Dial.WB -> if (isAuto(d)) "Auto" else wbNames[s.awb] ?: "–"
    }

    // Thang log cho ISO và tốc độ để mỗi nấc kéo tương ứng một bước sáng.
    private fun logAt(p: Int, lo: Double, hi: Double) = lo * (hi / lo).pow(p / 1000.0)
    private fun logPos(v: Double, lo: Double, hi: Double) = (1000 * ln(v / lo) / ln(hi / lo)).roundToInt().coerceIn(0, 1000)
    private fun maxExposure(c: CameraCaps) = min(c.exposureRange!!.upper, 10_000_000_000L).toDouble()

    private fun dialChanged(p: Int) {
        val c = cap ?: return
        when (dial) {
            Dial.ISO -> apply(s.copy(iso = logAt(p, c.isoRange!!.lower.toDouble(), c.isoRange.upper.toDouble()).roundToInt()))
            Dial.SHUTTER -> apply(s.copy(exposureNs = logAt(p, c.exposureRange!!.lower.toDouble(), maxExposure(c)).toLong()))
            Dial.EV -> apply(s.copy(ev = c.evRange!!.lower + p))
            Dial.FOCUS -> apply(s.copy(focus = c.minFocus * (p / 1000f).pow(2)))
            Dial.WB -> apply(s.copy(awb = wbList()[p]))
            null -> Unit
        }
    }

    private fun openDial(d: Dial?) {
        dial = if (d == dial) null else d
        val c = cap ?: return
        dialPanel.visibility = if (dial == null) View.INVISIBLE else View.VISIBLE
        syncSeek(c)
        dialLabels()
    }

    private fun syncSeek(c: CameraCaps) {
        val (mx, pos) = when (dial) {
            Dial.ISO -> 1000 to logPos((s.iso ?: meter.first ?: 100).toDouble(), c.isoRange!!.lower.toDouble(), c.isoRange.upper.toDouble())
            Dial.SHUTTER -> 1000 to logPos((s.exposureNs ?: meter.second ?: 10_000_000L).toDouble(), c.exposureRange!!.lower.toDouble(), maxExposure(c))
            Dial.EV -> c.evRange!!.let { it.upper - it.lower to s.ev - it.lower }
            Dial.FOCUS -> 1000 to (1000 * ((s.focus ?: meter.third ?: 0f) / c.minFocus).coerceIn(0f, 1f).pow(0.5f)).roundToInt()
            Dial.WB -> wbList().let { it.size - 1 to max(0, it.indexOf(s.awb)) }
            null -> return
        }
        seek.max = mx
        seek.progress = pos
    }

    private fun resetDial() {
        when (dial) {
            Dial.ISO -> apply(s.copy(iso = null))
            Dial.SHUTTER -> apply(s.copy(exposureNs = null))
            Dial.EV -> apply(s.copy(ev = 0))
            Dial.FOCUS -> apply(s.copy(focus = null))
            Dial.WB -> apply(s.copy(awb = CaptureRequest.CONTROL_AWB_MODE_AUTO))
            null -> Unit
        }
        cap?.let(::syncSeek)
    }

    // ---- Giao diện -------------------------------------------------------------------------

    private fun text(t: String, sp: Float = 13f, onClick: (() -> Unit)? = null) = TextView(this).apply {
        text = t
        textSize = sp
        setTextColor(Ui.TEXT)
        gravity = Gravity.CENTER
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        if (onClick != null) {
            minHeight = dp(44)
            minWidth = dp(44)
            setPadding(dp(10), 0, dp(10), 0)
            setOnClickListener { onClick() }
        }
    }

    private fun row() = LinearLayout(this).apply { gravity = Gravity.CENTER }
    private fun lp(w: Int, h: Int, weight: Float = 0f) = LinearLayout.LayoutParams(w, h, weight)

    private fun layout(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Ui.INK)
            setOnApplyWindowInsetsListener { v, i ->
                @Suppress("DEPRECATION")
                v.setPadding(0, i.systemWindowInsetTop, 0, i.systemWindowInsetBottom)
                i
            }
        }
        // Hàng trên: tiện ích
        val top = row()
        bTorch = text("") { apply(s.copy(torch = !s.torch)); topLabels() }
        bTimer = text("") { timer = when (timer) { 0 -> 3; 3 -> 10; else -> 0 }; pref { putInt("timer", timer) }; topLabels() }
        bRatio = text("") { if (!busy) { wide = !wide; pref { putBoolean("wide", wide) }; topLabels(); if (ready) describe() } }
        bGrid = text("") { overlay.grid = !overlay.grid; pref { putBoolean("grid", overlay.grid) }; topLabels() }
        for (v in listOf(bTorch, bTimer, bRatio, bGrid)) top.addView(v, lp(0, dp(48), 1f))
        root.addView(top, lp(-1, dp(48)))

        // Khung ngắm 3:4
        val finder = object : FrameLayout(this) {
            override fun onMeasure(w: Int, h: Int) {
                val a = cap?.preview?.let { it.width.toFloat() / it.height } ?: (4f / 3)
                var pw = MeasureSpec.getSize(w)
                var ph = (pw * a).roundToInt()
                val mh = MeasureSpec.getSize(h)
                if (ph > mh) { ph = mh; pw = (ph / a).roundToInt() }
                super.onMeasure(MeasureSpec.makeMeasureSpec(pw, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(ph, MeasureSpec.EXACTLY))
            }
        }
        surface = SurfaceView(this).apply { holder.addCallback(this@MainActivity) }
        overlay = OverlayView(this)
        count = text("", 96f)
        finder.addView(surface)
        finder.addView(overlay)
        finder.addView(count, FrameLayout.LayoutParams(-1, -1))
        zoomRow = row()
        finder.addView(zoomRow, FrameLayout.LayoutParams(-2, dp(44), Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { bottomMargin = dp(6) })
        val pinch = ScaleGestureDetector(this, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(d: ScaleGestureDetector): Boolean {
                val c = cap ?: return false
                apply(s.copy(zoom = (s.zoom * d.scaleFactor).coerceIn(c.minZoom, c.maxZoom)))
                return true
            }
        })
        var multi = false
        overlay.setOnTouchListener { v, e ->
            pinch.onTouchEvent(e)
            if (e.actionMasked == MotionEvent.ACTION_DOWN) multi = false
            if (e.pointerCount > 1) multi = true
            if (e.actionMasked == MotionEvent.ACTION_UP && !multi && ready && !busy) {
                if (s.focus != null) apply(s.copy(focus = null))
                overlay.focusAt(e.x, e.y)
                engine.focusAt(e.x / v.width, e.y / v.height)
            }
            true
        }
        val holder = FrameLayout(this)
        holder.addView(finder, FrameLayout.LayoutParams(-1, -1, Gravity.CENTER))
        root.addView(holder, lp(-1, 0, 1f))

        status = text("Đang mở camera", 12f).apply { setTextColor(Ui.DIM); setPadding(dp(12), 0, dp(12), 0); maxLines = 2 }
        status.setOnClickListener { showReport() }
        root.addView(status, lp(-1, dp(36)))

        // Thanh chỉnh thông số
        dialPanel = row().apply { visibility = View.INVISIBLE; setPadding(dp(12), 0, dp(4), 0) }
        dialValue = text("", 13f)
        seek = SeekBar(this).apply {
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(b: SeekBar, p: Int, user: Boolean) { if (user) dialChanged(p) }
                override fun onStartTrackingTouch(b: SeekBar) = Unit
                override fun onStopTrackingTouch(b: SeekBar) = Unit
            })
        }
        dialPanel.addView(dialValue, lp(dp(84), -1))
        dialPanel.addView(seek, lp(0, dp(44), 1f))
        dialPanel.addView(text("AUTO") { resetDial() }.apply { setTextColor(Ui.AMBER) }, lp(-2, dp(44)))
        root.addView(dialPanel, lp(-1, dp(44)))
        dialRow = row()
        root.addView(dialRow, lp(-1, dp(52)))

        modeRow = row()
        root.addView(HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            isFillViewport = true
            addView(modeRow, FrameLayout.LayoutParams(-2, -1, Gravity.CENTER_HORIZONTAL))
        }, lp(-1, dp(44)))

        // Hàng chụp
        val bottom = row()
        fun slot(v: View, w: Int, h: Int) = FrameLayout(this).also {
            it.addView(v, FrameLayout.LayoutParams(w, h, Gravity.CENTER))
            bottom.addView(it, lp(0, -1, 1f))
        }
        thumb = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            background = round(Ui.PANEL, 12)
            clipToOutline = true
            contentDescription = "Xem ảnh vừa chụp"
            setOnClickListener { openLast() }
        }
        slot(thumb, dp(52), dp(52))
        shutter = ShutterView(this).apply { setOnClickListener { press() } }
        slot(shutter, dp(76), dp(76))
        bFlip = text("Đổi\ncamera", 12f) { flip() }.apply { background = round(Ui.PANEL, 26) }
        slot(bFlip, -2, dp(52))
        root.addView(bottom, lp(-1, dp(100)))
        return root
    }

    private fun pref(f: android.content.SharedPreferences.Editor.() -> Unit) = getPreferences(MODE_PRIVATE).edit().apply(f).apply()

    private fun round(color: Int, r: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(r).toFloat() }

    private fun refresh() {
        topLabels()
        val c = cap ?: return
        bFlip.visibility = if (cams.size > 1) View.VISIBLE else View.INVISIBLE
        modeRow.removeAllViews()
        for (m in c.modes) modeRow.addView(text(m.label) { setMode(m) }.apply {
            isSelected = m == mode
            setTextColor(if (m == mode) Ui.AMBER else Ui.DIM)
        }, lp(-2, -1))
        dialRow.removeAllViews()
        for (d in dials(c)) dialRow.addView(text("") { openDial(d) }.apply { tag = d; textSize = 12f; setPadding(0, 0, 0, 0) }, lp(0, -1, 1f))
        if (dial == null) dialPanel.visibility = View.INVISIBLE
        dialLabels()
        zoomChips()
        surface.requestLayout()
    }

    private fun topLabels() {
        fun set(v: TextView, t: String, on: Boolean) { v.text = t; v.setTextColor(if (on) Ui.AMBER else Ui.TEXT) }
        set(bTorch, if (s.torch) "Đèn bật" else "Đèn tắt", s.torch)
        bTorch.visibility = if (cap?.hasFlash == true) View.VISIBLE else View.INVISIBLE
        set(bTimer, if (timer == 0) "Hẹn giờ" else "Hẹn ${timer}s", timer > 0)
        set(bRatio, if (wide) "16:9" else "4:3", wide)
        // Ảnh lấy thẳng từ cảm biến được giữ nguyên bản, không cắt.
        val canCrop = mode == Mode.ULTRA && cap?.native8k == null
        bRatio.visibility = if (canCrop) View.VISIBLE else View.INVISIBLE
        set(bGrid, "Lưới", overlay.grid)
        overlay.wide = wide && canCrop
    }

    private fun dialLabels() {
        for (i in 0 until dialRow.childCount) {
            val v = dialRow.getChildAt(i) as TextView
            val d = v.tag as Dial
            val t = "${d.label}\n${valueText(d)}"
            if (v.text.toString() != t) v.text = t // gọi nhiều lần mỗi giây, tránh vẽ lại vô ích
            v.setTextColor(if (d == dial) Ui.AMBER else if (isAuto(d)) Ui.DIM else Ui.TEXT)
        }
        dial?.let { val t = valueText(it); if (dialValue.text.toString() != t) dialValue.text = t }
    }

    private fun zoomChips() {
        val c = cap ?: return
        val stops = (listOf(c.minZoom) + listOf(1f, 2f, 5f)).filter { it in c.minZoom..c.maxZoom }.distinct().sorted()
        val near = stops.lastOrNull { it <= s.zoom + 0.01f } ?: stops.firstOrNull()
        if (zoomRow.childCount != stops.size) {
            zoomRow.removeAllViews()
            for (z in stops) zoomRow.addView(text("", 13f) { apply(s.copy(zoom = z)) }.apply {
                tag = z
                background = round(0x80000000.toInt(), 22)
            }, lp(dp(52), dp(44)).apply { marginStart = dp(3); marginEnd = dp(3) })
        }
        zoomRow.visibility = if (stops.size > 1) View.VISIBLE else View.INVISIBLE
        for ((i, z) in stops.withIndex()) (zoomRow.getChildAt(i) as TextView).apply {
            setOnClickListener { this@MainActivity.apply(s.copy(zoom = z)) }
            val v = if (z == near) s.zoom else z
            text = "%.1f".format(v).removeSuffix(".0").removeSuffix(",0") + if (z == near) "×" else ""
            setTextColor(if (z == near) Ui.AMBER else Ui.TEXT)
        }
    }
}
