package com.example.aixike

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice as TtsVoice
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

const val REQ_MIC = 4104
private const val GOOGLE_TTS = "com.google.android.tts"

// 🗣️ Giọng nói cho tab AI: nghe tiếng Việt thành chữ và đọc to câu trả lời, dùng bộ nghe / bộ đọc có sẵn của Android.
// Trang gọi qua Bridge (voiceInfo, voiceListen, voiceStop, voiceSpeak...), app báo lại bằng window.__xkVoice({...}).
// Lớp này chỉ chuyển tiếng thành chữ và ngược lại: không đặt lệnh, không gửi gì sang VPS hay MT5.
// Mọi hàm chạy trên luồng chính (bắt buộc với SpeechRecognizer); mỗi lần nghe / đọc có số riêng để bỏ qua báo cáo đến muộn.
class VoiceBox(private val activity: MainActivity, private val emit: (JSONObject) -> Unit) {

    private val main = Handler(Looper.getMainLooper())
    private val audio = activity.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    // ----- nghe -----
    private var rec: SpeechRecognizer? = null
    private var hearNo = 0
    private var waitPermission = false
    private var levelAt = 0L

    // ----- đọc -----
    // Một lần đọc: các câu, tốc độ, độ cao (cao hơn 1 nghe trong hơn), tên giọng ("" = tự chọn), bộ đọc ("" = tự chọn), số lần đọc
    private class Say(val list: List<String>, val speed: Float, val pitch: Float, val voice: String, val engine: String, val no: Int)

    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var ttsState = ""                       // "" đang mở / ok / novoice (máy chưa có giọng Việt) / none (không có bộ đọc)
    private var ttsAsked = ""                       // bộ đọc trang yêu cầu khi mở lần này
    private var ttsUsed = ""                        // bộ đọc đang dùng thật
    private val ttsTry = ArrayDeque<String>()       // các bộ đọc sẽ thử tiếp nếu bộ đang mở không có tiếng Việt ("" = mặc định của máy)
    private var waiting: Say? = null
    private var now: Say? = null
    private var wantList = false                    // trang đang chờ danh sách giọng
    private var netBadUntil = 0L                    // giọng cần mạng vừa lỗi: tạm dùng giọng không cần mạng tới giờ này
    private var sayNo = 0
    private var focus: AudioFocusRequest? = null

    private fun send(type: String, state: String, vararg more: Pair<String, Any>) {
        val o = JSONObject().put("type", type).put("state", state)
        for ((k, v) in more) o.put(k, v)
        emit(o)
    }

