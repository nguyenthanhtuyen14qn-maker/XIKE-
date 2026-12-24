package com.example.aixike

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.SocketTimeoutException
import java.net.URL
import java.net.UnknownHostException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream
import kotlin.math.sqrt

// ===== GIÁ TRỊ MẶC ĐỊNH (đổi được trong mục Cài đặt của app, không cần sửa code) =====
const val DEFAULT_SUPABASE_URL = "https://bpxgtftsmkaswkykcyhq.supabase.co"
const val DEFAULT_MODEL = "gemini-3.6-flash"
const val DEFAULT_FALLBACK_MODEL = "gemini-3.5-flash-lite"
const val DEFAULT_EMBED_MODEL = "gemini-embedding-2"
const val DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"

// Lời dặn chung cho AI, gửi kèm mọi lần phân tích và trò chuyện
val SYSTEM_PROMPT = """
Bạn là trợ lý phân tích kỹ thuật XAUUSD (vàng) cho một trader Việt Nam.
Luôn trả lời bằng tiếng Việt, văn bản thuần, không dùng Markdown (không dùng **, #, bảng).
Khi có ảnh biểu đồ: chỉ dùng các con số đọc được trên ảnh. Chỗ nào không đọc rõ thì nói là không đọc được, không bịa số.
Áp dụng đúng các quy tắc người dùng đã dạy. Nếu điều kiện chưa đủ thì nói rõ là chưa có tín hiệu, không ép ra lệnh.
Quy ước pip theo nhật ký của người dùng: 1 pip = 0.1 giá vàng, giá chạy 10 giá (10 USD) là 100 pip.
1 lot = 100 oz: giá chạy 1 giá thì 1 lot lãi hoặc lỗ 100 USD.
Khi nêu khoảng cách SL, TP hãy ghi cả số giá và số pip, ví dụ 10 giá (100 pip).
""".trimIndent()

// Lỗi có sẵn câu tiếng Việt để hiện thẳng cho người dùng
open class AppError(message: String) : Exception(message)

// Lỗi do Supabase thiếu bảng, cột hoặc quyền: cần chạy SQL trong mục Cài đặt
class SetupError(message: String) : AppError(message)

// Đọc chuỗi an toàn: ô trống hoặc null đều trả về ""
fun JSONObject.str(name: String): String = if (isNull(name)) "" else optString(name, "")

// Lấy câu báo lỗi trong phản hồi của Google hoặc Supabase
fun apiMessage(body: String): String {
    return try {
        val root = JSONObject(body)
        val err = root.opt("error")
        when {
            err is JSONObject -> err.optString("message", body.take(200))
            root.has("message") -> root.optString("message")
            else -> body.take(200)
        }
    } catch (e: Exception) {
        body.take(200)
    }
}

// Dòng đầu tiên có chữ của quy tắc, dùng làm tên
fun titleOf(text: String): String {
    val line = text.lineSequence().map { it.trim() }.firstOrNull { it.isNotEmpty() } ?: "Quy tắc"
    return if (line.length > 80) line.take(77) + "..." else line
}

// Chỉ cho phép mã gồm chữ, số, gạch nối để ghép an toàn vào địa chỉ Supabase
fun isSafeId(id: String): Boolean =
    id.isNotEmpty() && id.length <= 64 &&
        id.all { it in 'a'..'z' || it in 'A'..'Z' || it in '0'..'9' || it == '-' || it == '_' }

fun inlineImage(mime: String, b64: String): JSONObject =
    JSONObject().put("inline_data", JSONObject().put("mime_type", mime).put("data", b64))

// ===== CÀI ĐẶT: khoá và tên model lưu trong bộ nhớ riêng của app trên máy =====
class Settings(context: Context) {
    private val prefs = context.getSharedPreferences("aixike_settings", Context.MODE_PRIVATE)

    private fun read(name: String, fallback: String): String {
        val value = prefs.getString(name, "") ?: ""
        return if (value.isBlank()) fallback else value.trim()
    }

    fun write(name: String, value: String) {
        prefs.edit().putString(name, value.trim()).apply()
    }

