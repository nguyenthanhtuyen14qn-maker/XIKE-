# -*- coding: utf-8 -*-
"""Bảo vệ tài khoản: VPS từ chối lệnh mới khi vượt luật (app hay lúc nóng đầu cũng không vượt được).

Luật (mỗi mức đặt 0 = tắt luật đó):
- day_pct: lỗ trong ngày không quá day_pct % số dư đầu ngày. Tính cả phần có thể mất: lệnh đã đóng hôm nay
  + lệnh đang mở và lệnh chờ nếu chạm SL + lệnh mới nếu chạm SL. Lỗ đã đóng chạm mức thì nghỉ hết ngày.
- streak: thua đủ số lệnh liên tiếp trong ngày thì nghỉ hết ngày (lệnh lỗ rất nhỏ coi như hoà vốn, không tính).
- risk_pct: một lệnh nếu chạm SL không được lỗ quá risk_pct % số dư.
- max_orders: một ngày vào tối đa max_orders lệnh (lệnh đã vào hôm nay + lệnh chờ đang đặt). Đủ số thì không nhận lệnh mới.
- (đã bỏ luật giờ cấm 18h–22h: khoá "block" trong tệp cũ được giữ nhưng không còn tác dụng)
🤖 Bot đảo chiều, 🤖 Bot MACD + RSI (magic trong BOT_MAGICS): lệnh của bot không tính vào max_orders và streak (hai luật này dành cho lệnh bấm tay),
nhưng lời / lỗ của bot vẫn tính vào day_pct: lỗ ngày chạm mức thì cả bot lẫn lệnh tay cùng nghỉ. Bot vẫn qua luật risk_pct.
Lệnh mới bắt buộc có SL (đã có sẵn ở /order). Nới SL ra xa cũng bị kiểm tra như lệnh mới.

Ngày giao dịch: từ 5h sáng giờ VN tới 5h sáng hôm sau (lúc thị trường vàng nghỉ cuối phiên).
Siết luật thì có hiệu lực ngay. Nới luật (tắt, tăng %, tăng số lệnh) có hiệu lực ngay nếu hôm nay
chưa thua lệnh nào và không có lệnh đang lỗ; nếu không thì phải chờ tới ngày giao dịch sau.
Các hàm *_locked: người gọi phải đang giữ khoá MT5 (LOCK của server.py)."""
import json
import math
import os
import threading
import time
from datetime import datetime, timezone

VN = 7 * 3600
DAY_HOUR = 5                      # ngày giao dịch bắt đầu lúc 5h sáng giờ VN
DEFAULT = {"on": True, "day_pct": 10.0, "streak": 3, "risk_pct": 10.0, "max_orders": 5, "block": False}
OLD_DEFAULT = {"day_pct": 5.0, "risk_pct": 2.0}   # mặc định của bản đầu: file cũ còn giữ thì đổi sang mặc định mới
# Luật bạn chọn (SL 20 giá, mỗi lệnh 10% tài khoản, 1 ngày tối đa 5 lệnh, lỗ ngày chạm 10% thì nghỉ): tệp cũ đổi sang một lần
RULE3 = {"day_pct": 10.0, "risk_pct": 10.0, "max_orders": 5}
VER = 3
BOT_MAGICS = (14018, 14019)       # 🤖 Bot đảo chiều (bot_dc.BOT_MAGIC), 🤖 Bot MACD + RSI (bot_mr.BOT_MAGIC)
LIMITS = {"day_pct": (0.5, 30.0), "risk_pct": (0.1, 10.0), "streak": (1, 20), "max_orders": (1, 50)}


def day_bounds(now=None):
    """(đầu, cuối) ngày giao dịch hiện tại, giờ UTC (epoch giây)."""
    now = time.time() if now is None else now
    vn = now + VN
    start_vn = math.floor((vn - DAY_HOUR * 3600) / 86400) * 86400 + DAY_HOUR * 3600
    start = start_vn - VN
    return start, start + 86400


def vn_text(ts):
    t = time.gmtime(ts + VN)
    return f"{t.tm_hour}h {t.tm_mday:02d}/{t.tm_mon:02d}"


