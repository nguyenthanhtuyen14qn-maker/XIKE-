"""Bộ não cho 🧠 AI Agent: Gemini (dùng khoá Gemini của AI trên VPS) hoặc Claude (khoá Claude riêng, thư viện anthropic).

Một lượt hỏi là một vòng suy nghĩ nhiều bước: gửi câu hỏi kèm bộ công cụ; AI muốn số liệu thì gọi công cụ, VPS chạy công cụ
đó (chỉ đọc số liệu) rồi gửi kết quả lại; lặp tới khi AI trả lời xong hoặc hết số bước cho phép (bước cuối buộc AI trả lời
bằng chữ, không gọi thêm công cụ).

Lịch sử các lượt trước chỉ gửi lại phần chữ (câu hỏi và câu trả lời), không gửi lại các bước suy nghĩ / gọi công cụ cũ:
gọn, rẻ, và không vướng luật "không được sửa lịch sử" của các model Claude mới. Trong một lượt, câu trả lời của AI được
gửi lại nguyên vẹn (kể cả chữ ký suy nghĩ của Gemini 3 và khối suy nghĩ của Claude).

Công cụ mô tả một lần theo dạng chung:
  {"name": "chi_bao", "desc": "...", "params": {"tf": {"type": "string", "desc": "...", "enum": [...]}}, "required": ["tf"]}
và chạy qua exec_tool(name, args) -> {"text": "...", "image": "<jpeg base64>" (tuỳ chọn), "error": bool (tuỳ chọn)}.
"""
import json
import os
import time
import urllib.error
import urllib.request

GEMINI_BASE = os.environ.get("XIKE_GEMINI_BASE", "https://generativelanguage.googleapis.com")
CLAUDE_BASE = os.environ.get("XIKE_CLAUDE_BASE", "")          # để trống: máy chủ Claude thật (chỉ đổi khi kiểm thử)
HTTP_TIMEOUT = 120
ONCE_TOOLS = ("ghi_nho", "xoa_ghi_nho", "de_xuat_lenh", "de_xuat_sua_lenh", "de_xuat_dong_lenh", "de_xuat_huy_lenh_cho")   # không chạy lại hai lần

CLAUDE_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2")
CLAUDE_DEFAULT = "claude-opus-5-5"
# Các model nhận output_config.effort; các model được bật "fallbacks" phía máy chủ khi bị từ chối vì chính sách an toàn
_EFFORT_OK = ("claude-opus-5", "claude-sonnet-5", "claude-haiku-5", "claude-fable-5", "claude-mythos-5")
_FALLBACK_OK = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1")
EFFORTS = ("low", "medium", "high")
# Giá Claude (USD / 1 triệu token): vào, ra, đọc bộ đệm. Ghi bộ đệm = 1.25 × giá vào. Chỉ để ước tính, giá thật xem trang Claude.
CLAUDE_PRICE = {"claude-opus-5-5": (4.0, 20.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 0.10), "claude-haiku-5-5": (0.10, 0.50, 0.01),
                "claude-fable-5-2": (8.0, 40.0, 0.20), "claude-opus-4-8": (5.0, 25.0, 0.50), "claude-sonnet-5": (2.0, 10.0, 0.20)}


def claude_cost(model, tin, tout, cread=0, cwrite=0):
    """Ước tính tiền (USD) một lần gọi Claude; model lạ thì None."""
    pr = CLAUDE_PRICE.get(str(model or ""))
    if not pr:
        return None
    return (tin * pr[0] + tout * pr[1] + cread * pr[2] + cwrite * pr[0] * 1.25) / 1e6


class BrainError(RuntimeError):
    """Lỗi hiện cho người dùng (chữ tiếng Việt)."""


class BrainBusy(BrainError):
    """Máy chủ AI quá tải / quá giới hạn mỗi phút: thử lại sau.
    switch: lỗi của riêng model đó (máy chủ có trả lời), đổi sang model khác thì có thể được; mất mạng thì không."""
    switch = False


