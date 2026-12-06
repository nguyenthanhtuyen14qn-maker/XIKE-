// =====================================================================
// XI KE LAUNCHER - BIỂU TƯỢNG THƯ MỤC
// (Chấm thông báo đã bỏ: quyền đọc thông báo khiến Google Play Protect chặn cài đặt.)
// FolderIcon vẽ 4 biểu tượng nhỏ của các ứng dụng trong thư mục.
// =====================================================================
package xike.launcher

import android.graphics.Canvas
import android.graphics.ColorFilter
import android.graphics.PixelFormat
import android.graphics.drawable.Drawable

/** Biểu tượng thư mục: lưới 2×2 các biểu tượng ứng dụng bên trong. */
class FolderIcon(private val icons: List<Drawable?>) : Drawable() {
    private var filter: ColorFilter? = null

    override fun draw(c: Canvas) {
        // Thu vào trong để cả 4 biểu tượng nằm gọn trong khung tròn
        val ins = bounds.width() * 0.17f
        val bl = bounds.left + ins; val bt = bounds.top + ins; val bw = bounds.width() - ins * 2
        val gap = bw * 0.06f
        val cell = (bw - gap * 3) / 2f
        icons.take(4).forEachIndexed { i, d ->
            d ?: return@forEachIndexed
            val x = bl + gap + (i % 2) * (cell + gap)
            val y = bt + gap + (i / 2) * (cell + gap)
            d.setBounds(x.toInt(), y.toInt(), (x + cell).toInt(), (y + cell).toInt())
            d.colorFilter = filter
            d.draw(c)
        }
    }

    override fun setAlpha(alpha: Int) {}
    override fun setColorFilter(colorFilter: ColorFilter?) { filter = colorFilter }
    @Deprecated("Deprecated in Java")
    override fun getOpacity() = PixelFormat.TRANSLUCENT
}
