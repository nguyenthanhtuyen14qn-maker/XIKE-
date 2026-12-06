// =====================================================================
// XI KE LAUNCHER - TRỢ LÝ AI (AI AGENT)
// Lõi XI KE nhận câu nói/câu gõ, gửi cho "bộ não" AI (Gemini hoặc Claude, theo API key
// bạn nhập trong bảng cấu hình). AI tự chọn và gọi các công cụ trên điện thoại
// (mở ứng dụng, hẹn giờ, báo thức, gọi điện, nhắn tin, chỉ đường, đèn pin...)
// rồi trả lời ngắn gọn bằng tiếng Việt để đọc to.
// Gọi thẳng REST API bằng HttpURLConnection (launcher không dùng thư viện ngoài).
// =====================================================================
package xike.launcher

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Một công cụ AI được phép dùng. params: tên -> (kiểu, mô tả); kiểu: string | integer | boolean. */
class AgentTool(
    val name: String,
    val description: String,
    val params: List<Triple<String, String, String>> = emptyList(),
    val required: List<String> = emptyList(),
)

/** Điện thoại thực hiện công cụ (chạy ở luồng nền, tự chuyển sang luồng giao diện khi cần). */
interface AgentHands {
    fun run(tool: String, args: JSONObject): String
}

class XikeAgent(private val hands: AgentHands) {
    enum class Provider { GEMINI, CLAUDE }

    class Config(
        val provider: Provider,
        val key: String,
        val model: String,
        val userName: String,
    )

    class AgentError(msg: String) : Exception(msg)

    // Trí nhớ hội thoại (chỉ nối thêm, không sửa); quên sau 5 phút không dùng
    private var history = JSONArray()
    private var historyFor: Provider? = null
    private var lastUse = 0L

    fun forget() { history = JSONArray(); historyFor = null }

    /** Chạy ở luồng nền. Trả về câu trả lời cuối cùng (ngắn, để đọc to). */
    fun ask(cfg: Config, text: String, now: String, step: (String) -> Unit): String {
        val t = System.currentTimeMillis()
        if (historyFor != cfg.provider || t - lastUse > 5 * 60_000L || history.length() > 40) forget()
        historyFor = cfg.provider
        lastUse = t
        val userText = "[$now]\n$text"
        return when (cfg.provider) {
            Provider.CLAUDE -> askClaude(cfg, userText, step)
            Provider.GEMINI -> askGemini(cfg, userText, step)
        }
    }

    private fun system(cfg: Config) = """
Bạn là XI KE, trợ lý AI điều khiển điện thoại Android của ${cfg.userName}, chạy ngay trên màn hình chính (launcher).
Người dùng thường nói bằng giọng nói tiếng Việt, nên câu chữ có thể bị nhận sai, thiếu dấu hoặc sai chính tả tên ứng dụng: hãy đoán ý hợp lý nhất.
Khi người dùng muốn làm gì trên máy, hãy dùng công cụ để làm luôn, không hỏi lại nếu đã đủ thông tin. Có thể gọi nhiều công cụ liên tiếp cho yêu cầu nhiều bước.
Nếu không chắc tên ứng dụng, gọi list_apps để xem danh sách rồi chọn tên đúng.
Khi gọi điện hay nhắn tin cho một người theo tên, gọi find_contact trước để lấy số; nếu có nhiều người trùng tên thì chọn người khớp nhất, chỉ hỏi lại khi thật sự không đoán được.
Với câu hỏi kiến thức thông thường thì tự trả lời; với tin tức, giá cả, thời tiết hoặc thứ cần dữ liệu mới thì dùng web_search.
Câu trả lời cuối cùng sẽ được đọc to: trả lời bằng tiếng Việt tự nhiên, ngắn gọn 1-2 câu, không dùng markdown, không dùng danh sách, không dùng biểu tượng cảm xúc.
Gọi người dùng là "${cfg.userName}".
""".trim()