    val supabaseUrl: String get() = read("supabase_url", DEFAULT_SUPABASE_URL).trimEnd('/')
    val supabaseKey: String get() = read("supabase_key", "")
    val geminiKey: String get() = read("gemini_key", "")
    val model: String get() = read("model", DEFAULT_MODEL)
    val fallbackModel: String get() = read("fallback_model", DEFAULT_FALLBACK_MODEL)
    val embedModel: String get() = read("embed_model", DEFAULT_EMBED_MODEL)
    val claudeKey: String get() = read("claude_key", "")
    val claudeModel: String get() = read("claude_model", DEFAULT_CLAUDE_MODEL)
    // "claude" hoặc "gemini": AI dùng để trả lời và phân tích. Tạo vector luôn dùng Gemini.
    val provider: String get() = if (read("provider", "gemini") == "claude") "claude" else "gemini"
}

// ===== GỌI MẠNG =====
object Http {
    fun request(url: String, method: String, headers: Map<String, String>, body: String? = null): Pair<Int, String> {
        val conn = try {
            URL(url).openConnection() as HttpURLConnection
        } catch (e: Exception) {
            throw AppError("Địa chỉ không hợp lệ: $url")
        }
        try {
            conn.requestMethod = method
            conn.connectTimeout = 20000
            conn.readTimeout = 120000
            for ((key, value) in headers) conn.setRequestProperty(key, value)
            if (body != null) {
                conn.doOutput = true
                conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            return Pair(code, text)
        } catch (e: UnknownHostException) {
            throw AppError("Không kết nối được máy chủ. Kiểm tra mạng hoặc địa chỉ trong mục Cài đặt.")
        } catch (e: SocketTimeoutException) {
            throw AppError("Máy chủ phản hồi quá lâu. Hãy thử lại.")
        } finally {
            conn.disconnect()
        }
    }
}

// ===== SUPABASE: lưu quy tắc và ảnh mẫu =====
class Supabase(private val settings: Settings) {

    private fun headers(prefer: String): Map<String, String> {
        val key = settings.supabaseKey
        if (key.isEmpty()) throw AppError("Chưa nhập khoá Supabase. Vào mục Cài đặt để nhập.")
        return mapOf("apikey" to key, "Content-Type" to "application/json", "Prefer" to prefer)
    }

    private fun send(method: String, path: String, body: String?, prefer: String): String {
        val url = settings.supabaseUrl + "/rest/v1/" + path
        val (code, text) = Http.request(url, method, headers(prefer), body)
        if (code !in 200..299) throw fail(code, text)
        return text
    }

    fun get(path: String): String = send("GET", path, null, "return=minimal")

    fun insert(table: String, row: JSONObject) {
        send("POST", table, row.toString(), "return=minimal")
    }

    // Ghi đè theo id: dùng khi sửa quy tắc, giữ nguyên ảnh mẫu đã gắn
    fun upsert(table: String, row: JSONObject) {
        send("POST", "$table?on_conflict=id", row.toString(), "resolution=merge-duplicates,return=minimal")
    }

    fun delete(path: String) {
        send("DELETE", path, null, "return=minimal")
    }

    // Đọc thử một dòng để biết bảng đã đủ cột và quyền chưa
    fun check(table: String) {
        if (table == "rules") {
            get("rules?select=id,created_at,text,vector&limit=1")
        } else {
            get("cases?select=id,created_at,rule_id,image_mime&image_b64=is.null&limit=1")
        }
    }

    private fun fail(code: Int, body: String): AppError {
        val fix = "Vào mục Cài đặt, bấm Kiểm tra kết nối rồi chạy SQL ở cuối trang."
        return when {
            body.contains("PGRST205") -> SetupError("Supabase chưa có bảng cần dùng. $fix")
            body.contains("42501") || body.contains("permission denied") ->
                SetupError("Supabase chưa cấp quyền cho bảng. $fix")
            body.contains("42703") || body.contains("PGRST204") -> SetupError("Bảng Supabase thiếu cột. $fix")
            code == 401 || code == 403 -> AppError("Khoá Supabase bị từ chối. Kiểm tra lại khoá secret trong mục Cài đặt.")
            code == 404 -> AppError("Không tìm thấy dự án Supabase. Kiểm tra lại URL trong mục Cài đặt.")
            else -> AppError("Supabase lỗi HTTP $code: ${apiMessage(body)}")
        }
    }
}

// ===== GEMINI: phân tích, trò chuyện và tạo vector =====
class Gemini(private val settings: Settings) {

