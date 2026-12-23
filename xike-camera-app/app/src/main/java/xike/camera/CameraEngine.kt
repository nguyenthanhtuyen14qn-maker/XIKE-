package xike.camera

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Rect
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureFailure
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.hardware.camera2.DngCreator
import android.hardware.camera2.TotalCaptureResult
import android.hardware.camera2.params.MeteringRectangle
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.media.Image
import android.media.ImageReader
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.util.Size
import android.view.Surface
import android.view.SurfaceHolder
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executor
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

enum class Mode(val label: String) {
    ULTRA("8K"), PHOTO("ẢNH"), RAW("RAW"), SENSOR("CẢM BIẾN GỐC")
}

/** Thông số chụp do người dùng chọn. null = tự động. Chỉ sửa trên luồng giao diện. */
data class Settings(
    val iso: Int? = null,
    val exposureNs: Long? = null,
    val ev: Int = 0,
    val focus: Float? = null, // đi-ốp, 0 = vô cực
    val awb: Int = CaptureRequest.CONTROL_AWB_MODE_AUTO,
    val zoom: Float = 1f,
    val torch: Boolean = false
) {
    val manualExposure get() = iso != null || exposureNs != null
}

/** Dữ liệu EXIF cần giữ lại cho ảnh do app tự nén. */
class ShotInfo(val iso: Int?, val exposureNs: Long?, val focalMm: Float?, val aperture: Float?, val rotation: Int)

sealed interface Shot {
    val info: ShotInfo
    class Jpeg(val bytes: ByteArray, val dng: ByteArray?, override val info: ShotInfo) : Shot
    class Single(val frame: Frame, override val info: ShotInfo) : Shot
}

