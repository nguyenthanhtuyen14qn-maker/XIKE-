"""🧠 AI Agent trên VPS: trợ lý giao dịch có bộ công cụ, tự lấy số liệu (nến, chỉ báo XIKE, nhiều khung, ảnh biểu đồ,
tin tức, tài khoản, lệnh đang mở, lịch sử, báo cáo, quy tắc) để trả lời, suy nghĩ nhiều bước, có trí nhớ lâu dài.

Bộ não: Gemini (khoá Gemini của 🤖 AI trên VPS) hoặc Claude (khoá Claude riêng), chọn trong app.
Agent KHÔNG đặt / sửa / đóng lệnh: mọi công cụ chỉ đọc số liệu (bạn đã dặn không làm bot giao dịch).

Dữ liệu: agent.json (cài đặt + trí nhớ + cuộc trò chuyện), agent_khoa.json (khoá Claude, không gửi ngược về app).
"""
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

import canh_bao as cb
import nao_ai

VN = timezone(timedelta(hours=7))
KEEP_CHAT = 80              # số tin giữ lại trong cuộc trò chuyện
KEEP_MEM = 40               # số điều ghi nhớ tối đa
HIST_TURNS = 12             # số tin cũ gửi kèm mỗi lần hỏi (chỉ phần chữ)
HIST_CHARS = 2500           # mỗi tin cũ cắt còn chừng này chữ
TFS = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")

SYSTEM = """Bạn là 🧠 AI Agent của app AI XIKE: trợ lý giao dịch vàng (XAUUSD) riêng cho một người dùng, chạy trên VPS cạnh MT5.

Cách làm việc:
- Luôn trả lời bằng tiếng Việt, ngắn gọn, đi thẳng vào ý; giờ giấc dùng giờ Việt Nam.
- Cần số liệu thì gọi công cụ (gọi được nhiều công cụ trong một bước, nhiều bước liên tiếp). Chỉ dùng số liệu thật từ công cụ, không bịa số. Công cụ lỗi thì nói rõ phần nào chưa xem được.
- Chọn công cụ vừa đủ: câu hỏi nhanh về xu hướng thì chi_bao / nhieu_khung; chỉ chụp ảnh biểu đồ (xem_bieu_do, chậm) khi thật cần nhìn hình.
- Quy tắc XIKE của người dùng: Kết quả MUA / BÁN khi MACD, TRIX và Stoch RSI cùng chiều trên nến đã đóng (EMA 34/80 chỉ tham khảo xu hướng); có tin mạnh thì đứng ngoài. Gọi quy_tac khi cần chi tiết hoặc quy tắc riêng của người dùng.
- Bạn KHÔNG đặt, sửa hay đóng lệnh và không có công cụ nào làm việc đó: người dùng đã dặn không làm bot giao dịch tự động. Khi khuyên vào lệnh, nêu rõ hướng, vùng vào, SL, TP, lý do và rủi ro, để người dùng tự quyết và tự đặt trong app.
- Khi người dùng dặn điều cần nhớ lâu dài (thói quen, giới hạn rủi ro, quy tắc riêng), gọi ghi_nho. Điều đã ghi nhớ có trong phần Bối cảnh.
- Định dạng: chữ thường, xuống dòng rõ ràng, có thể dùng gạch đầu dòng "•" và **in đậm** vài chữ quan trọng; không dùng bảng markdown hay tiêu đề #."""