    private val base = "https://generativelanguage.googleapis.com/v1beta/models/"

    private fun headers(): Map<String, String> {
        val key = settings.geminiKey
        if (key.isEmpty()) throw AppError("Chưa nhập khoá Gemini. Vào mục Cài đặt để nhập.")
        return mapOf("x-goog-api-key" to key, "Content-Type" to "application/json")
    }

    // Gọi một model, tự thử lại khi Google quá tải (503)
    private fun post(model: String, body: String): Pair<Int, String> {
        val url = base + model + ":generateContent"
        var result = Http.request(url, "POST", headers(), body)
        for (wait in longArrayOf(2000L, 5000L)) {
            if (result.first != 503) break
            Thread.sleep(wait)
            result = Http.request(url, "POST", headers(), body)
        }
        return result
    }

    // Trả về (câu trả lời, tên model). Model chính hết lượt hoặc quá tải thì chuyển sang model dự phòng.
    fun generate(body: JSONObject): Pair<String, String> {
        val json = body.toString()
        val models = listOf(settings.model, settings.fallbackModel).filter { it.isNotEmpty() }.distinct()
        val errors = ArrayList<String>()
        for (model in models) {
            val (code, resp) = post(model, json)
            if (code in 200..299) return Pair(readAnswer(resp), model)
            errors.add(fail(code, resp, model).message ?: "Lỗi")
            val canFallback = code == 429 || code == 503 || code == 500 || code == 404
            if (!canFallback) break
        }
        throw AppError(errors.joinToString("\n"))
    }

