"""Giọng đọc AI của Google (Gemini TTS) cho phần 🗣️ Giọng nói trong app.

App gửi câu cần đọc, VPS gọi Gemini bằng khoá Gemini sẵn có (khoá không rời VPS) rồi trả về file WAV cho app phát.
Model 3.8 đọc nguyên văn mọi chữ nhận được: chỉ gửi đúng câu cần đọc, không kèm lời dặn.
Lỗi (hết lượt, quá tải, mất mạng) thì báo ngay kèm mã để app chuyển sang giọng có sẵn trong điện thoại, không chờ lâu.
"""
import base64
import json
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

import nao_ai
from ai_vps import parse_429, quota_reset_at

VN = timezone(timedelta(hours=7))
VOICES = ("Zephyr", "Erinome", "Leda", "Kore", "Iapetus", "Charon")
MODELS = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts")      # bản nhanh và rẻ trước, bận / hết lượt thì đổi bản kia
MAX_CHARS = 1500                 # một lần đọc (app tự cắt câu trả lời dài thành nhiều đoạn)
DAY_MAX = 150                    # số lần gọi mỗi ngày (giờ VN), chặn tốn tiền ngoài ý muốn
KEEP = 10                        # số đoạn vừa đọc giữ trong bộ nhớ: nghe lại không tốn thêm lượt
TIMEOUT = 40
SAMPLE_VER = "1"                 # đổi câu mẫu thì tăng số này
SAMPLE = "Xin chào, tôi là trợ lý XIKE. Giá vàng đang ở 3604,76. Lệnh của bạn đang lãi 4,31 đô."


class VoiceError(RuntimeError):
    """Không đọc được. code: nokey / quota / busy / net / other (chữ tiếng Việt hiện cho người dùng)."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def to_wav(raw, mime):
    """Gemini trả WAV hoặc âm thanh thô 16 bit một kênh (audio/L16;rate=24000): thô thì thêm phần đầu WAV."""
    if raw[:4] == b"RIFF":
        return raw
    m = re.search(r"rate=(\d+)", str(mime or ""))
    rate = int(m.group(1)) if m else 24000
    raw = raw[:len(raw) // 2 * 2]
    return (b"RIFF" + struct.pack("<I", 36 + len(raw)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(raw)) + raw)


class Speaker:
    def __init__(self, get_key, folder, on_usage=None, spent=None):
        self.get_key = get_key
        self.folder = folder
        self.path = os.path.join(folder, "giong_doc.json")
        self.on_usage = on_usage or (lambda *a: None)
        self.spent = spent if spent is not None else {}      # model -> lúc mở lại lượt trong ngày
        self.rest = {}                                       # model -> nghỉ tới lúc này (quá tải / quá giới hạn mỗi phút)
        self.cache = OrderedDict()
        self.lk = threading.Lock()
        self.gate = threading.Semaphore(2)                   # đoạn đang đọc + đoạn chuẩn bị trước
        self.calls = {"day": "", "n": 0}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.calls = {"day": str(d["day"]), "n": int(d["n"])}
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _today(self):
        day = datetime.now(VN).strftime("%Y-%m-%d")
        if self.calls["day"] != day:
            self.calls = {"day": day, "n": 0}
        return self.calls

    def public(self):
        with self.lk:
            n = self._today()["n"]
        return {"voices": list(VOICES), "key": bool(self.get_key()), "used": n, "max": DAY_MAX}

    def _count(self):
        with self.lk:
            c = self._today()
            if c["n"] >= DAY_MAX:
                raise VoiceError("quota", "giọng AI đã dùng hết " + str(DAY_MAX) + " lượt hôm nay")
            c["n"] += 1
            try:
                with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(c, f)
                os.replace(self.path + ".tmp", self.path)
            except OSError:
                pass

    def say(self, text, voice, sample=False):
        """Trả về bytes WAV. sample: đọc câu mẫu (lưu lại trên VPS, mỗi giọng chỉ tốn lượt một lần)."""
        if voice not in VOICES:
            raise ValueError("Không có giọng này")
        text = SAMPLE if sample else re.sub(r"[ \t]+", " ", str(text or "")).strip()
        if not re.search(r"\w", text):
            raise ValueError("Không có chữ để đọc")
        if len(text) > MAX_CHARS:
            raise ValueError("Đoạn đọc dài quá " + str(MAX_CHARS) + " chữ cái")
        keep = os.path.join(self.folder, "giong_mau_" + voice + "_" + SAMPLE_VER + ".wav")
        if sample:
            try:
                with open(keep, "rb") as f:
                    return f.read()
            except OSError:
                pass
        key = (voice, text)
        with self.lk:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
        with self.gate:
            wav = self._make(text, voice)
        if sample:
            try:
                with open(keep + ".tmp", "wb") as f:
                    f.write(wav)
                os.replace(keep + ".tmp", keep)
            except OSError:
                pass
        else:
            with self.lk:
                self.cache[key] = wav
                while len(self.cache) > KEEP:
                    self.cache.popitem(last=False)
        return wav

    def _make(self, text, voice):
        api_key = self.get_key()
        if not api_key:
            raise VoiceError("nokey", "VPS chưa có khoá Gemini")
        body = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
        }).encode("utf-8")
        bad = VoiceError("quota", "giọng AI đã hết lượt miễn phí hôm nay")      # mọi model đều đang hết lượt
        for model in MODELS:
            now = time.time()
            if self.spent.get(model, 0) > now:
                continue
            if self.rest.get(model, 0) > now:
                bad = VoiceError("busy", "giọng AI đang quá tải")
                continue
            self._count()
            req = urllib.request.Request(nao_ai.GEMINI_BASE.rstrip("/") + "/v1beta/models/" + model + ":generateContent", data=body,
                                         headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")
                if e.code in (401, 403) or (e.code == 400 and ("API key" in detail or "API_KEY" in detail)):
                    raise VoiceError("nokey", "Google từ chối khoá Gemini trên VPS")
                if e.code == 429:
                    per_day, delay, _limit = parse_429(detail)
                    if per_day:
                        self.spent[model] = quota_reset_at(now)
                    else:
                        self.rest[model] = now + min(max(delay, 20), 90)
                        bad = VoiceError("busy", "giọng AI quá giới hạn mỗi phút")
                elif e.code >= 500:
                    self.rest[model] = now + 20
                    bad = VoiceError("busy", "giọng AI đang quá tải")
                else:
                    bad = VoiceError("other", "Google báo lỗi HTTP " + str(e.code) + " với giọng AI")
                continue
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                bad = VoiceError("net", "VPS không gọi được giọng AI")
                continue
            u = d.get("usageMetadata") or {}
            try:
                self.on_usage("gemini", model, int(u.get("promptTokenCount") or 0), int(u.get("candidatesTokenCount") or 0), 0, 0)
            except Exception:
                pass
            for c in d.get("candidates") or []:
                for p in (c.get("content") or {}).get("parts") or []:
                    a = p.get("inlineData") or {}
                    if a.get("data"):
                        return to_wav(base64.b64decode(a["data"]), a.get("mimeType"))
            bad = VoiceError("other", "Google không trả về âm thanh")      # thỉnh thoảng có: thử model kia
        raise bad
