# -*- coding: utf-8 -*-
"""Bảo vệ tài khoản: VPS từ chối lệnh mới khi vượt luật (app hay lúc nóng đầu cũng không vượt được).

Luật (mỗi mức đặt 0 = tắt luật đó):
- day_pct: lỗ trong ngày không quá day_pct % số dư đầu ngày. Tính cả phần có thể mất: lệnh đã đóng hôm nay
  + lệnh đang mở và lệnh chờ nếu chạm SL + lệnh mới nếu chạm SL. Lỗ đã đóng chạm mức thì nghỉ hết ngày.
- streak: thua đủ số lệnh liên tiếp trong ngày thì nghỉ hết ngày (lệnh lỗ rất nhỏ coi như hoà vốn, không tính).
- risk_pct: một lệnh nếu chạm SL không được lỗ quá risk_pct % số dư.
- max_orders: một ngày vào tối đa max_orders lệnh (lệnh đã vào hôm nay + lệnh chờ đang đặt). Đủ số thì không nhận lệnh mới.
- goal_lock: 🔒 khoá gốc khi đạt mục tiêu ngày. Mục tiêu = % / ngày × vốn ban đầu của bậc Nhật Ký (app gửi lên VPS,
  bậc theo số dư đầu ngày; Bậc 1 vốn $200, 10% → +$20). Lãi đã đóng hôm nay chạm mục tiêu thì số dư đầu ngày bị khoá:
  từ đó chỉ được đánh bằng phần lãi (lệnh mới nếu chạm SL không được làm lãi ngày xuống dưới 0), lãi đã đóng về 0 thì
  nghỉ hết ngày. Lệnh đang mở giữ nguyên, VPS không tự đóng.
- ext_close: 🚫 lệnh mở ngoài app (đặt tay trong MT5, web, phần mềm khác) bị VPS đóng ngay, mỗi giây kiểm tra một lần;
  lệnh chờ đặt ngoài app bị huỷ. Nhận ra lệnh của app nhờ mã MAGIC gắn vào mọi lệnh đặt qua /order. Lệnh ngoài app đã có
  từ trước lúc bật luật (hoặc trước lúc đổi sang tài khoản MT5 khác) thì giữ nguyên.
- rsi_side: 🧭 không vào lệnh ngược xu hướng Stoch RSI khung M30 (nến đã đóng, trạng thái theo canh_bao.sr_state): đang mua / mua mạnh
  thì không nhận lệnh BÁN; đang bán / bán mạnh / từ dưới 20 lên mà chưa qua 50 thì không nhận lệnh MUA. Tính cả lệnh chờ: lúc đặt thì
  từ chối, đang chờ mà RSI đổi sang ngược chiều thì VPS huỷ và báo. Lệnh đang mở giữ nguyên.
- (đã bỏ luật giờ cấm 18h–22h: khoá "block" trong tệp cũ được giữ nhưng không còn tác dụng)
Lệnh mới bắt buộc có SL (đã có sẵn ở /order). Nới SL ra xa cũng bị kiểm tra như lệnh mới.

Ngày giao dịch: từ 5h sáng giờ VN tới 5h sáng hôm sau (lúc thị trường vàng nghỉ cuối phiên).
Sửa luật (nới hay siết) phải chờ đủ 30 ngày: có hiệu lực từ 5h sáng của ngày giao dịch đầu tiên sau khi đủ WAIT_DAYS ngày,
trong lúc chờ vẫn theo luật cũ. Huỷ hẹn (đặt lại như luật đang chạy) thì được ngay. Chỉ lần đặt đầu tiên trên VPS mới
(chưa có bao_ve.json, hoặc khôi phục sang VPS mới) có hiệu lực ngay.
Số ngày chờ chỉ tăng, không giảm: VPS nhớ số lớn nhất từng dùng ("wait" trong bao_ve.json), bản cập nhật ghi số nhỏ hơn thì không có
tác dụng; tăng lên thì các luật đang hẹn cũng phải chờ theo số mới. Xem thêm CLAUDE.md ở gốc dự án.
Các hàm *_locked: người gọi phải đang giữ khoá MT5 (LOCK của server.py)."""
import json
import math
import os
import threading
import time
from datetime import datetime, timezone