/** Khả năng của một camera, đọc một lần khi mở. */
class CameraCaps(val id: String, val c: CameraCharacteristics) {
    private val map = c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)!!
    private val caps = c.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES) ?: IntArray(0)
    private fun has(cap: Int) = caps.contains(cap)

    val active: Rect = c.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE)!!
    val sensorRotation = c.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90
    val front = c.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_FRONT
    val hasFlash = c.get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
    private val aeModes = c.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_MODES) ?: IntArray(0)
    private val manualSensor = has(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_MANUAL_SENSOR) &&
        aeModes.contains(CaptureRequest.CONTROL_AE_MODE_OFF)
    val isoRange = if (manualSensor) c.get(CameraCharacteristics.SENSOR_INFO_SENSITIVITY_RANGE) else null
    val exposureRange = if (manualSensor) c.get(CameraCharacteristics.SENSOR_INFO_EXPOSURE_TIME_RANGE) else null
    val evRange = c.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_RANGE)
    val evStep = c.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_STEP)?.toFloat() ?: 0f
    val afModes = c.get(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES) ?: IntArray(0)
    val minFocus = c.get(CameraCharacteristics.LENS_INFO_MINIMUM_FOCUS_DISTANCE) ?: 0f
    val manualFocus = minFocus > 0f && afModes.contains(CaptureRequest.CONTROL_AF_MODE_OFF)
    val awbModes = c.get(CameraCharacteristics.CONTROL_AWB_AVAILABLE_MODES) ?: IntArray(0)
    val edgeModes = c.get(CameraCharacteristics.EDGE_AVAILABLE_EDGE_MODES) ?: IntArray(0)
    val nrModes = c.get(CameraCharacteristics.NOISE_REDUCTION_AVAILABLE_NOISE_REDUCTION_MODES) ?: IntArray(0)
    val aeLock = c.get(CameraCharacteristics.CONTROL_AE_LOCK_AVAILABLE) == true
    val awbLock = c.get(CameraCharacteristics.CONTROL_AWB_LOCK_AVAILABLE) == true
    val afRegions = (c.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AF) ?: 0) > 0
    val aeRegions = (c.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AE) ?: 0) > 0

    private val zoomRatio = if (Build.VERSION.SDK_INT >= 30) c.get(CameraCharacteristics.CONTROL_ZOOM_RATIO_RANGE) else null
    val usesZoomRatio get() = zoomRatio != null
    val minZoom = zoomRatio?.lower ?: 1f
    val maxZoom = min(10f, zoomRatio?.upper ?: c.get(CameraCharacteristics.SCALER_AVAILABLE_MAX_DIGITAL_ZOOM) ?: 1f)

    /** Luồng thu nhỏ có tỉ lệ khác cảm biến sẽ bị cắt; ưu tiên đúng tỉ lệ cảm biến. */
    private val aspect = active.width().toFloat() / active.height()
    private fun Size.area() = width.toLong() * height
    private fun Size.matches() = abs(width.toFloat() / height - aspect) < 0.03f
    private fun best(s: Collection<Size>) = s.filter { it.matches() }.maxByOrNull { it.area() } ?: s.maxByOrNull { it.area() }

    val jpeg: Size = best(map.getOutputSizes(ImageFormat.JPEG).toList())!!
    val preview: Size = best(map.getOutputSizes(SurfaceHolder::class.java).filter {
        it.width <= 1920 && it.height <= 1440
    }) ?: Size(640, 480)

    /** Khung YUV để phóng lên 8K: tối đa 26 MP cho vừa bộ nhớ. null nếu nhỏ hơn hẳn ảnh JPEG. */
    val yuv: Size? = best(map.getOutputSizes(ImageFormat.YUV_420_888).orEmpty().filter {
        it.area() <= 26_000_000 && it.width % 2 == 0 && it.height % 2 == 0
    })?.takeIf { it.area() >= min(jpeg.area(), 26_000_000L) * 0.6 }

    val raw: Size? = if (has(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_RAW))
        map.getOutputSizes(ImageFormat.RAW_SENSOR)?.maxByOrNull { it.area() } else null

    /** Một cỡ JPEG; [maxMode] = cần bật chế độ độ phân giải tối đa của cảm biến Quad/Nona-Bayer. */
    class Native(val size: Size, val maxMode: Boolean)

    private val natives: List<Native> = buildList {
        map.getOutputSizes(ImageFormat.JPEG).forEach { add(Native(it, false)) }
        map.getHighResolutionOutputSizes(ImageFormat.JPEG)?.forEach { add(Native(it, false)) }
        if (Build.VERSION.SDK_INT >= 31 &&
            has(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_ULTRA_HIGH_RESOLUTION_SENSOR)
        ) c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP_MAXIMUM_RESOLUTION)?.let { m ->
            m.getOutputSizes(ImageFormat.JPEG)?.forEach { add(Native(it, true)) }
            m.getHighResolutionOutputSizes(ImageFormat.JPEG)?.forEach { add(Native(it, true)) }
        }
    }

    /** Cỡ nhỏ nhất đạt 8K (rộng từ 7680, từ 33 MP) mà máy chụp thẳng được. null = phải phóng lên 8K. */
    val native8k: Native? = natives.filter { it.size.width >= 7680 && it.size.area() >= 7680L * 4320 }
        .let { l -> l.filter { it.size.matches() }.ifEmpty { l } }.minByOrNull { it.size.area() }

    /** Cỡ lớn nhất cảm biến cho phép, chỉ có ý nghĩa khi hơn hẳn các chế độ còn lại. */
    val full: Native? = natives.maxByOrNull { it.size.area() }
        ?.takeIf { it.size.area() > max(jpeg.area(), native8k?.size?.area() ?: 0) * 1.2 }

    val modes = Mode.entries.filter { it != Mode.RAW || raw != null }.filter { it != Mode.SENSOR || full != null }

    companion object {
        /** Mọi mã camera đọc được: có trong danh sách, là ống kính vật lý, hoặc bị hãng ẩn. */
        private fun ids(m: CameraManager): List<String> {
            val listed = m.cameraIdList.toList()
            val physical = listed.flatMap { id ->
                runCatching { m.getCameraCharacteristics(id).physicalCameraIds.toList() }.getOrDefault(emptyList())
            }
            return (listed + physical + (0..9).map { "$it" }).distinct()
        }

        /** Camera sau mặc định, các camera sau khác chụp được 8K gốc, rồi camera trước. */
        fun load(m: CameraManager): List<CameraCaps> {
            val all = ids(m).mapNotNull { id ->
                runCatching {
                    val c = m.getCameraCharacteristics(id)
                    val caps = c.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES) ?: IntArray(0)
                    if (CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_BACKWARD_COMPATIBLE in caps) CameraCaps(id, c) else null
                }.onFailure { Log.w("XiKeCamera", "Bỏ qua camera $id: $it") }.getOrNull()
            }
            val back = all.firstOrNull { !it.front }
            // Ống kính không nằm trong danh sách thường không mở riêng được, nên xếp sau.
            val listed = m.cameraIdList
            val extra = all.filter { !it.front && it !== back && it.native8k != null }.sortedBy { it.id !in listed }
            return listOfNotNull(back) + extra + listOfNotNull(all.firstOrNull { it.front })
        }

        /** Bảng thông số để biết hãng mở những độ phân giải nào cho app ngoài. */
        fun report(m: CameraManager): String = buildString {
            append("${Build.MANUFACTURER} ${Build.MODEL} · Android ${Build.VERSION.RELEASE}\n")
            val listed = m.cameraIdList
            for (id in ids(m)) runCatching {
                val c = m.getCameraCharacteristics(id)
                val caps = c.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES) ?: IntArray(0)
                val front = c.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_FRONT
                val focal = c.get(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS)?.joinToString("/")
                append("\nCamera $id${if (id in listed) "" else " (ẩn)"} · ${if (front) "trước" else "sau"} · $focal mm\n")
                c.physicalCameraIds.takeIf { it.isNotEmpty() }?.let { append("  gồm: ${it.joinToString()}\n") }
                fun line(name: String, s: List<Size>) {
                    s.maxByOrNull { it.width.toLong() * it.height }?.let {
                        append("  $name: ${it.width}×${it.height} (%.0f MP)\n".format(it.width.toLong() * it.height / 1e6))
                    }
                }
                val formats = listOf("JPEG" to ImageFormat.JPEG, "YUV" to ImageFormat.YUV_420_888, "RAW" to ImageFormat.RAW_SENSOR)
                fun sizes(t: String, map: android.hardware.camera2.params.StreamConfigurationMap?) {
                    if (map == null) return
                    for ((n, f) in formats) line("$n$t", map.getOutputSizes(f).orEmpty().toList() +
                        map.getHighResolutionOutputSizes(f).orEmpty())
                }
                sizes("", c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP))
                if (Build.VERSION.SDK_INT >= 31) {
                    sizes(" tối đa", c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP_MAXIMUM_RESOLUTION))
                    c.get(CameraCharacteristics.SENSOR_INFO_PIXEL_ARRAY_SIZE_MAXIMUM_RESOLUTION)?.let { append("  cảm biến tối đa: $it\n") }
                }
                append("  tính năng: ${caps.sorted().joinToString()}\n")
            }
        }
    }
}