    // Vector 768 chiều. Quy tắc dùng dạng tài liệu, câu hỏi dùng dạng tìm kiếm.
    fun embed(text: String, isQuery: Boolean): JSONArray {
        val clean = text.trim().take(6000)
        val input = if (isQuery) "task: search result | query: $clean" else "title: ${titleOf(clean)} | text: $clean"
        val model = settings.embedModel
        val body = JSONObject()
            .put("model", "models/$model")
            .put("content", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", input))))
            .put("output_dimensionality", 768)
        val (code, resp) = Http.request(base + model + ":embedContent", "POST", headers(), body.toString())
        if (code !in 200..299) throw fail(code, resp, model)
        val root = JSONObject(resp)
        return root.optJSONObject("embedding")?.optJSONArray("values")
            ?: root.optJSONArray("embeddings")?.optJSONObject(0)?.optJSONArray("values")
            ?: throw AppError("Không đọc được vector từ $model.")
    }

    // Hỏi thông tin model: biết khoá đúng và model tồn tại, không tốn lượt phân tích
    fun checkModel(model: String) {
        val (code, resp) = Http.request(base + model, "GET", headers())
        if (code !in 200..299) throw fail(code, resp, model)
    }

    private fun readAnswer(resp: String): String {
        val root = JSONObject(resp)
        val candidate = root.optJSONArray("candidates")?.optJSONObject(0)
        val parts = candidate?.optJSONObject("content")?.optJSONArray("parts")
        val out = StringBuilder()
        if (parts != null) {
            for (i in 0 until parts.length()) {
                val part = parts.optJSONObject(i) ?: continue
                if (part.optBoolean("thought", false)) continue
                out.append(part.str("text"))
            }
        }
        val text = out.toString().trim()
        if (text.isNotEmpty()) return text
        val blocked = root.optJSONObject("promptFeedback")?.str("blockReason") ?: ""
        val finish = candidate?.str("finishReason") ?: ""
        throw AppError(
            when {
                blocked.isNotEmpty() -> "Google chặn yêu cầu này ($blocked). Hãy đổi ảnh hoặc câu hỏi."
                finish == "MAX_TOKENS" -> "Câu trả lời bị cắt vì quá dài. Hãy hỏi ngắn hơn."
                finish.isNotEmpty() -> "AI không trả lời ($finish). Hãy thử lại."
                else -> "AI không trả về nội dung. Hãy thử lại."
            }
        )
    }

    private fun fail(code: Int, body: String, model: String): AppError {
        val msg = apiMessage(body)
        return when {
            body.contains("API_KEY_INVALID") || body.contains("API key not valid") ->
                AppError("Khoá Gemini không hợp lệ. Tạo khoá mới trong Google AI Studio rồi nhập ở mục Cài đặt.")
            code == 429 -> AppError("Model $model đã hết lượt dùng. Giới hạn theo phút hết sau ít phút; giới hạn theo ngày đặt lại khoảng 14–15 giờ chiều giờ Việt Nam.")
            code == 503 -> AppError("Google đang quá tải với model $model. Hãy thử lại sau ít phút.")
            code == 404 -> AppError("Không tìm thấy model $model. Kiểm tra tên model trong mục Cài đặt.")
            code == 403 -> AppError("Khoá Gemini không có quyền dùng model $model: $msg")
            else -> AppError("Gemini lỗi HTTP $code ($model): $msg")
        }
    }
}

// ===== CLAUDE (Anthropic): trả lời và phân tích khi chọn Claude. Claude không tạo vector, quy tắc vẫn cần khoá Gemini =====
private const val CLAUDE_URL = "https://api.anthropic.com/v1/messages"
// Phiên bản API mới nhất. Từ bản này temperature, top_p, top_k bị từ chối (lỗi 400) nên app không gửi các tham số đó
private const val CLAUDE_VERSION = "2026-10-21"
private const val CLAUDE_MAX_TOKENS = 4096

// Đổi nội dung dạng Gemini (parts gồm text hoặc inline_data) sang dạng Claude (content gồm text hoặc image)
fun toClaudeMessages(contents: JSONArray): JSONArray {
    val out = JSONArray()
    for (i in 0 until contents.length()) {
        val item = contents.optJSONObject(i) ?: continue
        val role = if (item.str("role") == "model") "assistant" else "user"
        val blocks = JSONArray()
        val parts = item.optJSONArray("parts") ?: JSONArray()
        for (j in 0 until parts.length()) {
            val part = parts.optJSONObject(j) ?: continue
            val inline = part.optJSONObject("inline_data")
            if (inline != null) {
                val source = JSONObject()
                    .put("type", "base64")
                    .put("media_type", inline.str("mime_type").ifEmpty { "image/jpeg" })
                    .put("data", inline.str("data"))
                blocks.put(JSONObject().put("type", "image").put("source", source))
            } else {
                // Claude không nhận khối chữ rỗng
                val text = part.str("text")
                if (text.isNotBlank()) blocks.put(JSONObject().put("type", "text").put("text", text))
            }
        }
        if (blocks.length() > 0) out.put(JSONObject().put("role", role).put("content", blocks))
    }
    return out
}

fun buildClaudeBody(model: String, system: String, contents: JSONArray): JSONObject =
    JSONObject()
        .put("model", model)
        .put("max_tokens", CLAUDE_MAX_TOKENS)
        .put("system", system)
        .put("messages", toClaudeMessages(contents))

// Lấy phần chữ trong câu trả lời của Claude
fun parseClaudeAnswer(resp: String): String {
    val root = JSONObject(resp)
    val blocks = root.optJSONArray("content")
    val out = StringBuilder()
    if (blocks != null) {
        for (i in 0 until blocks.length()) {
            val block = blocks.optJSONObject(i) ?: continue
            if (block.str("type") == "text") out.append(block.str("text"))
        }
    }
    val text = out.toString().trim()
    val stop = root.str("stop_reason")
    if (text.isNotEmpty()) {
        return if (stop == "max_tokens") text + "\n\n(Câu trả lời bị cắt vì quá dài.)" else text
    }
    throw AppError(
        when (stop) {
            "refusal" -> "Claude không trả lời yêu cầu này. Hãy đổi ảnh hoặc câu hỏi."
            "max_tokens" -> "Câu trả lời bị cắt vì quá dài. Hãy hỏi ngắn hơn."
            else -> "AI không trả về nội dung. Hãy thử lại."
        }
    )
}

// Đổi mã lỗi của Anthropic sang câu tiếng Việt
fun claudeError(code: Int, body: String, model: String): AppError {
    val msg = apiMessage(body)
    return when {
        code == 401 -> AppError("Khoá Claude không hợp lệ hoặc đã bị thu hồi. Tạo khoá mới ở platform.claude.com rồi nhập ở mục Cài đặt.")
        code == 403 -> AppError("Khoá Claude không có quyền dùng model $model: $msg")
        code == 404 -> AppError("Không tìm thấy model $model. Kiểm tra tên model Claude trong mục Cài đặt.")
        code == 413 -> AppError("Yêu cầu quá lớn. Hãy chọn ảnh nhỏ hơn hoặc xoá bớt hội thoại.")
        code == 429 -> AppError("Claude đã hết hạn mức hoặc vượt giới hạn tốc độ: $msg")
        code == 400 && msg.contains("credit balance", ignoreCase = true) ->
            AppError("Tài khoản API Claude đã hết số dư. Nạp thêm trong Console rồi thử lại.")
        code == 400 -> AppError("Claude từ chối yêu cầu: $msg")
        code == 500 -> AppError("Claude đang gặp lỗi phía máy chủ. Hãy thử lại sau ít phút.")
        code == 529 -> AppError("Claude đang quá tải. Hãy thử lại sau ít phút.")
        else -> AppError("Claude lỗi HTTP $code ($model): $msg")
    }
}

class Claude(private val settings: Settings) {