VN = 7 * 3600
DAY_HOUR = 5                      # ngày giao dịch bắt đầu lúc 5h sáng giờ VN
DEFAULT = {"on": True, "day_pct": 10.0, "streak": 3, "risk_pct": 10.0, "max_orders": 5, "block": False, "goal_lock": True, "ext_close": True, "rsi_side": True}
BOOL_KEYS = ("on", "block", "goal_lock", "ext_close", "rsi_side")
RSI_TF = "M30"                    # khung xem xu hướng Stoch RSI cho luật rsi_side
MAGIC = 14014                     # mã gắn vào mọi lệnh đặt từ app AI XIKE / Agent (server.py MAGIC)
EXT_WAIT = 20                     # mới bật luật / mới đổi tài khoản: xem đủ 20 giây mới chốt danh sách lệnh có từ trước
OLD_DEFAULT = {"day_pct": 5.0, "risk_pct": 2.0}   # mặc định của bản đầu: file cũ còn giữ thì đổi sang mặc định mới
# Luật bạn chọn (SL 20 giá, mỗi lệnh 10% tài khoản, 1 ngày tối đa 5 lệnh, lỗ ngày chạm 10% thì nghỉ): tệp cũ đổi sang một lần
RULE3 = {"day_pct": 10.0, "risk_pct": 10.0, "max_orders": 5}
VER = 3
WAIT_DAYS = 30                    # sửa luật: chờ đủ số ngày này mới có hiệu lực. CHỈ ĐƯỢC TĂNG, KHÔNG GIẢM (yêu cầu của chủ tài khoản)
NAMES = {"on": "Bảo vệ tài khoản", "day_pct": "Lỗ tối đa trong ngày", "risk_pct": "Rủi ro mỗi lệnh", "streak": "Thua liên tiếp thì nghỉ",
         "max_orders": "Số lệnh tối đa một ngày", "goal_lock": "Khoá gốc khi đạt mục tiêu ngày", "ext_close": "Đóng ngay lệnh mở ngoài app",
         "rsi_side": "Không vào lệnh ngược xu hướng RSI M30", "block": "Giờ cấm 18h–22h"}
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


def vn_date(ts):
    return vn_text(ts) + "/" + str(time.gmtime(ts + VN).tm_year)


def change_at(now=None, days=WAIT_DAYS):
    """Sửa luật lúc này thì có hiệu lực từ: 5h sáng kế tiếp + số ngày chờ (luôn đủ ngày, không đổi luật giữa ngày giao dịch)."""
    return int(day_bounds(now)[1]) + days * 86400


def wait_max(saved):
    """Số ngày chờ đang dùng: số lớn nhất giữa bản cập nhật này và số VPS đã nhớ."""
    if isinstance(saved, bool) or not isinstance(saved, (int, float)) or not 0 < saved <= 3650:
        return WAIT_DAYS
    return max(WAIT_DAYS, int(saved))


def change_text(key, old, new):
    """vd "Thua liên tiếp thì nghỉ: 3 lệnh → 5 lệnh", "Không vào lệnh ngược xu hướng RSI M30: bật → tắt"."""
    def one(v):
        if key in BOOL_KEYS:
            return "bật" if v else "tắt"
        return "không giới hạn" if not v else f"{v:g}" + ("%" if key.endswith("_pct") else " lệnh")
    return f"{NAMES[key]}: {one(old)} → {one(new)}"


def _money(x):
    return f"{x:,.2f}".replace(",", " ")


