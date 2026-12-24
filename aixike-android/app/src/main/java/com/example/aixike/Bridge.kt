package com.example.aixike

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.Build
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

// Cầu nối giữa trang HTML và Kotlin.
// Trang gọi AndroidBridge.call(tên, dữ liệu, mã); Kotlin làm xong thì gọi lại window.__resolve(mã, kết quả).
class Bridge(private val activity: MainActivity, private val view: WebView) {

    private val ctx = activity.applicationContext
    private val settings = Settings(ctx)
    private val store = LocalStore(ctx)
    private val supabase = Supabase(settings)
    private val gemini = Gemini(settings)
    private val claude = Claude(settings)

    @JavascriptInterface
    fun call(method: String, argsJson: String, reqId: String) {
        Thread {
            val result = JSONObject()
            try {
                val args = if (argsJson.isBlank()) JSONObject() else JSONObject(argsJson)
                result.put("data", handle(method, args))
                result.put("ok", true)
            } catch (e: AppError) {
                result.put("ok", false)
                result.put("error", e.message ?: "Lỗi")
                result.put("setup", e is SetupError)
            } catch (e: Exception) {
                result.put("ok", false)
                result.put("error", "Lỗi: " + (e.message ?: e.javaClass.simpleName))
            }
            val js = "window.__resolve(" + JSONObject.quote(reqId) + "," + JSONObject.quote(result.toString()) + ")"
            view.post { view.evaluateJavascript(js, null) }
        }.start()
    }

    private fun handle(method: String, a: JSONObject): Any {
        return when (method) {
            "getSettings" -> settingsInfo()
            "saveSettings" -> saveSettings(a)
            "diagnose" -> diagnose()
            "listRules" -> listRules()
            "saveRule" -> saveRule(a)
            "deleteRule" -> deleteRule(a.str("id"))
            "chat" -> chat(a)
            "load" -> store.load(a.str("name"))
            "loadBak" -> store.loadBak(a.str("name"))
            "save" -> {
                store.save(a.str("name"), a.str("data"))
                true
            }
            "copy" -> copy(a.str("text"))
            // Số bản app Android đang cài: trang so với bản GitHub vừa build để báo có APK mới
            "appInfo" -> {
                val pi = ctx.packageManager.getPackageInfo(ctx.packageName, 0)
                JSONObject().put("code", pi.longVersionCode).put("name", pi.versionName ?: "")
                    .put("screen", activity.screenInfo() ?: JSONObject.NULL)
            }
            // Ảnh chụp lệnh của nhật ký gấp thếp
            "imgSave" -> {
                ImageStore.save(ctx, a.str("name"), a.str("b64"))
                a.str("name")
            }
            // Nút mũi tên khi xem ảnh: lưu bản gốc ra Thư viện (Pictures/AIXIKE)
            "imgExport" -> ImageStore.export(ctx, a.str("name"), a.str("b64"), a.str("file"))
            "imgDelete" -> ImageStore.delete(ctx, a.str("name"))
            "imgPrune" -> ImageStore.prune(ctx, names(a.optJSONArray("keep")).toSet())
            // Sao lưu ra Download/AIXIKE và khôi phục từ file .zip
            "backup" -> Backup.export(ctx, store, names(a.optJSONArray("images")))
            "restore" -> {
                val uri = activity.pickBackupFile() ?: throw AppError("Đã huỷ chọn file.")
                Backup.restore(ctx, store, uri)
            }
            // 🗣️ Giọng nói trong tab AI (Voice.kt): nghe thành chữ, đọc to câu trả lời. Kết quả báo về window.__xkVoice
            "voiceInfo" -> activity.voice.info()
            "voiceListen" -> activity.voice.listen()
            "voiceSpeak" -> activity.voice.speak(a.optJSONArray("parts"), a.optDouble("rate", 1.0), a.optDouble("pitch", 1.0), a.str("voice"), a.str("engine"))
            "voiceList" -> activity.voice.list(a.str("engine"))
            "voiceStop" -> activity.voice.stop()
            "voiceInstall" -> activity.voice.installVoice()
            else -> throw AppError("Không có chức năng: $method")
        }
    }