/**
 * Bọc Camera2. Mọi thao tác camera chạy trên một luồng riêng; mọi callback cũng được gọi trên luồng đó.
 */
class CameraEngine(context: Context, private val listener: Listener) {
    interface Listener {
        fun onReady()
        fun onError(message: String)
        fun onMeter(iso: Int?, exposureNs: Long?, focus: Float?)
        fun onFocus(ok: Boolean)
    }

    private val manager = context.getSystemService(CameraManager::class.java)!!
    private val thread = HandlerThread("camera").apply { start() }
    private val h = Handler(thread.looper)
    private val exec = Executor { r -> h.post(r) }

    private var device: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var caps: CameraCaps? = null
    private var mode = Mode.ULTRA
    private var preview: Surface? = null
    private var main: ImageReader? = null
    private var rawReader: ImageReader? = null
    private var set = Settings()
    private var touch: MeteringRectangle? = null
    private var lastResult: CaptureResult? = null
    private var shooting = false
    private var active: Capture? = null
    private var native: CameraCaps.Native? = null // cỡ lấy thẳng từ cảm biến
    private var upscale = false // phóng một khung lên 8K
    private var frameAsJpeg = false
    private var generation = 0 // vô hiệu callback của phiên cũ
    private var focusWait: ((Boolean) -> Unit)? = null
    private var focusFrame = Long.MAX_VALUE

    fun open(caps: CameraCaps, mode: Mode, preview: Surface, s: Settings) = h.post { openNow(caps, mode, preview, s) }
    fun close() = h.post { closeNow() }
    fun release() { h.post { closeNow(); thread.quitSafely() } }

    fun update(s: Settings) = h.post {
        if (s.focus != set.focus) touch = null
        set = s
        repeat()
    }