    private fun headers(): Map<String, String> {
        val key = settings.claudeKey
        if (key.isEmpty()) throw AppError("Chưa nhập khoá Claude. Vào mục Cài đặt để nhập.")
        return mapOf(
            "Authorization" to "Bearer $key",
            "anthropic-version" to CLAUDE_VERSION,
            "content-type" to "application/json"
        )
    }

    // Thử lại khi Claude quá tải (529) hoặc lỗi máy chủ tạm thời (500), như cách làm với Gemini
    private fun post(body: String): Pair<Int, String> {
        var result = Http.request(CLAUDE_URL, "POST", headers(), body)
        for (wait in longArrayOf(2000L, 5000L)) {
            if (result.first != 529 && result.first != 500) break
            Thread.sleep(wait)
            result = Http.request(CLAUDE_URL, "POST", headers(), body)
        }
        return result
    }

    // Trả về (câu trả lời, tên model)
    fun generate(system: String, contents: JSONArray): Pair<String, String> {
        val model = settings.claudeModel
        val (code, resp) = post(buildClaudeBody(model, system, contents).toString())
        if (code !in 200..299) throw claudeError(code, resp, model)
        return Pair(parseClaudeAnswer(resp), model)
    }

    // Thử khoá và tên model bằng một lượt rất ngắn, dùng cho nút Kiểm tra kết nối
    fun ping() {
        val model = settings.claudeModel
        val body = JSONObject()
            .put("model", model)
            .put("max_tokens", 5)
            .put("messages", JSONArray().put(JSONObject().put("role", "user").put("content", "Chào")))
        val (code, resp) = Http.request(CLAUDE_URL, "POST", headers(), body.toString())
        if (code !in 200..299) throw claudeError(code, resp, model)
    }
}

// ===== QUY TẮC: tải một lần rồi giữ trong 10 phút, chọn quy tắc gần câu hỏi nhất =====
class RuleItem(val id: String, val text: String, val vector: DoubleArray?)

class Sample(val ruleId: String, val b64: String, val mime: String)

object RuleCache {
    private var items: List<RuleItem>? = null
    private var loadedAt = 0L

    @Synchronized
    fun all(supabase: Supabase): List<RuleItem> {
        val now = System.currentTimeMillis()
        val cached = items
        if (cached != null && now - loadedAt < 10 * 60 * 1000L) return cached
        val arr = JSONArray(supabase.get("rules?select=id,text,vector&order=created_at.asc&limit=300"))
        val list = ArrayList<RuleItem>()
        for (i in 0 until arr.length()) {
            val row = arr.getJSONObject(i)
            val v = row.optJSONArray("vector")
            val vector = if (v != null && v.length() > 0) DoubleArray(v.length()) { v.optDouble(it, 0.0) } else null
            list.add(RuleItem(row.str("id"), row.str("text"), vector))
        }
        items = list
        loadedAt = now
        return list
    }