    fun info(): JSONObject = JSONObject()
        .put("hear", SpeechRecognizer.isRecognitionAvailable(activity))
        .put("mic", activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
        .put("tts", ttsState)
        .put("voice", if (ttsState == "ok") tts?.voice?.name.orEmpty() else "")

    // ===== NGHE =====
    fun listen() = main.post {
        stopSpeaking()
        stopHearing()
        if (!SpeechRecognizer.isRecognitionAvailable(activity)) {
            send("hear", "error", "code" to "none")
            return@post
        }
        if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            waitPermission = true
            activity.requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC)
            return@post
        }
        startHearing()
    }

    // Người dùng vừa trả lời hộp xin quyền micro
    fun onPermission(granted: Boolean) {
        if (!waitPermission) return
        waitPermission = false
        if (granted) main.postDelayed({ startHearing() }, 350)      // chờ hộp xin quyền đóng hẳn
        else send("hear", "error", "code" to "denied")
    }

    private fun startHearing() {
        stopHearing()
        val no = ++hearNo
        val r = SpeechRecognizer.createSpeechRecognizer(activity)
        rec = r
        r.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) { if (no == hearNo) send("hear", "ready") }
            override fun onBeginningOfSpeech() { if (no == hearNo) send("hear", "speech") }
            // Độ to của tiếng nói (khoảng -2..10 dB) cho dải sóng âm trên màn hình, tối đa 12 lần mỗi giây
            override fun onRmsChanged(rmsdB: Float) {
                val t = System.currentTimeMillis()
                if (no != hearNo || t - levelAt < 80) return
                levelAt = t
                send("hear", "level", "v" to ((rmsdB + 2f) / 12f).coerceIn(0f, 1f).toDouble())
            }
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() { if (no == hearNo) send("hear", "end") }
            override fun onPartialResults(partial: Bundle?) {
                if (no != hearNo) return
                val t = best(partial)
                if (t.isNotEmpty()) send("hear", "partial", "text" to t)
            }
            override fun onResults(results: Bundle?) {
                if (no != hearNo) return
                val t = best(results)
                stopHearing()
                if (t.isEmpty()) send("hear", "error", "code" to "nothing") else send("hear", "final", "text" to t)
            }
            override fun onError(error: Int) {
                if (no != hearNo) return
                stopHearing()
                send("hear", "error", "code" to errName(error), "n" to error)
            }
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "vi-VN")
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "vi-VN")
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        try {
            r.startListening(i)
        } catch (e: Exception) {
            stopHearing()
            send("hear", "error", "code" to "other")
        }
    }

    private fun best(b: Bundle?): String =
        b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim().orEmpty()

    private fun errName(e: Int): String = when (e) {
        SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "nothing"
        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT,
        SpeechRecognizer.ERROR_SERVER, SpeechRecognizer.ERROR_SERVER_DISCONNECTED -> "network"
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "denied"
        SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED, SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE -> "lang"
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY, SpeechRecognizer.ERROR_TOO_MANY_REQUESTS -> "busy"
        SpeechRecognizer.ERROR_AUDIO -> "audio"
        else -> "other"
    }

    private fun stopHearing() {
        hearNo++                                    // báo cáo của lần nghe cũ (nếu còn) bị bỏ qua
        val r = rec ?: return
        rec = null
        try { r.cancel() } catch (e: Exception) { /* bộ nghe đã tắt */ }
        try { r.destroy() } catch (e: Exception) { /* bộ nghe đã tắt */ }
    }

    // ===== ĐỌC =====
    fun speak(parts: JSONArray?, rate: Double, pitch: Double, voice: String, engine: String) = main.post {
        stopHearing()
        stopSpeaking()
        val list = ArrayList<String>()
        if (parts != null) for (i in 0 until minOf(parts.length(), 200)) {
            val t = parts.optString(i, "").trim()
            if (t.isNotEmpty()) list.add(t.take(TextToSpeech.getMaxSpeechInputLength() - 10))
        }
        val no = ++sayNo
        if (list.isEmpty()) {
            send("say", "done")
            return@post
        }
        val s = Say(list, rate.toFloat().coerceIn(0.6f, 1.8f), pitch.toFloat().coerceIn(0.7f, 1.5f), voice, engine, no)
        if (ttsState == "ok" && ttsReady && ttsAsked == engine) {
            sayNow(s, 0)
            return@post
        }
        waiting = s
        needTts(engine)
    }

    // Danh sách giọng Việt của bộ đọc, để người dùng nghe thử và chọn
    fun list(engine: String) = main.post {
        wantList = true
        if (ttsState == "ok" && ttsReady && ttsAsked == engine) sendList() else needTts(engine)
    }

    private fun sendList() {
        wantList = false
        val t = tts
        val voices = JSONArray()
        val engines = JSONArray()
        if (t != null && ttsState == "ok") {
            for (v in viVoices(t).sortedWith(compareBy({ it.name.removeSuffix("-network").removeSuffix("-local") }, { !it.isNetworkConnectionRequired }))) {
                voices.put(JSONObject().put("name", v.name).put("net", v.isNetworkConnectionRequired).put("quality", v.quality))
            }
            try {
                for (e in t.engines) engines.put(JSONObject().put("name", e.name).put("label", e.label ?: e.name))
            } catch (e: Exception) { /* không đọc được danh sách bộ đọc */ }
        }
        send("voices", if (ttsState == "ok") "ok" else "error", "code" to ttsState, "voices" to voices, "engines" to engines, "engine" to ttsUsed)
    }

    // Mở bộ đọc: bộ người dùng chọn → bộ đọc của Google (giọng nét hơn) → bộ mặc định của máy
    private fun needTts(engine: String) {
        if (tts != null && !ttsReady && ttsAsked == engine) return      // đang mở đúng bộ này rồi
        ttsAsked = engine
        ttsTry.clear()
        if (engine.isNotEmpty()) ttsTry.add(engine)
        if (hasGoogleTts() && engine != GOOGLE_TTS) ttsTry.add(GOOGLE_TTS)
        ttsTry.add("")
        openTts(ttsTry.removeFirst())
    }

    private fun openTts(engine: String) {
        closeTts()
        ttsState = ""
        ttsUsed = engine
        lateinit var made: TextToSpeech
        val cb = TextToSpeech.OnInitListener { status -> main.post { if (tts === made) onTtsOpen(status) } }
        made = if (engine.isEmpty()) TextToSpeech(activity.applicationContext, cb) else TextToSpeech(activity.applicationContext, cb, engine)
        tts = made
    }

    private fun onTtsOpen(status: Int) {
        val t = tts ?: return
        val ok = status == TextToSpeech.SUCCESS && t.setLanguage(Locale.forLanguageTag("vi-VN")) >= TextToSpeech.LANG_AVAILABLE
        if (!ok) {
            if (ttsTry.isNotEmpty()) {              // bộ đọc này không có tiếng Việt: thử bộ kế tiếp
                openTts(ttsTry.removeFirst())
                return
            }
            ttsReady = true
            ttsState = if (status == TextToSpeech.SUCCESS) "novoice" else "none"
            val had = waiting != null
            waiting = null
            if (wantList) sendList()
            if (had) send("say", "error", "code" to ttsState)
            return
        }
        if (ttsUsed.isEmpty()) ttsUsed = t.defaultEngine.orEmpty()
        t.setAudioAttributes(speechAttrs())
        t.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) { main.post { if (mine(id) && idx(id) == 0) send("say", "start") } }
            override fun onDone(id: String?) { main.post { if (mine(id) && id!!.endsWith(":end")) finishSay("done") } }
            @Deprecated("Android cũ")
            override fun onError(id: String?) { main.post { if (mine(id)) sayFailed(id, 0) } }
            override fun onError(id: String?, errorCode: Int) { main.post { if (mine(id)) sayFailed(id, errorCode) } }
        })
        ttsReady = true
        ttsState = "ok"
        if (wantList) sendList()
        val w = waiting
        waiting = null
        if (w != null && w.no == sayNo) sayNow(w, 0)
    }

    private fun sayFailed(id: String?, code: Int) {
        val s = now
        val net = code == TextToSpeech.ERROR_NETWORK || code == TextToSpeech.ERROR_NETWORK_TIMEOUT
        // Giọng nét cần mạng mà mạng yếu: đọc tiếp ngay từ câu đang dở bằng giọng không cần mạng
        if (s != null && tts?.voice?.isNetworkConnectionRequired == true && System.currentTimeMillis() >= netBadUntil) {
            netBadUntil = System.currentTimeMillis() + 5 * 60_000L
            sayNow(Say(s.list, s.speed, s.pitch, s.voice, s.engine, ++sayNo), maxOf(0, idx(id)))
            return
        }
        finishSay("error", if (net) "network" else if (code == TextToSpeech.ERROR_NOT_INSTALLED_YET) "novoice" else "other")
    }

    private fun hasGoogleTts(): Boolean = try {
        activity.packageManager.getPackageInfo(GOOGLE_TTS, 0)
        true
    } catch (e: PackageManager.NameNotFoundException) { false }

    private fun viVoices(t: TextToSpeech): List<TtsVoice> = try {
        t.voices.orEmpty().filter { it.locale.language == "vi" && TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED !in it.features.orEmpty() }
            .sortedBy { it.name }                   // thứ tự cố định: lần nào mở app cũng tự chọn cùng một giọng
    } catch (e: Exception) { emptyList() }

    // Giọng người dùng chọn; không chọn thì lấy giọng nét nhất (bản qua mạng của Google nét hơn bản trong máy)
    private fun applyVoice(t: TextToSpeech, name: String) {
        try {
            val offline = System.currentTimeMillis() < netBadUntil
            val all = viVoices(t)
            val usable = all.filter { !offline || !it.isNetworkConnectionRequired }
            val picked = usable.firstOrNull { it.name == name }
                ?: usable.firstOrNull { name.endsWith("-network") && it.name == name.removeSuffix("-network") + "-local" }
                ?: usable.maxWithOrNull(compareBy<TtsVoice>({ it.quality }, { it.isNetworkConnectionRequired }))
            if (picked != null) t.voice = picked
        } catch (e: Exception) { /* bộ đọc không cho chọn giọng: dùng giọng mặc định */ }
    }

    private fun mine(id: String?) = id != null && id.startsWith("$sayNo:")
    private fun idx(id: String?) = id?.split(":")?.getOrNull(1)?.toIntOrNull() ?: -1

    private fun sayNow(s: Say, from: Int) {
        val t = tts ?: return
        now = s
        applyVoice(t, s.voice)
        t.setSpeechRate(s.speed)
        t.setPitch(s.pitch)
        takeFocus()
        for (i in from until s.list.size) {
            val id = "${s.no}:$i" + if (i == s.list.size - 1) ":end" else ""
            if (t.speak(s.list[i], if (i == from) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, id) != TextToSpeech.SUCCESS) {
                ttsState = "none"                   // bộ đọc bị tắt giữa chừng: lần sau mở lại
                finishSay("error", "other")
                return
            }
        }
    }

    private fun finishSay(state: String, code: String = "") {
        sayNo++
        now = null
        if (state == "error") tts?.stop()
        dropFocus()
        send("say", state, "code" to code)
    }

    private fun stopSpeaking() {
        sayNo++
        waiting = null
        now = null
        tts?.stop()
        dropFocus()
    }

    private fun speechAttrs() = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_MEDIA)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .build()

    // Đang mở nhạc thì nhạc nhỏ lại trong lúc đọc; có cuộc gọi tới thì ngừng đọc
    private fun takeFocus() {
        dropFocus()
        val f = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
            .setAudioAttributes(speechAttrs())
            .setOnAudioFocusChangeListener({ c ->
                if (c == AudioManager.AUDIOFOCUS_LOSS || c == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) {
                    stopSpeaking()
                    send("say", "stopped")
                }
            }, main)
            .build()
        focus = f
        audio.requestAudioFocus(f)
    }

    private fun dropFocus() {
        focus?.let { audio.abandonAudioFocusRequest(it) }
        focus = null
    }

    // ===== CHUNG =====
    fun stop() = main.post {
        waitPermission = false
        stopHearing()
        stopSpeaking()
    }

    // App ra nền: tắt micro và ngừng đọc (hộp xin quyền micro cũng làm app tạm dừng: khi đó chưa nghe nên không ảnh hưởng)
    fun onPause() {
        val was = rec != null || focus != null || waiting != null
        stopHearing()
        stopSpeaking()
        if (was) send("all", "stopped")
    }

    // Mở trang tải giọng đọc tiếng Việt của máy
    fun installVoice() = main.post {
        val go = listOf(
            Intent("com.android.settings.TTS_SETTINGS"),
            Intent(TextToSpeech.Engine.ACTION_INSTALL_TTS_DATA),
            Intent(android.provider.Settings.ACTION_SETTINGS)
        )
        for (i in go) {
            try {
                activity.startActivity(i)
                return@post
            } catch (e: Exception) { /* máy không có trang này: thử trang sau */ }
        }
    }

    private fun closeTts() {
        val t = tts
        tts = null
        ttsReady = false
        try { t?.shutdown() } catch (e: Exception) { /* đã tắt */ }
    }

    fun close() {
        stopHearing()
        stopSpeaking()
        closeTts()
    }
}