def _busy(text):
    e = BrainBusy(text)
    e.switch = True
    return e


class BrainQuota(BrainError):
    """Hết lượt (miễn phí trong ngày, hoặc hết tiền / hạn mức). stop: hết giới hạn đặt trong thẻ 🧠 AI Agent, đổi model không giúp được."""
    stop = False


# ===== chuyển mô tả công cụ =====
def gemini_decl(spec):
    d = {"name": spec["name"], "description": spec["desc"]}
    props = spec.get("params") or {}
    if props:
        d["parameters"] = {
            "type": "OBJECT",
            "properties": {k: dict({"type": v["type"].upper(), "description": v.get("desc", "")},
                                   **({"enum": list(v["enum"])} if v.get("enum") else {})) for k, v in props.items()},
            "required": list(spec.get("required") or []),
        }
    return d


def claude_tool(spec):
    props = spec.get("params") or {}
    return {"name": spec["name"], "description": spec["desc"], "input_schema": {
        "type": "object",
        "properties": {k: dict({"type": v["type"], "description": v.get("desc", "")},
                               **({"enum": list(v["enum"])} if v.get("enum") else {})) for k, v in props.items()},
        "required": list(spec.get("required") or []),
        "additionalProperties": False,
    }}


def _clip(s, n=20000):
    s = str(s or "")
    return s if len(s) <= n else s[:n] + "\n…(đã cắt bớt)"


class Brain:
    """Gốc chung: on_call() được gọi trước mỗi lần hỏi máy chủ AI (đếm lượt / chặn khi hết lượt trong ngày),
    on_usage(brain, model, vào, ra, đọc đệm, ghi đệm) sau mỗi lần có số token."""
    name = ""

    def __init__(self, on_call=None, on_usage=None):
        self.on_call = on_call or (lambda: None)
        self.on_usage = on_usage or (lambda *a: None)

    def _usage(self, model, tin, tout, cread=0, cwrite=0):
        try:
            self.on_usage(self.name, model, int(tin or 0), int(tout or 0), int(cread or 0), int(cwrite or 0))
        except Exception:
            pass

    def run(self, system, turns, user_text, tools, exec_tool, on_step=None, max_steps=8, images=None):
        """images: [{"mime": "image/jpeg", "data": "<base64>"}] gửi kèm câu hỏi (ảnh biểu đồ người dùng chụp)."""
        raise NotImplementedError


