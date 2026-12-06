// =====================================================================
// XI KE LAUNCHER - CHẤM THÔNG BÁO + BIỂU TƯỢNG THƯ MỤC
// XikeNotificationListener đếm thông báo chưa đọc theo từng ứng dụng
// (cần bật quyền "Truy cập thông báo" cho XI KE Launcher).
// FolderIcon vẽ 4 biểu tượng nhỏ của các ứng dụng trong thư mục.
// =====================================================================
package xike.launcher

import android.app.Notification
import android.content.ComponentName
import android.content.Context
import android.graphics.Canvas
import android.graphics.ColorFilter
import android.graphics.PixelFormat
import android.graphics.drawable.Drawable
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

class XikeNotificationListener : NotificationListenerService() {
    companion object {
        /** Số thông báo chưa đọc theo tên gói ứng dụng. */
        @Volatile var counts: Map<String, Int> = emptyMap()
            private set
        /** Launcher đăng ký để vẽ lại chấm khi có thay đổi (gọi trên luồng chính). */
        var onChange: (() -> Unit)? = null
        private val main = Handler(Looper.getMainLooper())

        fun count(pkg: String) = counts[pkg] ?: 0

        fun isEnabled(ctx: Context): Boolean {
            val flat = Settings.Secure.getString(ctx.contentResolver, "enabled_notification_listeners") ?: return false
            val me = ComponentName(ctx, XikeNotificationListener::class.java)
            return flat.split(':').any { ComponentName.unflattenFromString(it) == me }
        }
    }

    private fun rebuild() {
        val list = runCatching { activeNotifications }.getOrNull() ?: emptyArray<StatusBarNotification>()
        val m = HashMap<String, Int>()
        for (sbn in list) {
            val n = sbn.notification
            if (sbn.isOngoing || n.flags and Notification.FLAG_GROUP_SUMMARY != 0) continue
            if (sbn.packageName == packageName) continue
            m[sbn.packageName] = (m[sbn.packageName] ?: 0) + 1
        }
        counts = m
        main.post { onChange?.invoke() }
    }

    override fun onListenerConnected() = rebuild()
    override fun onListenerDisconnected() { counts = emptyMap(); main.post { onChange?.invoke() } }
    override fun onNotificationPosted(sbn: StatusBarNotification?) = rebuild()
    override fun onNotificationRemoved(sbn: StatusBarNotification?) = rebuild()
}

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