class Guard:
    def __init__(self, mt5, lock, path, push=None, offset=None):
        self.mt5 = mt5
        self.lock = lock                 # khoá MT5 dùng chung với server.py
        self.path = path
        self.push = push                 # push(title, msg, priority, tags): gửi ntfy
        self.offset = offset             # offset(): giờ server MT5 lệch UTC (giây), người gọi đang giữ khoá
        self.goal_fn = None              # goal_fn(số dư đầu ngày, tiền tệ) -> {"amount", "t", "von", "pct"} | None (server.py nối vào Nhật Ký)
        self.lk = threading.Lock()       # khoá cấu hình
        self.cfg = dict(DEFAULT)
        self.pending = {}                # luật đã hẹn đổi: khoá -> {"v": mức mới, "at": lúc hẹn, "from": lúc có hiệu lực}
        self.fixed = False               # đã đặt luật lần đầu chưa (VPS mới tinh: lần đầu có hiệu lực ngay, sau đó chờ 30 ngày)
        self.wait = WAIT_DAYS            # số ngày chờ đang dùng: chỉ tăng
        self._news = []                  # luật vừa có hiệu lực, chờ báo về điện thoại
        self.closer = None               # closer(ticket, ghi chú) -> (thành công, chữ): đóng lệnh (server.py gán)
        self.canceller = None            # canceller(ticket) -> (thành công, chữ): huỷ lệnh chờ
        self.ext = None                  # 🚫 {"login", "at", "keep": [ticket ngoài app có từ trước lúc bật luật]}
        self._ext_new = None             # đang chốt danh sách: [login, lúc bắt đầu, {ticket}]
        self._ext_try = {}               # ticket -> [số lần đóng hỏng, lúc thử tiếp, lý do]
        self.symbols = []                # mã giao dịch (server.py gán): báo chiều RSI M30 cho app
        self._rsi = {}                   # mã -> chiều Stoch RSI M30 của nến vừa đóng (tính lại khi có nến mới)
        self._rsi_try = {}               # ticket lệnh chờ -> [số lần huỷ hỏng, lúc thử tiếp]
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
            self.fixed = d.get("set") is not False
            self.wait = wait_max(d.get("wait"))
            p = d.get("pending") if isinstance(d.get("pending"), dict) else {}
            if "items" not in p:                # bản trước (chờ tới hôm sau): phần chưa có hiệu lực cũng phải chờ đủ 30 ngày
                p = {"items": {k: {"v": v} for k, v in (p.get("cfg") or {}).items() if d.get("ver", 1) >= 3 or k not in RULE3}}
            self.pending = self._read_pend(p["items"])
            self.state = d.get("state") or {}
            x = d.get("ext")
            if isinstance(x, dict) and isinstance(x.get("keep"), list):
                self.ext = x
            if d.get("ver", 1) < 3:
                self.cfg.update(RULE3)
                self.cfg["on"] = True
            if d.get("ver", 1) < 3 or d.get("wait") != self.wait:
                self._save()
        except (OSError, ValueError, KeyError, TypeError):
            pass

    # ----- lưu / cấu hình -----
    def _save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"ver": VER, "cfg": self.cfg, "set": self.fixed, "wait": self.wait, "pending": self._pend_out(), "state": self.state, "ext": self.ext}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            self.last_error = "không lưu được bao_ve.json: " + str(e)[:120]

    def _read_pend(self, items):
        """Đọc các luật đã hẹn (từ tệp hoặc bản sao lưu); phần hỏng thì bỏ. Giờ hiệu lực không bao giờ sớm hơn lúc hẹn + số ngày chờ đang dùng."""
        out = {}
        for k, x in (items if isinstance(items, dict) else {}).items():
            try:
                v = self._clean({k: x["v"]})[k]
                at = float(x.get("at") or time.time())
                frm = max(float(x.get("from") or 0), change_at(at, self.wait))
                if v != self.cfg[k] and k != "block" and math.isfinite(at + frm):
                    out[k] = {"v": v, "at": int(at), "from": int(frm)}
            except (KeyError, TypeError, ValueError, AttributeError):
                pass
        return out

    def _pend_out(self):
        """Các luật đã hẹn cho app (cfg, from: để app bản cũ vẫn đọc được)."""
        if not self.pending:
            return None
        return {"cfg": {k: x["v"] for k, x in self.pending.items()}, "from": min(x["from"] for x in self.pending.values()),
                "items": {k: dict(x) for k, x in self.pending.items()}}

    def _apply_pending(self):
        """Luật đã hẹn tới giờ thì áp dụng. Gọi khi đang giữ self.lk."""
        now = time.time()
        due = [k for k, x in self.pending.items() if now >= x["from"]]
        for k in due:
            v = self.pending.pop(k)["v"]
            self._news.append(change_text(k, self.cfg[k], v))
            self.cfg[k] = v
        if due:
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
            if k in BOOL_KEYS:
                if not isinstance(v, (bool, int)):       # giá trị rỗng / hỏng không được phép làm tắt luật
                    raise ValueError("Ô bật / tắt " + k + " không hợp lệ")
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
        """Đổi luật từ app. Trả (trạng thái, câu báo)."""
        msg = self._change(data)
        return self.status(), msg

    def _change(self, data):
        """Đổi luật: chờ đủ 30 ngày mới có hiệu lực; gửi đúng mức đang chạy là huỷ hẹn. Trả câu báo."""
        new = self._clean(data or {})
        later, off = [], []
        with self.lk:
            self._apply_pending()
            first, frm = not self.fixed, change_at(None, self.wait)
            for k, v in new.items():
                old = self.pending.get(k)
                if v == self.cfg[k]:
                    if self.pending.pop(k, None):
                        off.append(NAMES[k])
                elif first or k == "block":              # "block" không còn tác dụng: đổi ngay cũng như không
                    self.cfg[k] = v
                elif not old or old["v"] != v:           # đã hẹn đúng mức này thì giữ ngày cũ, không tính lại từ đầu
                    self.pending[k] = {"v": v, "at": int(time.time()), "from": frm}
                    later.append(change_text(k, self.cfg[k], v))
            self.fixed = True
            self._save()
        if first:
            msg = f"Đã lưu lên VPS, có hiệu lực ngay. Từ giờ muốn sửa luật phải chờ {self.wait} ngày."
        elif later:
            msg = "Đã hẹn đổi luật: " + "; ".join(later) + f". Có hiệu lực từ {vn_date(frm)} (giờ VN), đủ {self.wait} ngày. Tới lúc đó VPS vẫn theo luật cũ."
        elif off:
            msg = "Đã huỷ hẹn: " + ", ".join(off) + ". VPS giữ luật đang chạy."
        else:
            msg = "Không có gì thay đổi."
        return msg

    def restore(self, cfg, pend=None, wait=None):
        """Khôi phục từ bản sao lưu. VPS mới: áp dụng ngay, giữ nguyên ngày của các luật đã hẹn. VPS đang dùng: đi đường thường
        (mức nào khác luật đang chạy thì chờ 30 ngày). Trả câu báo ("" = đã áp dụng đủ)."""
        with self.lk:
            self._apply_pending()
            first = not self.fixed
            self.wait = max(self.wait, wait_max(wait))
            diff = {k: v for k, v in self._clean(cfg).items() if first or v != self.cfg[k]}
        if not first and not diff:
            return ""
        msg = self._change(diff)
        if not first:
            return msg
        with self.lk:
            self.pending = self._read_pend(pend)
            self._save()
        return ""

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
        for d in deals:
            t = d.time - off
            net = d.profit + d.commission + d.swap + getattr(d, "fee", 0.0)
            if d.type in trade_types:
                if d.entry == m.DEAL_ENTRY_IN:
                    ins[d.position_id] = d
                    if start <= t < end:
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
        done = sorted(((c[1], c[0]) for pid, c in closed.items() if pid not in open_ids), reverse=True)
        streak = 0
        for _, net in done:
            if net < -thr:
                streak += 1
            else:
                break
        losses = sum(1 for _, net in done if net < -thr)
        open_worst, nosl = 0.0, []
        for p in ps:
            buy = p.type == m.POSITION_TYPE_BUY
            if p.sl:
                open_worst += self._calc(p.symbol, buy, p.volume, p.price_open, p.sl) + p.swap
            else:
                open_worst += p.profit + p.swap
                nosl.append(p.ticket)
        ccy = getattr(a, "currency", "USD") if a else "USD"
        goal = None
        if self.goal_fn:
            try:
                goal = self.goal_fn(start_bal, ccy)
            except Exception:
                goal = None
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
            g_on = bool(cfg["on"] and cfg.get("goal_lock"))
            if g_on and goal and goal.get("amount") and not st.get("goal_hit") and realized >= goal["amount"] - 0.005:
                st["goal_hit"] = int(now)            # 🎯 đạt mục tiêu ngày: khoá gốc đầu ngày tới hết ngày giao dịch
                st["goal"] = {k: goal.get(k) for k in ("amount", "t", "von", "pct")}
                self._save()
            hit = bool(g_on and st.get("goal_hit"))
            if cfg["on"] and not lock:
                if cfg["day_pct"] and realized <= -limit:
                    lock = "day"
                elif cfg["streak"] and streak >= cfg["streak"]:
                    lock = "streak"
                elif hit and realized <= 0.005:
                    lock = "goal"                    # lỗ hết phần lãi, về lại gốc đầu ngày
                if lock:
                    st["lock"] = lock
                    st["lock_at"] = int(now)
                    self._save()
            pending, fixed = self._pend_out(), self.fixed
            g_at = st.get("goal") if hit else None
            g_hit_at = int(st.get("goal_hit") or 0) if hit else 0
        gsrc = g_at or goal
        g_out = {"on": bool(cfg.get("goal_lock")), "nk": goal is not None, "hit": g_hit_at,
                 "amount": gsrc.get("amount") if gsrc else None, "t": gsrc.get("t") if gsrc else None,
                 "von": gsrc.get("von") if gsrc else None, "pct": gsrc.get("pct") if gsrc else None,
                 "room": round(worst, 2) if g_hit_at else None}   # đã khoá gốc: còn được rủi ro bao nhiêu (phần lãi, tính cả lệnh mở / chờ chạm SL)
        keep = set((self.ext or {}).get("keep") or ())
        x_out = {"on": bool(cfg.get("ext_close")), "ready": self.ext is not None,
                 "kept": sum(1 for p in list(ps) + list(orders) if p.ticket in keep and int(getattr(p, "magic", 0) or 0) != MAGIC),
                 "closed": int(st.get("ext_n") or 0), "cancelled": int(st.get("ext_c") or 0),
                 "err": next((v[2] for v in list(self._ext_try.values()) if v[0] >= 2), "")}
        risk_cap = cfg["risk_pct"] / 100 * balance if cfg["risk_pct"] else math.inf
        room = limit + worst
        out = {
            "cfg": cfg, "pending": pending, "wait_days": self.wait, "fixed": fixed, "day": {"start": start, "end": end},
            "currency": ccy, "goal": g_out, "ext": x_out,
            "balance": round(balance, 2), "start_balance": round(start_bal, 2),
            "realized": round(realized, 2), "open_worst": round(open_worst, 2), "pending_worst": round(pend_worst, 2),
            "worst": round(worst, 2), "limit": None if limit == math.inf else round(limit, 2),
            "room": None if room == math.inf else round(room, 2),
            "risk_cap": None if risk_cap == math.inf else round(risk_cap, 2),
            "streak": streak, "losses": losses, "closed": len(done), "nosl": nosl,
            "entered": len(entered), "pending_n": len(orders), "used": len(entered) + len(orders),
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
        if s["lock"] == "goal":
            g = s.get("goal") or {}
            return (f"Hôm nay đã đạt mục tiêu +{_money(g.get('amount') or 0)} {s['currency']}"
                    + (f" ({g['pct']:g}% vốn Bậc {g['t']})" if g.get("t") and g.get("pct") else "")
                    + f" rồi lỗ hết phần lãi, về lại gốc đầu ngày {_money(s['start_balance'])} {s['currency']}. 🔒 Khoá gốc: " + till)
        return ""

    def check_order_locked(self, sym, buy, vol, price, sl, info=None):
        """Lệnh mới có được phép không. Trả None nếu được, ngược lại câu giải thích."""
        s = self.stats_locked()
        cfg = s["cfg"]
        if not cfg["on"]:
            return None
        if s["why"]:
            return s["why"]
        if cfg.get("max_orders") and s["used"] >= cfg["max_orders"]:
            return (f"Hôm nay đã vào {s['entered']} lệnh" + (f", đang đặt {s['pending_n']} lệnh chờ" if s["pending_n"] else "")
                    + f": đủ tối đa {cfg['max_orders']} lệnh một ngày. VPS không nhận lệnh mới tới " + vn_text(s["day"]["end"]) + " (giờ VN)."
                    + (" Huỷ bớt lệnh chờ thì đặt được lệnh khác." if s["pending_n"] else ""))
        if cfg.get("rsi_side"):                      # 🧭 không vào lệnh ngược xu hướng Stoch RSI M30 (cả lệnh chờ)
            r = self.rsi_locked(sym)
            if r is None:
                return "🧭 VPS chưa đọc được nến " + RSI_TF + " nên chưa biết xu hướng RSI: bấm gửi lại sau vài giây."
            why = self.rsi_against(r, buy)
            if why:
                return why
        if s["balance"] <= 0 or s["start_balance"] <= 0:
            return None                              # chưa đọc được số dư: để MT5 tự kiểm tra ký quỹ
        info = info or self.mt5.symbol_info(sym)
        risk = -self._calc(sym, buy, vol, price, sl, info)
        if risk <= 0:
            return None
        return self._limit_msg(s, risk, vol, info, "Lệnh này")

    # ----- 🧭 xu hướng Stoch RSI M30 -----
    def rsi_locked(self, sym):
        """Chiều Stoch RSI M30 trên nến vừa đóng: {"t", "st", "dir": 1 mua / -1 bán / 0 chưa rõ, "k", "text", "why"}; None: chưa đọc được nến.
        "why": câu giải thích cho lệnh ngược chiều. Người gọi giữ khoá MT5."""
        import canh_bao as cb
        m = self.mt5
        tf = getattr(m, "TIMEFRAME_" + RSI_TF)
        head = m.copy_rates_from_pos(sym, tf, 0, 2)
        if head is None or len(head) < 2:
            return None
        c = self._rsi.get(sym)
        if c and c["t"] == int(head[0]["time"]):
            return c
        rates = m.copy_rates_from_pos(sym, tf, 0, 1000)
        if rates is None or len(rates) < 2:
            return None
        k, _d = cb.stoch_rsi([float(r["close"]) for r in rates][:-1], 14, 14, 3, 3)     # bỏ nến đang chạy
        st = cb.sr_state(k)
        s, x = st[-1], k[-1]
        out = {"t": int(rates[-2]["time"]), "st": s, "dir": 1 if s > 0 else -1 if s < 0 else 0,
               "k": round(x, 1) if cb._fin(x) else None, "text": cb.sr_text(s, cb.sr_run(st, len(st) - 1))}
        need = {1: "K xuống dưới 20, hoặc vượt 80 rồi rơi xuống dưới 80", 2: "K rơi xuống dưới 80",
                -1: "K vượt lại 80, hoặc xuống dưới 20 rồi lên qua 50", -2: "K lên qua 50", -3: "K lên qua 50"}.get(s, "")
        no, yes = ("BÁN", "MUA") if s > 0 else ("MUA", "BÁN")
        out["why"] = (f"🧭 Ngược xu hướng RSI {RSI_TF}: Stoch RSI {out['text']}" + (f" (K {out['k']:g})" if out["k"] is not None else "")
                      + f". Không vào lệnh {no}, kể cả lệnh chờ; chỉ nhận lệnh {yes}. Muốn {no} thì chờ nến {RSI_TF} đóng với {need}.") if out["dir"] else ""
        if len(rates) >= 300:                        # MT5 mới mở, nến tải chưa đủ: chưa nhớ, lần sau tính lại
            self._rsi[sym] = out
        return out

    @staticmethod
    def rsi_against(r, buy):
        """Câu giải thích nếu hướng lệnh ngược chiều RSI, thuận hoặc chưa rõ chiều thì None."""
        return r["why"] if r and r["dir"] and (r["dir"] > 0) != bool(buy) else None

    def rsi_why(self, sym, buy):
        """Cho AI trên VPS: kế hoạch hướng này có ngược RSI M30 không (luật đang tắt hoặc chưa đọc được nến thì None)."""
        with self.lk:
            on = self.cfg["on"] and self.cfg.get("rsi_side")
        if not on:
            return None
        with self.lock:
            return self.rsi_against(self.rsi_locked(sym), buy)

    def rsi_tick(self, now=None):
        """Mỗi giây: lệnh chờ đặt từ app mà RSI M30 đã đổi sang ngược chiều thì huỷ, để không tự khớp ngược xu hướng."""
        now = time.time() if now is None else now
        with self.lk:
            on = self.cfg["on"] and self.cfg.get("rsi_side")
        if not on or self.canceller is None:
            self._rsi_try.clear()
            return
        bad = []
        with self.lock:
            a, t = self.mt5.account_info(), self.mt5.terminal_info()
            if not (a and a.login and t and t.connected):
                return
            od = [o for o in (self.mt5.orders_get() or ()) if not self._outside(o)]
            for o in od:
                why = self.rsi_against(self.rsi_locked(o.symbol), self._side(o) == "MUA")
                if why:
                    bad.append((o, why))
        live = {o.ticket for o in od}
        for k in [k for k in self._rsi_try if k not in live]:
            self._rsi_try.pop(k, None)
        for o, why in bad:
            tr = self._rsi_try.get(o.ticket)
            if tr and now < tr[1]:
                continue
            name = f"Lệnh chờ {self._side(o)} {getattr(o, 'volume_current', 0):g} {o.symbol} giá {o.price_open:.10g} #{o.ticket}"
            ok, txt = self.canceller(o.ticket)
            if ok:
                self._rsi_try.pop(o.ticket, None)
                if self.push and txt == "đã huỷ":    # lệnh vừa khớp / vừa bị huỷ chỗ khác thì không báo
                    self.push("XIKE 🧭 Đã huỷ lệnh chờ ngược RSI " + RSI_TF, name + ": đã huỷ.\n" + why
                              + "\nXem luật: Vị thế → 🛡️ Bảo vệ tài khoản.", 4, "compass")
                continue
            n = (tr[0] if tr else 0) + 1
            self._rsi_try[o.ticket] = [n, now + (2, 5, 15, 60, 300)[min(n, 5) - 1]]
            if n == 3 and self.push:
                self.push("XIKE ⚠️ Chưa huỷ được lệnh chờ ngược RSI " + RSI_TF, name + ": " + str(txt)[:160]
                          + ".\nVPS vẫn thử lại. Cần gấp thì bạn tự huỷ trong app hoặc MT5.", 4, "warning")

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
        g = s.get("goal") or {}
        if g.get("room") is not None and risk > g["room"] + 0.005:
            ml = max_lot(max(0.0, g["room"]))
            return (f"🔒 Hôm nay đã đạt mục tiêu ngày, gốc đầu ngày {_money(s['start_balance'])} {ccy} đang khoá: chỉ được đánh bằng phần lãi. "
                    f"{what} nếu chạm SL mất {_money(risk)} {ccy}, lãi ngày còn {_money(g['room'] - risk)} {ccy} (ăn vào gốc). "
                    + (f"Còn được rủi ro {_money(max(0.0, g['room']))} {ccy}: với SL này lot tối đa {ml:.2f}." if ml
                       else "Phần lãi còn lại không đủ cho lệnh nhỏ nhất với SL này: đặt SL gần hơn, chờ lệnh đang mở dời SL về hoà vốn, hoặc nghỉ tới mai."))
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
        g = s.get("goal") or {}
        if g.get("room") is not None and extra > g["room"] + 0.005:
            return (f"🔒 Gốc đầu ngày đang khoá (đã đạt mục tiêu ngày): nới SL lệnh #{p.ticket} thêm rủi ro {_money(extra)} {ccy}, "
                    f"nhưng phần lãi chỉ còn cho phép {_money(max(0.0, g['room']))} {ccy}.")
        return None

    # ----- cho app xem -----
    def status(self):
        try:
            with self.lock:
                s = self.stats_locked()
                by = {}
                for sym in self.symbols:
                    r = self.rsi_locked(sym)
                    if r:
                        by[sym] = r
                s["rsi"] = {"on": bool(s["cfg"]["on"] and s["cfg"].get("rsi_side")), "tf": RSI_TF, "by": by}
                return s
        except Exception as e:
            self.last_error = "lỗi tính bảo vệ tài khoản: " + str(e)[:160]
            if self.last:
                return dict(self.last, stale=True)
            raise

    # ----- luồng nền: báo về điện thoại khi bắt đầu nghỉ -----
    def start(self):
        threading.Thread(target=self._loop, name="xike-guard", daemon=True).start()
        threading.Thread(target=self._ext_loop, name="xike-ngoai-app", daemon=True).start()

    # ----- 🚫 đóng ngay lệnh mở ngoài app -----
    def _ext_loop(self):
        while True:
            time.sleep(1)
            try:
                self.ext_tick()
            except Exception as e:
                self.last_error = "lỗi luồng đóng lệnh ngoài app: " + str(e)[:160]
            try:
                self.rsi_tick()
            except Exception as e:
                self.last_error = "lỗi luồng huỷ lệnh chờ ngược RSI: " + str(e)[:160]

    @staticmethod
    def _outside(x):
        return int(getattr(x, "magic", 0) or 0) != MAGIC

    def _side(self, x):
        m = self.mt5
        return "MUA" if x.type in (m.POSITION_TYPE_BUY, m.ORDER_TYPE_BUY_LIMIT, m.ORDER_TYPE_BUY_STOP, getattr(m, "ORDER_TYPE_BUY_STOP_LIMIT", 6)) else "BÁN"

    def ext_tick(self, now=None):
        """Một lượt kiểm tra (mỗi giây). Lệnh ngoài app mở sau khi bật luật: đóng ngay, hỏng thì thử lại dày rồi thưa dần."""
        now = time.time() if now is None else now
        m = self.mt5
        with self.lk:
            self._apply_pending()
            if not (self.cfg["on"] and self.cfg.get("ext_close")):
                self._ext_new = None
                self._ext_try.clear()
                if self.ext is not None:             # tắt luật: lần sau bật lại thì chốt danh sách mới
                    self.ext = None
                    self._save()
                return
        with self.lock:
            a, t = m.account_info(), m.terminal_info()
            if not (a and a.login and t and t.connected):
                self._ext_new = None                 # mất kết nối: danh sách đang chốt có thể thiếu, chốt lại từ đầu
                return
            ps = m.positions_get()
            od = m.orders_get()
            off = 0
            try:
                off = int(self.offset() or 0) if self.offset else 0
            except Exception:
                off = 0
        if ps is None:
            return                                   # MT5 bận / lỗi đọc: lượt sau
        out_p, out_o = [p for p in ps if self._outside(p)], [o for o in (od or ()) if self._outside(o)]
        if self.ext is None or self.ext.get("login") != a.login:
            # Mới bật luật hoặc mới đổi tài khoản: lệnh ngoài app đang có là lệnh có từ trước, giữ nguyên
            if self._ext_new is None or self._ext_new[0] != a.login:
                self._ext_new = [a.login, now, set()]
            self._ext_new[2].update(x.ticket for x in out_p + out_o)
            if now - self._ext_new[1] < EXT_WAIT:
                return
            keep = sorted(self._ext_new[2])
            with self.lk:
                self.ext = {"login": a.login, "at": int(self._ext_new[1]), "keep": keep}
                self._ext_new = None
                self._save()
            live = [x for x in out_p + out_o if x.ticket in keep]
            if live and self.push:
                self.push("XIKE 🚫 Đã bật luật đóng lệnh ngoài app",
                          "Có " + str(len(live)) + " lệnh ngoài app từ trước nên VPS giữ nguyên, bạn tự quyết: "
                          + ", ".join(f"{self._side(x)} {getattr(x, 'volume', None) or getattr(x, 'volume_current', 0):g} {x.symbol} #{x.ticket}" for x in live[:8])
                          + ".\nTừ giờ lệnh mở ngoài app AI XIKE sẽ bị đóng ngay.", 3, "no_entry")
            return
        keep, at = set(self.ext.get("keep") or ()), float(self.ext.get("at") or 0)
        # Mở trước lúc bật luật mà lúc chốt chưa thấy (MT5 nạp chậm): cũng là lệnh có từ trước
        late = [x.ticket for x in out_p + out_o if x.ticket not in keep
                and 0 < float(getattr(x, "time", 0) or getattr(x, "time_setup", 0) or 0) - off < at - 5]
        if late:
            keep.update(late)
            with self.lk:
                self.ext["keep"] = sorted(keep)
                self._save()
        live = {x.ticket for x in out_p + out_o}
        for k in [k for k in self._ext_try if k not in live]:
            self._ext_try.pop(k, None)
        done, bad = [], []
        for x, pend in [(p, False) for p in out_p] + [(o, True) for o in out_o]:
            tr = self._ext_try.get(x.ticket)
            if x.ticket in keep or (tr and now < tr[1]):
                continue
            fn = self.canceller if pend else self.closer
            if fn is None:
                continue
            ok, txt = fn(x.ticket) if pend else fn(x.ticket, "XIKE lenh ngoai")
            if ok:
                self._ext_try.pop(x.ticket, None)
                done.append((x, pend, txt))
            else:
                n = (tr[0] if tr else 0) + 1
                self._ext_try[x.ticket] = [n, now + (1, 2, 5, 15, 30)[min(n, 5) - 1], str(txt)[:160]]
                if n == 2:                           # hỏng 2 lần liền mới báo (báo giá đổi lúc gửi thì lần sau được ngay)
                    bad.append((x, pend, txt))
        if done:
            with self.lk:
                st = self._day_state()
                st["ext_n"] = int(st.get("ext_n") or 0) + sum(1 for d in done if not d[1])
                st["ext_c"] = int(st.get("ext_c") or 0) + sum(1 for d in done if d[1])
                self._save()
        if self.push and done:
            lines = []
            for x, pend, txt in done:
                if pend:
                    lines.append(f"Lệnh chờ {self._side(x)} {getattr(x, 'volume_current', 0):g} {x.symbol} giá {x.price_open:.10g} #{x.ticket}: đã huỷ")
                else:
                    net = self._net(x)
                    lines.append(f"{self._side(x)} {x.volume:g} {x.symbol} vào {x.price_open:.10g} #{x.ticket}: {txt}"
                                 + (f", {'lãi' if net >= 0 else 'lỗ'} {_money(abs(net))} {getattr(a, 'currency', 'USD')}" if net is not None else ""))
            np = sum(1 for d in done if not d[1])
            self.push("XIKE 🚫 Đã đóng " + str(np) + " lệnh mở ngoài app" if np else "XIKE 🚫 Đã huỷ " + str(len(done)) + " lệnh chờ đặt ngoài app",
                      "\n".join(lines) + "\nChỉ lệnh đặt từ app AI XIKE được giữ. Xem luật: Vị thế → 🛡️ Bảo vệ tài khoản.", 5, "no_entry")
        if self.push and bad:
            self.push("XIKE ⚠️ Chưa đóng được lệnh mở ngoài app",
                      "\n".join(f"{'Lệnh chờ ' if pend else ''}{self._side(x)} {x.symbol} #{x.ticket}: {txt}" for x, pend, txt in bad)
                      + "\nVPS vẫn thử lại liên tục. Cần gấp thì bạn tự đóng trong MT5.", 5, "warning")

    def _net(self, p):
        """Lãi/lỗ thật của lệnh vừa đóng (gồm phí, swap); chưa có trong lịch sử thì lấy số lúc đóng."""
        m = self.mt5
        try:
            with self.lock:
                ds = m.history_deals_get(position=p.ticket) or ()
            if any(d.entry != m.DEAL_ENTRY_IN for d in ds):
                return sum(d.profit + d.commission + d.swap + getattr(d, "fee", 0.0) for d in ds)
            return float(p.profit) + float(p.swap)
        except Exception:
            return None

    def _loop(self):
        while True:
            time.sleep(15)
            try:
                self._tell_news()
                self._tick()
            except Exception as e:
                self.last_error = "lỗi luồng bảo vệ: " + str(e)[:160]

    def _tell_news(self):
        """Báo về điện thoại khi luật đã hẹn bắt đầu có hiệu lực."""
        with self.lk:
            self._apply_pending()
            news, self._news = self._news, []
        if news and self.push:
            self.push("XIKE 🛡️ Luật mới đã có hiệu lực", "\n".join("• " + x for x in news)
                      + f"\nBạn đã hẹn đổi từ trước. Muốn sửa nữa thì lại chờ {self.wait} ngày.", 4, "shield")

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
                todo.append((s["lock"], "XIKE 🔒 Khoá gốc: nghỉ giao dịch hôm nay" if s["lock"] == "goal" else "XIKE 🛑 Nghỉ giao dịch hôm nay",
                             s["why"], 5, "lock" if s["lock"] == "goal" else "stop_sign"))
            g = s.get("goal") or {}
            if g.get("hit") and "goal_hit" not in sent and not s["lock"]:
                todo.append(("goal_hit", "XIKE 🎯 Đạt mục tiêu ngày: đã khoá gốc",
                             f"Hôm nay đã lãi {_money(s['realized'])} {s['currency']}, đạt mục tiêu +{_money(g.get('amount') or 0)} {s['currency']}"
                             + (f" ({g['pct']:g}% vốn Bậc {g['t']} ${_money(g['von'])})" if g.get("t") and g.get("pct") and g.get("von") else "")
                             + f". Gốc đầu ngày {_money(s['start_balance'])} {s['currency']} đã khoá: từ giờ chỉ đánh bằng phần lãi, "
                             f"lỗ hết lãi thì VPS ngưng nhận lệnh mới tới {vn_text(s['day']['end'])} (giờ VN).", 4, "dart"))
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