    @Synchronized
    fun clear() {
        items = null
    }
}

fun cosine(a: DoubleArray, b: DoubleArray): Double {
    if (a.isEmpty() || a.size != b.size) return -1.0
    var dot = 0.0
    var normA = 0.0
    var normB = 0.0
    for (i in a.indices) {
        dot += a[i] * b[i]
        normA += a[i] * a[i]
        normB += b[i] * b[i]
    }
    val denom = sqrt(normA) * sqrt(normB)
    return if (denom == 0.0) -1.0 else dot / denom
}

fun relevantRules(supabase: Supabase, gemini: Gemini, query: String, topK: Int): List<RuleItem> {
    val all = RuleCache.all(supabase)
    // Ít quy tắc thì gửi hết cho AI, đỡ tốn một lượt gọi Gemini
    if (all.size <= topK + 1) return all
    val q = query.trim()
    if (q.isEmpty()) return all.takeLast(topK)
    val qv = try {
        gemini.embed(q, true)
    } catch (e: Exception) {
        return all.takeLast(topK)
    }
    val query768 = DoubleArray(qv.length()) { qv.optDouble(it, 0.0) }
    return all.sortedByDescending { rule ->
        val v = rule.vector
        if (v == null) -1.0 else cosine(query768, v)
    }.take(topK)
}

fun samplesFor(supabase: Supabase, ruleIds: List<String>, max: Int): List<Sample> {
    val ids = ruleIds.filter { isSafeId(it) }
    if (ids.isEmpty() || max <= 0) return emptyList()
    val path = "cases?select=rule_id,image_b64,image_mime&rule_id=in.(" + ids.joinToString(",") +
        ")&image_b64=not.is.null&order=created_at.desc&limit=$max"
    val arr = JSONArray(supabase.get(path))
    val list = ArrayList<Sample>()
    for (i in 0 until arr.length()) {
        val row = arr.getJSONObject(i)
        val b64 = row.str("image_b64")
        if (b64.isEmpty()) continue
        list.add(Sample(row.str("rule_id"), b64, row.str("image_mime").ifEmpty { "image/jpeg" }))
    }
    return list
}

// ===== LƯU TRÊN MÁY: nhật ký gấp thếp, hội thoại =====
object StoreLock

// gapthep: bảng gấp thếp ở tab Nhật Ký. chat: hội thoại với AI. journal: dữ liệu của bản v3, giữ lại để không mất.
private val STORE_NAMES = setOf("gapthep", "chat", "journal")

class LocalStore(private val context: Context) {

    private fun file(name: String): File {
        if (name !in STORE_NAMES) throw AppError("Tên dữ liệu không hợp lệ: $name")
        return File(context.filesDir, "$name.json")
    }

    fun load(name: String): String = synchronized(StoreLock) {
        val f = file(name)
        if (f.exists()) f.readText(Charsets.UTF_8) else ""
    }

    // Bản lưu ngay trước lần ghi gần nhất, dùng khi file chính bị hỏng
    fun loadBak(name: String): String = synchronized(StoreLock) {
        file(name)
        val f = File(context.filesDir, "$name.bak.json")
        if (f.exists()) f.readText(Charsets.UTF_8) else ""
    }

    // Ghi ra file tạm rồi đổi tên, giữ thêm một bản .bak, để không mất dữ liệu nếu app tắt giữa chừng
    fun save(name: String, data: String) {
        synchronized(StoreLock) {
            val f = file(name)
            val tmp = File(context.filesDir, "$name.json.tmp")
            tmp.writeText(data, Charsets.UTF_8)
            if (f.exists()) f.copyTo(File(context.filesDir, "$name.bak.json"), overwrite = true)
            val moved = tmp.renameTo(f)
            if (!moved) {
                f.writeText(data, Charsets.UTF_8)
                tmp.delete()
            }
            Unit
        }
    }
}

// ===== ẢNH CHỤP LỆNH CỦA NHẬT KÝ: mỗi ảnh một file JPEG trong bộ nhớ riêng của app =====
// Trang mở ảnh qua địa chỉ https://aixike.local/img/<tên>, MainActivity đọc file và trả về.
object ImageStore {
    private val NAME = Regex("^[A-Za-z0-9_-]{1,80}\\.jpg$")
    const val MAX_BYTES = 15 * 1024 * 1024

    fun isSafeName(name: String): Boolean = NAME.matches(name)

    fun dir(context: Context): File {
        val d = File(context.filesDir, "gapthep_img")
        if (!d.exists()) d.mkdirs()
        return d
    }

    // Trả về null khi tên không hợp lệ, để không bao giờ đọc file ngoài thư mục ảnh
    fun fileOrNull(context: Context, name: String): File? =
        if (isSafeName(name)) File(dir(context), name) else null