TOOLS = [
    {"name": "gia_hien_tai", "desc": "Giá Bid / Ask, spread, giá mở / cao / thấp trong ngày của mã (mặc định XAUUSD).",
     "params": {"ma": {"type": "string", "desc": "Mã, ví dụ XAUUSD (bỏ trống = mã chính)"}}},
    {"name": "nen", "desc": "Các nến gần nhất (giờ VN, mở / cao / thấp / đóng) của một khung, kèm biên độ. Nến cuối là nến đang chạy.",
     "params": {"tf": {"type": "string", "desc": "Khung", "enum": list(TFS)},
                "so_nen": {"type": "integer", "desc": "Số nến, 10 đến 150 (mặc định 50)"}},
     "required": ["tf"]},
    {"name": "chi_bao", "desc": "Bảng tín hiệu XIKE trên nến vừa đóng của một khung: Kết quả MUA / BÁN / ĐỨNG NGOÀI, MACD (cột %, lực), "
                                "TRIX, Stoch RSI, EMA 34/80, mẫu nến, cảnh báo đặc biệt cùng chiều, ATR, đồng thuận khung lớn, có tin mạnh không.",
     "params": {"tf": {"type": "string", "desc": "Khung", "enum": list(TFS)}}, "required": ["tf"]},
    {"name": "nhieu_khung", "desc": "Kết quả XIKE trên nến vừa đóng của mọi khung M5, M15, M30, H1, H4, D1 (mỗi khung một dòng) để xem đồng thuận.",
     "params": {}},
    {"name": "xem_bieu_do", "desc": "Chụp ảnh biểu đồ XIKE (nến, EMA, MACD, TRIX, Stoch RSI, lệnh đang mở) kèm bảng tín hiệu chi tiết. "
                                    "Chậm (tới 1 phút): chỉ dùng khi cần nhìn hình (vùng giá, mẫu hình, cản).",
     "params": {"tf": {"type": "string", "desc": "Khung", "enum": ["M5", "M15", "M30", "H1", "H4"]}}, "required": ["tf"]},
    {"name": "tin_tuc", "desc": "Lịch tin kinh tế: tin đã ra trong 24 giờ (có số thực tế, ảnh hưởng tới vàng) và tin sắp ra.",
     "params": {}},
    {"name": "tai_khoan", "desc": "Số dư, vốn, ký quỹ, lãi / lỗ đang chạy và tình trạng 🛡️ Bảo vệ tài khoản (lỗ hôm nay, còn được lỗ bao nhiêu, thua liên tiếp, đang nghỉ không).",
     "params": {}},
    {"name": "lenh_dang_mo", "desc": "Các lệnh đang mở (giá vào, SL, TP, lãi / lỗ, cách SL / TP bao nhiêu giá) và lệnh chờ.",
     "params": {}},
    {"name": "lich_su_lenh", "desc": "Lệnh đã đóng trong N ngày gần nhất: thống kê thắng / thua, lãi / lỗ, sụt giảm, chuỗi thua và danh sách lệnh.",
     "params": {"so_ngay": {"type": "integer", "desc": "Số ngày, 1 đến 60 (mặc định 7)"}}},
    {"name": "bao_cao_giao_dich", "desc": "Báo cáo giao dịch N ngày gần nhất như báo cáo tuần: tổng kết, lỗi hay mắc kèm lời khuyên, "
                                          "vào lệnh thuận / ngược Kết quả XIKE, theo giờ, so với kỳ trước.",
     "params": {"so_ngay": {"type": "integer", "desc": "Số ngày, 1 đến 31 (mặc định 7)"}}},
    {"name": "quy_tac", "desc": "Quy tắc giao dịch XIKE đầy đủ và các quy tắc riêng người dùng đã nhập trong app.",
     "params": {}},
    {"name": "ai_vps_gan_day", "desc": "Các lần 🤖 AI trên VPS tự phân tích gần nhất (khi MACD / TRIX cắt): thời gian, khung, lý do, nhận định.",
     "params": {"so": {"type": "integer", "desc": "Số lần, 1 đến 5 (mặc định 3)"}}},
    {"name": "ghi_nho", "desc": "Ghi nhớ lâu dài một điều người dùng dặn (một câu ngắn, rõ ràng). Lần sau vẫn nhớ.",
     "params": {"noi_dung": {"type": "string", "desc": "Điều cần nhớ"}}, "required": ["noi_dung"]},
    {"name": "xoa_ghi_nho", "desc": "Xoá một điều đã ghi nhớ (theo mã trong phần Bối cảnh) khi người dùng bảo quên đi hoặc điều đó đã sai.",
     "params": {"id": {"type": "string", "desc": "Mã điều ghi nhớ"}}, "required": ["id"]},
]

LABEL = {
    "gia_hien_tai": "💲 Xem giá", "nen": "🕯️ Xem nến {tf}", "chi_bao": "📋 Đọc chỉ báo {tf}", "nhieu_khung": "🧭 So các khung",
    "xem_bieu_do": "📸 Chụp biểu đồ {tf}", "tin_tuc": "📰 Đọc lịch tin", "tai_khoan": "💰 Xem tài khoản",
    "lenh_dang_mo": "📂 Xem lệnh đang mở", "lich_su_lenh": "📜 Xem lịch sử {so_ngay} ngày", "bao_cao_giao_dich": "📊 Làm báo cáo {so_ngay} ngày",
    "quy_tac": "📏 Đọc quy tắc", "ai_vps_gan_day": "🤖 Xem AI VPS phân tích", "ghi_nho": "📝 Ghi nhớ", "xoa_ghi_nho": "🗑️ Xoá ghi nhớ",
}


def step_label(name, args):
    a = {"tf": "", "so_ngay": 7}
    a.update({k: v for k, v in (args or {}).items() if isinstance(v, (str, int, float))})
    try:
        return LABEL.get(name, "🔧 " + name).format(**a).strip()
    except (KeyError, IndexError, ValueError):
        return LABEL.get(name, "🔧 " + name).split(" {")[0]