# ===== Gemini =====
class GeminiBrain(Brain):
    name = "gemini"

    def __init__(self, key, models, on_call=None, spent=None, on_usage=None):
        super().__init__(on_call, on_usage)
        self.key = key
        self.models = [m for m in models if m]
        self.spent = spent if spent is not None else {}    # model -> lúc mở lại lượt (dùng chung với AI trên VPS)

    def _post(self, model, body):
        req = urllib.request.Request(GEMINI_BASE.rstrip("/") + "/v1beta/models/" + model + ":generateContent",
                                     data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": self.key}, method="POST")
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))

    def _call(self, model, body, first):
        """Một lần hỏi Gemini, có thử lại một lần khi quá tải. Hết lượt trong ngày ở lần đầu: ném BrainQuota để thử model khác."""
        from ai_vps import parse_429, quota_reset_at
        for attempt in (0, 1):
            try:
                self.on_call()
            except BrainQuota as e:
                e.stop = True
                raise
            try:
                return self._post(model, body)
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")
                if e.code in (401, 403) or (e.code == 400 and ("API key" in detail or "API_KEY" in detail)):
                    raise BrainError("Gemini từ chối khoá (HTTP " + str(e.code) + "): kiểm tra khoá Gemini trong thẻ 🤖 AI trên VPS")
                if e.code == 429:
                    per_day, delay, _limit = parse_429(detail)
                    if per_day:
                        self.spent[model] = quota_reset_at(time.time())
                        raise BrainQuota(model + " hết lượt miễn phí hôm nay")
                    if attempt == 0:
                        time.sleep(min(max(delay, 10), 40))
                        continue
                    raise _busy("Gemini " + model + " quá giới hạn mỗi phút, thử lại sau ít phút")
                if e.code >= 500:
                    if attempt == 0:
                        time.sleep(4 if first else 10)      # bước đầu còn model dự phòng: đổi nhanh
                        continue
                    raise _busy("Gemini " + model + " đang quá tải (HTTP " + str(e.code) + "), thử lại sau")
                try:
                    why = str((json.loads(detail).get("error") or {}).get("message") or "")[:200]
                except ValueError:
                    why = detail[:200]
                if first and e.code in (400, 404):
                    raise BrainQuota(model + " lỗi HTTP " + str(e.code) + (": " + why if why else ""))   # model sai: thử model dự phòng
                raise BrainError("Gemini " + model + " lỗi HTTP " + str(e.code) + (": " + why if why else ""))
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt == 0:
                    time.sleep(5)
                    continue
                raise BrainBusy("Không gọi được Gemini (mất mạng hoặc chờ quá lâu: " + str(e)[:80] + ")")
        raise BrainBusy("Gemini không trả lời")

    def run(self, system, turns, user_text, tools, exec_tool, on_step=None, max_steps=8, images=None):
        if not self.key:
            raise BrainError("Chưa có khoá Gemini trên VPS: nhập trong Cài đặt → Cảnh báo → 🤖 AI trên VPS")
        contents = [{"role": "model" if t["role"] == "agent" else "user", "parts": [{"text": t["text"]}]} for t in turns]
        contents.append({"role": "user", "parts": [{"text": user_text}] + [{"inlineData": {"mimeType": im["mime"], "data": im["data"]}} for im in images or []]})
        decl = [gemini_decl(s) for s in tools]
        now = time.time()
        models = [m for m in self.models if self.spent.get(m, 0) <= now]
        if not models:
            raise BrainQuota("Khoá Gemini đã hết lượt miễn phí hôm nay ở mọi model (mở lại khoảng 15:00 giờ VN). "
                             "Có thể chuyển sang Claude trong thẻ 🧠 AI Agent.")
        model, steps, errs, dead = None, [], [], set()
        for step in range(max_steps + 1):
            last = step == max_steps
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                    "generationConfig": {"temperature": 0.4}}
            if decl:
                body["tools"] = [{"functionDeclarations": decl}]
                body["toolConfig"] = {"functionCallingConfig": {"mode": "NONE" if last else "AUTO"}}
            if model is None:                              # bước đầu: chọn model còn lượt; cả lượt hỏi dùng một model
                data, busy = None, []
                for turn in (0, 1):                          # model quá tải thì sang model dự phòng; mọi model đều quá tải thì nghỉ rồi thử thêm một vòng
                    for m in [m for m in models if m not in dead]:
                        try:
                            data = self._call(m, body, True)
                            model = m
                            break
                        except BrainQuota as e:
                            if e.stop:                       # hết lượt gọi AI của Agent hôm nay: đổi model cũng vậy
                                raise
                            errs.append(str(e))
                            dead.add(m)
                        except BrainBusy as e:
                            if not e.switch:
                                raise
                            if m not in busy:
                                busy.append(m)
                    if data is not None or not busy:
                        break
                    if turn == 0:
                        time.sleep(12)
                if data is None and busy:
                    raise BrainBusy("Máy chủ Gemini của Google đang quá tải (đã thử " + ", ".join(busy) + ", mỗi model vài lần). Không phải do khoá "
                                    "hay hết lượt: thử lại sau 5–10 phút, hoặc bấm chọn bộ não Claude nếu đang cần gấp.")
                if data is None:
                    raise BrainQuota("Gemini không dùng được: " + "; ".join(errs))
            else:
                try:
                    data = self._call(model, body, False)
                except BrainBusy as e:
                    # Đang hỏi dở mà model quá tải: hỏi lại từ đầu bằng model khác (công cụ chỉ đọc số liệu nên chạy lại vô hại;
                    # đã đề xuất lệnh hoặc ghi nhớ thì thôi, khỏi làm hai lần)
                    rest = [m for m in models if m != model and m not in dead]
                    if not e.switch or not rest or any(x["tool"] in ONCE_TOOLS for x in steps):
                        raise
                    return GeminiBrain(self.key, rest, self.on_call, self.spent, self.on_usage).run(
                        system, turns, user_text, tools, exec_tool, on_step, max_steps, images)
            um = data.get("usageMetadata") or {}
            self._usage(model, um.get("promptTokenCount", 0), (um.get("candidatesTokenCount") or 0) + (um.get("thoughtsTokenCount") or 0),
                        um.get("cachedContentTokenCount", 0), 0)
            cand = (data.get("candidates") or [{}])[0]
            content = cand.get("content") or {}
            parts = content.get("parts") or []
            calls = [p["functionCall"] for p in parts if isinstance(p, dict) and p.get("functionCall")]
            if not calls or last:
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
                if not text:
                    why = cand.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason") or "trả rỗng"
                    raise BrainError("Gemini không trả lời (" + str(why) + ")")
                return {"text": text, "model": model, "steps": steps}
            content = dict(content, role="model")         # gửi lại nguyên vẹn (giữ thoughtSignature của Gemini 3)
            contents.append(content)
            resp_parts, img_parts = [], []
            for fc in calls:
                name, args = str(fc.get("name", "")), fc.get("args") or {}
                if on_step:
                    on_step(name, args)
                r = exec_tool(name, args)
                steps.append({"tool": name, "args": args, "error": bool(r.get("error"))})
                fr = {"name": name, "response": {"ket_qua": _clip(r.get("text"))}}
                if fc.get("id"):
                    fr["id"] = fc["id"]
                resp_parts.append({"functionResponse": fr})
                if r.get("image"):
                    img_parts.append({"inlineData": {"mimeType": "image/jpeg", "data": r["image"]}})
            contents.append({"role": "user", "parts": resp_parts + img_parts})
        raise BrainError("Agent không trả lời được trong số bước cho phép")