    fun save(context: Context, name: String, b64: String) {
        if (!isSafeName(name)) throw AppError("Tên ảnh không hợp lệ.")
        val bytes = try {
            Base64.decode(b64, Base64.DEFAULT)
        } catch (e: IllegalArgumentException) {
            throw AppError("Ảnh bị lỗi, hãy chọn lại.")
        }
        if (bytes.size < 4 || bytes[0] != 0xFF.toByte() || bytes[1] != 0xD8.toByte()) {
            throw AppError("Ảnh không đúng định dạng JPEG, hãy chọn lại.")
        }
        if (bytes.size > MAX_BYTES) throw AppError("Ảnh quá lớn.")
        val target = File(dir(context), name)
        val tmp = File(dir(context), "$name.tmp")
        tmp.writeBytes(bytes)
        if (!tmp.renameTo(target)) {
            target.writeBytes(bytes)
            tmp.delete()
        }
    }

    // Lưu một ảnh ra Thư viện của điện thoại: Pictures/AIXIKE (ảnh app tự tạo nên không cần xin quyền).
    // Có tên: ảnh đang nằm trong Nhật Ký, chép nguyên tệp. Không có tên: trang gửi ảnh dạng base64.
    fun export(context: Context, name: String, b64: String, title: String): JSONObject {
        val bytes = if (name.isNotEmpty()) {
            val f = fileOrNull(context, name)
            if (f == null || !f.exists()) throw AppError("Không tìm thấy ảnh này trong máy.")
            f.readBytes()
        } else {
            try {
                Base64.decode(b64, Base64.DEFAULT)
            } catch (e: IllegalArgumentException) {
                throw AppError("Ảnh bị lỗi, hãy mở lại ảnh rồi thử lần nữa.")
            }
        }
        if (bytes.size > MAX_BYTES) throw AppError("Ảnh quá lớn.")
        val jpg = bytes.size > 3 && bytes[0] == 0xFF.toByte() && bytes[1] == 0xD8.toByte()
        val png = bytes.size > 3 && bytes[0] == 0x89.toByte() && bytes[1] == 0x50.toByte()
        if (!jpg && !png) throw AppError("Ảnh không đúng định dạng.")
        val clean = title.replace(Regex("[^A-Za-z0-9_-]"), "").take(60)
            .ifEmpty { "XIKE_" + SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(Date()) }
        val file = clean + (if (jpg) ".jpg" else ".png")
        val resolver = context.contentResolver
        val values = ContentValues()
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, file)
        values.put(MediaStore.MediaColumns.MIME_TYPE, if (jpg) "image/jpeg" else "image/png")
        values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/AIXIKE")
        values.put(MediaStore.MediaColumns.IS_PENDING, 1)
        val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
            ?: throw AppError("Không tạo được ảnh trong Thư viện.")
        try {
            val out = resolver.openOutputStream(uri) ?: throw AppError("Không ghi được ảnh vào Thư viện.")
            out.use { it.write(bytes) }
            val done = ContentValues()
            done.put(MediaStore.MediaColumns.IS_PENDING, 0)
            resolver.update(uri, done, null, null)
        } catch (e: Exception) {
            try {
                resolver.delete(uri, null, null)
            } catch (ignored: Exception) {
            }
            if (e is AppError) throw e
            throw AppError(e.message ?: "không rõ lỗi")
        }
        return JSONObject().put("name", file).put("folder", "Pictures/AIXIKE").put("size", bytes.size)
    }

    fun delete(context: Context, name: String): Boolean {
        val f = fileOrNull(context, name) ?: return false
        return f.delete()
    }

    // Xoá các ảnh không còn nằm trong danh sách cần giữ
    fun prune(context: Context, keep: Set<String>): Int {
        var removed = 0
        for (f in dir(context).listFiles().orEmpty()) {
            if (f.name !in keep && f.delete()) removed++
        }
        return removed
    }
}

// ===== SAO LƯU VÀ KHÔI PHỤC NHẬT KÝ =====
// File .zip gồm gapthep.json và thư mục img/, lưu ở Download/AIXIKE (không cần xin quyền).
object Backup {
    private const val JSON_ENTRY = "gapthep.json"
    private const val MAX_JSON = 20 * 1024 * 1024