    // Lấy danh sách tên ảnh hợp lệ từ trang gửi xuống
    private fun names(arr: JSONArray?): List<String> {
        val out = ArrayList<String>()
        if (arr == null) return out
        for (i in 0 until arr.length()) {
            val name = arr.optString(i, "")
            if (ImageStore.isSafeName(name)) out.add(name)
        }
        return out
    }

    // ===== CÀI ĐẶT =====
    // Không gửi khoá đầy đủ ra trang HTML, chỉ gửi vài ký tự đầu và cuối để nhận ra
    private fun mask(key: String): String = when {
        key.isEmpty() -> ""
        key.length <= 10 -> "••••"
        else -> key.take(6) + "••••" + key.takeLast(4)
    }

    private fun settingsInfo(): JSONObject = JSONObject()
        .put("supabaseUrl", settings.supabaseUrl)
        .put("supabaseKeyHint", mask(settings.supabaseKey))
        .put("geminiKeyHint", mask(settings.geminiKey))
        .put("model", settings.model)
        .put("fallbackModel", settings.fallbackModel)
        .put("embedModel", settings.embedModel)
        .put("hasSupabase", settings.supabaseKey.isNotEmpty())
        .put("hasGemini", settings.geminiKey.isNotEmpty())
        .put("claudeKeyHint", mask(settings.claudeKey))
        .put("claudeModel", settings.claudeModel)
        .put("provider", settings.provider)
        .put("hasClaude", settings.claudeKey.isNotEmpty())

    private fun saveSettings(a: JSONObject): JSONObject {
        val url = a.str("supabaseUrl").trim().trimEnd('/')
        if (url.isNotEmpty() && !url.startsWith("https://")) throw AppError("URL Supabase phải bắt đầu bằng https://")
        val supaKey = a.str("supabaseKey").trim()
        if (supaKey.startsWith("sb_publishable_")) {
            throw AppError("Đây là khoá publishable. App cần khoá secret, bắt đầu bằng sb_secret_.")
        }
        val gemKey = a.str("geminiKey").trim()
        val claudeKey = a.str("claudeKey").trim()
        if (claudeKey.isNotEmpty() && !claudeKey.startsWith("sk-ant-")) {
            throw AppError("Khoá Claude phải bắt đầu bằng sk-ant-. Kiểm tra lại khoá vừa dán.")
        }
        if (url.isNotEmpty()) settings.write("supabase_url", url)
        // Ô khoá để trống nghĩa là giữ khoá cũ
        if (supaKey.isNotEmpty()) settings.write("supabase_key", supaKey)
        if (gemKey.isNotEmpty()) settings.write("gemini_key", gemKey)
        if (claudeKey.isNotEmpty()) settings.write("claude_key", claudeKey)
        settings.write("claude_model", a.str("claudeModel"))
        settings.write("provider", if (a.str("provider") == "claude") "claude" else "gemini")
        settings.write("model", a.str("model"))
        settings.write("fallback_model", a.str("fallbackModel"))
        settings.write("embed_model", a.str("embedModel"))
        RuleCache.clear()
        return settingsInfo()
    }

    private fun diagnose(): JSONObject {
        val items = JSONArray()
        var needSql = false

        fun add(name: String, error: String?) {
            items.put(JSONObject().put("name", name).put("ok", error == null).put("detail", error ?: "Hoạt động tốt"))
        }

        fun attempt(block: () -> Unit): String? = try {
            block()
            null
        } catch (e: Exception) {
            e.message ?: "Lỗi"
        }

        if (settings.geminiKey.isEmpty()) {
            add("Khoá Gemini", "Chưa nhập khoá.")
        } else {
            add("Model chính (${settings.model})", attempt { gemini.checkModel(settings.model) })
            if (settings.fallbackModel != settings.model) {
                add("Model dự phòng (${settings.fallbackModel})", attempt { gemini.checkModel(settings.fallbackModel) })
            }
            add("Model tạo vector (${settings.embedModel})", attempt { gemini.checkModel(settings.embedModel) })
        }

        if (settings.supabaseKey.isEmpty()) {
            add("Khoá Supabase", "Chưa nhập khoá.")
        } else {
            for (table in listOf("rules", "cases")) {
                var error: String? = null
                try {
                    supabase.check(table)
                } catch (e: SetupError) {
                    needSql = true
                    error = e.message
                } catch (e: Exception) {
                    error = e.message ?: "Lỗi"
                }
                add("Bảng $table", error)
            }
        }
        if (settings.claudeKey.isNotEmpty()) {
            add("Claude (${settings.claudeModel})", attempt { claude.ping() })
        } else if (settings.provider == "claude") {
            add("Khoá Claude", "Chưa nhập khoá.")
        }
        return JSONObject().put("items", items).put("needSql", needSql)
    }