    @SuppressLint("MissingPermission") // quyền được kiểm tra trước khi gọi
    private fun openNow(cp: CameraCaps, md: Mode, surface: Surface, s: Settings) {
        closeNow()
        val gen = ++generation
        caps = cp; mode = md; preview = surface; set = s
        native = when (md) { Mode.ULTRA -> cp.native8k; Mode.SENSOR -> cp.full; else -> null }
        upscale = md == Mode.ULTRA && native == null
        frameAsJpeg = cp.yuv == null
        try {
            manager.openCamera(cp.id, object : CameraDevice.StateCallback() {
                override fun onOpened(d: CameraDevice) {
                    if (gen != generation) { d.close(); return }
                    device = d
                    guarded { createSession(gen) }
                }
                override fun onDisconnected(d: CameraDevice) {
                    d.close()
                    if (gen == generation) { closeNow(); listener.onError("Camera đang được ứng dụng khác sử dụng") }
                }
                override fun onError(d: CameraDevice, error: Int) {
                    d.close()
                    if (gen == generation) { closeNow(); listener.onError("Camera báo lỗi (mã $error)") }
                }
            }, h)
        } catch (e: Exception) {
            Log.e(TAG, "open", e)
            listener.onError("Không mở được camera: ${e.message}")
        }
    }

    private fun closeNow() {
        generation++
        // Lần chụp dở dang phải được trả lời, nếu không giao diện sẽ kẹt ở trạng thái đang chụp.
        focusWait?.let { focusWait = null; it(false) }
        active?.abort()
        shooting = false
        touch = null
        lastResult = null
        runCatching { session?.close() }
        runCatching { device?.close() }
        main?.close(); rawReader?.close()
        session = null; device = null; main = null; rawReader = null
    }

    private fun guarded(block: () -> Unit) {
        try { block() } catch (e: Exception) {
            Log.e(TAG, "camera", e)
            shooting = false
            listener.onError("Lỗi camera: ${e.message}")
        }
    }

    private fun createSession(gen: Int) {
        val d = device ?: return
        val cp = caps!!
        main?.close(); rawReader?.close(); rawReader = null
        val pixelMode = native?.maxMode == true
        main = when {
            native != null -> reader(native!!.size, ImageFormat.JPEG, 1)
            upscale && !frameAsJpeg -> reader(cp.yuv!!, ImageFormat.YUV_420_888, 2)
            else -> reader(cp.jpeg, ImageFormat.JPEG, 2)
        }
        if (mode == Mode.RAW) rawReader = reader(cp.raw!!, ImageFormat.RAW_SENSOR, 2)
        val outs = arrayListOf(OutputConfiguration(preview!!), OutputConfiguration(main!!.surface).also {
            if (pixelMode && Build.VERSION.SDK_INT >= 31) {
                it.addSensorPixelModeUsed(CaptureRequest.SENSOR_PIXEL_MODE_MAXIMUM_RESOLUTION)
            }
        })
        rawReader?.let { outs.add(OutputConfiguration(it.surface)) }
        d.createCaptureSession(SessionConfiguration(SessionConfiguration.SESSION_REGULAR, outs, exec,
            object : CameraCaptureSession.StateCallback() {
                override fun onConfigured(s: CameraCaptureSession) {
                    if (gen != generation) return
                    session = s
                    repeat()
                    listener.onReady()
                }
                override fun onConfigureFailed(s: CameraCaptureSession) {
                    if (gen != generation) return
                    if (mode == Mode.ULTRA && native != null) {
                        // Máy khai báo có cỡ 8K nhưng không mở được: chụp cỡ thường rồi phóng.
                        native = null
                        upscale = true
                        guarded { createSession(gen) }
                    } else if (upscale && !frameAsJpeg) {
                        // Máy đời thấp không cho YUV cỡ lớn kèm xem trước.
                        frameAsJpeg = true
                        guarded { createSession(gen) }
                    } else listener.onError("Máy không hỗ trợ chế độ ${mode.label}")
                }
            }))
    }

    private fun reader(s: Size, format: Int, max: Int) = ImageReader.newInstance(s.width, s.height, format, max)

    // ---- Dựng yêu cầu chụp -----------------------------------------------------------------