    fun export(context: Context, store: LocalStore, images: List<String>): JSONObject {
        val data = store.load("gapthep")
        if (data.isBlank()) throw AppError("Chưa có dữ liệu để sao lưu.")
        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm", Locale.US).format(Date())
        val name = "XIKE-GOLD_$stamp.zip"
        val resolver = context.contentResolver
        val values = ContentValues()
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, name)
        values.put(MediaStore.MediaColumns.MIME_TYPE, "application/zip")
        values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/AIXIKE")
        values.put(MediaStore.MediaColumns.IS_PENDING, 1)
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
            ?: throw AppError("Không tạo được file trong thư mục Download.")
        var count = 0
        try {
            val out = resolver.openOutputStream(uri) ?: throw AppError("Không ghi được file sao lưu.")
            ZipOutputStream(BufferedOutputStream(out)).use { zip ->
                zip.putNextEntry(ZipEntry(JSON_ENTRY))
                zip.write(data.toByteArray(Charsets.UTF_8))
                zip.closeEntry()
                for (img in images.distinct()) {
                    val f = ImageStore.fileOrNull(context, img) ?: continue
                    if (!f.exists()) continue
                    zip.putNextEntry(ZipEntry("img/$img"))
                    f.inputStream().use { it.copyTo(zip) }
                    zip.closeEntry()
                    count++
                }
            }
            val done = ContentValues()
            done.put(MediaStore.MediaColumns.IS_PENDING, 0)
            resolver.update(uri, done, null, null)
        } catch (e: Exception) {
            try {
                resolver.delete(uri, null, null)
            } catch (ignored: Exception) {
            }
            if (e is AppError) throw e
            throw AppError("Lỗi khi sao lưu: " + (e.message ?: "không rõ"))
        }
        return JSONObject().put("name", name).put("folder", "Download/AIXIKE").put("images", count)
    }

    // Đọc file .zip người dùng chọn, kiểm tra xong mới thay dữ liệu đang có
    fun restore(context: Context, store: LocalStore, uri: Uri): JSONObject {
        val temp = File(context.cacheDir, "restore_img")
        temp.deleteRecursively()
        temp.mkdirs()
        var json: String? = null
        var count = 0
        try {
            val input = context.contentResolver.openInputStream(uri) ?: throw AppError("Không mở được file đã chọn.")
            ZipInputStream(BufferedInputStream(input)).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    if (entry.isDirectory) continue
                    val entryName = entry.name
                    if (entryName == JSON_ENTRY) {
                        json = readLimited(zip, MAX_JSON).toString(Charsets.UTF_8)
                    } else if (entryName.startsWith("img/")) {
                        val img = entryName.substring(4)
                        if (!ImageStore.isSafeName(img)) continue
                        File(temp, img).outputStream().use { out -> copyLimited(zip, out, ImageStore.MAX_BYTES) }
                        count++
                    }
                }
            }
        } catch (e: Exception) {
            temp.deleteRecursively()
            if (e is AppError) throw e
            throw AppError("Không đọc được file này. Hãy chọn đúng file .zip đã sao lưu.")
        }
        val data = json
        // Chấp nhận dạng của bảng gốc (tierDays) và dạng của bản v4 đầu tiên (cfg)
        val valid = data != null && try {
            val root = JSONObject(data)
            root.has("tierDays") || root.has("cfg")
        } catch (e: Exception) {
            false
        }
        if (data == null || !valid) {
            temp.deleteRecursively()
            throw AppError("File này không phải bản sao lưu nhật ký XIKE GOLD.")
        }
        val dir = ImageStore.dir(context)
        for (f in temp.listFiles().orEmpty()) {
            val target = File(dir, f.name)
            if (!f.renameTo(target)) {
                f.copyTo(target, overwrite = true)
                f.delete()
            }
        }
        temp.deleteRecursively()
        store.save("gapthep", data)
        return JSONObject().put("data", data).put("images", count)
    }

    private fun readLimited(input: InputStream, max: Int): ByteArray {
        val out = ByteArrayOutputStream()
        copyLimited(input, out, max)
        return out.toByteArray()
    }

    private fun copyLimited(input: InputStream, out: OutputStream, max: Int) {
        val buf = ByteArray(64 * 1024)
        var total = 0L
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            total += n
            if (total > max) throw AppError("File sao lưu có mục quá lớn.")
            out.write(buf, 0, n)
        }
    }
}
