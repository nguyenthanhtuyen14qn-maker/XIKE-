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

    // ----- đọc -----
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var ttsState = ""                       // "" đang mở / ok / novoice (máy chưa có giọng Việt) / none (không có bộ đọc)
    private var ttsEngine: String? = null
    private var waiting: Triple<List<String>, Float, Int>? = null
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
            override fun onRmsChanged(rmsdB: Float) {}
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
    fun speak(parts: JSONArray?, rate: Double) = main.post {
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
        val speed = rate.toFloat().coerceIn(0.6f, 1.8f)
        if (tts != null && ttsReady && ttsState == "ok") {
            sayNow(list, speed, no)
            return@post
        }
        waiting = Triple(list, speed, no)
        // Chưa mở, hoặc lần trước máy chưa có giọng Việt (có thể vừa tải xong): mở lại từ đầu
        if (tts == null || ttsReady) openTts(null)
    }

    private fun openTts(engine: String?) {
        closeTts()
        ttsState = ""
        ttsEngine = engine
        lateinit var made: TextToSpeech
        val cb = TextToSpeech.OnInitListener { status -> main.post { if (tts === made) onTtsOpen(status) } }
        made = if (engine == null) TextToSpeech(activity.applicationContext, cb) else TextToSpeech(activity.applicationContext, cb, engine)
        tts = made
    }

    private fun onTtsOpen(status: Int) {
        val t = tts ?: return
        val vi = Locale.forLanguageTag("vi-VN")
        val ok = status == TextToSpeech.SUCCESS && t.setLanguage(vi) >= TextToSpeech.LANG_AVAILABLE
        if (!ok) {
            // Bộ đọc mặc định của máy không có tiếng Việt: thử bộ đọc của Google
            if (ttsEngine == null && hasGoogleTts(t, status)) {
                openTts(GOOGLE_TTS)
                return
            }
            ttsReady = true
            ttsState = if (status == TextToSpeech.SUCCESS) "novoice" else "none"
            waiting = null
            send("say", "error", "code" to ttsState)
            return
        }
        pickVoice(t)
        t.setAudioAttributes(speechAttrs())
        t.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) { main.post { if (mine(id) && idx(id) == 0) send("say", "start") } }
            override fun onDone(id: String?) { main.post { if (mine(id) && id!!.endsWith(":end")) finishSay("done") } }
            @Deprecated("Android cũ")
            override fun onError(id: String?) { main.post { if (mine(id)) finishSay("error", "other") } }
            override fun onError(id: String?, errorCode: Int) {
                main.post {
                    val net = errorCode == TextToSpeech.ERROR_NETWORK || errorCode == TextToSpeech.ERROR_NETWORK_TIMEOUT
                    val noData = errorCode == TextToSpeech.ERROR_NOT_INSTALLED_YET
                    if (mine(id)) finishSay("error", if (net) "network" else if (noData) "novoice" else "other")
                }
            }
        })
        ttsReady = true
        ttsState = "ok"
        val w = waiting
        waiting = null
        if (w != null && w.third == sayNo) sayNow(w.first, w.second, w.third)
    }

    private fun hasGoogleTts(t: TextToSpeech, status: Int): Boolean =
        if (status == TextToSpeech.SUCCESS) t.defaultEngine != GOOGLE_TTS && t.engines.any { it.name == GOOGLE_TTS }
        else try {
            activity.packageManager.getPackageInfo(GOOGLE_TTS, 0)
            true
        } catch (e: PackageManager.NameNotFoundException) { false }

    // Chọn giọng Việt đã tải sẵn, chất lượng cao nhất, không cần mạng (đọc nhanh hơn); không có thì để giọng mặc định
    private fun pickVoice(t: TextToSpeech) {
        try {
            val v = t.voices.orEmpty()
                .filter { it.locale.language == "vi" && !it.isNetworkConnectionRequired && TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED !in it.features.orEmpty() }
                .maxByOrNull { v: TtsVoice -> v.quality }
            if (v != null) t.voice = v
        } catch (e: Exception) { /* bộ đọc không cho chọn giọng: dùng giọng mặc định */ }
    }

    private fun mine(id: String?) = id != null && id.startsWith("$sayNo:")
    private fun idx(id: String?) = id?.split(":")?.getOrNull(1)?.toIntOrNull() ?: -1

    private fun sayNow(list: List<String>, speed: Float, no: Int) {
        val t = tts ?: return
        t.setSpeechRate(speed)
        takeFocus()
        list.forEachIndexed { i, s ->
            val id = "$no:$i" + if (i == list.size - 1) ":end" else ""
            if (t.speak(s, if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, id) != TextToSpeech.SUCCESS) {
                ttsReady = true
                ttsState = "none"                   // bộ đọc bị tắt giữa chừng: lần sau mở lại
                finishSay("error", "other")
                return
            }
        }
    }

    private fun finishSay(state: String, code: String = "") {
        sayNo++
        if (state == "error") tts?.stop()
        dropFocus()
        send("say", state, "code" to code)
    }

    private fun stopSpeaking() {
        sayNo++
        waiting = null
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