# ===== Claude =====
class ClaudeBrain(Brain):
    name = "claude"

    def __init__(self, key, model, effort="medium", on_call=None, on_usage=None):
        super().__init__(on_call, on_usage)
        self.key = key
        self.model = model or CLAUDE_DEFAULT
        self.effort = effort if effort in EFFORTS else "medium"

    def _client(self):
        try:
            import anthropic
        except ImportError:
            raise BrainError("VPS chưa cài thư viện anthropic: chạy lại lệnh cập nhật VPS (cai_dat.ps1) rồi thử lại")
        kw = {"api_key": self.key, "max_retries": 2, "timeout": HTTP_TIMEOUT}
        if CLAUDE_BASE:
            kw["base_url"] = CLAUDE_BASE
        return anthropic, anthropic.Anthropic(**kw)

    def _create(self, anthropic, client, kw):
        self.on_call()
        try:
            return client.beta.messages.create(**kw)
        except anthropic.AuthenticationError:
            raise BrainError("Claude từ chối khoá (khoá sai hoặc đã bị thu hồi): kiểm tra khoá Claude trong Cài đặt → 🧠 AI Agent")
        except anthropic.PermissionDeniedError as e:
            raise BrainError("Khoá Claude không có quyền dùng model " + self.model + ": " + str(getattr(e, "message", e))[:160])
        except anthropic.NotFoundError:
            raise BrainError("Không có model " + self.model + " trên Claude: chọn lại model trong thẻ 🧠 AI Agent")
        except anthropic.RateLimitError:
            raise BrainBusy("Claude đang giới hạn số lần gọi (HTTP 429), thử lại sau ít phút")
        except anthropic.BadRequestError as e:
            msg = str(getattr(e, "message", e))
            if "credit" in msg.lower() or "billing" in msg.lower():
                raise BrainQuota("Tài khoản Claude hết tiền / hết hạn mức: nạp thêm trong trang quản lý khoá Claude")
            raise BrainError("Claude báo yêu cầu sai: " + msg[:200])
        except anthropic.APIStatusError as e:
            code = getattr(e, "status_code", 0) or 0
            msg = str(getattr(e, "message", e))
            if code == 402 or "spend" in msg.lower() or "credit" in msg.lower():
                raise BrainQuota("Tài khoản Claude hết tiền / hết hạn mức: nạp thêm trong trang quản lý khoá Claude")
            if code >= 500:
                raise BrainBusy("Claude đang quá tải (HTTP " + str(code) + "), thử lại sau")
            raise BrainError("Claude lỗi HTTP " + str(code) + ": " + msg[:200])
        except anthropic.APIConnectionError as e:
            raise BrainBusy("Không gọi được Claude (mất mạng hoặc chờ quá lâu: " + str(e)[:80] + ")")

    def run(self, system, turns, user_text, tools, exec_tool, on_step=None, max_steps=8, images=None):
        if not self.key:
            raise BrainError("Chưa có khoá Claude trên VPS: nhập trong Cài đặt → 🧠 AI Agent")
        anthropic, client = self._client()
        messages = [{"role": "assistant" if t["role"] == "agent" else "user", "content": t["text"]} for t in turns]
        if images:
            messages.append({"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": im["mime"], "data": im["data"]}}
                                                         for im in images] + [{"type": "text", "text": user_text}]})
        else:
            messages.append({"role": "user", "content": user_text})
        ctools = [claude_tool(s) for s in tools]
        if ctools:
            ctools[-1] = dict(ctools[-1], cache_control={"type": "ephemeral"})   # bộ công cụ + lời dặn giống nhau mỗi lượt: lưu đệm cho rẻ
        steps, pauses = [], 0
        step = 0
        while True:
            last = step >= max_steps
            kw = {"model": self.model, "max_tokens": 16000,
                  "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                  "messages": messages}
            if ctools:
                kw["tools"] = ctools
                if last:
                    kw["tool_choice"] = {"type": "none"}     # bước cuối: buộc trả lời bằng chữ
            if self.model.startswith(_EFFORT_OK):
                kw["output_config"] = {"effort": self.effort}
            if self.model in _FALLBACK_OK:                  # bị bộ lọc an toàn từ chối: máy chủ tự chạy lại bằng model dự phòng
                kw["betas"] = ["server-side-fallback-2026-07-01"]
                kw["fallbacks"] = "default"
            resp = self._create(anthropic, client, kw)
            u = getattr(resp, "usage", None)
            if u is not None:
                self._usage(getattr(resp, "model", self.model) or self.model, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0),
                            getattr(u, "cache_read_input_tokens", 0) or 0, getattr(u, "cache_creation_input_tokens", 0) or 0)
            stop = resp.stop_reason
            if stop == "refusal":
                raise BrainError("Claude từ chối trả lời câu này (bộ lọc an toàn). Hỏi lại cách khác.")
            if stop == "pause_turn" and pauses < 3:
                pauses += 1
                messages.append({"role": "assistant", "content": resp.content})
                continue
            uses = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
            if stop != "tool_use" or not uses or last:
                text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text").strip()
                if not text:
                    raise BrainError("Claude không trả lời (" + str(stop) + ")")
                return {"text": text, "model": getattr(resp, "model", self.model) or self.model, "steps": steps}
            messages.append({"role": "assistant", "content": resp.content})   # nguyên vẹn, kể cả khối suy nghĩ
            results = []
            for b in uses:
                args = b.input if isinstance(b.input, dict) else {}
                if on_step:
                    on_step(b.name, args)
                r = exec_tool(b.name, args)
                steps.append({"tool": b.name, "args": args, "error": bool(r.get("error"))})
                content = [{"type": "text", "text": _clip(r.get("text")) or "(trống)"}]
                if r.get("image"):
                    content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": r["image"]}})
                res = {"type": "tool_result", "tool_use_id": b.id, "content": content}
                if r.get("error"):
                    res["is_error"] = True
                results.append(res)
            messages.append({"role": "user", "content": results})            # mọi kết quả trong một tin
            step += 1