def _inf(v):
    """Mức 0 = tắt luật = không giới hạn."""
    return math.inf if not v else float(v)


def looser(key, old, new):
    if key in ("on", "block"):
        return bool(old) and not bool(new)
    return _inf(new) > _inf(old)


def _money(x):
    return f"{x:,.2f}".replace(",", " ")


class Guard:
    def __init__(self, mt5, lock, path, push=None, offset=None):
        self.mt5 = mt5
        self.lock = lock                 # khoá MT5 dùng chung với server.py
        self.path = path
        self.push = push                 # push(title, msg, priority, tags): gửi ntfy
        self.offset = offset             # offset(): giờ server MT5 lệch UTC (giây), người gọi đang giữ khoá
        self.lk = threading.Lock()       # khoá cấu hình
        self.cfg = dict(DEFAULT)
        self.pending = None              # {"cfg": {...nới lỏng chờ...}, "from": epoch}
        self.state = {}                  # {"day": đầu ngày, "lock": lý do nghỉ, "sent": [đã báo]}
        self.last = None                 # trạng thái gần nhất (để app xem khi MT5 bận)
        self.last_error = ""
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            self.cfg.update({k: d["cfg"][k] for k in DEFAULT if k in d.get("cfg", {})})
            if d.get("ver", 1) < 2:         # file của bản đầu: tự lưu cả mức mặc định cũ, đổi sang mặc định mới
                for k, v in OLD_DEFAULT.items():
                    if self.cfg.get(k) == v:
                        self.cfg[k] = DEFAULT[k]
            self.pending = d.get("pending") or None
            self.state = d.get("state") or {}
            if d.get("ver", 1) < 3:
                self.cfg.update(RULE3)
                self.cfg["on"] = True
                if self.pending and isinstance(self.pending.get("cfg"), dict):
                    for k in RULE3:
                        self.pending["cfg"].pop(k, None)
                    if not self.pending["cfg"]:
                        self.pending = None
                self._save()
        except (OSError, ValueError, KeyError, TypeError):
            pass

    # ----- lưu / cấu hình -----
    def _save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"ver": VER, "cfg": self.cfg, "pending": self.pending, "state": self.state}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            self.last_error = "không lưu được bao_ve.json: " + str(e)[:120]

    def _apply_pending(self):
        """Nới lỏng đã tới giờ thì áp dụng. Gọi khi đang giữ self.lk."""
        if self.pending and time.time() >= float(self.pending.get("from", 0)):
            self.cfg.update(self.pending.get("cfg") or {})
            self.pending = None
            self._save()

    def _day_state(self):
        start, _ = day_bounds()
        if self.state.get("day") != start:
            self.state = {"day": start, "lock": "", "sent": []}
            self._save()
        return self.state

    @staticmethod
    def _clean(data):
        out = {}
        for k in DEFAULT:
            if k not in data:
                continue
            v = data[k]
            if k in ("on", "block"):
                out[k] = bool(v)
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ValueError("Mức " + k + " phải là số")
            if v < 0:
                raise ValueError("Mức " + k + " không được âm")
            if v:
                lo, hi = LIMITS[k]
                if not lo <= v <= hi:
                    name = {"day_pct": "Lỗ tối đa trong ngày (%)", "risk_pct": "Rủi ro mỗi lệnh (%)", "streak": "Số lệnh thua liên tiếp",
                            "max_orders": "Số lệnh tối đa một ngày"}[k]
                    raise ValueError(f"{name} phải từ {lo:g} tới {hi:g} (0 = tắt)")
            out[k] = int(v) if k in ("streak", "max_orders") else round(v, 2)
        return out

    def update(self, data):
        """Đổi cấu hình. Trả (trạng thái, câu báo)."""
        new = self._clean(data or {})
        with self.lock:
            s = self.stats_locked()
        calm = s["calm"]
        now_on, later = [], []
        with self.lk:
            self._apply_pending()
            pend = dict((self.pending or {}).get("cfg") or {})
            for k, v in new.items():
                cur = self.cfg[k]
                if v == cur:
                    pend.pop(k, None)
                elif not looser(k, cur, v) or calm:
                    self.cfg[k] = v
                    pend.pop(k, None)
                    now_on.append(k)
                else:
                    pend[k] = v
                    later.append(k)
            _, end = day_bounds()
            self.pending = {"cfg": pend, "from": end} if pend else None
            self._save()
        msg = "Đã lưu lên VPS."
        if later:
            msg = ("Phần siết luật có hiệu lực ngay. " if now_on else "") + \
                  "Phần nới lỏng chỉ có hiệu lực từ " + vn_text(day_bounds()[1]) + \
                  " (giờ VN), vì hôm nay đã có lệnh thua hoặc đang có lệnh lỗ. Muốn huỷ thì đặt lại như cũ."
        return self.status(), msg

    # ----- tính toán (người gọi giữ khoá MT5) -----
    def _calc(self, sym, buy, vol, p_open, p_close, info=None):
        """Lời/lỗ (tiền tài khoản) nếu lệnh vol lot đi từ p_open tới p_close."""
        m = self.mt5
        try:
            v = m.order_calc_profit(m.ORDER_TYPE_BUY if buy else m.ORDER_TYPE_SELL, sym, vol, p_open, p_close)
            if v is not None:
                return float(v)
        except Exception:
            pass
        info = info or m.symbol_info(sym)
        d = (p_close - p_open) if buy else (p_open - p_close)
        ts = getattr(info, "trade_tick_size", 0) or 0
        if ts > 0:
            tv = getattr(info, "trade_tick_value_loss", 0) if d < 0 else getattr(info, "trade_tick_value", 0)
            tv = tv or getattr(info, "trade_tick_value", 0)
            return d / ts * tv * vol
        return d * getattr(info, "trade_contract_size", 100) * vol

    def stats_locked(self):
        m = self.mt5
        a = m.account_info()
        start, end = day_bounds()
        now = time.time()
        off = 0
        try:
            off = int(self.offset() or 0) if self.offset else 0
        except Exception:
            off = 0
        deals = m.history_deals_get(datetime.fromtimestamp(start - 2 * 86400, timezone.utc),
                                    datetime.fromtimestamp(now + 2 * 86400, timezone.utc)) or ()
        trade_types = (m.DEAL_TYPE_BUY, m.DEAL_TYPE_SELL)
        outs = (m.DEAL_ENTRY_OUT, getattr(m, "DEAL_ENTRY_OUT_BY", 3), getattr(m, "DEAL_ENTRY_INOUT", 2))
        realized, bal_ops = 0.0, 0.0
        closed = {}                                  # vị thế đóng hôm nay -> [lời/lỗ, giờ đóng cuối]
        ins = {}
        entered = set()                              # vị thế vào hôm nay (đếm số lệnh trong ngày)
        bots = {d.position_id for d in deals if getattr(d, "magic", 0) in BOT_MAGICS}   # vị thế của bot
        for d in deals:
            t = d.time - off
            net = d.profit + d.commission + d.swap + getattr(d, "fee", 0.0)
            if d.type in trade_types:
                if d.entry == m.DEAL_ENTRY_IN:
                    ins[d.position_id] = d
                    if start <= t < end and d.position_id not in bots:
                        entered.add(d.position_id)
                if t < start:
                    continue
                realized += net
                if d.entry in outs:
                    c = closed.setdefault(d.position_id, [0.0, 0])
                    c[0] += net
                    c[1] = max(c[1], t)
            elif t >= start and d.type == getattr(m, "DEAL_TYPE_BALANCE", 2):
                bal_ops += d.profit                  # nạp / rút trong ngày: không tính là lời lỗ
        for pid, c in closed.items():                # phí lúc vào lệnh (kể cả vào từ hôm trước)
            o = ins.get(pid)
            if o is not None:
                c[0] += o.commission + getattr(o, "fee", 0.0)
        ps = m.positions_get() or ()
        open_ids = {p.ticket for p in ps}
        balance = float(a.balance) if a else 0.0
        start_bal = balance - realized - bal_ops
        if start_bal <= 0:
            start_bal = balance
        thr = max(0.5, 0.001 * start_bal)            # lỗ nhỏ hơn mức này coi như hoà vốn
        done = sorted(((c[1], c[0]) for pid, c in closed.items() if pid not in open_ids and pid not in bots), reverse=True)
        streak = 0
        for _, net in done:
            if net < -thr:
                streak += 1
            else:
                break
        losses = sum(1 for _, net in done if net < -thr)
        open_worst, nosl, open_losing = 0.0, [], False
        for p in ps:
            buy = p.type == m.POSITION_TYPE_BUY
            if p.profit + p.swap < -thr:             # lỗ do chênh lệch giá mua/bán lúc mới vào không tính
                open_losing = True
            if p.sl:
                open_worst += self._calc(p.symbol, buy, p.volume, p.price_open, p.sl) + p.swap
            else:
                open_worst += p.profit + p.swap
                nosl.append(p.ticket)
        pend_worst = 0.0
        buy_types = (m.ORDER_TYPE_BUY_LIMIT, m.ORDER_TYPE_BUY_STOP)
        orders = m.orders_get() or ()
        for o in orders:
            if o.sl:
                pend_worst += min(0.0, self._calc(o.symbol, o.type in buy_types, o.volume_current, o.price_open, o.sl))
        with self.lk:
            self._apply_pending()
            cfg = dict(self.cfg)
            st = self._day_state()
            limit = cfg["day_pct"] / 100 * start_bal if cfg["day_pct"] else math.inf
            worst = realized + open_worst + pend_worst
            lock = st.get("lock", "")
            if cfg["on"] and not lock:
                if cfg["day_pct"] and realized <= -limit:
                    lock = "day"
                elif cfg["streak"] and streak >= cfg["streak"]:
                    lock = "streak"
                if lock:
                    st["lock"] = lock
                    st["lock_at"] = int(now)
                    self._save()
            pending = json.loads(json.dumps(self.pending)) if self.pending else None
        risk_cap = cfg["risk_pct"] / 100 * balance if cfg["risk_pct"] else math.inf
        room = limit + worst
        out = {
            "cfg": cfg, "pending": pending, "day": {"start": start, "end": end},
            "currency": getattr(a, "currency", "USD") if a else "USD",
            "balance": round(balance, 2), "start_balance": round(start_bal, 2),
            "realized": round(realized, 2), "open_worst": round(open_worst, 2), "pending_worst": round(pend_worst, 2),
            "worst": round(worst, 2), "limit": None if limit == math.inf else round(limit, 2),
            "room": None if room == math.inf else round(room, 2),
            "risk_cap": None if risk_cap == math.inf else round(risk_cap, 2),
            "day_hit": bool(cfg["on"] and cfg["day_pct"] and realized <= -limit),     # lỗ đã đóng chạm mức ngày (kể cả khi đang khoá vì lý do khác)
            "streak": streak, "losses": losses, "closed": len(done), "nosl": nosl,
            "bot_n": len({pid for pid in bots if pid in closed or pid in open_ids}),
            "entered": len(entered), "pending_n": len(orders), "used": len(entered) + len(orders),
            # nới luật ngay chỉ khi hôm nay chưa thua lệnh nào, tính cả lệnh của bot
            "calm": not any(c[0] < -thr for pid, c in closed.items() if pid not in open_ids) and not open_losing,
            "block_now": False, "lock": lock if cfg["on"] else "",
            "at": int(now),
        }
        out["why"] = self._why(out)
        self.last = out
        return out

    def _why(self, s):
        """Câu giải thích khi đang nghỉ (không nhận lệnh mới)."""
        if not s["cfg"]["on"]:
            return ""
        till = "VPS không nhận lệnh mới tới " + vn_text(s["day"]["end"]) + " (giờ VN)."
        if s["lock"] == "day":
            return (f"Hôm nay đã lỗ {_money(-s['realized'])} {s['currency']} "
                    f"({-s['realized'] / s['start_balance'] * 100:.1f}% số dư đầu ngày), chạm giới hạn {s['cfg']['day_pct']:g}%. " + till)
        if s["lock"] == "streak":
            return f"Hôm nay đã thua {s['cfg']['streak']} lệnh liên tiếp. Nghỉ cho đầu óc tỉnh lại: " + till
        return ""

    def check_order_locked(self, sym, buy, vol, price, sl, info=None, magic=None):
        """Lệnh mới có được phép không. Trả None nếu được, ngược lại câu giải thích.
        magic trong BOT_MAGICS (bot): bỏ qua luật số lệnh / ngày và thua liên tiếp, vẫn giữ lỗ ngày và rủi ro mỗi lệnh."""
        s = self.stats_locked()
        cfg = s["cfg"]
        if not cfg["on"]:
            return None
        bot = magic in BOT_MAGICS
        if bot and s["day_hit"] and s["lock"] != "day":
            return self._why(dict(s, lock="day"))
        if s["why"] and not (bot and s["lock"] == "streak"):
            return s["why"]
        if not bot and cfg.get("max_orders") and s["used"] >= cfg["max_orders"]:
            return (f"Hôm nay đã vào {s['entered']} lệnh" + (f", đang đặt {s['pending_n']} lệnh chờ" if s["pending_n"] else "")
                    + f": đủ tối đa {cfg['max_orders']} lệnh một ngày. VPS không nhận lệnh mới tới " + vn_text(s["day"]["end"]) + " (giờ VN)."
                    + (" Huỷ bớt lệnh chờ thì đặt được lệnh khác." if s["pending_n"] else ""))
        if s["balance"] <= 0 or s["start_balance"] <= 0:
            return None                              # chưa đọc được số dư: để MT5 tự kiểm tra ký quỹ
        info = info or self.mt5.symbol_info(sym)
        risk = -self._calc(sym, buy, vol, price, sl, info)
        if risk <= 0:
            return None
        return self._limit_msg(s, risk, vol, info, "Lệnh này")

    def _limit_msg(self, s, risk, vol, info, what):
        cfg, ccy = s["cfg"], s["currency"]
        per_lot = risk / vol if vol > 0 else 0
        step = getattr(info, "volume_step", 0.01) or 0.01
        vmin = getattr(info, "volume_min", 0.01) or 0.01

        def max_lot(money):
            if per_lot <= 0:
                return None
            lot = math.floor(money / per_lot / step + 1e-9) * step
            return round(lot, 2) if lot >= vmin - 1e-9 else 0.0
        if s["risk_cap"] is not None and risk > s["risk_cap"] * 1.005 + 0.005:     # chừa 0.5% cho làm tròn
            ml = max_lot(s["risk_cap"])
            return (f"{what} nếu chạm SL sẽ lỗ {_money(risk)} {ccy} ({risk / s['balance'] * 100:.1f}% số dư), "
                    f"quá mức {cfg['risk_pct']:g}% mỗi lệnh ({_money(s['risk_cap'])} {ccy}). "
                    + (f"Với SL này lot tối đa là {ml:.2f}." if ml else "Với SL này lot nhỏ nhất cũng vượt mức: đặt SL gần hơn."))
        if s["room"] is not None and risk > s["room"] + 0.005 + 0.005 * (s["limit"] or 0):
            after = s["worst"] - risk
            ml = max_lot(max(0.0, s["room"]))
            return (f"{what} nếu chạm SL thì lỗ trong ngày có thể tới {_money(-after)} {ccy} "
                    f"({-after / s['start_balance'] * 100:.1f}% số dư đầu ngày), quá giới hạn {cfg['day_pct']:g}% ({_money(s['limit'])} {ccy}). "
                    + (f"Hôm nay còn được rủi ro {_money(max(0.0, s['room']))} {ccy}: với SL này lot tối đa {ml:.2f}." if ml
                       else "Hôm nay không còn chỗ cho thêm rủi ro: chờ lệnh đang mở chạm TP / dời SL về hoà vốn, hoặc nghỉ tới mai."))
        return None

    def check_modify_locked(self, p, new_sl, info=None):
        """Nới SL ra xa (tăng rủi ro) cũng phải qua luật. Kéo SL về phía an toàn thì luôn được."""
        m = self.mt5
        buy = p.type == m.POSITION_TYPE_BUY
        old = p.sl or 0
        if old and ((buy and new_sl >= old) or (not buy and new_sl <= old)):
            return None
        s = self.stats_locked()
        if not s["cfg"]["on"]:
            return None
        info = info or m.symbol_info(p.symbol)
        new_w = self._calc(p.symbol, buy, p.volume, p.price_open, new_sl, info)
        old_w = self._calc(p.symbol, buy, p.volume, p.price_open, old, info) if old else p.profit
        extra = old_w - new_w                        # rủi ro tăng thêm
        if extra <= 0:
            return None
        if s["why"]:
            return "Đang nghỉ theo luật bảo vệ tài khoản, chỉ được kéo SL về phía an toàn. " + s["why"]
        if s["balance"] <= 0 or s["start_balance"] <= 0:
            return None
        cfg, ccy = s["cfg"], s["currency"]
        whole = -new_w                               # rủi ro cả lệnh tính từ giá vào
        if s["risk_cap"] is not None and whole > s["risk_cap"] * 1.005 + 0.005:
            return (f"SL mới làm lệnh #{p.ticket} có thể lỗ {_money(whole)} {ccy} ({whole / s['balance'] * 100:.1f}% số dư), "
                    f"quá mức {cfg['risk_pct']:g}% mỗi lệnh. Chỉ được nới SL tới khi lỗ tối đa {_money(s['risk_cap'])} {ccy}.")
        if s["room"] is not None and extra > s["room"] + 0.005:
            return (f"Nới SL lệnh #{p.ticket} thêm rủi ro {_money(extra)} {ccy}, nhưng hôm nay chỉ còn được "
                    f"{_money(max(0.0, s['room']))} {ccy} trước giới hạn {cfg['day_pct']:g}%.")
        return None

    # ----- cho app xem -----
    def status(self):
        try:
            with self.lock:
                return self.stats_locked()
        except Exception as e:
            self.last_error = "lỗi tính bảo vệ tài khoản: " + str(e)[:160]
            if self.last:
                return dict(self.last, stale=True)
            raise

    # ----- luồng nền: báo về điện thoại khi bắt đầu nghỉ -----
    def start(self):
        threading.Thread(target=self._loop, name="xike-guard", daemon=True).start()

    def _loop(self):
        while True:
            time.sleep(15)
            try:
                self._tick()
            except Exception as e:
                self.last_error = "lỗi luồng bảo vệ: " + str(e)[:160]

    def _tick(self):
        with self.lock:
            a = self.mt5.account_info()
            t = self.mt5.terminal_info()
            if not (a and a.login and t and t.connected):
                return
            s = self.stats_locked()
        if not self.push or not s["cfg"]["on"]:
            return
        with self.lk:
            sent = self.state.setdefault("sent", [])
            todo = []
            if s["lock"] and s["lock"] not in sent:
                todo.append((s["lock"], "XIKE 🛑 Nghỉ giao dịch hôm nay", s["why"], 5, "stop_sign"))
            # Sắp chạm giới hạn ngày: lỗ đã đóng quá 70% mức
            if s["limit"] and not s["lock"] and -s["realized"] >= 0.7 * s["limit"] and "near" not in sent:
                todo.append(("near", "XIKE ⚠️ Sắp chạm giới hạn lỗ ngày",
                             f"Hôm nay đã lỗ {_money(-s['realized'])} {s['currency']} trên giới hạn {_money(s['limit'])} {s['currency']} "
                             f"({s['cfg']['day_pct']:g}%). Còn được rủi ro {_money(max(0.0, s['room'] or 0))} {s['currency']}: đánh nhỏ lại hoặc nghỉ.", 4, "warning"))
            for key, *_ in todo:
                sent.append(key)
            if todo:
                self._save()
        for _, title, msg, prio, tags in todo:
            self.push(title, msg, prio, tags)