    // ------------------------------------------------------------------ Claude
    private fun askClaude(cfg: Config, userText: String, step: (String) -> Unit): String {
        history.put(JSONObject().put("role", "user").put("content", userText))
        repeat(MAX_STEPS) {
            val body = JSONObject()
                .put("model", cfg.model)
                .put("max_tokens", 4096)
                .put("system", system(cfg))
                .put("tools", claudeTools())
                .put("messages", history)
                .put("output_config", JSONObject().put("effort", "low"))      // nhanh: điều khiển máy không cần nghĩ sâu
                .put("cache_control", JSONObject().put("type", "ephemeral"))  // lưu đệm phần đầu cố định cho rẻ, nhanh
            val withFallback = cfg.model in FALLBACK_MODELS
            if (withFallback) body.put("fallbacks", "default")                // mô hình từ chối thì tự chuyển mô hình dự phòng
            val headers = mutableMapOf(
                "x-api-key" to cfg.key,
                "anthropic-version" to "2026-10-21",
                "content-type" to "application/json",
            )
            if (withFallback) headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
            val res = post("https://api.anthropic.com/v1/messages", headers, body, "Claude")
            val content = res.optJSONArray("content") ?: JSONArray()
            // Giữ nguyên toàn bộ nội dung trả về (kể cả khối thinking) trong lịch sử
            history.put(JSONObject().put("role", "assistant").put("content", content))
            when (res.optString("stop_reason")) {
                "tool_use" -> {
                    val results = JSONArray()
                    for (i in 0 until content.length()) {
                        val b = content.getJSONObject(i)
                        if (b.optString("type") != "tool_use") continue
                        val name = b.optString("name")
                        step(name)
                        val out = runCatching { hands.run(name, b.optJSONObject("input") ?: JSONObject()) }
                        results.put(JSONObject()
                            .put("type", "tool_result")
                            .put("tool_use_id", b.optString("id"))
                            .put("content", out.getOrElse { "Lỗi: ${it.message}" })
                            .apply { if (out.isFailure) put("is_error", true) })
                    }
                    history.put(JSONObject().put("role", "user").put("content", results))
                }
                "refusal" -> { forget(); return "Xin lỗi, yêu cầu này mình không làm được." }
                "pause_turn" -> Unit   // tiếp tục vòng sau với cùng lịch sử
                else -> return textOf(content).ifBlank { "Xong." }
            }
        }
        return "Mình đã làm xong các bước có thể."
    }

    private fun textOf(content: JSONArray): String {
        val sb = StringBuilder()
        for (i in 0 until content.length()) {
            val b = content.getJSONObject(i)
            if (b.optString("type") == "text") sb.append(b.optString("text")).append(' ')
        }
        return sb.toString().trim()
    }

    private fun claudeTools(): JSONArray {
        val arr = JSONArray()
        for (t in TOOLS) {
            val props = JSONObject()
            for ((n, type, desc) in t.params) props.put(n, JSONObject().put("type", type).put("description", desc))
            arr.put(JSONObject()
                .put("name", t.name)
                .put("description", t.description)
                .put("input_schema", JSONObject().put("type", "object").put("properties", props).put("required", JSONArray(t.required))))
        }
        return arr
    }

