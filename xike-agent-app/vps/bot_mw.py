"""🤖 Bot Lực MACD trên VPS: vào lệnh theo đúng tín hiệu "📉 Lực MACD yếu" của canh_bao (cùng luật, cùng cài đặt trong thẻ
📉 Lực MACD: khung nến (mặc định M30), mức ≤ %, lọc EMA 34/80 và vùng EMA).

- Tín hiệu BUY (lực bán yếu) thì MUA, SELL (lực mua yếu) thì BÁN, vào ngay khi nến khung báo đóng (giá thị trường).
- SL cách giá vào sl_atr × ATR (mặc định 1,5 × ATR14 của khung báo, tính ở nến tín hiệu), TP cách tp_atr × ATR (mặc định 2 × ATR).
- Lot theo % rủi ro (risk_pct, mặc định 1% số dư mất nếu chạm SL), không vượt mức rủi ro mỗi lệnh và phần lỗ ngày còn lại của
  🛡️ Bảo vệ tài khoản. Lệnh của bot không tính vào số lệnh / ngày và thua liên tiếp của lệnh tay (xem bao_ve.BOT_MAGICS).
- Mỗi lúc 1 lệnh. Tín hiệu NGƯỢC chiều lệnh đang giữ (flip, mặc định bật): đóng lệnh cũ rồi vào lệnh mới; tín hiệu cùng chiều thì
  giữ lệnh cũ. flip tắt: đang có lệnh thì bỏ qua mọi tín hiệu.
- Tự dời SL riêng cho lệnh bot (trail, mặc định tắt; cùng cách tính với 🛡️ Tự dời SL: canh_bao.trail_plan): bước 1 giá đi s1.at %
  quãng tới TP thì SL còn s1.sl % khoảng SL ban đầu (0 = hoà vốn); bước 2 giá đi s2.at % quãng tới TP thì SL lên khoá lãi s2.lock %
  quãng TP. Cần lệnh có TP. SL chỉ dời về phía an toàn. Áp dụng cho lệnh thật lẫn lệnh giả lập.
- Chế độ mode: off | paper (giả lập: ghi lệnh và lời / lỗ giả định theo giá thật, KHÔNG đặt lệnh) | live (đặt lệnh thật).
  Mặc định giả lập (bạn chọn chạy giả lập trước). Lệnh thật mang magic BOT_MAGIC 14017, ghi chú "XIKE bot MACD".
"""
import json
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

BOT_MAGIC = 14017
NAME = "Bot Lực MACD"
MODES = ("off", "paper", "live")
STALE_SEC = 120                # không có giá mới quá ngần này giây (thị trường nghỉ / mất kết nối): bot đứng yên
SIG_MAX_AGE = 300              # tín hiệu chờ quá ngần này giây chưa xử lý được (mất giá, MT5 bận) thì bỏ, không vào trễ
PAPER_KEEP = 7 * 86400         # lệnh giả lập còn mở lúc VPS khởi động lại: giữ nếu mở chưa quá 7 ngày
VN = timezone(timedelta(hours=7))
EXIT_VI = {"sl": "chạm SL", "tp": "chạm TP", "trail": "SL đã dời", "flip": "đảo lệnh", "stop": "tắt bot", "be": "SL hoà vốn", "weekend": "trước cuối tuần",
           "manual": "đóng tay", "so": "sàn cắt", "other": "khác"}


def default_config():
    return {
        "mode": "paper",          # off | paper (giả lập) | live (đặt lệnh thật) — bạn chọn chạy giả lập trước
        "risk_pct": 1.0,          # % số dư mất nếu chạm SL (bạn tự chỉnh trong app; không vượt mức của 🛡️ Bảo vệ tài khoản)
        "sl_atr": 1.5,            # SL cách giá vào sl_atr × ATR
        "tp_atr": 2.0,            # TP cách giá vào tp_atr × ATR (0 = không đặt TP)
        "atr_n": 14,              # chu kỳ ATR (số nến của khung báo)
        "flip": True,             # tín hiệu ngược chiều: đóng lệnh cũ, vào lệnh mới
        "max_day": 0,             # tối đa số lệnh THẬT mỗi ngày (giờ VN); 0 = không giới hạn
        "max_spread": 1.0,        # bỏ qua khi spread (giá) lớn hơn mức này (0 = tắt)
        "news_stop": True,        # đứng ngoài khi có tin kinh tế mạnh sắp ra / vừa ra (không đóng lệnh đang giữ)
        # tự dời SL cho lệnh bot (cùng cấu trúc với "trail" của canh_bao)
        "trail": {"on": False, "s1": {"on": False, "at": 50.0, "sl": 50.0}, "s2": {"on": True, "at": 66.7, "lock": 33.3}},
    }


def vn_day(ts):
    return datetime.fromtimestamp(ts, VN).strftime("%Y-%m-%d")


def _f2(x):
    return format(x, ".2f")


def _sg(x):
    return ("+" if x > 0 else "") + _f2(x)


def new_pstat():
    return {"n": 0, "w": 0, "net": 0.0, "r": 0.0, "by": {}, "day": {"d": "", "n": 0, "w": 0, "net": 0.0}, "last": []}


