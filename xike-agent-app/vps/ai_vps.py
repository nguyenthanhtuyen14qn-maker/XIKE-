"""AI XIKE chạy trên VPS: tự phân tích khi MACD hoặc TRIX cắt đường tín hiệu (hoặc Stoch RSI vượt 80 / xuống 20 nếu bật), báo về điện thoại.

Mỗi khi một nến của khung đã chọn (mặc định M15) đóng, VPS xét:
  - MACD (12, 26, 9) vừa cắt lên / xuống đường tín hiệu
  - TRIX (25, 15) vừa cắt lên / xuống đường tín hiệu
  - (tuỳ chọn, mặc định tắt) Stoch RSI đổi trạng thái: vượt lên 80 (lực mua mạnh), từ trên 80 xuống dưới 80 (đang bán),
    xuống dưới 20 (lực bán mạnh), từ dưới 20 lên qua 50 (đang mua)
Lý do gửi AI kèm chỉ báo còn lại đang ở phía nào và trạng thái Stoch RSI, giống Kết quả XIKE.
Có điểm cần xét thì chụp biểu đồ XIKE (chup_bieu_do.py), gửi ảnh + số liệu + quy tắc của bạn cho Gemini,
lưu kết quả (ai_phan_tich.json, ảnh trong thư mục ai_anh) và báo qua kênh ntfy. App XIKE lấy kết quả qua
GET /ai/feed và /ai/img/<id>, hiện trong tab Phân tích để bạn chốt lệnh.

Khoá Gemini lưu riêng trong ai_khoa.json trên VPS, không bao giờ trả về app.
"""
import base64
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

import canh_bao as cb

GEMINI_BASE = os.environ.get("XIKE_GEMINI_BASE", "https://generativelanguage.googleapis.com")
KEEP_ITEMS = 60                      # giữ 60 lần phân tích gần nhất (cả ảnh)
GEMINI_TIMEOUT = 180                 # chờ Gemini trả lời tối đa 3 phút mỗi lần gọi
RETRY_AFTER = 120                    # Gemini không trả lời / mất mạng: 2 phút sau tự phân tích lại nến đó một lần
RULES_MAX_CHARS = 24000
XIKE_RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quy_tac_xike.md")   # bộ quy tắc XIKE có sẵn