    // ------------------------------------------------------------------ Gemini
    private fun askGemini(cfg: Config, userText: String, step: (String) -> Unit): String {
        history.put(JSONObject().put("role", "user").put("parts", JSONArray().put(JSONObject().put("text", userText))))
        repeat(MAX_STEPS) {
            val body = JSONObject()
                .put("systemInstruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", system(cfg)))))
                .put("contents", history)
                .put("tools", JSONArray().put(JSONObject().put("functionDeclarations", geminiTools())))
                .put("generationConfig", JSONObject().put("maxOutputTokens", 2048))
            val url = "https://generativelanguage.googleapis.com/v1beta/models/${cfg.model.trim()}:generateContent"
            val res = post(url, mapOf("x-goog-api-key" to cfg.key, "content-type" to "application/json"), body, "Gemini")
            val cand = res.optJSONArray("candidates")?.optJSONObject(0)
                ?: throw AgentError("Gemini không trả lời (${res.optJSONObject("promptFeedback")?.optString("blockReason") ?: "trống"})")
            val content = cand.optJSONObject("content") ?: JSONObject().put("role", "model").put("parts", JSONArray())
            if (!content.has("role")) content.put("role", "model")
            // Giữ nguyên các phần trả về (kể cả chữ ký suy nghĩ) trong lịch sử
            history.put(content)
            val parts = content.optJSONArray("parts") ?: JSONArray()
            val replies = JSONArray()
            val text = StringBuilder()
            for (i in 0 until parts.length()) {
                val p = parts.getJSONObject(i)
                val call = p.optJSONObject("functionCall")
                if (call != null) {
                    val name = call.optString("name")
                    step(name)
                    val out = runCatching { hands.run(name, call.optJSONObject("args") ?: JSONObject()) }
                        .getOrElse { "Lỗi: ${it.message}" }
                    val fr = JSONObject().put("name", name).put("response", JSONObject().put("result", out))
                    if (call.has("id")) fr.put("id", call.optString("id"))
                    replies.put(JSONObject().put("functionResponse", fr))
                } else if (p.has("text") && !p.optBoolean("thought")) {
                    text.append(p.optString("text")).append(' ')
                }
            }
            if (replies.length() == 0) return text.toString().trim().ifBlank { "Xong." }
            history.put(JSONObject().put("role", "user").put("parts", replies))
        }
        return "Mình đã làm xong các bước có thể."
    }

    private fun geminiTools(): JSONArray {
        val arr = JSONArray()
        for (t in TOOLS) {
            val d = JSONObject().put("name", t.name).put("description", t.description)
            if (t.params.isNotEmpty()) {
                val props = JSONObject()
                for ((n, type, desc) in t.params) props.put(n, JSONObject().put("type", type.uppercase()).put("description", desc))
                d.put("parameters", JSONObject().put("type", "OBJECT").put("properties", props).put("required", JSONArray(t.required)))
            }
            arr.put(d)
        }
        return arr
    }

    // ------------------------------------------------------------------ HTTP
    private fun post(url: String, headers: Map<String, String>, body: JSONObject, who: String): JSONObject {
        val c = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"; doOutput = true
            connectTimeout = 15000; readTimeout = 90000
            headers.forEach { (k, v) -> setRequestProperty(k, v) }
        }
        try {
            c.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            val code = c.responseCode
            val txt = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
            if (code !in 200..299) {
                val msg = runCatching { JSONObject(txt).optJSONObject("error")?.optString("message") }.getOrNull().orEmpty()
                throw AgentError(when (code) {
                    400 -> if (msg.contains("API key", true)) "API key $who không đúng." else "$who báo lỗi yêu cầu: ${msg.take(120)}"
                    401, 403 -> "API key $who không đúng hoặc chưa được cấp quyền."
                    404 -> "Không tìm thấy mô hình AI \"${body.optString("model").ifEmpty { "đã chọn" }}\" của $who. Kiểm tra tên mô hình trong cấu hình."
                    429 -> "$who đang hết hạn mức sử dụng, thử lại sau."
                    500, 502, 503, 529 -> "$who đang quá tải, thử lại sau giây lát."
                    else -> "$who lỗi $code: ${msg.take(120)}"
                })
            }
            return JSONObject(txt)
        } catch (e: java.io.IOException) {
            throw AgentError("Không kết nối được $who. Kiểm tra mạng.")
        } finally { c.disconnect() }
    }

    companion object {
        private const val MAX_STEPS = 8
        private val FALLBACK_MODELS = setOf("claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2", "claude-sonnet-5-5")
        const val DEFAULT_CLAUDE = "claude-opus-5-5"
        const val DEFAULT_GEMINI = "gemini-3.8-flash"

        private fun p(n: String, type: String, d: String) = Triple(n, type, d)

        val TOOLS = listOf(
            AgentTool("open_app", "Mở một ứng dụng đã cài trên máy theo tên (vd Zalo, Facebook, YouTube, Máy ảnh).",
                listOf(p("name", "string", "Tên ứng dụng")), listOf("name")),
            AgentTool("list_apps", "Liệt kê tên tất cả ứng dụng đã cài, để chọn đúng tên khi không chắc."),
            AgentTool("web_search", "Tìm trên Google và mở kết quả trong trình duyệt. Dùng cho tin tức, giá cả, thời tiết, thông tin mới.",
                listOf(p("query", "string", "Từ khoá tìm kiếm")), listOf("query")),
            AgentTool("open_url", "Mở một địa chỉ web.", listOf(p("url", "string", "Địa chỉ đầy đủ, bắt đầu bằng https://")), listOf("url")),
            AgentTool("set_timer", "Đặt hẹn giờ đếm ngược.",
                listOf(p("seconds", "integer", "Số giây"), p("label", "string", "Tên hẹn giờ (không bắt buộc)")), listOf("seconds")),
            AgentTool("set_alarm", "Đặt báo thức vào giờ cụ thể trong ngày (24 giờ).",
                listOf(p("hour", "integer", "Giờ 0-23"), p("minute", "integer", "Phút 0-59"), p("label", "string", "Tên báo thức (không bắt buộc)")),
                listOf("hour", "minute")),
            AgentTool("find_contact", "Tìm số điện thoại trong danh bạ theo tên (vd mẹ, anh Hùng, vợ). Dùng trước dial/compose_sms khi người dùng nói tên thay vì số.",
                listOf(p("name", "string", "Tên hoặc một phần tên người cần tìm")), listOf("name")),
            AgentTool("dial", "Mở trình gọi điện với số điện thoại đã điền sẵn (người dùng bấm gọi).",
                listOf(p("number", "string", "Số điện thoại")), listOf("number")),
            AgentTool("compose_sms", "Mở ứng dụng tin nhắn với người nhận và nội dung điền sẵn (người dùng bấm gửi).",
                listOf(p("number", "string", "Số điện thoại người nhận"), p("text", "string", "Nội dung tin nhắn")), listOf("number", "text")),
            AgentTool("navigate", "Mở bản đồ chỉ đường tới một địa điểm.",
                listOf(p("destination", "string", "Địa điểm đến")), listOf("destination")),
            AgentTool("flashlight", "Bật hoặc tắt đèn pin.", listOf(p("on", "boolean", "true = bật, false = tắt")), listOf("on")),
            AgentTool("open_settings", "Mở một trang cài đặt Android.",
                listOf(p("page", "string", "Một trong: wifi, bluetooth, display, sound, battery, location, apps, data, notifications, main")),
                listOf("page")),
            AgentTool("play_media", "Phát nhạc hoặc video theo tên bài hát, ca sĩ hoặc chủ đề (YouTube hoặc ứng dụng nhạc).",
                listOf(p("query", "string", "Tên bài, ca sĩ hoặc nội dung cần phát")), listOf("query")),
            AgentTool("device_status", "Xem pin, đang sạc hay không, bộ nhớ RAM, dung lượng trống của máy."),
            AgentTool("launcher_action", "Thao tác trên launcher XI KE.",
                listOf(p("action", "string", "Một trong: open_drawer (mở kho ứng dụng), settings (bảng cấu hình XI KE), open_claude (mở app Claude), open_gemini (mở trợ lý Gemini của máy để người dùng nói chuyện trực tiếp với Gemini)")),
                listOf("action")),
        )
    }
}