    // ===== QUY TẮC =====
    private fun listRules(): JSONObject {
        val rules = JSONArray(supabase.get("rules?select=id,created_at,text&order=created_at.desc&limit=300"))
        val cases = JSONArray(supabase.get("cases?select=rule_id&limit=2000"))
        val imageCount = HashMap<String, Int>()
        for (i in 0 until cases.length()) {
            val id = cases.getJSONObject(i).str("rule_id")
            imageCount[id] = (imageCount[id] ?: 0) + 1
        }
        val out = JSONArray()
        for (i in 0 until rules.length()) {
            val row = rules.getJSONObject(i)
            val id = row.str("id")
            val text = row.str("text")
            out.put(
                JSONObject()
                    .put("id", id)
                    .put("createdAt", row.str("created_at"))
                    .put("title", titleOf(text))
                    .put("text", text)
                    .put("images", imageCount[id] ?: 0)
            )
        }
        return JSONObject().put("rules", out).put("imageCount", cases.length())
    }

    private fun saveRule(a: JSONObject): JSONObject {
        val text = a.str("text").trim()
        if (text.isEmpty()) throw AppError("Nội dung quy tắc đang trống.")
        val editId = a.str("id")
        if (editId.isNotEmpty() && !isSafeId(editId)) throw AppError("Mã quy tắc không hợp lệ.")
        val id = if (editId.isNotEmpty()) editId else UUID.randomUUID().toString()

        // Hết lượt tạo vector vẫn lưu được quy tắc, không mất phần bạn vừa gõ
        var warning = ""
        val vector = try {
            gemini.embed(text, false)
        } catch (e: Exception) {
            warning = "Đã lưu nhưng chưa tạo được vector: " + (e.message ?: "lỗi") +
                "\nQuy tắc vẫn được gửi cho AI khi bạn có từ 6 quy tắc trở xuống."
            JSONArray()
        }
        val row = JSONObject().put("id", id).put("text", text).put("vector", vector)
        if (editId.isNotEmpty()) supabase.upsert("rules", row) else supabase.insert("rules", row)
        RuleCache.clear()

        val image = a.str("imageB64")
        if (image.isNotEmpty()) {
            try {
                // Khi sửa quy tắc và chọn ảnh mới: ảnh mới thay ảnh mẫu cũ
                if (editId.isNotEmpty()) supabase.delete("cases?rule_id=eq.$id")
                supabase.insert(
                    "cases",
                    JSONObject()
                        .put("id", UUID.randomUUID().toString())
                        .put("rule_id", id)
                        .put("image_b64", image)
                        .put("image_mime", a.str("imageMime").ifEmpty { "image/jpeg" })
                )
            } catch (e: Exception) {
                val line = "Đã lưu quy tắc nhưng lỗi khi lưu ảnh mẫu: " + (e.message ?: "lỗi")
                warning = if (warning.isEmpty()) line else warning + "\n" + line
            }
        }
        return JSONObject().put("id", id).put("warning", warning)
    }

    private fun deleteRule(id: String): Boolean {
        if (!isSafeId(id)) throw AppError("Mã quy tắc không hợp lệ.")
        supabase.delete("cases?rule_id=eq.$id")
        supabase.delete("rules?id=eq.$id")
        RuleCache.clear()
        return true
    }