def lot_for(money, dist, info):
    """Lot để chạm SL cách `dist` giá thì mất `money` (làm tròn xuống theo bước lot, không quá lot tối đa). Trả (lot, tiền mỗi lot)."""
    tv = getattr(info, "trade_tick_value_loss", 0) or info.trade_tick_value
    ts = info.trade_tick_size or info.point
    per_lot = dist / ts * tv if ts and tv else 0
    if not (per_lot > 0):
        return 0.0, 0.0
    step = info.volume_step or 0.01
    vol = math.floor(money / per_lot / step + 1e-9) * step
    return round(min(vol, info.volume_max), 8), per_lot


class MwBot:
    def __init__(self, mt5, lock, symbols, folder, alerts=None, guard=None, opener=None, closer=None):
        self.mt5, self.lock, self.symbols = mt5, lock, list(symbols)
        self.alerts, self.guard, self.opener, self.closer = alerts, guard, opener, closer
        self.path = os.path.join(folder, "bot_mw.json")
        self.cfg_lock = threading.Lock()
        self.cfg = default_config()
        self.log = []                # [{t, kind: in / out / skip / err / info, text}] mới nhất ở cuối
        self.days = {}               # ngày VN -> số lệnh thật đã mở
        self.why = {}                # ticket (chữ) -> lý do vào lệnh
        self.sl0 = {}                # ticket (chữ) -> SL lúc vào lệnh (để tự dời SL tính theo khoảng SL ban đầu)
        self._tr_fail = {}           # ticket (chữ) -> (lúc MT5 từ chối dời SL, bước) — thử lại sau 30 giây
        self.paper = None            # lệnh giả lập đang mở
        self.pstat = new_pstat()     # thống kê giả lập (đơn vị giá; r = tổng R, 1R = khoảng SL)
        self.pending = None          # tín hiệu chờ vòng lặp xử lý (từ luồng cảnh báo)
        self.last_sig = None         # tín hiệu gần nhất bot nhận
        self.last = None             # quyết định gần nhất (chữ)
        self.busy = ""
        self.last_error = ""
        self.feed = ""               # "" chưa biết | ok | stale (không có giá mới / thị trường nghỉ) | mt5 (MT5 chưa sẵn sàng)
        self._tk_s, self._tk_w = 0.0, 0.0      # giá mới nhất: giờ server và giờ máy lúc nhận
        self._st, self._st_at = None, 0        # thống kê lệnh thật (lưu tạm 60 giây)
        self._once_at = {}
        self._new = not os.path.exists(self.path)
        self._load()

    # ----- lưu trữ -----
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        try:
            self.cfg = self._merge(default_config(), dict(d.get("cfg") or {}))
        except (TypeError, ValueError):
            c = default_config()                      # tệp cài đặt hỏng / sửa tay sai: về mặc định nhưng để TẮT cho an toàn
            c["mode"] = "off"
            self.cfg = c
        self.log = list(d.get("log") or [])[-40:]
        self.days = dict(d.get("days") or {})
        self.why = dict(list((d.get("why") or {}).items())[-100:])
        self.sl0 = dict(list((d.get("sl0") or {}).items())[-100:])
        ps = d.get("pstat")
        if isinstance(ps, dict):
            base = new_pstat()
            base.update({k: ps[k] for k in base if k in ps})
            self.pstat = base
        pp = d.get("paper")
        if (isinstance(pp, dict) and {"sym", "side", "pin", "sl", "tp", "dist"} <= set(pp)
                and time.time() - float(pp.get("t") or 0) < PAPER_KEEP and self.cfg["mode"] == "paper"):
            self.paper = pp

    def _save(self):
        tmp = self.path + ".tmp"
        with self.cfg_lock:
            d = {"ver": 1, "cfg": dict(self.cfg), "log": self.log[-40:], "days": dict(list(self.days.items())[-10:]),
                 "why": dict(list(self.why.items())[-100:]), "sl0": dict(list(self.sl0.items())[-100:]), "pstat": self.pstat, "paper": self.paper}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _note(self, kind, text, push=None, prio=3, sig=None):
        """Ghi nhật ký bot; push = tiêu đề thông báo (None: không báo về điện thoại); sig = mã: gửi kèm bảng tín hiệu."""
        self.log.append({"t": int(time.time()), "kind": kind, "text": text})
        self.log = self.log[-40:]
        self._st_at = 0
        if kind == "err":
            self.last_error = text
        try:
            self._save()
        except OSError:
            pass
        if push and self.alerts:                      # gửi ở luồng riêng: mạng chậm không làm chậm vòng lặp của bot
            threading.Thread(target=self._push, args=(push, text, prio, sig), daemon=True).start()

    def _push(self, title, text, prio, sig=None):
        try:
            if sig and getattr(self.alerts, "_sig_block", None):
                text += self.alerts._sig_block(sig)
            self.alerts.push(title, text, prio, "robot")
        except Exception:
            pass

    def _once(self, key, sec):
        now = time.time()
        if now - self._once_at.get(key, 0) < sec:
            return False
        self._once_at[key] = now
        if len(self._once_at) > 60:
            self._once_at = dict(list(self._once_at.items())[-20:])
        return True

    def _err_once(self, text):
        if self._once("err:" + text, 60):
            self._note("err", text)

    def _say(self, text):
        self.last = {"t": int(time.time()), "text": text}

    def _tag(self, c=None):
        c = c or self.cfg
        return "GIẢ LẬP · " if c["mode"] == "paper" else ""

    def _cfg_text(self, c=None):
        c = c or self.cfg
        return (" · SL " + format(c["sl_atr"], "g") + "×ATR" + str(c["atr_n"])
                + (" · TP " + format(c["tp_atr"], "g") + "×ATR" if c["tp_atr"] else " · không đặt TP")
                + " · rủi ro " + format(c["risk_pct"], "g") + "%/lệnh"
                + (" · tín hiệu ngược thì đảo lệnh" if c["flip"] else " · đang có lệnh thì bỏ qua tín hiệu mới")
                + (" · tối đa " + str(c["max_day"]) + " lệnh/ngày" if c["max_day"] else "")
                + (" · spread tối đa " + format(c["max_spread"], "g") if c["max_spread"] else "")
                + self._trail_text(c))

    def _trail_text(self, c=None):
        t = (c or self.cfg).get("trail") or {}
        if not t.get("on"):
            return ""
        s1, s2 = t.get("s1") or {}, t.get("s2") or {}
        parts = []
        if s1.get("on"):
            parts.append(format(s1["at"], "g") + "% quãng TP → SL còn " + format(s1["sl"], "g") + "%")
        if s2.get("on"):
            parts.append(format(s2["at"], "g") + "% quãng TP → khoá lãi " + format(s2["lock"], "g") + "%")
        return " · tự dời SL: " + ("; ".join(parts) if parts else "chưa bật bước nào")

    # ----- cổng /bot_mw -----
    def active(self):
        """canh_bao gọi: bot đang chạy thì vẫn tính tín hiệu Lực MACD kể cả khi tắt thông báo Lực MACD."""
        return self.cfg.get("mode") != "off"

    def public(self):
        with self.cfg_lock:
            out = {"ok": True, "cfg": dict(self.cfg)}
        pp = self.paper
        mw = {}
        try:
            mw = dict((self.alerts.cfg or {}).get("mweak") or {}) if self.alerts is not None else {}
        except Exception:
            pass
        out.update({
            "name": NAME, "magic": BOT_MAGIC, "today": self.days.get(vn_day(time.time()), 0), "log": self.log[-15:],
            "busy": self.busy, "last_error": self.last_error, "positions": self._positions_safe(), "guard_risk": self._guard_risk(),
            "last": self.last, "last_sig": self.last_sig, "feed": self.feed, "stats": self.stats(),
            "paper_open": ({k: pp.get(k) for k in ("sym", "side", "pin", "sl", "tp", "t", "name")} if pp else None),
            "paper": self._paper_public(),
            "sig_tf": mw.get("tf", "M30"), "alert_on": bool(mw.get("on", True)),
        })
        return out

    def _paper_public(self):
        ps = self.pstat
        day = ps.get("day") or {}
        today = vn_day(time.time())
        return {"n": ps["n"], "w": ps["w"], "net": round(ps["net"], 2), "r": round(ps.get("r", 0.0), 2), "by": ps["by"], "last": ps["last"][-8:],
                "today": ({"n": day["n"], "w": day["w"], "net": round(day["net"], 2)} if day.get("d") == today else {"n": 0, "w": 0, "net": 0.0})}

    def stats(self):
        """Thống kê lệnh THẬT của bot đã đóng (lịch sử MT5): tuần này và 30 ngày. Lưu tạm 60 giây."""
        now = int(time.time())
        if self._st is not None and now - self._st_at < 60:
            return self._st
        try:
            import bao_cao
            off = 0
            if self.alerts is not None and getattr(self.alerts, "offset", None):
                with self.lock:
                    off = int(self.alerts.offset() or 0)
            tr, _ = bao_cao.fetch(self.mt5, self.lock, now - 30 * 86400, now + 60, off)
            ws = bao_cao.week_start(now)
            self._st = {"week": bao_cao.bot_stats([t for t in tr if t["tout"] >= ws], BOT_MAGIC),
                        "d30": bao_cao.bot_stats(tr, BOT_MAGIC)}
        except Exception as e:
            self._st = {"error": str(e)[:160]}
        self._st_at = now
        return self._st

    def _merge(self, c, body):
        """Gộp các ô trong body vào bản cài đặt c, có kiểm tra giá trị (sai thì ValueError / TypeError)."""
        if "mode" in body:
            if body["mode"] not in MODES:
                raise ValueError("Chế độ phải là tắt / giả lập / thật")
            c["mode"] = body["mode"]
        if "risk_pct" in body:
            r = float(body["risk_pct"])
            if not 0.1 <= r <= 10:
                raise ValueError("Rủi ro mỗi lệnh phải trong khoảng 0,1% – 10%")
            c["risk_pct"] = round(r, 2)
        if "sl_atr" in body:
            v = float(body["sl_atr"])
            if not 0.3 <= v <= 10:
                raise ValueError("SL phải trong khoảng 0,3 – 10 × ATR")
            c["sl_atr"] = round(v, 2)
        if "tp_atr" in body:
            v = float(body["tp_atr"] or 0)
            if not (v == 0 or 0.3 <= v <= 20):
                raise ValueError("TP phải trong khoảng 0,3 – 20 × ATR (0 = không đặt TP)")
            c["tp_atr"] = round(v, 2)
        if "atr_n" in body:
            n = int(body["atr_n"])
            if not 2 <= n <= 100:
                raise ValueError("Chu kỳ ATR phải từ 2 đến 100 nến")
            c["atr_n"] = n
        if "max_day" in body:
            c["max_day"] = max(0, min(100, int(body["max_day"] or 0)))
        if "max_spread" in body:
            v = float(body["max_spread"] or 0)
            if not 0 <= v <= 20:
                raise ValueError("Spread tối đa phải trong khoảng 0 – 20 giá (0 = tắt)")
            c["max_spread"] = v
        for k in ("flip", "news_stop"):
            if k in body:
                c[k] = bool(body[k])
        if isinstance(body.get("trail"), dict):        # cùng kiểm tra với 🛡️ Tự dời SL của canh_bao
            import canh_bao
            try:
                c["trail"] = canh_bao._trail_cfg(body["trail"], c.get("trail") or default_config()["trail"])
            except ValueError as e:
                raise ValueError("Tự dời SL: " + str(e))
        return c

    def update(self, body):
        with self.cfg_lock:
            c = dict(self.cfg)
        old = c["mode"]
        c = self._merge(c, body)
        if body.get("stop"):
            c["mode"] = "off"
        with self.cfg_lock:
            self.cfg = c
        if c["mode"] != "paper" and self.paper:       # đổi khỏi giả lập: bỏ lệnh giả lập đang mở (không tính vào thống kê)
            self.paper = None
        if body.get("reset_paper"):
            self.pstat = new_pstat()
            self.paper = None
        if body.get("stop"):                          # 🛑 tắt bot và đóng mọi lệnh thật của bot
            self.pending = None
            n, errs = 0, []
            for p in self._positions():
                ok, msg = self.closer(p.ticket, "XIKE MACD bot dung") if self.closer else (False, "chưa nối hàm đóng lệnh")
                if ok:
                    n += 1
                else:
                    errs.append("#" + str(p.ticket) + ": " + msg)
            self._note("out", "Đã tắt " + NAME + (" và đóng " + str(n) + " lệnh của bot" if n else "")
                       + ("; chưa đóng được " + "; ".join(errs) if errs else "") + ".", push="XIKE 🤖 " + NAME + " đã tắt", prio=4)
        else:
            self._note("info", "Đã lưu cài đặt " + NAME + ": " + {"off": "TẮT", "paper": "GIẢ LẬP", "live": "BẬT THẬT"}[c["mode"]]
                       + (self._cfg_text(c) if c["mode"] != "off" or old != "off" else "") + ".",
                       push=("XIKE 🤖 " + NAME + " đang chạy THẬT") if c["mode"] == "live" and old != "live" else None, prio=4)
        self._st_at = 0
        return self.public()

    def backup(self):
        with self.cfg_lock:
            return dict(self.cfg)

    def restore(self, cfg):
        if isinstance(cfg, dict):
            self.update({k: v for k, v in cfg.items() if k in default_config()})

    def why_of(self, ticket):
        return self.why.get(str(ticket), "")

    # ----- tín hiệu từ canh_bao (luồng cảnh báo) -----
    def on_signal(self, sym, tf, bars, idx, res):
        """canh_bao._check_mweak gọi khi có tín hiệu Lực MACD yếu đã qua bộ lọc (nến idx vừa đóng). Chỉ ghi lại, vòng lặp bot xử lý."""
        if self.cfg.get("mode") == "off" or sym not in self.symbols:
            return
        import canh_bao
        pw = res["pw"]
        n = int(self.cfg.get("atr_n", 14))
        at = canh_bao.atr_n(bars, n)
        atr = at[idx] if idx < len(at) else float("nan")
        side = 1 if pw["dir"] < 0 else -1                 # lực bán yếu → MUA, lực mua yếu → BÁN
        when = ""
        try:
            when = self.alerts._when(bars[idx][0]) if self.alerts is not None else ""
        except Exception:
            when = ""
        name = ("lực bán" if side > 0 else "lực mua") + " MACD yếu còn " + str(pw["pct"]) + "% (đỉnh đợt " + str(res.get("peak", 0)) + "%"
        name += ") · " + tf + " " + (when or "nến vừa đóng")
        self.pending = {"sym": sym, "tf": tf, "bar": int(bars[idx][0]), "side": side, "pct": int(pw["pct"]), "atr": atr,
                        "close": float(bars[idx][4]), "name": name, "at": time.time()}
        self.last_sig = {k: self.pending[k] for k in ("sym", "tf", "bar", "side", "pct", "name")}
        self.last_sig["t"] = int(time.time())
        self.last_sig["atr"] = round(atr, 2) if atr == atr else None

    # ----- vòng lặp -----
    def start(self):
        if self._new:
            self._note("info", NAME + " đã cài: đang chạy " + {"off": "TẮT", "paper": "GIẢ LẬP (không đặt lệnh thật)", "live": "THẬT"}[self.cfg["mode"]]
                       + self._cfg_text() + ". Vào lệnh theo tín hiệu 📉 Lực MACD yếu. Xem / chỉnh trong app: Cài đặt → Cảnh báo → 🤖 Bot MACD.",
                       push="XIKE 🤖 " + NAME + ": chạy giả lập", prio=3)
            self._new = False
        threading.Thread(target=self._loop, name="xike-bot-mw", daemon=True).start()

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:                    # không để bot chết vì một lỗi lẻ
                self.busy = ""
                self._err_once(NAME + " gặp lỗi: " + str(e)[:200])
            time.sleep(1)

    def _guard_risk(self):
        g = self.guard
        try:
            if g is not None and g.cfg.get("on"):
                return float(g.cfg.get("risk_pct") or 0) or None
        except Exception:
            pass
        return None

    def _positions(self, sym=None):
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
        return [p for p in ps if getattr(p, "magic", 0) == BOT_MAGIC and (sym is None or p.symbol == sym)]

    def _positions_safe(self):
        try:
            m = self.mt5
            return [{"ticket": p.ticket, "symbol": p.symbol, "type": "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL", "volume": p.volume,
                     "price_open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit} for p in self._positions()]
        except Exception:
            return []

    def _ready(self):
        m = self.mt5
        with self.lock:
            a, t = m.account_info(), m.terminal_info()
        return bool(a and a.login and t and t.connected)

    def _tick_of(self, sym):
        m = self.mt5
        with self.lock:
            m.symbol_select(sym, True)
            return m.symbol_info_tick(sym)

    def _tick(self):
        with self.cfg_lock:
            c = dict(self.cfg)
        if not self.symbols or not self._ready():
            self.feed = "mt5"
            return
        sym = (self.paper or {}).get("sym") or (self.pending or {}).get("sym") or self.symbols[0]
        tk = self._tick_of(sym)
        if tk is None or not (tk.bid and tk.ask):
            self.feed = "stale"
            return
        tms = float(getattr(tk, "time_msc", 0) or tk.time * 1000) / 1000.0
        if tms != self._tk_s:
            self._tk_s, self._tk_w = tms, time.time()
        if time.time() - self._tk_w > STALE_SEC:
            self.feed = "stale"                       # không có giá mới: thị trường nghỉ / mất kết nối
            return
        self.feed = "ok"
        self._trail_live(c)
        if self.paper:
            ptk = tk if self.paper.get("sym") == sym else self._tick_of(self.paper["sym"])
            if ptk is not None and ptk.bid and ptk.ask:
                self._exit_paper(ptk)
        sig = self.pending
        if sig is None:
            return
        self.pending = None
        if c["mode"] == "off":
            return
        if time.time() - sig["at"] > SIG_MAX_AGE:
            self._note("skip", self._tag(c) + "Bỏ tín hiệu " + ("MUA" if sig["side"] > 0 else "BÁN") + " (" + sig["name"]
                       + ") vì chờ quá " + str(SIG_MAX_AGE // 60) + " phút chưa xử lý được (mất giá / MT5 bận).")
            return
        stk = tk if sig["sym"] == sym else self._tick_of(sig["sym"])
        if stk is None or not (stk.bid and stk.ask):
            self._note("skip", self._tag(c) + "Bỏ tín hiệu " + sig["name"] + " vì chưa có giá " + sig["sym"] + ".")
            return
        self._handle(c, sig, stk)

    # ----- xử lý một tín hiệu -----
    def _handle(self, c, sig, tk):
        live = c["mode"] == "live"
        sym, side = sig["sym"], sig["side"]
        word = "MUA" if side > 0 else "BÁN"
        tag = self._tag(c)
        # 1) lệnh đang giữ: cùng chiều thì giữ, ngược chiều thì đảo (hoặc bỏ qua nếu tắt đảo lệnh)
        if live:
            held = self._positions()
            same = [p for p in held if (p.type == self.mt5.POSITION_TYPE_BUY) == (side > 0)]
            opp = [p for p in held if p not in same]
        else:
            pp = self.paper
            same = [pp] if pp and pp["side"] == side else []
            opp = [pp] if pp and pp["side"] != side else []
        if same:
            self._say("Tín hiệu " + word + " (" + sig["name"] + "): đang giữ lệnh cùng chiều, giữ nguyên")
            self._note("skip", tag + "Tín hiệu " + word + " (" + sig["name"] + "): đang giữ lệnh " + word + " cùng chiều, giữ nguyên.")
            return
        if opp and not c["flip"]:
            self._say("Tín hiệu " + word + ": đang có lệnh ngược chiều, bỏ qua (tắt đảo lệnh)")
            self._note("skip", tag + "Tín hiệu " + word + " (" + sig["name"] + "): đang có lệnh ngược chiều, bỏ qua vì đã tắt đảo lệnh.")
            return
        if opp:
            if live:
                for p in opp:
                    ok, msg = self.closer(p.ticket, "XIKE MACD bot dao") if self.closer else (False, "chưa nối hàm đóng lệnh")
                    pside = "Mua" if p.type == self.mt5.POSITION_TYPE_BUY else "Bán"
                    self._note("out" if ok else "err", ("Đảo lệnh: đóng" if ok else "Chưa đóng được") + " lệnh " + pside + " " + format(p.volume, "g")
                               + " lot #" + str(p.ticket) + " vì có tín hiệu " + word + " · " + msg + (" · lãi/lỗ " + _f2(p.profit) if ok else ""),
                               push=None if ok else "XIKE 🤖 " + NAME + " chưa đóng được lệnh", prio=4)
                    if not ok:
                        self._say("Chưa đóng được lệnh ngược chiều: chưa vào lệnh mới")
                        return
            else:
                self._close_paper(self.paper, tk, "flip")
        # 2) điều kiện vào lệnh
        atr = sig["atr"]
        if not (atr == atr and atr > 0):
            self._note("skip", tag + "Tín hiệu " + word + " (" + sig["name"] + "): chưa tính được ATR, bỏ qua.")
            return
        sp = float(tk.ask - tk.bid)
        why = ""
        if live and c["max_day"] and self.days.get(vn_day(time.time()), 0) >= c["max_day"]:
            why = "đã đủ " + str(c["max_day"]) + " lệnh hôm nay"
        elif c["max_spread"] and sp > c["max_spread"]:
            why = "spread " + _f2(sp) + " giá lớn hơn mức " + format(c["max_spread"], "g")
        else:
            why = self._market_block(c, time.time())
        if why:
            self._say("Tín hiệu " + word + ": bỏ qua vì " + why)
            self._note("skip", tag + "Tín hiệu " + word + " (" + sig["name"] + "): bỏ qua vì " + why + ".")
            return
        dist = c["sl_atr"] * atr
        tpd = c["tp_atr"] * atr
        if live:
            self._enter_live(c, sig, tk, dist, tpd)
        else:
            self._enter_paper(c, sig, tk, dist, tpd)

    def _market_block(self, c, now):
        """Lý do đứng ngoài vì thị trường (nghỉ hoặc sắp nghỉ, có tin mạnh), rỗng nếu được vào."""
        try:
            import canh_bao as cb
            if not (cb.gold_open(now) and cb.gold_open(now + 600)):
                return "thị trường vàng đang nghỉ hoặc sắp nghỉ"
        except Exception:
            pass
        if c.get("news_stop") and self.alerts is not None:
            try:
                ev = self.alerts._news_hard(now)
            except Exception:
                ev = None
            if ev:
                return "có tin mạnh sắp ra / vừa ra"
        return ""

    # ----- lệnh thật -----
    def _enter_live(self, c, sig, tk, dist, tpd):
        m = self.mt5
        sym, buy = sig["sym"], sig["side"] > 0
        word = "MUA" if buy else "BÁN"
        name = sig["name"]
        with self.lock:
            info = m.symbol_info(sym)
            a = m.account_info()
        if info is None or a is None:
            self._note("err", name + ": chưa vào lệnh vì MT5 không trả thông tin mã / tài khoản.", push="XIKE 🤖 " + NAME + " chưa vào lệnh")
            return
        price = tk.ask if buy else tk.bid
        sl = round(price - dist if buy else price + dist, info.digits)
        tp = round(price + tpd if buy else price - tpd, info.digits) if tpd else 0.0
        risk = c["risk_pct"]
        gr = self._guard_risk()
        if gr:
            risk = min(risk, gr)
        if not (a.balance > 0):
            self._note("err", name + ": chưa vào lệnh vì số dư tài khoản không dương.")
            return
        money = a.balance * risk / 100
        g = self.guard
        if g is not None and g.cfg.get("on"):             # 🛡️ lỗ ngày: bot đánh nhỏ lại cho vừa phần rủi ro còn lại hôm nay
            try:
                with self.lock:
                    gs = g.stats_locked()
            except Exception:
                gs = None
            if gs:
                if gs.get("lock") == "day" or gs.get("day_hit"):
                    self._say("Tín hiệu " + word + ": bỏ qua, hôm nay đã chạm giới hạn lỗ ngày")
                    if self._once("dayloss:" + vn_day(time.time()), 86400):
                        self._note("skip", "Bot nghỉ: hôm nay đã chạm giới hạn lỗ ngày của 🛡️ Bảo vệ tài khoản.", push="XIKE 🤖 " + NAME + " nghỉ hôm nay", prio=4)
                    return
                room = gs.get("room")
                if room is not None and room * 0.98 < money:
                    money = max(0.0, room * 0.98)
        vol, per_lot = lot_for(money, dist, info)
        if not (per_lot > 0):
            self._note("err", name + ": chưa vào lệnh vì không tính được giá trị mỗi lot.")
            return
        if vol < info.volume_min - 1e-9:
            need = info.volume_min * per_lot / a.balance * 100
            self._say("Tín hiệu " + word + ": bỏ qua, lot nhỏ nhất " + format(info.volume_min, "g") + " đã rủi ro " + format(need, ".1f") + "% số dư")
            self._note("skip", name + " → " + word + ": bỏ qua vì lot nhỏ nhất " + format(info.volume_min, "g") + " với SL " + _f2(dist)
                       + " giá đã rủi ro " + format(need, ".1f") + "% số dư (> " + format(money / a.balance * 100, ".2g") + "% được phép). Tăng rủi ro mỗi lệnh "
                       + "trong app, giảm SL × ATR, hoặc cần số dư lớn hơn.",
                       push="XIKE 🤖 " + NAME + " chưa vào được lệnh" if self._once("lotpush:" + vn_day(time.time()), 86400) else None, prio=4)
            return
        self.busy = "đang đặt lệnh " + word
        try:
            ok, msg, ticket = (self.opener(sym, buy, vol, sl, tp, "XIKE bot MACD", magic=BOT_MAGIC)
                               if self.opener else (False, "chưa nối hàm đặt lệnh", 0))
        finally:
            self.busy = ""
        if not ok:
            self._say("Tín hiệu " + word + ": sàn / Bảo vệ tài khoản chưa cho vào lệnh: " + msg)
            if self._once("fail:" + re.sub(r"[\d.,]+", "#", msg), 1800):
                self._note("err", name + ": sàn / Bảo vệ tài khoản chưa cho vào lệnh " + word + ": " + msg, push="XIKE 🤖 " + NAME + " chưa vào lệnh", prio=4)
            return
        today = vn_day(time.time())
        self.days[today] = self.days.get(today, 0) + 1
        self.last_error = ""
        self.sl0[str(ticket)] = sl
        self.why[str(ticket)] = name + " · SL " + format(c["sl_atr"], "g") + "×ATR (" + _f2(dist) + " giá)" + (" · TP " + format(c["tp_atr"], "g") + "×ATR" if tpd else "")
        self._say("Đã vào lệnh " + word + " theo " + name)
        self._note("in", ("Vào MUA " if buy else "Vào BÁN ") + format(vol, "g") + " lot #" + str(ticket) + " giá ~" + _f2(price)
                   + " · SL " + _f2(sl) + (" · TP " + _f2(tp) if tp else " · không TP") + " (ATR " + _f2(sig["atr"]) + ", rủi ro "
                   + format(risk, "g") + "% ≈ " + _f2(vol * per_lot) + " " + str(a.currency) + ") · vì " + name,
                   push="XIKE 🤖 " + NAME + " vào " + ("MUA " if buy else "BÁN ") + format(vol, "g") + " lot", prio=3, sig=sym)

    # ----- lệnh giả lập -----
    def _enter_paper(self, c, sig, tk, dist, tpd):
        buy = sig["side"] > 0
        price = tk.ask if buy else tk.bid
        dg = 2
        try:
            with self.lock:
                info = self.mt5.symbol_info(sig["sym"])
            dg = getattr(info, "digits", 2) or 2
        except Exception:
            pass
        sl = round(price - dist if buy else price + dist, dg)
        tp = round(price + tpd if buy else price - tpd, dg) if tpd else 0.0
        self.paper = {"sym": sig["sym"], "side": sig["side"], "pin": price, "sl": sl, "sl0": sl, "tp": tp, "dist": dist, "t": int(time.time()),
                      "bar": sig["bar"], "name": sig["name"], "atr": sig["atr"]}
        self._say("Đã vào lệnh giả lập " + ("MUA" if buy else "BÁN") + " theo " + sig["name"])
        self._note("in", "GIẢ LẬP · " + ("Vào MUA " if buy else "Vào BÁN ") + "giá ~" + _f2(price) + " · SL " + _f2(sl) + (" · TP " + _f2(tp) if tp else " · không TP")
                   + " (ATR " + _f2(sig["atr"]) + ", SL cách " + _f2(dist) + " giá) · vì " + sig["name"] + " (không đặt lệnh thật)",
                   push="XIKE 🤖 " + NAME + " (giả lập) " + ("MUA" if buy else "BÁN"), prio=2)

    def _exit_paper(self, tk):
        pp = self.paper
        if not pp:
            return
        buy = pp["side"] > 0
        px = tk.bid if buy else tk.ask                  # giá thoát: Mua thoát ở giá Bán, Bán thoát ở giá Mua
        if (px <= pp["sl"]) if buy else (px >= pp["sl"]):
            out = min(px, pp["sl"]) if buy else max(px, pp["sl"])   # nhảy giá qua SL (mở cửa đầu tuần): khớp ở giá thật, xấu hơn SL
            self._close_paper(pp, tk, "trail" if pp.get("tn") else "sl", out)
        elif pp["tp"] and ((px >= pp["tp"]) if buy else (px <= pp["tp"])):
            self._close_paper(pp, tk, "tp", pp["tp"])
        else:
            self._trail_paper(pp, px)

    # ----- tự dời SL -----
    def _trail_step(self, side, entry, tp, sl0, cur_sl, px, digits=3, point=0.001):
        """Bước tự dời SL đến hạn (bước xa nhất), hoặc None. Cùng cách tính với 🛡️ Tự dời SL (canh_bao.trail_plan)."""
        tc = self.cfg.get("trail") or {}
        if not tc.get("on") or not tp or not sl0:
            return None
        import canh_bao as cb
        plan = cb.trail_plan(side, entry, tp, sl0, tc, digits)
        pct = cb.tp_progress(side, entry, tp, px)
        if pct is None:
            return None
        due = [st for st in plan if pct >= st["at_pct"] and cb.sl_better(side, st["sl"], cur_sl, point)]
        return max(due, key=lambda x: x["n"]) if due else None

    def _trail_paper(self, pp, px):
        buy = pp["side"] > 0
        st = self._trail_step("BUY" if buy else "SELL", pp["pin"], pp["tp"], pp.get("sl0", pp["sl"]), pp["sl"], px)
        if not st:
            return
        old = pp["sl"]
        pp["sl"], pp["tn"] = st["sl"], st["n"]
        self._note("info", "GIẢ LẬP · Tự dời SL lệnh " + ("MUA" if buy else "BÁN") + " " + _f2(old) + " → " + _f2(st["sl"]) + " ("
                   + ("bước 1: giảm rủi ro" if st["n"] == 1 else "bước 2: khoá lãi") + ", giá đã đi " + format(st["at_pct"], "g") + "% quãng tới TP)")

    def _trail_live(self, c):
        """Tự dời SL cho lệnh thật của bot (cả khi bot đã chọn Tắt mà lệnh còn mở)."""
        if not (c.get("trail") or {}).get("on"):
            return
        m = self.mt5
        for p in self._positions():
            if not (p.sl and p.tp):
                continue
            side = "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL"
            k = str(p.ticket)
            sl0 = self.sl0.get(k)
            if sl0 is None:                           # lệnh mở trước khi có ghi SL gốc: lấy SL hiện tại nếu còn ở phía lỗ
                if (p.sl < p.price_open) if side == "BUY" else (p.sl > p.price_open):
                    sl0 = self.sl0[k] = p.sl
                else:
                    continue
            with self.lock:
                info = m.symbol_info(p.symbol)
            digits = getattr(info, "digits", 3) if info else 3
            point = getattr(info, "point", 0.001) if info else 0.001
            st = self._trail_step(side, p.price_open, p.tp, sl0, p.sl, p.price_current, digits, point)
            if not st:
                continue
            fail_at, fail_n = self._tr_fail.get(k, (0, 0))
            if time.time() - fail_at < 30:
                continue
            stops = (getattr(info, "trade_stops_level", 0) or 0) * point if info else 0
            if (side == "BUY" and st["sl"] >= p.price_current - stops) or (side == "SELL" and st["sl"] <= p.price_current + stops):
                continue                              # giá đã lùi sát mức SL mới: chờ lần sau
            with self.lock:
                r = m.order_send({"action": m.TRADE_ACTION_SLTP, "symbol": p.symbol, "position": p.ticket, "sl": st["sl"], "tp": p.tp,
                                  "magic": BOT_MAGIC})
            what = "bước 1: giảm rủi ro" if st["n"] == 1 else "bước 2: khoá lãi"
            if r is not None and r.retcode == m.TRADE_RETCODE_DONE:
                self._tr_fail.pop(k, None)
                self._note("info", "Tự dời SL lệnh " + ("Mua" if side == "BUY" else "Bán") + " #" + k + " " + _f2(p.sl) + " → " + _f2(st["sl"])
                           + " (" + what + ", giá " + _f2(p.price_current) + " đã đi " + format(st["at_pct"], "g") + "% quãng tới TP " + _f2(p.tp) + ")",
                           push="XIKE 🤖 " + NAME + " dời SL " + ("Mua" if side == "BUY" else "Bán"), prio=3)
                continue
            self._tr_fail[k] = (time.time(), st["n"])
            if fail_n != st["n"]:                     # báo lỗi một lần cho mỗi bước, vẫn tự thử lại sau 30 giây
                self._note("err", "Chưa dời được SL lệnh #" + k + " → " + _f2(st["sl"]) + " (" + what + "): MT5 từ chối (mã "
                           + str(getattr(r, "retcode", "?")) + " " + str(getattr(r, "comment", "") or "") + "). Bot sẽ tự thử lại.",
                           push="XIKE 🤖 " + NAME + " chưa dời được SL", prio=4)

    def _close_paper(self, pp, tk, why, out=None):
        buy = pp["side"] > 0
        if out is None:
            out = tk.bid if buy else tk.ask
        pts = (out - pp["pin"]) if buy else (pp["pin"] - out)
        r = pts / pp["dist"] if pp.get("dist") else 0.0
        ps, now = self.pstat, time.time()
        today = vn_day(now)
        if ps["day"].get("d") != today:
            ps["day"] = {"d": today, "n": 0, "w": 0, "net": 0.0}
        for g in (ps, ps["day"]):
            g["n"] += 1
            g["w"] += 1 if pts > 0 else 0
            g["net"] = round(g["net"] + pts, 2)
        ps["r"] = round(ps.get("r", 0.0) + r, 2)
        b = ps["by"].setdefault(why, {"n": 0, "net": 0.0})
        b["n"] += 1
        b["net"] = round(b["net"] + pts, 2)
        ps["last"] = (ps["last"] + [{"t": int(now), "tin": pp.get("t"), "side": pp["side"], "pin": round(pp["pin"], 2), "pout": round(out, 2),
                                     "pts": round(pts, 2), "r": round(r, 2), "exit": why}])[-20:]
        self.paper = None
        self._note("out", "GIẢ LẬP · Đóng lệnh " + ("MUA" if buy else "BÁN") + " " + EXIT_VI.get(why, why) + " · giá vào " + _f2(pp["pin"])
                   + " → ra " + _f2(out) + " · " + _sg(pts) + " giá (" + _sg(r) + "R)",
                   push="XIKE 🤖 " + NAME + " (giả lập) đóng " + ("MUA" if buy else "BÁN") + " " + _sg(pts) + " giá", prio=2)