def xike_rules():
    """Bộ quy tắc giao dịch XIKE (quy_tac_xike.md, cạnh file này): các dòng "- ..." gom theo mục "## ...".
    Đọc lại mỗi lần phân tích nên sửa file là dùng ngay. Trả (chữ đưa vào lời dặn AI, số quy tắc)."""
    try:
        with open(XIKE_RULES, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return "", 0
    out, n = [], 0
    for ln in lines:
        t = ln.strip()
        if t.startswith("## "):
            out.append(t[3:])
        elif t.startswith("- "):
            out.append(t)
            n += 1
    return "\n".join(out), n

# Giống LIVE_PROMPT trong app (ai_1.html) để kết quả cùng dạng, app vẽ được entry/SL/TP lên ảnh
LIVE_PROMPT = "\n".join([
    "Phân tích XAUUSD từ ảnh biểu đồ, dữ liệu nến, chỉ báo và BẢNG TÍN HIỆU CÁC CHỈ BÁO dưới đây (số đã tính sẵn từ giá thật), theo đúng các quy tắc tôi đã dạy. Trả lời theo thứ tự:",
    "1. Khung thời gian và giá hiện tại.",
    "2. Bảng tín hiệu: ghi KẾT QUẢ XIKE của bảng, khung lớn thuận hay ngược, và lưu ý của bảng nếu có.",
    "3. Quy tắc tín hiệu (khung M30): MACD và Stoch RSI cùng chiều là có tín hiệu vào lệnh. MUA khi MACD trên đường tín hiệu và Stoch RSI đang mua hoặc mua mạnh; BÁN khi MACD dưới đường tín hiệu và Stoch RSI đang bán hoặc bán mạnh; ngược chiều hoặc Stoch RSI chưa có chiều là ĐỨNG NGOÀI. (Quy tắc này thay quy tắc cũ cần thêm TRIX.) TRIX chỉ tham khảo: cùng chiều thì tín hiệu chắc hơn, ngược chiều là tín hiệu sớm, nên đánh lot nhỏ. BOLL 20/2 chỉ tham khảo: giá chạm dải cùng phía tín hiệu thì dễ hồi về đường giữa, dải bó hẹp là giá đi ngang, dễ có tín hiệu giả. EMA 34/80 là xu hướng, chỉ để tham khảo (không đổi Kết quả): EMA 34 trên EMA 80 là xu hướng tăng, dưới là giảm; cùng chiều tín hiệu thì xu hướng đã rõ, ngược chiều thì xu hướng chưa rõ, nên đánh lot nhỏ. Stoch RSI K: vượt lên 80 là lực mua mạnh, từ trên 80 xuống dưới 80 là đang bán; xuống dưới 20 là lực bán mạnh, từ dưới 20 lên qua 50 là đang mua (chưa qua 50 thì chưa có chiều). MACD và Stoch RSI cùng chiều mà Stoch RSI ở vùng 80 / 20 là MUA MẠNH / BÁN MẠNH. Sức mạnh xu hướng theo cột MACD (Hist): cột hiện tại cao hơn bao nhiêu % số cột trong 200 nến gần nhất, từ 70% là mạnh, dưới 40% là yếu; cột cao dần là đang mạnh lên, thấp dần là đang yếu đi. Ghi % này và chiều của từng chỉ báo. Ghi giá trị trong dữ liệu. Mẫu nến (nhấn chìm, búa / pin bar, sao băng, sao mai / sao hôm, doji) chỉ để tham khảo thời điểm vào, không đổi Kết quả.",
    "4. Tín hiệu theo quy tắc: đã có hay chưa, thuộc quy tắc nào, còn thiếu điều kiện gì.",
    "5. Kế hoạch: BUY, SELL hoặc ĐỨNG NGOÀI, bám theo KẾT QUẢ XIKE của bảng: bảng ĐỨNG NGOÀI thì không vào lệnh và ghi cần chờ điều kiện gì; bảng MUA thì chỉ xét BUY, bảng BÁN thì chỉ xét SELL. Ngược khung lớn hoặc bảng có lưu ý thì nói rõ nên giảm lot. Thấy ảnh hoặc dữ liệu khác với bảng thì nói rõ chỗ khác. Nếu vào lệnh thì ghi entry, SL cách entry đúng 20 giá (200 pip) và một mức TP cách entry đúng 20 giá (200 pip): đây là luật đặt lệnh của tôi, không lấy SL/TP theo Gann Fan hay ATR. Gann Fan, hỗ trợ, kháng cự chỉ để nhận xét: có vùng cản nằm trước TP hoặc SL dễ bị quét thì nói rõ, không tự đổi mức.",
    "6. Điều kiện huỷ kế hoạch.",
    "Viết ngắn gọn, khoảng 300 chữ. Chỉ dùng số trong dữ liệu, không đoán.",
    "",
    "7. Cuối câu trả lời, thêm khối số liệu để app vẽ lên biểu đồ: dòng <<<VE, một JSON hợp lệ, rồi dòng VE>>>. Không giải thích khối này. Mẫu:",
    "<<<VE",
    '{"bias":"SELL","now":3624.63,"resistance":[3695.19],"support":[3600,3500],"entry":3655,"sl":3675,"tp":[3635],"note":"Giảm mạnh dưới dải EMA"}',
    "VE>>>",
    "bias: BUY, SELL hoặc SIDEWAY. resistance, support: tối đa 2 mức chính mỗi loại, lấy từ đỉnh/đáy hoặc EMA trong dữ liệu. entry, sl để null và tp để [] nếu ĐỨNG NGOÀI.",
])


class GeminiBusy(RuntimeError):
    """Gemini quá tải / chờ quá lâu / mất mạng: lỗi tạm thời, nên phân tích lại sau ít phút."""


class GeminiQuota(RuntimeError):
    """Mọi model đã hết lượt miễn phí trong ngày (HTTP 429 theo ngày): thử lại trong ngày cũng vô ích."""


def quota_reset_at(now):
    """Lượt miễn phí Gemini mở lại lúc 0:00 giờ Thái Bình Dương (khoảng 15:00 giờ VN): lấy 08:05 UTC kế tiếp."""
    t = (int(now) // 86400) * 86400 + 8 * 3600 + 300
    return t if t > now else t + 86400


def parse_429(detail):
    """Đọc lỗi 429 của Gemini: (hết lượt theo ngày?, số giây nên chờ, chữ ngắn)."""
    per_day, delay, limit = "PerDay" in detail or "per day" in detail.lower(), 0.0, ""
    try:
        err = json.loads(detail).get("error") or {}
        for d in err.get("details") or []:
            rd = str(d.get("retryDelay") or "")
            if rd.endswith("s"):
                delay = float(rd[:-1] or 0)
            for v in d.get("violations") or []:
                if "PerDay" in str(v.get("quotaId", "")):
                    per_day = True
                    limit = str(v.get("quotaValue") or "")
    except (ValueError, AttributeError, TypeError):
        pass
    if not delay:
        m = re.search(r"retry in ([0-9.]+)s", detail)
        delay = float(m.group(1)) if m else 0.0
    return per_day, delay, limit


def default_config():
    return {
        "on": False,                 # bật trong app: Cài đặt → Cảnh báo → AI trên VPS
        "tf": "M15",
        "macd": True, "trix": True,  # phân tích khi MACD / TRIX cắt đường tín hiệu (bản cũ: chạm EMA, tín hiệu EMA, Stoch RSI)
        "srsi": False,               # và khi Stoch RSI đổi trạng thái (vượt 80, rời 80, xuống 20, lên qua 50)
        "force": False,              # và khi lực mua / bán theo cột MACD đổi trạng thái (yếu dần 3 nến, mạnh lên trở lại)
        "day_max": 20,               # tối đa 20 lần phân tích mỗi ngày (giờ VN)
        "model": "gemini-3.8-flash", "fallback": "gemini-3.6-flash",
    }


def crosses(bars, idx, want):
    """Lý do phân tích trên nến idx (đã đóng): MACD / TRIX vừa cắt đường tín hiệu. bars: (t, o, h, l, c).
    want: tập {"macd", "trix", "srsi", "force"}. Phía của MACD / TRIX tính giống Kết quả XIKE (canh_bao.verdict_dirs).
    srsi: trạng thái Stoch RSI (cb.sr_state) vừa đổi sang mua mạnh / đang bán / bán mạnh / đang mua ở nến idx.
    force: lực mua / bán theo cột MACD (cb.macd_force) vừa yếu dần đủ 3 nến liền (coi chừng MACD cắt ngược),
    hoặc vừa mạnh lên trở lại sau ít nhất 2 nến yếu dần.
    Trả [] nếu không có điểm cắt cần xét, không thì [lý do chính, MACD hist + % cột MACD + Stoch RSI]."""
    c = [b[4] for b in bars]
    mac = cb.macd_line(c, 12, 26)
    sg = cb.ema(mac, 9)
    t, s = cb.trix_calc(c, 25, 15)
    k, _d = cb.stoch_rsi(c, 14, 14, 3, 3)
    if idx < 1 or not all(cb._fin(x) for x in (mac[idx], sg[idx], mac[idx - 1], sg[idx - 1], t[idx], s[idx], t[idx - 1], s[idx - 1])):
        return []
    m, m0 = (1 if mac[idx] - sg[idx] > 0 else -1), (1 if mac[idx - 1] - sg[idx - 1] > 0 else -1)
    x, x0 = (1 if t[idx] > s[idx] else -1), (1 if t[idx - 1] > s[idx - 1] else -1)
    mc, tc = m != m0, x != x0
    kk = k[idx]
    st = cb.sr_state(k)
    cs = st[idx]                                         # trạng thái Stoch RSI (cb.sr_state)
    sd = 1 if cs > 0 else -1 if cs < 0 else 0
    sc = cs != st[idx - 1] and cs not in (0, -3)          # vừa đổi sang mua mạnh / đang bán / bán mạnh / đang mua
    mt = (mc and "macd" in want) or (tc and "trix" in want)
    ss = sc and "srsi" in want
    hs = [a - b if cb._fin(a) and cb._fin(b) else cb.NAN for a, b in zip(mac, sg)]
    pw = cb.macd_power(hs, idx)
    pw0 = cb.macd_power(hs, idx - 1)
    weak3 = bool(pw and pw["age"] > 1 and pw["grow"] < 0 and pw["run"] == 3)                  # vừa yếu dần đủ 3 nến
    back = bool(pw and pw0 and pw["age"] > 1 and pw["grow"] > 0 and pw0["grow"] < 0 and pw0["run"] >= 2)   # mạnh lên trở lại
    ff = (weak3 or back) and "force" in want
    if not (mt or ss or ff):
        return []
    ud = {1: "lên", -1: "xuống"}
    pos = {1: "trên", -1: "dưới"}
    side = {1: "Mua", -1: "Bán"}
    parts = []
    if mt and mc and tc:
        parts.append(("MACD và TRIX cùng cắt " + ud[m] + ": cùng chiều " + side[m]) if m == x else
                     ("MACD cắt " + ud[m] + ", TRIX cắt " + ud[x] + ": ngược chiều"))
    elif mt and mc:
        parts.append("MACD cắt " + ud[m] + ", TRIX đang " + pos[x] + ": " + ("cùng chiều " + side[m] if m == x else "chưa cùng chiều"))
    elif mt:
        parts.append("TRIX cắt " + ud[x] + ", MACD đang " + pos[m] + ": " + ("cùng chiều " + side[x] if m == x else "chưa cùng chiều"))
    if ss:
        parts.append("Stoch RSI " + cb.sr_text(cs, 1) + " (K " + str(round(kk)) + "), MACD đang " + pos[m] + ": "
                     + (("cùng chiều " + side[m] + (" (" + ("MUA" if m > 0 else "BÁN") + " MẠNH)" if abs(cs) == 2 else "")) if sd == m
                        else "ngược chiều (Kết quả XIKE đứng ngoài)"))
    if ff:
        f = cb.macd_force(pw)
        if back:
            parts.append(f["tag"].replace("đang mạnh lên", "mạnh lên trở lại") + " sau " + str(pw0["run"]) + " nến yếu dần: " + f["text"])
        else:
            parts.append(f["tag"] + ": " + f["text"])
    main = "; ".join(parts)
    # Kết quả XIKE thật trên nến idx (MACD, Stoch RSI cùng chiều; TRIX, EMA 34/80 tham khảo), giống bảng trong app
    vdirs, vinf = cb.verdict_dirs([b[:5] for b in bars[:idx + 1]], detail_from=idx)
    vi, vd = vinf.get(idx) or {}, vdirs[idx] if idx < len(vdirs) else 0
    vword = ("MUA" if vd > 0 else "BÁN" if vd < 0 else "ĐỨNG NGOÀI") + (" MẠNH" if vd and vi.get("strong") else "") \
        + ((", xu hướng EMA 34/80 đã rõ" if vi.get("clear") else ", EMA 34/80 ngược chiều: xu hướng chưa rõ") if vd else
           (" (" + cb.vd_wait(vi) + ")" if vi.get("al") else ""))
    main = main.replace("(Kết quả XIKE đứng ngoài)", "(Kết quả XIKE " + vword + ")")
    extra = "MACD hist " + format(mac[idx] - sg[idx], "+.2f")
    if pw:
        extra += " · cột MACD " + cb.pow_text(pw)
    if cb._fin(kk):
        extra += " · Stoch RSI K " + str(round(kk)) + ": " + cb.SR_WORD[cs]
        if cs == 2 * m:                                  # vùng 80 / 20 cùng chiều MACD: Kết quả XIKE MUA MẠNH / BÁN MẠNH
            extra += ", cùng chiều MACD (Kết quả XIKE " + ("MUA" if m > 0 else "BÁN") + " MẠNH)"
        elif sd == -m:                                   # ngược chiều MACD: Kết quả đứng ngoài
            extra += ", ngược chiều MACD"
    extra += " · Kết quả XIKE " + vword
    return [main, extra]


def extract_draw(text):
    """Tách khối <<<VE {...} VE>>> như app. Trả (chữ còn lại, dict hoặc None)."""
    m = re.search(r"<<<\s*VE\s*([\s\S]*?)\s*VE\s*>>>", text or "")
    if not m:
        return (text or "").strip(), None
    clean = re.sub(r"\n{3,}", "\n\n", (text[:m.start()] + text[m.end():])).strip()
    raw = m.group(1)
    a, b = raw.find("{"), raw.rfind("}")
    try:
        return clean, json.loads(raw[a:b + 1]) if 0 <= a < b else None
    except ValueError:
        return clean, None


def fix_plan(text, draw):
    """Luật đặt lệnh của người dùng: SL cách entry cb.SL_FIX giá, TP cách entry cb.TP_FIX giá. AI trả mức khác thì VPS sửa lại số liệu
    (ảnh, thông báo, nút Điền vào Đặt lệnh đều lấy từ đây) và ghi rõ trong bài. Trả (chữ, số liệu)."""
    if not isinstance(draw, dict):
        return text, draw
    bias = str(draw.get("bias", "")).upper()
    try:
        entry = float(draw.get("entry") or 0)
    except (TypeError, ValueError):
        entry = 0.0
    if bias not in ("BUY", "SELL") or not (cb._fin(entry) and entry > 0):
        return text, draw
    g = 1 if bias == "BUY" else -1
    sl, tp = round(entry - g * cb.SL_FIX, 2), round(entry + g * cb.TP_FIX, 2)

    def same(v, want):
        try:
            return abs(float(v) - want) < 0.5
        except (TypeError, ValueError):
            return False
    tps = draw.get("tp") if isinstance(draw.get("tp"), list) else [draw.get("tp")]
    if not (same(draw.get("sl"), sl) and len(tps) == 1 and same(tps[0], tp)):
        text = ((text or "").rstrip() + "\n\n📏 VPS đặt lại theo luật đặt lệnh của bạn: " + ("MUA" if g > 0 else "BÁN") + " " + cb._fmt(entry) + " · SL " + cb._fmt(sl)
                + " (" + format(cb.SL_FIX, "g") + " giá) · TP " + cb._fmt(tp) + " (" + format(cb.TP_FIX, "g") + " giá). Mức SL / TP khác ở trên chỉ để tham khảo.")
    return text, dict(draw, sl=sl, tp=[tp])


def plan_text(d):
    """Tóm tắt kế hoạch một dòng cho thông báo."""
    if not isinstance(d, dict):
        return "Xem phân tích trong app"
    bias = str(d.get("bias", "")).upper()
    if not d.get("entry") or bias not in ("BUY", "SELL"):
        return "ĐỨNG NGOÀI" + (" · " + str(d["note"]) if d.get("note") else "")
    tp = [cb._fmt(x) for x in (d.get("tp") or []) if x][:3]
    return (bias + " · entry " + cb._fmt(d.get("entry")) + " · SL " + (cb._fmt(d.get("sl")) or "—")
            + (" · TP " + "/".join(tp) if tp else "") + (" · " + str(d["note"]) if d.get("note") else ""))


class VpsAI:
    def __init__(self, mt5, lock, symbols, folder, alerts):
        self.mt5, self.lock, self.symbols, self.alerts = mt5, lock, list(symbols), alerts
        self.cfg_path = os.path.join(folder, "ai_vps.json")
        self.key_path = os.path.join(folder, "ai_khoa.json")
        self.feed_path = os.path.join(folder, "ai_phan_tich.json")
        self.img_dir = os.path.join(folder, "ai_anh")
        self.cfg_lock = threading.Lock()
        self.cfg, self.rules, self.rules_at = default_config(), [], 0
        self.key = ""
        self.brain_fn = None          # () -> "claude" | "gemini": bộ não chung chọn trong app (🧠 AI Agent)
        self.side_fn = None           # (mã, là lệnh MUA) -> câu giải thích nếu ngược xu hướng RSI M30 (bao_ve.Guard.rsi_why), không thì None
        self.claude_fn = None         # (câu hỏi, ảnh base64) -> (chữ, model): gọi Claude qua Agent (chung khoá, chung hạn mức tiền)
        self.items = []
        self.busy = ""                # đang làm gì (hiện trong app)
        self.last_error = ""
        self._err_sent = {}           # lỗi -> lần báo gần nhất (không báo lặp)
        self._bar = {}                # (mã, khung) -> nến đã xét
        self._manual = None
        self._spent = {}              # model -> lúc mở lại lượt miễn phí (đã hết lượt trong ngày)
        self._retry = None            # phân tích lỗi vì Gemini không trả lời: {sym, tf, bar, reasons, at} để thử lại một lần
        self._store_lock = threading.Lock()   # các lượt AI phân tích cùng ghi danh sách kết quả
        self._load()

    # ----- lưu trữ -----
    def _read(self, path, default):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def _write(self, path, data):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)

    def _load(self):
        saved = self._read(self.cfg_path, {})
        for k in self.cfg:
            if k in saved.get("cfg", {}):
                self.cfg[k] = saved["cfg"][k]
        self.rules, self.rules_at = saved.get("rules", []), saved.get("rules_at", 0)
        self.key = str(self._read(self.key_path, {}).get("gemini", ""))
        self.items = self._read(self.feed_path, [])

    def _save_cfg(self):
        self._write(self.cfg_path, {"cfg": self.cfg, "rules": self.rules, "rules_at": self.rules_at})

    # ----- app đọc / sửa -----
    def today_count(self):
        day = datetime.now(cb.VN).date()
        return sum(1 for it in self.items if not it.get("error") and datetime.fromtimestamp(it["t"], cb.VN).date() == day)

    def public(self):
        with self.cfg_lock:
            out = {"ok": True, "cfg": dict(self.cfg)}
        out.update({
            "has_key": bool(self.key), "key_tail": self.key[-4:] if len(self.key) > 8 else "",
            "rules_count": len(self.rules), "rules_at": self.rules_at, "xike_rules": xike_rules()[1],
            "busy": self.busy, "last_error": self.last_error, "today": self.today_count(), "brain": self._brain(),
            "last": self.items[-1]["t"] if self.items else 0,
        })
        return out

    def update(self, body):
        with self.cfg_lock:
            c = self.cfg
            for k in ("on", "macd", "trix", "srsi", "force"):
                if k in body:
                    c[k] = bool(body[k])
            if body.get("tf") in cb.TF_SEC and body["tf"] != "D1":
                c["tf"] = body["tf"]
            if "day_max" in body:
                c["day_max"] = max(1, min(100, int(body["day_max"])))
            for k in ("model", "fallback"):
                if k in body:
                    v = str(body[k]).strip()
                    if v and not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", v):
                        raise ValueError("Tên model không hợp lệ")
                    c[k] = v or c[k]
            if isinstance(body.get("rules"), list):
                rules = []
                for r in body["rules"][:200]:
                    if isinstance(r, dict) and str(r.get("text", "")).strip():
                        rules.append({"title": str(r.get("title", ""))[:120], "text": str(r["text"])[:6000]})
                self.rules, self.rules_at = rules, int(time.time())
            self._save_cfg()
        if "key" in body:
            k = str(body["key"]).strip()
            if k and not re.fullmatch(r"[A-Za-z0-9._-]{20,300}", k):      # dạng cũ AIza..., dạng mới AQ.Ab8...
                raise ValueError("Khoá Gemini không đúng dạng (bắt đầu bằng AIza... hoặc AQ.)")
            self.key = k
            self._write(self.key_path, {"gemini": k})
        if body.get("run"):
            if not self.key:
                raise ValueError("Chưa có khoá Gemini trên VPS")
            self._manual = "Bạn bấm Phân tích ngay"
        return self.public()

    def feed(self, after=""):
        out = [dict((k, v) for k, v in it.items() if k != "prompt") for it in self.items if it["id"] > after]
        return {"ok": True, "items": out[-20:]}

    def image_path(self, item_id):
        if not re.fullmatch(r"[0-9]{10}-[0-9a-f]{8}", item_id or ""):
            return None
        p = os.path.join(self.img_dir, item_id + ".jpg")
        return p if os.path.exists(p) else None

    # ----- luồng nền -----
    def start(self):
        threading.Thread(target=self._loop, name="xike-ai", daemon=True).start()

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:      # không để luồng chết
                self.last_error = "lỗi luồng AI: " + str(e)[:200]
                self.busy = ""
            time.sleep(5)

    def _ready(self):
        m = self.mt5
        with self.lock:
            a, t = m.account_info(), m.terminal_info()
        return bool(a and a.login and t and t.connected)

    def _rates(self, sym, tf, n):
        m = self.mt5
        with self.lock:
            m.symbol_select(sym, True)
            rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, n)
        if rates is None:
            return []
        return [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["tick_volume"]))
                for r in rates]

    def _tick(self):
        with self.cfg_lock:
            c = dict(self.cfg)
        manual, self._manual = self._manual, None
        if not (c["on"] or manual) or not self.symbols:
            return
        if not self._ready():
            if manual:
                self.last_error = "MT5 trên VPS chưa đăng nhập hoặc mất kết nối broker"
            return
        sym, tf = self.symbols[0], c["tf"]
        bars = self._rates(sym, tf, 1000)
        if len(bars) < 200:
            return
        idx = len(bars) - 2                              # nến vừa đóng (nến cuối đang chạy)
        if manual:
            self._run(sym, tf, bars, [manual], manual=True)
            return
        rt = self._retry
        if rt and time.time() >= rt["at"]:
            self._retry = None
            if rt["sym"] == sym and rt["tf"] == tf and bars[idx][0] == rt["bar"]:     # nến mới đã đóng thì thôi, chờ tín hiệu mới
                self._run(sym, tf, bars, rt["reasons"], again=True)
                return
        key = (sym, tf)
        first = key not in self._bar
        if self._bar.get(key) == bars[idx][0]:
            return
        self._bar[key] = bars[idx][0]
        if first:                                        # vừa chạy: không phân tích nến cũ
            return
        want = {k for k in ("macd", "trix", "srsi", "force") if c.get(k)}
        reasons = crosses([b[:5] for b in bars], idx, want)
        if not reasons:
            return
        if self.today_count() >= c["day_max"]:
            self._error_once("Đã đủ " + str(c["day_max"]) + " lần phân tích hôm nay (giới hạn trong app)")
            return
        self._run(sym, tf, bars, reasons)                # mỗi nến đóng xét một lần (self._bar), không cần giãn cách

    # ----- một lần phân tích -----
    def _brain(self):
        try:
            return "claude" if self.brain_fn and self.claude_fn and self.brain_fn() == "claude" else "gemini"
        except Exception:
            return "gemini"

    def _ask_ai(self, prompt, img_b64):
        """Hỏi bộ não đang chọn: Claude (qua Agent) hoặc Gemini. Lỗi tạm thời của Claude đổi sang GeminiBusy để hẹn thử lại."""
        if self._brain() != "claude":
            return self._gemini(prompt, img_b64)
        import nao_ai
        self.busy = "AI đang phân tích (Claude)"
        try:
            return self.claude_fn(prompt, img_b64)
        except nao_ai.BrainBusy as e:
            raise GeminiBusy(str(e))
        except nao_ai.BrainError as e:
            raise RuntimeError(str(e))

    def _run(self, sym, tf, bars, reasons, manual=False, again=False):
        import chup_bieu_do
        if not self.key and self._brain() != "claude":
            self._error_once("Chưa có khoá Gemini trên VPS: nhập trong app, Cài đặt → Cảnh báo → AI trên VPS")
            return
        try:
            snap, img_b64, text, model = self._ask(sym, tf, bars, reasons)
        except Exception as e:
            self.busy = ""
            msg = str(e)
            # Gemini không trả lời kịp / mất mạng (không phải khoá sai, hết lượt): 2 phút sau tự thử lại nến này một lần
            slow = isinstance(e, GeminiBusy)
            if slow and not again:
                self._retry = {"sym": sym, "tf": tf, "bar": bars[len(bars) - 2][0], "reasons": reasons, "at": time.time() + RETRY_AFTER}
            text = ("Không phân tích được: " + msg[:300]
                    + (" · VPS tự thử lại sau 2 phút" if slow and not again else
                       " · đã thử lại vẫn lỗi, chờ tín hiệu sau" if slow and again else ""))
            if slow and not again:
                self.last_error = text                   # lỗi tạm thời: chưa gửi thông báo, 2 phút sau thử lại
            else:
                self._error_once(text)
            return
        item = self._store(sym, tf, reasons, manual, snap, img_b64, text, model)
        draw = item["draw"]
        bias = str((draw or {}).get("bias", "")).upper()
        icon = "🟢" if bias == "BUY" and (draw or {}).get("entry") else "🔴" if bias == "SELL" and (draw or {}).get("entry") else "⚪"
        if self.alerts:
            self.alerts.push("XIKE 🤖 AI " + tf + ": " + plan_text(draw).split(" · ")[0] + " · " + reasons[0][:60],
                             icon + " " + plan_text(draw) + ("\n" + item["against"] if item.get("against") else "") + "\nVì: " + "; ".join(reasons) + "\nMở app → Phân tích để xem ảnh và chốt.",
                             4 if icon != "⚪" else 3, "robot")

    def _ask(self, sym, tf, bars, reasons):
        """Chụp biểu đồ (kèm Bảng tín hiệu, khung lớn, lịch tin) rồi hỏi Gemini. Trả (snap, ảnh base64, chữ, model)."""
        import chup_bieu_do
        self.busy = "Đang chụp biểu đồ " + tf
        try:
            m = self.mt5
            with self.lock:
                ps = m.positions_get() or ()
            pos = [{"ticket": p.ticket, "symbol": p.symbol, "type": "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL",
                    "volume": p.volume, "price_open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit} for p in ps]
            as_dict = lambda bs: [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]} for b in bs]
            # Bảng tín hiệu trong trang biểu đồ cần nến khung lớn (đồng thuận nhiều khung) và lịch tin (đứng ngoài khi có tin mạnh)
            htf = {}
            for h in cb.HTF2.get(tf, ()):
                hb = self._rates(sym, h, 400)
                if len(hb) >= 100:
                    htf[h] = as_dict(hb)
            news = []
            if self.alerts:
                try:
                    news = self.alerts.public().get("news_list") or []
                except Exception:
                    news = []
            snap = chup_bieu_do.snapshot(as_dict(bars), tf, sym, pos, htf=htf, news=news)
            prompt = self._prompt(reasons, snap["text"], ps)
            self.busy = "AI đang phân tích " + tf
            img_b64 = snap["image"].split(",", 1)[1]
            text, model = self._ask_ai(prompt, img_b64)
        finally:
            self.busy = ""
        return snap, img_b64, text, model

    def _store(self, sym, tf, reasons, manual, snap, img_b64, text, model):
        """Lưu một lần phân tích (ảnh + chữ + số liệu vẽ) cho tab Phân tích của app. Trả item."""
        self.last_error = ""
        item_id = f"{int(time.time()):010d}-{secrets.token_hex(4)}"
        os.makedirs(self.img_dir, exist_ok=True)
        with open(os.path.join(self.img_dir, item_id + ".jpg"), "wb") as f:
            f.write(base64.b64decode(img_b64))
        clean, draw = fix_plan(*extract_draw(text))
        bias = str((draw or {}).get("bias", "")).upper() if isinstance(draw, dict) else ""
        against = ""
        if self.side_fn and bias in ("BUY", "SELL") and draw.get("entry"):
            try:
                against = self.side_fn(sym, bias == "BUY") or ""      # 🧭 luật của bạn: không vào lệnh ngược RSI M30
            except Exception:
                against = ""
            if against:
                clean = (clean or "").rstrip() + "\n\n" + against
        item = {"id": item_id, "t": int(time.time()), "symbol": sym, "tf": tf, "reasons": reasons, "manual": manual,
                "text": clean, "draw": draw, "model": model, "now": snap.get("now"),
                "against": against, "axis": snap.get("axis"), "last_x": snap.get("last_x"), "pane": snap.get("pane")}
        with self._store_lock:
            self.items.append(item)
            for old in self.items[:-KEEP_ITEMS]:
                try:
                    os.remove(os.path.join(self.img_dir, old["id"] + ".jpg"))
                except OSError:
                    pass
            self.items = self.items[-KEEP_ITEMS:]
            self._write(self.feed_path, self.items)
        return item

    def _prompt(self, reasons, data, ps=()):
        rules = ""
        be = "\n".join("- " + ("MUA " if s == "BUY" else "BÁN ") + p.symbol + " #" + str(p.ticket) + ": " + cb.be_note(s, p.price_open, p.price_current, p.sl, p.symbol)
                       for p, s in ((p, "BUY" if p.type == self.mt5.POSITION_TYPE_BUY else "SELL") for p in list(ps)[:8]))
        for r in self.rules:
            block = r["text"].strip().replace("\n", " / ")      # dòng đầu của quy tắc là tên quy tắc
            if len(rules) + len(block) > RULES_MAX_CHARS:
                break
            rules += "- " + block + "\n"
        xk, _n = xike_rules()
        return (LIVE_PROMPT
                + "\n\nVPS TỰ PHÂN TÍCH VÌ: " + "; ".join(reasons)
                + ". Đánh giá riêng điểm này: có vào lệnh theo quy tắc không; nếu đang có lệnh mở thì nên giữ, dời SL hay đóng."
                + ("\n\nQUY TẮC GIAO DỊCH XIKE (luôn áp dụng; Kết quả XIKE trong Bảng tín hiệu đã tính theo đúng các quy tắc này; "
                   "khi quy tắc của tôi bên dưới mâu thuẫn với phần này thì theo phần này):\n" + xk if xk else "")
                + ("\n\nQUY TẮC CỦA TÔI:\n" + rules if rules else "")
                + "\n\nDỮ LIỆU:\n" + data
                + ("\n\nGIÁ HOÀ VỐN CÁC LỆNH ĐANG MỞ (VPS tính sẵn; khuyên dời SL thì ghi rõ mức đó khoá lãi hay vẫn lỗ bao nhiêu giá):\n" + be if be else ""))

    def _gemini(self, prompt, img_b64):
        """Gọi Gemini (model chính rồi model dự phòng). Lỗi tạm thời (quá tải 429/5xx, chờ quá lâu, mất mạng):
        đợi 15 giây rồi gọi lại model chính thêm một lần, sau đó mới sang dự phòng. Hết cách thì ném GeminiBusy
        để _run hẹn phân tích lại sau; lỗi khác (khoá sai, model sai, trả rỗng) ném RuntimeError."""
        with self.cfg_lock:
            models = [self.cfg["model"]] + ([self.cfg["fallback"]] if self.cfg.get("fallback") else [])
        parts = [{"text": prompt}] + ([{"inlineData": {"mimeType": "image/jpeg", "data": img_b64}}] if img_b64 else [])
        body = json.dumps({
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.3},
        }).encode("utf-8")
        errs, busy_only, dead, kinds = [], True, set(), set()
        now = time.time()
        for model in models:                              # hết lượt hôm nay từ lần gọi trước: chưa gọi lại tới lúc mở lượt
            if self._spent.get(model, 0) > now:
                dead.add(model)
                kinds.add("day")
                errs.append(model + " đã hết lượt miễn phí hôm nay (mở lại khoảng " + datetime.utcfromtimestamp(self._spent[model] + 7 * 3600).strftime("%H:%M") + " giờ VN)")
        for model in models[:1] * 2 + models[1:]:
            if model in dead:                             # model này đã lỗi hẳn (model sai, trả rỗng, hết lượt ngày): không gọi lại
                continue
            req = urllib.request.Request(GEMINI_BASE.rstrip("/") + "/v1beta/models/" + model + ":generateContent", data=body,
                                         headers={"Content-Type": "application/json", "x-goog-api-key": self.key}, method="POST")
            try:
                self.busy = "AI đang phân tích (" + model + ")"
                with urllib.request.urlopen(req, timeout=GEMINI_TIMEOUT) as r:
                    data = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")
                if e.code in (400, 401, 403) and ("API key" in detail or "API_KEY" in detail or e.code != 400):
                    raise RuntimeError("Gemini từ chối khoá (HTTP " + str(e.code) + "): kiểm tra khoá trong app")
                try:
                    info = json.loads(detail).get("error") or {}
                    why = str(info.get("message") or "")[:160]
                except ValueError:
                    why = detail[:160]
                if e.code == 429:
                    per_day, delay, limit = parse_429(detail)
                    if per_day:                           # hết lượt miễn phí trong ngày: bỏ model này tới khi Google mở lượt
                        self._spent[model] = quota_reset_at(time.time())
                        errs.append(model + " hết lượt miễn phí hôm nay" + (" (" + limit + " lượt/ngày)" if limit else ""))
                        kinds.add("day")
                        dead.add(model)
                    else:                                 # quá giới hạn mỗi phút: chờ đúng số giây Gemini yêu cầu
                        wait = int(min(max(delay, 15), 60))
                        errs.append(model + " quá giới hạn mỗi phút (HTTP 429, chờ " + str(wait) + " giây)")
                        kinds.add("busy")
                        self.busy = "Gemini " + model + " quá giới hạn mỗi phút, chờ " + str(wait) + " giây"
                        time.sleep(wait)
                elif e.code >= 500:                       # quá tải: chờ rồi thử lại
                    errs.append(model + " quá tải (HTTP " + str(e.code) + ")")
                    kinds.add("busy")
                    self.busy = "Gemini " + model + " đang quá tải, chờ 15 giây"
                    time.sleep(15)
                else:                                     # model sai, yêu cầu hỏng...: bỏ model này
                    errs.append(model + " lỗi HTTP " + str(e.code) + (": " + why if why else ""))
                    busy_only = False
                    dead.add(model)
                continue
            except Exception as e:
                errs.append(model + " không trả lời trong " + str(GEMINI_TIMEOUT // 60) + " phút hoặc mất mạng (" + str(e)[:80] + ")")
                kinds.add("busy")
                time.sleep(5)
                continue
            parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts).strip()
            if text:
                return text, model
            errs.append(model + " không trả lời (" + str((data.get("candidates") or [{}])[0].get("finishReason", "")) + ")")
            busy_only = False
            dead.add(model)
        if errs and busy_only and kinds == {"day"}:
            raise GeminiQuota("Khoá Gemini đã hết lượt miễn phí hôm nay ở mọi model (" + "; ".join(errs)
                              + "). Lượt mở lại khoảng 15:00 giờ VN; muốn chạy tiếp thì chọn model dự phòng khác (vd bản flash-lite) hoặc bật trả phí cho khoá.")
        if errs and busy_only and "busy" in kinds:
            raise GeminiBusy("Gemini đang quá tải hoặc không trả lời (không phải lỗi của bạn): " + "; ".join(errs))
        raise RuntimeError("Gemini lỗi: " + ("; ".join(errs) or "không trả lời"))

    def _error_once(self, msg):
        self.last_error = msg
        now = time.time()
        if now - self._err_sent.get(msg, 0) < 3600:      # cùng một lỗi: báo tối đa 1 lần mỗi giờ
            return
        self._err_sent[msg] = now
        if self.alerts:
            self.alerts.push("XIKE 🤖 AI trên VPS chưa chạy được", msg, 3, "warning")