    // ===== PHÂN TÍCH VÀ TRÒ CHUYỆN =====
    private fun chat(a: JSONObject): JSONObject {
        val history = a.optJSONArray("history") ?: JSONArray()
        if (history.length() == 0) throw AppError("Chưa có nội dung để gửi.")
        val image = a.str("imageB64")
        val mime = a.str("imageMime").ifEmpty { "image/jpeg" }
        val analyze = a.optBoolean("analyze", false)

        // Chưa có Supabase vẫn trò chuyện được, chỉ là không kèm quy tắc
        var rules: List<RuleItem> = emptyList()
        var note = ""
        try {
            rules = relevantRules(supabase, gemini, a.str("query"), 5)
        } catch (e: Exception) {
            note = "Không tải được quy tắc: " + (e.message ?: "lỗi")
        }

        val system = StringBuilder(SYSTEM_PROMPT)
        if (rules.isEmpty()) {
            system.append("\n\nNgười dùng chưa dạy quy tắc nào.")
        } else {
            system.append("\n\nCÁC QUY TẮC NGƯỜI DÙNG ĐÃ DẠY:")
            for ((i, rule) in rules.withIndex()) {
                system.append("\n\n[").append(i + 1).append("] ").append(rule.text.take(2500))
            }
        }
        val extra = a.str("extraContext")
        if (extra.isNotEmpty()) system.append("\n\n").append(extra.take(8000))

        val contents = JSONArray()
        for (i in 0 until history.length()) {
            val item = history.optJSONObject(i) ?: continue
            val role = if (item.str("role") == "model") "model" else "user"
            val parts = JSONArray().put(JSONObject().put("text", item.str("text")))
            contents.put(JSONObject().put("role", role).put("parts", parts))
        }
        if (contents.length() == 0) throw AppError("Chưa có nội dung để gửi.")

        // Ảnh chỉ gắn vào tin nhắn mới nhất: ảnh mẫu của quy tắc trước, ảnh cần phân tích sau cùng
        if (image.isNotEmpty()) {
            val last = contents.getJSONObject(contents.length() - 1)
            val oldParts = last.getJSONArray("parts")
            val parts = JSONArray()
            if (analyze && rules.isNotEmpty()) {
                val samples = try {
                    samplesFor(supabase, rules.map { it.id }, 2)
                } catch (e: Exception) {
                    emptyList<Sample>()
                }
                for (s in samples) {
                    val title = rules.firstOrNull { it.id == s.ruleId }?.let { titleOf(it.text) } ?: "quy tắc"
                    parts.put(JSONObject().put("text", "Ảnh mẫu của quy tắc \"$title\", chỉ để tham khảo cách đọc chỉ báo:"))
                    parts.put(inlineImage(s.mime, s.b64))
                }
            }
            for (j in 0 until oldParts.length()) parts.put(oldParts.get(j))
            parts.put(JSONObject().put("text", "Ảnh biểu đồ cần phân tích:"))
            parts.put(inlineImage(mime, image))
            last.put("parts", parts)
        }

        // Claude nhận system và messages; Gemini nhận system_instruction và contents
        val answer = if (settings.provider == "claude") {
            claude.generate(system.toString(), contents)
        } else {
            val body = JSONObject()
                .put("system_instruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", system.toString()))))
                .put("contents", contents)
            gemini.generate(body)
        }

        val used = JSONArray()
        for (rule in rules) used.put(titleOf(rule.text))
        return JSONObject()
            .put("text", answer.first)
            .put("model", answer.second)
            .put("rules", used)
            .put("note", note)
    }

    // ===== SAO CHÉP =====
    private fun copy(text: String): Boolean {
        activity.runOnUiThread {
            val clipboard = activity.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("AI XIKE", text))
            // Android 13 trở lên tự hiện thông báo đã sao chép
            if (Build.VERSION.SDK_INT < 33) Toast.makeText(activity, "Đã sao chép", Toast.LENGTH_SHORT).show()
        }
        return true
    }
}
