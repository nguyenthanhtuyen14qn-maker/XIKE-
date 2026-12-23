package xike.camera

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import java.io.File
import java.io.InputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Ghép và lưu ảnh vào thư viện (DCIM/XiKeCamera). Gọi trên luồng nền. */
class PhotoStore(private val ctx: Context) {
    class Saved(val uri: Uri, val w: Int, val h: Int, val note: String)

    fun save(shot: Shot, wide: Boolean, progress: (Float) -> Unit): Saved {
        val now = Date()
        val name = "XIKE_" + SimpleDateFormat("yyyyMMdd_HHmmss_SSS", Locale.US).format(now)
        return when (shot) {
            is Shot.Jpeg -> {
                shot.dng?.let { insert("$name.dng", "image/x-adobe-dng", it.inputStream()) }
                val uri = insert("$name.jpg", "image/jpeg", shot.bytes.inputStream())
                val o = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
                android.graphics.BitmapFactory.decodeByteArray(shot.bytes, 0, shot.bytes.size, o)
                Saved(uri, o.outWidth, o.outHeight, if (shot.dng != null) "JPEG + DNG" else "JPEG")
            }
            is Shot.Burst -> burst(shot, wide, name, now, progress)
        }
    }

    private fun burst(shot: Shot.Burst, wide: Boolean, name: String, now: Date, progress: (Float) -> Unit): Saved {
        var frames = shot.frames
        while (true) {
            try {
                return fuse(frames, shot.info, wide, name, now, progress)
            } catch (e: OutOfMemoryError) {
                // Thiếu bộ nhớ: bớt khung rồi thử lại, còn hơn mất ảnh.
                if (frames.size == 1) throw IllegalStateException("Không đủ bộ nhớ để tạo ảnh 8K. Hãy đóng bớt ứng dụng.")
                frames = frames.take(frames.size / 2)
            }
        }
    }

    private fun fuse(frames: List<Frame>, info: ShotInfo, wide: Boolean, name: String, now: Date, progress: (Float) -> Unit): Saved {
        val f = frames[0]
        val (crop, size) = Fusion.plan8k(f.w, f.h, wide)
        val bmp = Bitmap.createBitmap(size[0], size[1], Bitmap.Config.ARGB_8888)
        val tmp = File(ctx.cacheDir, "$name.jpg")
        try {
            bmp.setHasAlpha(false)
            val st = Fusion.fuse(frames, crop, size[0], size[1], progress = { progress(it * 0.9f) }) { row, n, px ->
                synchronized(bmp) { bmp.setPixels(px, 0, size[0], 0, row, size[0], n) }
            }
            tmp.outputStream().buffered(1 shl 16).use {
                check(bmp.compress(Bitmap.CompressFormat.JPEG, 95, it)) { "Không nén được ảnh" }
            }
            exif(tmp, info, now)
            val uri = tmp.inputStream().use { insert("$name.jpg", "image/jpeg", it) }
            progress(1f)
            return Saved(uri, size[0], size[1], "ghép ${frames.size} khung, hiệu dụng %.1f".format(st.used))
        } finally {
            bmp.recycle()
            tmp.delete()
        }
    }

    private fun exif(file: File, i: ShotInfo, now: Date) {
        val e = ExifInterface(file)
        val t = SimpleDateFormat("yyyy:MM:dd HH:mm:ss", Locale.US).format(now)
        e.setAttribute(ExifInterface.TAG_ORIENTATION, CameraEngine.exifOrientation(i.rotation).toString())
        e.setAttribute(ExifInterface.TAG_DATETIME, t)
        e.setAttribute(ExifInterface.TAG_DATETIME_ORIGINAL, t)
        e.setAttribute(ExifInterface.TAG_MAKE, Build.MANUFACTURER)
        e.setAttribute(ExifInterface.TAG_MODEL, Build.MODEL)
        e.setAttribute(ExifInterface.TAG_SOFTWARE, "XI KE Camera")
        i.iso?.let { e.setAttribute(ExifInterface.TAG_ISO_SPEED_RATINGS, it.toString()) }
        i.exposureNs?.let { e.setAttribute(ExifInterface.TAG_EXPOSURE_TIME, (it / 1e9).toString()) }
        i.aperture?.let { e.setAttribute(ExifInterface.TAG_F_NUMBER, it.toString()) }
        i.focalMm?.let { e.setAttribute(ExifInterface.TAG_FOCAL_LENGTH, "${(it * 1000).toInt()}/1000") }
        e.saveAttributes()
    }

    private fun insert(name: String, mime: String, data: InputStream): Uri {
        val r = ctx.contentResolver
        val v = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DCIM + "/XiKeCamera")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = r.insert(MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v)
            ?: error("Không tạo được file ảnh")
        try {
            (r.openOutputStream(uri) ?: error("Không ghi được file ảnh")).use { data.copyTo(it, 1 shl 16) }
            r.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
        } catch (e: Exception) {
            runCatching { r.delete(uri, null, null) }
            throw e
        }
        return uri
    }
}
