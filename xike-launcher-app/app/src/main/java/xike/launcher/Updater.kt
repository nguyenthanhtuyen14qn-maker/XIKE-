// =====================================================================
// XI KE LAUNCHER - TỰ CẬP NHẬT
// Xem bản mới nhất trên GitHub Releases (tag launcher-v1.0.N, N = số bản build),
// tải XiKeLauncher.apk và cài đè bằng PackageInstaller (cùng khoá ký nên giữ dữ liệu).
// =====================================================================
package xike.launcher

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.widget.Toast
import org.json.JSONArray
import java.net.HttpURLConnection
import java.net.URL

object Updater {
    private const val RELEASES = "https://api.github.com/repos/nguyenthanhtuyen14qn-maker/XIKE-/releases?per_page=100"
    private const val LATEST = "https://api.github.com/repos/nguyenthanhtuyen14qn-maker/XIKE-/releases/latest"
    private val TAG = Regex("^launcher-v1\\.0\\.(\\d+)$")
    private const val ACTION_DONE = "xike.launcher.INSTALL_DONE"

    class Release(val build: Int, val url: String, val size: Long)

    fun currentBuild(ctx: Context): Long =
        runCatching { ctx.packageManager.getPackageInfo(ctx.packageName, 0).longVersionCode }.getOrDefault(0L)

    private fun getJson(url: String): String? {
        val c = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 10000; readTimeout = 15000
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("User-Agent", "XiKeLauncher")
        }
        try {
            return if (c.responseCode == 200) c.inputStream.bufferedReader().use { it.readText() } else null
        } finally { c.disconnect() }
    }

    /** Chạy ở luồng nền. Trả về bản mới hơn bản đang cài, hoặc null. */
    fun findNewer(ctx: Context): Release? {
        // GitHub xếp danh sách theo tên tag (1.0.9 đứng trước 1.0.19), nên đọc cả bản "mới nhất" lẫn 100 bản gần đây
        val list = getJson(RELEASES) ?: throw java.io.IOException("Không đọc được danh sách bản phát hành")
        val arr = JSONArray(list)
        getJson(LATEST)?.let { runCatching { arr.put(org.json.JSONObject(it)) } }
        var best: Release? = null
        for (i in 0 until arr.length()) {
            val r = arr.getJSONObject(i)
            if (r.optBoolean("draft") || r.optBoolean("prerelease")) continue
            val n = TAG.find(r.optString("tag_name"))?.groupValues?.get(1)?.toIntOrNull() ?: continue
            val assets = r.optJSONArray("assets") ?: continue
            for (j in 0 until assets.length()) {
                val a = assets.getJSONObject(j)
                if (a.optString("name").endsWith(".apk") && (best == null || n > best.build)) {
                    best = Release(n, a.getString("browser_download_url"), a.optLong("size"))
                }
            }
        }
        return best?.takeIf { it.build > currentBuild(ctx) }
    }

    /** Máy đã cho phép launcher cài ứng dụng chưa; nếu chưa thì mở trang cho phép. */
    fun ensureInstallAllowed(ctx: Context): Boolean {
        if (ctx.packageManager.canRequestPackageInstalls()) return true
        runCatching {
            ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
        Toast.makeText(ctx, "Bật \"Cho phép từ nguồn này\" cho XI KE Launcher, rồi bấm cập nhật lại", Toast.LENGTH_LONG).show()
        return false
    }

    /** Chạy ở luồng nền: tải và cài. progress nhận 0..100. */
    fun downloadAndInstall(ctx: Context, rel: Release, progress: (Int) -> Unit) {
        val pi = ctx.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(ctx.packageName)
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val id = pi.createSession(params)
        val session = pi.openSession(id)
        try {
            val c = (URL(rel.url).openConnection() as HttpURLConnection).apply {
                connectTimeout = 15000; readTimeout = 30000
                instanceFollowRedirects = true
                setRequestProperty("User-Agent", "XiKeLauncher")
            }
            try {
                val total = if (c.contentLengthLong > 0) c.contentLengthLong else rel.size
                c.inputStream.use { input ->
                    session.openWrite("base.apk", 0, if (total > 0) total else -1).use { out ->
                        val buf = ByteArray(64 * 1024)
                        var done = 0L; var lastPct = -1
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            out.write(buf, 0, n); done += n
                            if (total > 0) {
                                val pct = (done * 100 / total).toInt()
                                if (pct / 10 != lastPct / 10) { lastPct = pct; progress(pct) }
                            }
                        }
                        session.fsync(out)
                    }
                }
            } finally { c.disconnect() }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            val done = PendingIntent.getBroadcast(ctx, id,
                Intent(ctx, InstallReceiver::class.java).setAction(ACTION_DONE), flags)
            session.commit(done.intentSender)
        } catch (e: Exception) {
            session.abandon()
            throw e
        } finally {
            session.close()
        }
    }
}

/** Nhận kết quả cài đặt: nếu máy cần người dùng xác nhận thì mở hộp xác nhận. */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
                runCatching { ctx.startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
            PackageInstaller.STATUS_SUCCESS -> Unit   // launcher tự khởi động lại bản mới
            else -> {
                val msg = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: ""
                Toast.makeText(ctx, "Cập nhật không thành công. $msg", Toast.LENGTH_LONG).show()
            }
        }
    }
}