    private fun build(template: Int, still: Boolean): CaptureRequest.Builder {
        val cp = caps!!
        val b = device!!.createCaptureRequest(template)
        b.set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO)
        if (set.manualExposure && cp.isoRange != null && cp.exposureRange != null) {
            val (iso, exp) = manualPair()
            b.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_OFF)
            if (still || exp <= PREVIEW_MAX_NS) {
                b.set(CaptureRequest.SENSOR_SENSITIVITY, iso)
                b.set(CaptureRequest.SENSOR_EXPOSURE_TIME, exp)
            } else {
                // Phơi sáng dài: xem trước dùng tốc độ nhanh hơn và bù ISO để hình không bị giật.
                val comp = (iso.toDouble() * exp / PREVIEW_MAX_NS).coerceAtMost(cp.isoRange.upper.toDouble()).toInt()
                b.set(CaptureRequest.SENSOR_SENSITIVITY, comp)
                b.set(CaptureRequest.SENSOR_EXPOSURE_TIME, PREVIEW_MAX_NS)
            }
        } else {
            b.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON)
            cp.evRange?.let { b.set(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION, set.ev.coerceIn(it.lower, it.upper)) }
        }
        if (cp.hasFlash) b.set(CaptureRequest.FLASH_MODE,
            if (set.torch) CaptureRequest.FLASH_MODE_TORCH else CaptureRequest.FLASH_MODE_OFF)
        if (set.awb in cp.awbModes) b.set(CaptureRequest.CONTROL_AWB_MODE, set.awb)

        val f = set.focus
        if (f != null && cp.manualFocus) {
            b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_OFF)
            b.set(CaptureRequest.LENS_FOCUS_DISTANCE, f)
        } else {
            val want = if (touch != null) CaptureRequest.CONTROL_AF_MODE_AUTO else CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE
            listOf(want, CaptureRequest.CONTROL_AF_MODE_AUTO).firstOrNull { it in cp.afModes }
                ?.let { b.set(CaptureRequest.CONTROL_AF_MODE, it) }
        }
        touch?.let {
            if (cp.afRegions) b.set(CaptureRequest.CONTROL_AF_REGIONS, arrayOf(it))
            if (cp.aeRegions) b.set(CaptureRequest.CONTROL_AE_REGIONS, arrayOf(it))
        }
        val z = set.zoom.coerceIn(cp.minZoom, cp.maxZoom)
        if (cp.usesZoomRatio && Build.VERSION.SDK_INT >= 30) {
            b.set(CaptureRequest.CONTROL_ZOOM_RATIO, z)
        } else if (z > 1f) {
            val w = (cp.active.width() / z).toInt()
            val hh = (cp.active.height() / z).toInt()
            val x = (cp.active.width() - w) / 2
            val y = (cp.active.height() - hh) / 2
            b.set(CaptureRequest.SCALER_CROP_REGION, Rect(x, y, x + w, y + hh))
        }
        return b
    }

    /** Khi chỉ chỉnh một trong hai, giá trị còn lại lấy theo đo sáng tự động gần nhất. */
    private fun manualPair(): Pair<Int, Long> {
        val cp = caps!!
        val iso = set.iso ?: meteredIso
        val exp = set.exposureNs ?: meteredExp
        return iso.coerceIn(cp.isoRange!!.lower, cp.isoRange.upper) to exp.coerceIn(cp.exposureRange!!.lower, cp.exposureRange.upper)
    }

    private var meteredIso = 100
    private var meteredExp = 16_666_667L

    private fun repeat() {
        val s = session ?: return
        if (shooting) return
        guarded {
            val b = build(CameraDevice.TEMPLATE_PREVIEW, false)
            b.addTarget(preview!!)
            s.setRepeatingRequest(b.build(), previewCallback, h)
        }
    }

    private var tick = 0
    private val previewCallback = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, t: TotalCaptureResult) {
            if (s !== session) return
            lastResult = t
            if (r.get(CaptureRequest.CONTROL_AE_MODE) != CaptureRequest.CONTROL_AE_MODE_OFF) {
                t.get(CaptureResult.SENSOR_SENSITIVITY)?.let { meteredIso = it }
                t.get(CaptureResult.SENSOR_EXPOSURE_TIME)?.let { meteredExp = it }
            }
            if (tick++ % 8 == 0) listener.onMeter(t.get(CaptureResult.SENSOR_SENSITIVITY),
                t.get(CaptureResult.SENSOR_EXPOSURE_TIME), t.get(CaptureResult.LENS_FOCUS_DISTANCE))
            val af = t.get(CaptureResult.CONTROL_AF_STATE)
            // Bỏ qua kết quả của các khung trước lệnh lấy nét, chúng còn mang trạng thái cũ.
            if (t.frameNumber < focusFrame) return
            if (af == CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED || af == CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED) {
                focusWait?.let { focusWait = null; it(af == CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED) }
            }
        }
    }

    // ---- Lấy nét ---------------------------------------------------------------------------

    /** Chạm lấy nét và đo sáng. (nx, ny) là toạ độ 0..1 trên khung xem trước dọc. */
    fun focusAt(nx: Float, ny: Float) = h.post {
        val cp = caps ?: return@post
        if (session == null || shooting) return@post
        // Đổi từ toạ độ màn hình dọc sang toạ độ cảm biến.
        val x = if (cp.front) 1 - nx else nx
        val (sx, sy) = when (cp.sensorRotation) {
            90 -> ny to 1 - x
            270 -> 1 - ny to x
            180 -> 1 - x to 1 - ny
            else -> x to ny
        }
        // Với zoom ratio, toạ độ đã tính theo vùng đang hiển thị; với crop region thì phải tự quy đổi.
        val z = if (cp.usesZoomRatio) 1f else set.zoom.coerceIn(1f, cp.maxZoom)
        val cx = ((sx - 0.5f) / z + 0.5f) * cp.active.width()
        val cy = ((sy - 0.5f) / z + 0.5f) * cp.active.height()
        val r = (cp.active.width() * 0.05f / z).toInt()
        val left = (cx - r).toInt().coerceIn(0, cp.active.width() - 2 * r)
        val top = (cy - r).toInt().coerceIn(0, cp.active.height() - 2 * r)
        touch = MeteringRectangle(left, top, 2 * r, 2 * r, MeteringRectangle.METERING_WEIGHT_MAX)
        focusFrame = Long.MAX_VALUE
        trigger(CaptureRequest.CONTROL_AF_TRIGGER_CANCEL)
        repeat()
        lockFocus { listener.onFocus(it) }
    }

    fun resetFocus() = h.post {
        if (touch == null) return@post
        touch = null
        trigger(CaptureRequest.CONTROL_AF_TRIGGER_CANCEL)
        repeat()
    }

    private fun trigger(t: Int) {
        val s = session ?: return
        guarded {
            val b = build(CameraDevice.TEMPLATE_PREVIEW, false)
            b.addTarget(preview!!)
            b.set(CaptureRequest.CONTROL_AF_TRIGGER, t)
            s.capture(b.build(), object : CameraCaptureSession.CaptureCallback() {
                override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, res: TotalCaptureResult) {
                    if (t == CaptureRequest.CONTROL_AF_TRIGGER_START) focusFrame = res.frameNumber
                }
            }, h)
        }
    }

    /** Khoá nét rồi gọi [then]; sau 1,2 giây không khoá được thì vẫn đi tiếp. */
    private fun lockFocus(then: (Boolean) -> Unit) {
        val cp = caps!!
        val auto = cp.afModes.any { it == CaptureRequest.CONTROL_AF_MODE_AUTO || it == CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE }
        if (!auto || (set.focus != null && cp.manualFocus)) { then(true); return }
        if (touch != null && focusWait == null &&
            lastResult?.get(CaptureResult.CONTROL_AF_STATE) == CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED &&
            (lastResult?.frameNumber ?: 0) >= focusFrame
        ) { then(true); return } // đã khoá đúng điểm chạm, không quét lại
        focusWait?.invoke(false)
        focusWait = then
        focusFrame = Long.MAX_VALUE
        val gen = generation
        trigger(CaptureRequest.CONTROL_AF_TRIGGER_START)
        h.postDelayed({
            if (gen == generation && focusWait === then) { focusWait = null; then(false) }
        }, 1200)
    }

    // ---- Chụp ------------------------------------------------------------------------------

    /** Chụp đúng một ảnh. [rotation]: góc xoay cần ghi vào ảnh. Gọi [done] đúng một lần. */
    fun shoot(rotation: Int, done: (Result<Shot>) -> Unit) = h.post {
        if (session == null || shooting) { done(Result.failure(IllegalStateException("Camera chưa sẵn sàng"))); return@post }
        val gen = generation
        lockFocus {
            if (gen != generation || session == null) {
                done(Result.failure(IllegalStateException("Camera đã đóng")))
            } else {
                shooting = true
                Capture(gen, rotation, done).also { active = it }.start()
            }
        }
    }

    /** Một lần bấm máy: đợi đủ ảnh và kết quả rồi trả về, hoặc báo lỗi khi quá hạn. */
    private inner class Capture(val gen: Int, val rotation: Int, val done: (Result<Shot>) -> Unit) {
        private var frame: Frame? = null
        private var jpeg: ByteArray? = null
        private var raw: Image? = null
        private var result: TotalCaptureResult? = null
        private var finished = false
        private val timeout = Runnable { if (frame != null) complete() else fail("Quá thời gian chờ camera") }

        fun abort() { if (frame != null) complete() else fail("Camera đã đóng") }

        fun start() = try {
            val cp = caps!!
            val s = session!!
            main!!.setOnImageAvailableListener({ r -> guard { r.acquireNextImage()?.use { onMain(it) } } }, h)
            rawReader?.setOnImageAvailableListener({ r -> guard { raw?.close(); raw = r.acquireNextImage(); check() } }, h)
            val b = build(CameraDevice.TEMPLATE_STILL_CAPTURE, true)
            b.addTarget(main!!.surface)
            rawReader?.let { b.addTarget(it.surface) }
            // Ảnh phóng 8K do app tự nén nên hướng được ghi vào EXIF sau.
            b.set(CaptureRequest.JPEG_ORIENTATION, if (upscale) 0 else rotation)
            b.set(CaptureRequest.JPEG_QUALITY, 98.toByte())
            if (CaptureRequest.EDGE_MODE_HIGH_QUALITY in cp.edgeModes) b.set(CaptureRequest.EDGE_MODE, CaptureRequest.EDGE_MODE_HIGH_QUALITY)
            if (CaptureRequest.NOISE_REDUCTION_MODE_HIGH_QUALITY in cp.nrModes) {
                b.set(CaptureRequest.NOISE_REDUCTION_MODE, CaptureRequest.NOISE_REDUCTION_MODE_HIGH_QUALITY)
            }
            if (native?.maxMode == true && Build.VERSION.SDK_INT >= 31) {
                b.set(CaptureRequest.SENSOR_PIXEL_MODE, CaptureRequest.SENSOR_PIXEL_MODE_MAXIMUM_RESOLUTION)
                // Toạ độ vùng đo thuộc hệ của chế độ thường nên không dùng được ở đây.
                b.set(CaptureRequest.CONTROL_AF_REGIONS, null)
                b.set(CaptureRequest.CONTROL_AE_REGIONS, null)
            }
            val expMs = (if (set.manualExposure) manualPair().second else meteredExp) / 1_000_000
            h.postDelayed(timeout, 15_000 + expMs * 2)
            s.stopRepeating()
            s.capture(b.build(), callback, h)
        } catch (e: Exception) {
            Log.e(TAG, "shoot", e)
            fail(e.message ?: "Không chụp được")
        }

        private val callback = object : CameraCaptureSession.CaptureCallback() {
            override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, t: TotalCaptureResult) {
                result = t
                check()
            }
            override fun onCaptureFailed(s: CameraCaptureSession, r: CaptureRequest, f: CaptureFailure) {
                if (!finished) fail("Camera không trả về ảnh")
            }
        }

        private fun guard(block: () -> Unit) {
            if (finished || gen != generation) return
            try { block() } catch (e: Exception) {
                Log.e(TAG, "image", e)
                fail(e.message ?: "Lỗi đọc ảnh")
            } catch (e: OutOfMemoryError) {
                fail("Không đủ bộ nhớ")
            }
        }

        private fun onMain(img: Image) {
            if (img.format == ImageFormat.YUV_420_888) frame = yuvFrame(img)
            else {
                val buf = img.planes[0].buffer
                val bytes = ByteArray(buf.remaining()).also { buf.get(it) }
                if (upscale) frame = jpegFrame(bytes) else jpeg = bytes
            }
            check()
        }

        private fun check() {
            if (finished) return
            val image = if (upscale) frame != null else jpeg != null && (mode != Mode.RAW || raw != null)
            if (image && result != null) complete()
        }

        private fun complete() {
            if (finished) return
            try {
                val r: CaptureResult? = result ?: lastResult
                val info = ShotInfo(r?.get(CaptureResult.SENSOR_SENSITIVITY), r?.get(CaptureResult.SENSOR_EXPOSURE_TIME),
                    r?.get(CaptureResult.LENS_FOCAL_LENGTH), r?.get(CaptureResult.LENS_APERTURE), rotation)
                val shot = if (upscale) Shot.Single(frame!!, info) else {
                    val dng = raw?.let { img ->
                        ByteArrayOutputStream(img.planes[0].buffer.remaining() + 1_000_000).also { o ->
                            DngCreator(caps!!.c, result!!).use { it.setOrientation(exifOrientation(rotation)).writeImage(o, img) }
                        }.toByteArray()
                    }
                    Shot.Jpeg(jpeg!!, dng, info)
                }
                finish(Result.success(shot))
            } catch (e: Exception) {
                Log.e(TAG, "complete", e)
                fail(e.message ?: "Lỗi xử lý ảnh")
            } catch (e: OutOfMemoryError) {
                fail("Không đủ bộ nhớ")
            }
        }

        private fun fail(m: String) = finish(Result.failure(IllegalStateException(m)))

        private fun finish(r: Result<Shot>) {
            if (finished) return
            finished = true
            active = null
            h.removeCallbacks(timeout)
            raw?.close()
            if (gen == generation) {
                main?.setOnImageAvailableListener({ it.acquireLatestImage()?.close() }, h)
                rawReader?.setOnImageAvailableListener({ it.acquireLatestImage()?.close() }, h)
                shooting = false
                if (touch == null) trigger(CaptureRequest.CONTROL_AF_TRIGGER_CANCEL)
                repeat()
            }
            done(r)
        }
    }

    companion object {
        private const val TAG = "XiKeCamera"
        private const val PREVIEW_MAX_NS = 100_000_000L

        fun exifOrientation(rotation: Int) = when (rotation) { 90 -> 6; 180 -> 3; 270 -> 8; else -> 1 }

        private fun yuvFrame(img: Image): Frame {
            val w = img.width
            val h = img.height
            fun plane(i: Int, pw: Int, ph: Int): ByteArray {
                val p = img.planes[i]
                val buf = p.buffer.duplicate()
                val out = ByteArray(pw * ph)
                if (p.pixelStride == 1) {
                    for (y in 0 until ph) { buf.position(y * p.rowStride); buf.get(out, y * pw, pw) }
                } else {
                    val row = ByteArray((pw - 1) * p.pixelStride + 1)
                    for (y in 0 until ph) {
                        buf.position(y * p.rowStride)
                        buf.get(row)
                        var s = 0
                        for (x in 0 until pw) { out[y * pw + x] = row[s]; s += p.pixelStride }
                    }
                }
                return out
            }
            return Frame(w, h, plane(0, w, h), plane(1, w / 2, h / 2), plane(2, w / 2, h / 2))
        }

        private fun jpegFrame(bytes: ByteArray): Frame {
            val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
            val opt = BitmapFactory.Options()
            while (o.outWidth.toLong() * o.outHeight / opt.inSampleSize.let { max(1, it) * max(1, it) } > 26_000_000) {
                opt.inSampleSize = max(1, opt.inSampleSize) * 2
            }
            val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opt) ?: error("Không đọc được JPEG")
            val w = bmp.width and 1.inv()
            val h = bmp.height and 1.inv()
            val y = ByteArray(w * h)
            val cb = ByteArray(w * h / 4)
            val cr = ByteArray(w * h / 4)
            val px = IntArray(w * 2)
            for (j in 0 until h step 2) {
                bmp.getPixels(px, 0, w, 0, j, w, 2)
                for (i in 0 until w step 2) {
                    var r = 0; var g = 0; var b = 0
                    for (k in 0 until 4) {
                        val a = i + (k and 1)
                        val row = k shr 1
                        val p = px[row * w + a]
                        val pr = p shr 16 and 255
                        val pg = p shr 8 and 255
                        val pb = p and 255
                        y[(j + row) * w + a] = ((19595 * pr + 38470 * pg + 7471 * pb + 32768) shr 16).toByte()
                        r += pr; g += pg; b += pb
                    }
                    val c = j / 2 * (w / 2) + i / 2
                    cb[c] = (128 + (-0.168736f * r - 0.331264f * g + 0.5f * b) / 4).toInt().coerceIn(0, 255).toByte()
                    cr[c] = (128 + (0.5f * r - 0.418688f * g - 0.081312f * b) / 4).toInt().coerceIn(0, 255).toByte()
                }
            }
            bmp.recycle()
            return Frame(w, h, y, cb, cr)
        }
    }
}