def default_config():
    return {
        "brain": "gemini",            # gemini | claude
        "g_model": "",                # trống: dùng model của 🤖 AI trên VPS (và model dự phòng)
        "c_model": nao_ai.CLAUDE_DEFAULT,
        "effort": "medium",           # Claude: mức suy nghĩ low / medium / high
        "day_max": 150,               # tối đa số lần gọi máy chủ AI mỗi ngày (giờ VN), mỗi câu hỏi thường 2-6 lần
        "steps": 8,                   # tối đa số bước gọi công cụ cho một câu hỏi
    }


def _int(v, lo, hi, dflt):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return dflt


class Agent:
    def __init__(self, mt5, lock, symbols, folder, alerts=None, ai=None, guard=None, offset=None):
        self.mt5, self.lock, self.symbols = mt5, lock, list(symbols) or ["XAUUSD"]
        self.alerts, self.ai, self.guard, self.offset = alerts, ai, guard, offset
        self.path = os.path.join(folder, "agent.json")
        self.key_path = os.path.join(folder, "agent_khoa.json")
        self.cfg = default_config()
        self.mem, self.chat = [], []
        self.calls = {"day": "", "n": 0}
        self.claude_key = ""
        self.run = None               # lượt đang chạy / vừa xong: {id, q, status, steps, t0, brain, error}
        self.lk = threading.RLock()
        self._run_lock = threading.Lock()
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
        d = self._read(self.path, {})
        for k in self.cfg:
            if k in (d.get("cfg") or {}):
                self.cfg[k] = d["cfg"][k]
        self.mem = [m for m in d.get("mem") or [] if isinstance(m, dict) and m.get("text")][-KEEP_MEM:]
        self.chat = [m for m in d.get("chat") or [] if isinstance(m, dict) and m.get("id")][-KEEP_CHAT:]
        self.calls = d.get("calls") or {"day": "", "n": 0}
        self.claude_key = str(self._read(self.key_path, {}).get("claude", ""))

    def _save(self):
        with self.lk:
            self._write(self.path, {"cfg": self.cfg, "mem": self.mem, "chat": self.chat, "calls": self.calls})

    # ----- app đọc / sửa -----
    def _today(self):
        day = datetime.now(VN).strftime("%Y-%m-%d")
        if self.calls.get("day") != day:
            self.calls = {"day": day, "n": 0}
        return self.calls

    def public(self, after=""):
        with self.lk:
            c = self._today()
            chat = [m for m in self.chat if m["id"] > after] if after else self.chat[-30:]
            g_models = []
            if self.ai is not None:
                with self.ai.cfg_lock:
                    g_models = [self.ai.cfg.get("model", ""), self.ai.cfg.get("fallback", "")]
            return {"ok": True, "cfg": dict(self.cfg), "mem": list(self.mem), "chat": chat,
                    "run": dict(self.run, steps=list(self.run["steps"])) if self.run else None,
                    "today": c["n"], "has_claude": bool(self.claude_key),
                    "claude_tail": self.claude_key[-4:] if len(self.claude_key) > 12 else "",
                    "has_gemini": bool(self.ai and self.ai.key), "g_models": [m for m in g_models if m],
                    "claude_models": list(nao_ai.CLAUDE_MODELS)}

    def update(self, body):
        with self.lk:
            c = self.cfg
            if body.get("brain") in ("gemini", "claude"):
                c["brain"] = body["brain"]
            for k in ("g_model", "c_model"):
                if k in body:
                    v = str(body[k] or "").strip()
                    if v and not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", v):
                        raise ValueError("Tên model không hợp lệ")
                    c[k] = v if (v or k == "g_model") else nao_ai.CLAUDE_DEFAULT
            if body.get("effort") in nao_ai.EFFORTS:
                c["effort"] = body["effort"]
            if "day_max" in body:
                c["day_max"] = _int(body["day_max"], 10, 2000, c["day_max"])
            if "steps" in body:
                c["steps"] = _int(body["steps"], 2, 15, c["steps"])
            if body.get("mem_del"):
                self.mem = [m for m in self.mem if m["id"] != str(body["mem_del"])]
            if body.get("mem_clear"):
                self.mem = []
            if body.get("clear_chat"):
                if self.run and self.run.get("status") == "running":
                    raise ValueError("Agent đang trả lời, chờ xong rồi xoá")
                self.chat, self.run = [], None
            self._save()
        if "claude_key" in body:
            k = str(body["claude_key"] or "").strip()
            if k and not re.fullmatch(r"[A-Za-z0-9_-]{20,300}", k):
                raise ValueError("Khoá Claude không đúng dạng (bắt đầu bằng sk-ant-...)")
            self.claude_key = k
            self._write(self.key_path, {"claude": k})
        return self.public()

    def backup(self):
        with self.lk:
            return {"cfg": dict(self.cfg), "mem": list(self.mem)}, self.claude_key

    def restore(self, data, key=None):
        with self.lk:
            for k in self.cfg:
                if k in (data.get("cfg") or {}):
                    self.cfg[k] = data["cfg"][k]
            if isinstance(data.get("mem"), list):
                self.mem = [m for m in data["mem"] if isinstance(m, dict) and m.get("text")][-KEEP_MEM:]
            self._save()
        if key is not None and re.fullmatch(r"[A-Za-z0-9_-]{20,300}", str(key)):
            self.claude_key = str(key)
            self._write(self.key_path, {"claude": self.claude_key})

    # ----- hỏi -----
    def _msg(self, role, text, **extra):
        m = {"id": f"{int(time.time() * 1000):013d}-{secrets.token_hex(3)}", "role": role, "text": text, "t": int(time.time())}
        m.update(extra)
        return m

    def _add(self, m):
        with self.lk:
            self.chat.append(m)
            self.chat = self.chat[-KEEP_CHAT:]
            self._save()

    def brain(self):
        cfg = dict(self.cfg)

        def on_call():
            with self.lk:
                c = self._today()
                if c["n"] >= cfg["day_max"]:
                    raise nao_ai.BrainQuota("Đã dùng hết " + str(cfg["day_max"]) + " lần gọi AI hôm nay (giới hạn trong thẻ 🧠 AI Agent)")
                c["n"] += 1
        if cfg["brain"] == "claude":
            return nao_ai.ClaudeBrain(self.claude_key, cfg["c_model"], cfg["effort"], on_call=on_call)
        models = [cfg["g_model"]] if cfg["g_model"] else []
        spent = None
        if self.ai is not None:
            with self.ai.cfg_lock:
                models += [self.ai.cfg.get("model", ""), self.ai.cfg.get("fallback", "")]
            spent = self.ai._spent
        seen = []
        for m in models:
            if m and m not in seen:
                seen.append(m)
        return nao_ai.GeminiBrain(self.ai.key if self.ai else "", seen, on_call=on_call, spent=spent)

    def ask(self, text, src="app"):
        """Bắt đầu một lượt hỏi (chạy nền). Trả mã tin câu hỏi. Đang có lượt khác chạy thì báo lỗi."""
        text = str(text or "").strip()
        if not text:
            raise ValueError("Nhập câu hỏi cho Agent")
        if len(text) > 4000:
            text = text[:4000]
        if not self._run_lock.acquire(blocking=False):
            raise ValueError("Agent đang trả lời câu trước, chờ một chút")
        try:
            br = self.brain()
            if br.name == "claude" and not self.claude_key:
                raise ValueError("Chưa có khoá Claude: nhập trong thẻ 🧠 AI Agent, hoặc chọn bộ não Gemini")
            if br.name == "gemini" and not (self.ai and self.ai.key):
                raise ValueError("Chưa có khoá Gemini: nhập trong thẻ 🤖 AI trên VPS, hoặc chọn bộ não Claude")
            with self.lk:
                turns = [m for m in self.chat if m["role"] in ("user", "agent") and not m.get("err")][-HIST_TURNS:]
                q = self._msg("user", text, src=src)
                self.chat.append(q)
                self.chat = self.chat[-KEEP_CHAT:]
                self.run = {"id": q["id"], "q": q["id"], "status": "running", "steps": [], "t0": time.time(), "brain": br.name, "error": ""}
                self._save()
        except Exception:
            self._run_lock.release()
            raise
        threading.Thread(target=self._go, args=(br, turns, q), name="xike-agent", daemon=True).start()
        return q["id"]

    def _go(self, br, turns, q):
        run = self.run
        try:
            hist = [{"role": m["role"], "text": m["text"][:HIST_CHARS]} for m in turns]
            if hist and hist[0]["role"] == "agent":          # tin đầu phải là của người dùng
                hist = hist[1:]
            user = self._context() + "\n\n[CÂU HỎI]\n" + q["text"]

            def on_step(name, args):
                with self.lk:
                    run["steps"].append({"t": int(time.time()), "tool": name, "label": step_label(name, args)})

            out = br.run(SYSTEM, hist, user, TOOLS, self.exec_tool, on_step=on_step, max_steps=int(self.cfg["steps"]))
            a = self._msg("agent", out["text"], q=q["id"], model=out.get("model", ""), brain=br.name,
                          steps=[s["label"] for s in run["steps"]], dur=round(time.time() - run["t0"], 1))
            with self.lk:
                run["status"] = "done"
            self._add(a)
        except Exception as e:
            msg = str(e) if isinstance(e, (nao_ai.BrainError, ValueError)) else "Agent gặp lỗi: " + str(e)[:200]
            a = self._msg("agent", "⚠️ " + msg, q=q["id"], err=True, brain=br.name, steps=[s["label"] for s in run["steps"]])
            with self.lk:
                run["status"], run["error"] = "error", msg
            self._add(a)
        finally:
            self._run_lock.release()

    def _context(self):
        now = datetime.now(VN)
        lines = ["[BỐI CẢNH]", "Bây giờ: " + now.strftime("%H:%M %A %d/%m/%Y") + " (giờ Việt Nam). Mã chính: " + self.symbols[0] + "."]
        with self.lk:
            mem = list(self.mem)
        if mem:
            lines.append("Điều đã ghi nhớ về người dùng:")
            lines += ["• [" + m["id"] + "] " + m["text"] for m in mem]
        return "\n".join(lines)

    # ----- công cụ (chỉ đọc) -----
    def exec_tool(self, name, args):
        fn = getattr(self, "t_" + str(name), None)
        if fn is None or name not in LABEL:
            return {"text": "Không có công cụ " + str(name), "error": True}
        try:
            out = fn(**{k: v for k, v in (args or {}).items() if isinstance(k, str)})
            return out if isinstance(out, dict) else {"text": str(out)}
        except TypeError as e:
            return {"text": "Sai tham số cho " + name + ": " + str(e)[:160], "error": True}
        except Exception as e:
            return {"text": "Lỗi khi chạy " + name + ": " + str(e)[:200], "error": True}

    def _sym(self, ma=None):
        ma = str(ma or "").strip().upper()
        if not ma:
            return self.symbols[0]
        if ma not in self.symbols:
            raise ValueError("Mã " + ma + " không nằm trong danh sách cho phép (" + ", ".join(self.symbols) + ")")
        return ma

    def _off(self):
        try:
            return int(self.offset() or 0) if self.offset else 0
        except Exception:
            return 0

    def _vn(self, srv_t, off=None):
        """Giờ server MT5 -> chữ giờ VN."""
        off = self._off() if off is None else off
        return datetime.fromtimestamp(int(srv_t) - off, VN).strftime("%d/%m %H:%M")

    def _bars(self, sym, tf, n):
        if tf not in TFS:
            raise ValueError("Khung phải là một trong " + ", ".join(TFS))
        m = self.mt5
        with self.lock:
            rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, n)
        if rates is None or len(rates) == 0:
            raise ValueError("MT5 chưa trả nến " + sym + " " + tf)
        return [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]

    def _digits(self, sym):
        with self.lock:
            info = self.mt5.symbol_info(sym)
        return int(getattr(info, "digits", 2) or 2)

    def t_gia_hien_tai(self, ma=None):
        sym = self._sym(ma)
        m = self.mt5
        with self.lock:
            tk = m.symbol_info_tick(sym)
            d1 = m.copy_rates_from_pos(sym, m.TIMEFRAME_D1, 0, 2)
        if tk is None:
            raise ValueError("MT5 chưa trả giá " + sym)
        dg = self._digits(sym)
        f = lambda x: format(float(x), "." + str(dg) + "f")
        out = [sym + ": Bid " + f(tk.bid) + " · Ask " + f(tk.ask) + " · spread " + format(tk.ask - tk.bid, ".2f") + " giá"
               + " · lúc " + self._vn(tk.time)]
        if d1 is not None and len(d1):
            r = d1[-1]
            chg = tk.bid - float(r["open"])
            out.append("Hôm nay (nến D1 của sàn): mở " + f(r["open"]) + " · cao " + f(r["high"]) + " · thấp " + f(r["low"])
                       + " · so với giá mở " + ("+" if chg >= 0 else "") + format(chg, ".2f") + " giá")
            if len(d1) > 1:
                p = d1[-2]
                out.append("Hôm qua: cao " + f(p["high"]) + " · thấp " + f(p["low"]) + " · đóng " + f(p["close"]))
        return {"text": "\n".join(out)}

    def t_nen(self, tf, so_nen=50):
        sym = self.symbols[0]
        n = _int(so_nen, 10, 150, 50)
        bars = self._bars(sym, tf, n)
        dg = self._digits(sym)
        off = self._off()
        f = lambda x: format(x, "." + str(dg) + "f")
        hi, lo = max(b[2] for b in bars), min(b[3] for b in bars)
        rows = [self._vn(b[0], off) + "  " + " ".join(f(x) for x in b[1:5]) for b in bars]
        head = (sym + " " + tf + ": " + str(len(bars)) + " nến (giờ VN, mở cao thấp đóng; nến cuối đang chạy). Cao nhất " + f(hi)
                + " · thấp nhất " + f(lo) + " · biên độ " + format(hi - lo, ".2f") + " giá · từ đóng nến đầu tới giá hiện tại "
                + format(bars[-1][4] - bars[0][4], "+.2f") + " giá")
        return {"text": head + "\n" + "\n".join(rows)}

    def t_chi_bao(self, tf):
        sym = self.symbols[0]
        bars = self._bars(sym, tf, 1000)
        if len(bars) < cb.BT_WARM + 50:
            raise ValueError("Chưa đủ nến " + tf + " để tính chỉ báo")
        idx = len(bars) - 2
        dirs, info = cb.verdict_dirs(bars, detail_from=idx)
        d = info.get(idx)
        if not d:
            raise ValueError("Chưa tính được chỉ báo " + tf)
        off = self._off()
        out = [cb.sig_table(bars, idx, tf, "nến đóng " + self._vn(bars[idx][0], off), d)]
        side, tier, parts = cb.combo_tier(d.get("al"))
        out.append(("⚡ Cảnh báo đặc biệt bậc " + str(tier) + "/4: " + ", ".join(parts) + " cùng chiều " + ("Mua" if side > 0 else "Bán"))
                   if tier else "⚡ Chưa có cảnh báo đặc biệt (MACD và Stoch RSI chưa cùng chiều)")
        run = 0
        for i in range(idx, max(cb.BT_WARM, idx - 300), -1):
            if dirs[i] != dirs[idx]:
                break
            run += 1
        out.append("Kết quả này đã giữ " + str(run) + " nến liên tiếp.")
        atr = cb.atr14(bars)[idx]
        if cb._fin(atr):
            out.append("ATR14: " + format(atr, ".2f") + " giá · giá hiện tại " + format(bars[-1][4], ".2f"))
        if self.alerts is not None:
            try:
                v = self.alerts.verdict_for(sym, tf)
                if v and v.get("stand"):
                    out.append("Thẻ Kết quả trong app đang ĐỨNG NGOÀI vì: " + str(v["stand"]))
                if v and v.get("htf"):
                    hs = ["%s %s" % (h, "Mua" if x > 0 else "Bán" if x < 0 else "đứng ngoài") for h, x in (v["htf"] or {}).items()]
                    if hs:
                        out.append("Khung lớn: " + " · ".join(hs))
            except Exception:
                pass
        return {"text": "\n".join(x for x in out if x)}

    def t_nhieu_khung(self):
        sym = self.symbols[0]
        out = ["Kết quả XIKE trên nến vừa đóng (MACD · TRIX · Stoch RSI; EMA 34/80 tham khảo):"]
        for tf in ("M5", "M15", "M30", "H1", "H4", "D1"):
            try:
                bars = self._bars(sym, tf, 600)
                idx = len(bars) - 2
                d = cb.verdict_dirs(bars, detail_from=idx)[1].get(idx)
                if not d:
                    out.append(tf + ": chưa đủ nến")
                    continue
                e, mc, tr, sr = d["al"]
                dd = mc if mc and tr == mc and sr == mc else 0
                res = (("MUA" if dd > 0 else "BÁN") + (" MẠNH" if d.get("strong") else "")) if dd else "ĐỨNG NGOÀI"
                w = lambda x: "Mua" if x > 0 else "Bán" if x < 0 else "chưa rõ"
                out.append(tf + ": " + res + " · MACD " + w(mc) + " · TRIX " + w(tr) + " · Stoch RSI "
                           + cb.SR_TAG.get(d.get("sst", 0), "Chưa rõ") + " · EMA " + ("tăng" if e > 0 else "giảm"))
            except Exception as ex:
                out.append(tf + ": lỗi " + str(ex)[:80])
        return {"text": "\n".join(out)}

    def t_xem_bieu_do(self, tf):
        import chup_bieu_do
        sym = self.symbols[0]
        if tf not in ("M5", "M15", "M30", "H1", "H4"):
            raise ValueError("Khung chụp phải là M5, M15, M30, H1 hoặc H4")
        as_dict = lambda bs: [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": 0} for b in bs]
        bars = self._bars(sym, tf, 400)
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
        pos = [{"ticket": p.ticket, "symbol": p.symbol, "type": "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL",
                "volume": p.volume, "price_open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit} for p in ps]
        htf = {}
        for h in cb.HTF2.get(tf, ()):
            try:
                hb = self._bars(sym, h, 400)
                if len(hb) >= 100:
                    htf[h] = as_dict(hb)
            except Exception:
                pass
        news = []
        if self.alerts is not None:
            try:
                news = self.alerts.public().get("news_list") or []
            except Exception:
                news = []
        snap = chup_bieu_do.snapshot(as_dict(bars), tf, sym, pos, htf=htf, news=news)
        img = str(snap.get("image") or "")
        return {"text": "Ảnh biểu đồ " + sym + " " + tf + " (đính kèm). Số liệu:\n" + str(snap.get("text") or ""),
                "image": img.split(",", 1)[1] if "," in img else ""}

    def t_tin_tuc(self):
        if self.alerts is None:
            raise ValueError("Chưa có lịch tin")
        lst = self.alerts.public().get("news_list") or []
        now = time.time()
        fmt = lambda e: (datetime.fromtimestamp(e["t"], VN).strftime("%d/%m %H:%M") + " · " + str(e.get("country", "")) + " · "
                         + ("🔴 mạnh" if e.get("impact") == "High" else "🟠 vừa" if e.get("impact") == "Medium" else "thấp") + " · "
                         + str(e.get("vi") or e.get("title", "")) + " (" + str(e.get("title", "")) + ")"
                         + " · dự báo " + (e.get("forecast") or "—") + " · kỳ trước " + (e.get("previous") or "—")
                         + ((" · thực tế " + str(e["actual"]) + (" · " + str(e.get("gold")) if e.get("gold") else "")) if e.get("actual") else ""))
        past = [fmt(e) for e in lst if e["t"] < now]
        nxt = [fmt(e) for e in lst if e["t"] >= now]
        return {"text": "Giờ VN.\nTin đã ra (24 giờ qua):\n" + ("\n".join(past) or "(không có)")
                        + "\n\nTin sắp ra:\n" + ("\n".join(nxt) or "(không có)")}

    def t_tai_khoan(self):
        m = self.mt5
        with self.lock:
            a = m.account_info()
        if a is None or not getattr(a, "login", 0):
            raise ValueError("MT5 chưa đăng nhập tài khoản")
        cur = a.currency
        out = ["Số dư " + format(a.balance, ".2f") + " " + cur + " · vốn (equity) " + format(a.equity, ".2f")
               + " · lãi/lỗ đang chạy " + format(a.profit, "+.2f") + " · ký quỹ " + format(a.margin, ".2f")
               + " · ký quỹ trống " + format(a.margin_free, ".2f")
               + (" · tỷ lệ ký quỹ " + format(a.margin_level, ".0f") + "%" if a.margin else "") + " · đòn bẩy 1:" + str(a.leverage)]
        if self.guard is not None:
            try:
                s = self.guard.status()
                g = s.get("cfg") or {}
                if g.get("on"):
                    out.append("🛡️ Bảo vệ tài khoản đang bật: lỗ ngày tối đa " + str(g.get("day_pct")) + "% · thua liên tiếp tối đa "
                               + str(g.get("streak")) + " · rủi ro mỗi lệnh " + str(g.get("risk_pct")) + "% · tối đa "
                               + str(g.get("max_orders", "—")) + " lệnh/ngày")
                    out.append("Hôm nay: đã chốt " + format(s.get("realized", 0), "+.2f") + " · lỗ xấu nhất nếu chạm hết SL "
                               + format(s.get("worst", 0), ".2f") + " · còn được lỗ " + (format(s["room"], ".2f") if s.get("room") is not None else "không giới hạn")
                               + " · thua liên tiếp " + str(s.get("streak", 0)) + " · đã vào " + str(s.get("used", 0)) + " lệnh")
                    if s.get("lock"):
                        out.append("⛔ Đang nghỉ giao dịch: " + str(s["lock"]))
                    if s.get("why"):
                        out.append("Ghi chú bảo vệ: " + str(s["why"])[:300])
                else:
                    out.append("🛡️ Bảo vệ tài khoản đang tắt")
            except Exception as e:
                out.append("Chưa đọc được Bảo vệ tài khoản: " + str(e)[:100])
        return {"text": "\n".join(out)}

    def t_lenh_dang_mo(self):
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
            os_ = m.orders_get() or ()
        off = self._off()
        out = []
        for p in ps:
            buy = p.type == m.POSITION_TYPE_BUY
            cur = p.price_current
            line = ("#" + str(p.ticket) + " " + ("MUA" if buy else "BÁN") + " " + format(p.volume, ".2f") + " " + p.symbol
                    + " vào " + format(p.price_open, ".2f") + " lúc " + self._vn(p.time, off) + " · giá giờ " + format(cur, ".2f")
                    + " · lãi/lỗ " + format(p.profit, "+.2f"))
            line += " · SL " + (format(p.sl, ".2f") + " (cách " + format(abs(cur - p.sl), ".2f") + " giá)" if p.sl else "KHÔNG CÓ")
            line += " · TP " + (format(p.tp, ".2f") + " (cách " + format(abs(p.tp - cur), ".2f") + " giá)" if p.tp else "không có")
            if getattr(p, "comment", ""):
                line += " · ghi chú: " + str(p.comment)
            out.append(line)
        kinds = {2: "Mua Limit", 3: "Bán Limit", 4: "Mua Stop", 5: "Bán Stop"}
        pend = ["#" + str(o.ticket) + " " + kinds.get(int(o.type), "lệnh chờ") + " " + format(o.volume_current, ".2f") + " " + o.symbol
                + " giá " + format(o.price_open, ".2f") + " · SL " + (format(o.sl, ".2f") if o.sl else "không") + " · TP "
                + (format(o.tp, ".2f") if o.tp else "không") for o in os_]
        return {"text": ("Lệnh đang mở:\n" + "\n".join(out) if out else "Không có lệnh đang mở.")
                        + ("\nLệnh chờ:\n" + "\n".join(pend) if pend else "\nKhông có lệnh chờ.")}

    def t_lich_su_lenh(self, so_ngay=7):
        import bao_cao
        days = _int(so_ngay, 1, 60, 7)
        now = int(time.time())
        trades, cash = bao_cao.fetch(self.mt5, self.lock, now - days * 86400, now, self._off())
        if not trades:
            return {"text": "Không có lệnh nào đóng trong " + str(days) + " ngày qua."}
        s = bao_cao.summary(trades)
        out = [str(days) + " ngày qua: " + str(s["n"]) + " lệnh · thắng " + str(s["w"]) + " · thua " + str(s["l"])
               + " · tổng " + format(s["net"], "+.2f") + " · lời TB " + format(s["avg_w"], ".2f") + " · lỗ TB " + format(s["avg_l"], ".2f")
               + " · hệ số lợi nhuận " + (format(s["pf"], ".2f") if s["pf"] else "—") + " · sụt giảm lớn nhất " + format(s["dd"], ".2f")
               + " · chuỗi thua dài nhất " + str(s["streak"]) + (" · nạp/rút " + format(cash, "+.2f") if cash else "")]
        out.append("Các lệnh (giờ VN, cũ → mới):")
        for t in trades[-30:]:
            kind = bao_cao.exit_kind(t)
            out.append(datetime.fromtimestamp(t["tin"], VN).strftime("%d/%m %H:%M") + " → " + datetime.fromtimestamp(t["tout"], VN).strftime("%H:%M")
                       + " " + ("Mua" if t["side"] > 0 else "Bán") + " " + format(t["vol"], ".2f") + " " + t["sym"] + " " + format(t["pin"], ".2f")
                       + " → " + format(t["pout"], ".2f") + " · " + format(t["net"], "+.2f") + " · " + bao_cao.EXIT_VI.get(kind, kind)
                       + (" · SL " + format(t["sl"], ".2f") if t["sl"] else " · không SL"))
        return {"text": "\n".join(out)}

    def t_bao_cao_giao_dich(self, so_ngay=7):
        if self.alerts is None:
            raise ValueError("Chưa có báo cáo")
        days = _int(so_ngay, 1, 31, 7)
        now = int(time.time())
        title, text, n = self.alerts.report_make(now - days * 86400, now)
        return {"text": title + "\n" + text}

    def t_quy_tac(self):
        import ai_vps
        xk, _n = ai_vps.xike_rules()
        out = ["QUY TẮC XIKE:\n" + (xk or "(chưa có)")]
        rules = list(self.ai.rules) if self.ai is not None else []
        if rules:
            out.append("QUY TẮC RIÊNG CỦA NGƯỜI DÙNG:")
            out += ["• " + r.get("text", "").strip()[:1500] for r in rules[:40]]
        return {"text": "\n".join(out)}

    def t_ai_vps_gan_day(self, so=3):
        n = _int(so, 1, 5, 3)
        items = [it for it in (self.ai.items if self.ai is not None else []) if not it.get("error")][-n:]
        if not items:
            return {"text": "🤖 AI trên VPS chưa có lần phân tích nào."}
        out = []
        for it in items:
            out.append(datetime.fromtimestamp(it["t"], VN).strftime("%d/%m %H:%M") + " · " + str(it.get("symbol", "")) + " " + str(it.get("tf", ""))
                       + " · vì: " + "; ".join(it.get("reasons") or []) + "\n" + str(it.get("text", ""))[:1500])
        return {"text": "\n\n".join(out)}

    def t_ghi_nho(self, noi_dung):
        text = re.sub(r"\s+", " ", str(noi_dung or "")).strip()[:300]
        if not text:
            raise ValueError("Nội dung ghi nhớ trống")
        with self.lk:
            if any(m["text"].lower() == text.lower() for m in self.mem):
                return {"text": "Điều này đã có trong ghi nhớ."}
            mid = "n" + secrets.token_hex(2)
            self.mem.append({"id": mid, "t": int(time.time()), "text": text})
            self.mem = self.mem[-KEEP_MEM:]
            self._save()
        return {"text": "Đã ghi nhớ [" + mid + "]: " + text}

    def t_xoa_ghi_nho(self, id):
        with self.lk:
            before = len(self.mem)
            self.mem = [m for m in self.mem if m["id"] != str(id)]
            self._save()
            return {"text": "Đã xoá ghi nhớ " + str(id) if len(self.mem) < before else "Không có ghi nhớ mã " + str(id),
                    "error": len(self.mem) == before}
