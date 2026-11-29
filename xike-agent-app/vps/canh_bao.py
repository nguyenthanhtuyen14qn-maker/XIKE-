"""Cảnh báo về điện thoại cho XIKE Bridge (chế độ MT5).

Chạy một luồng nền trên VPS, kể cả khi app trên điện thoại đang tắt:
  - giá chạm mức đã đặt
  - tín hiệu chỉ báo trên nến vừa đóng: EMA 34/80 (BUY/SELL, BUY P/SELL P), TRIX 25/15, Stoch RSI PRO
  - lệnh mới mở, lệnh đóng (chạm SL, chạm TP, đóng tay)
  - tin kinh tế mạnh sắp ra (Non-Farm, CPI, FOMC...): báo trước N phút và trước 5 phút
    (lịch ForexFactory: https://nfs.faireconomy.media/ff_calendar_thisweek.json, tải lại mỗi giờ)

Thông báo gửi qua ntfy (https://ntfy.sh): cài app "ntfy" trên điện thoại, đăng ký đúng tên kênh (topic)
mà app XIKE hiện trong Cài đặt → Cảnh báo. Tên kênh dài, ngẫu nhiên, lưu trong canh_bao.json.

Công thức chỉ báo chép từ biểu đồ XIKE (ai.html) để tín hiệu trùng với nhãn trên biểu đồ.
"""
import json
import math
import os
import secrets
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

NAN = float("nan")


def _fin(x):
    return x == x and x not in (math.inf, -math.inf)


# ===== Chỉ báo (giống ai.html) =====
def smooth_seed(a, n, al):
    out, cnt, s, prev = [NAN] * len(a), 0, 0.0, NAN
    for i, x in enumerate(a):
        if not _fin(x):
            continue
        if _fin(prev):
            prev += al * (x - prev)
            out[i] = prev
        else:
            s += x
            cnt += 1
            if cnt == n:
                prev = s / n
                out[i] = prev
    return out


def ema(a, n):
    return smooth_seed(a, n, 2 / (n + 1))


def rma(a, n):
    return smooth_seed(a, n, 1 / n)


def sma(a, n):
    out, s, bad = [NAN] * len(a), 0.0, 0
    for i, x in enumerate(a):
        if _fin(x):
            s += x
        else:
            bad += 1
        if i >= n:
            y = a[i - n]
            if _fin(y):
                s -= y
            else:
                bad -= 1
        if i >= n - 1 and bad == 0:
            out[i] = s / n
    return out


def macd_line(c, f, s):
    a, b = ema(c, f), ema(c, s)
    return [x - y if _fin(x) and _fin(y) else NAN for x, y in zip(a, b)]


def zone_marks(h, l, c, e34, e80, mac, nb=3, bt=0.5, st=1.0):
    out = []
    b_cnt, b_lock, s_cnt, s_lock = 0, False, 0, False
    for i in range(len(c)):
        f, s, m, hi, lo, cl = e34[i], e80[i], mac[i], h[i], l[i], c[i]
        pf = e34[i - 1] if i > 0 else NAN
        ps = e80[i - 1] if i > 0 else NAN
        bull, bear, mac_up, mac_dn = f > s, f < s, m > 0, m < 0
        if f > s and pf <= ps and mac_up:
            out.append((i, "BUY"))
        if f < s and pf >= ps and mac_dn:
            out.append((i, "SELL"))
        b_ok = bull and cl > s and mac_up
        b_touch = b_ok and lo <= f and not b_lock
        b_next = (b_cnt + 1 if b_ok else 0) if b_cnt > 0 else (1 if b_touch else 0)
        b_final = b_cnt == nb - 1
        buy_live = b_final and lo <= f and hi >= s and not b_lock and m > bt
        if buy_live:
            out.append((i, "BUY P"))
        b_cnt = 0 if b_final else b_next
        b_lock = True if buy_live else (False if (lo > f or not bull) else b_lock)
        s_ok = bear and cl < s and mac_dn
        s_touch = s_ok and hi >= f and not s_lock
        s_next = (s_cnt + 1 if s_ok else 0) if s_cnt > 0 else (1 if s_touch else 0)
        s_final = s_cnt == nb - 1
        sell_live = s_final and hi >= f and lo <= s and not s_lock and m < st
        if sell_live:
            out.append((i, "SELL P"))
        s_cnt = 0 if s_final else s_next
        s_lock = True if sell_live else (False if (hi < f or not bear) else s_lock)
    return out


def trix_calc(c, n=25, m=15):
    e3 = ema(ema(ema(c, n), n), n)
    t = [NAN] * len(c)
    for i in range(1, len(c)):
        a, b = e3[i], e3[i - 1]
        if _fin(a) and _fin(b) and b != 0:
            t[i] = 10000 * (a - b) / b
    return t, sma(t, m)


def trix_marks(t, s):
    out = []
    for i in range(1, len(t)):
        a, b, pa, pb = t[i], s[i], t[i - 1], s[i - 1]
        if a > b and pa <= pb:
            out.append((i, "Buy"))
        if a < b and pa >= pb:
            out.append((i, "Sell"))
    return out


def rsi(c, n):
    g, lo = [NAN] * len(c), [NAN] * len(c)
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        g[i] = d if d > 0 else 0.0
        lo[i] = -d if d < 0 else 0.0
    ag, al = rma(g, n), rma(lo, n)
    out = [NAN] * len(c)
    for i in range(len(c)):
        a, b = ag[i], al[i]
        if _fin(a) and _fin(b):
            out[i] = (50.0 if a == 0 else 100.0) if b == 0 else 100 - 100 / (1 + a / b)
    return out


def stoch_rsi(c, rl=14, sl=14, ks=3, ds=3):
    r = rsi(c, rl)
    raw = [NAN] * len(c)
    for i in range(sl - 1, len(c)):
        win = r[i - sl + 1:i + 1]
        if not all(_fin(x) for x in win):
            continue
        hh, ll = max(win), min(win)
        if hh - ll > 0:
            raw[i] = 100 * (r[i] - ll) / (hh - ll)
    k = sma(raw, ks)
    return k, sma(k, ds)


def stoch_marks(k, ob=80, os_=20):
    out = []
    for i in range(1, len(k)):
        a, b = k[i], k[i - 1]
        if not (_fin(a) and _fin(b)):
            continue
        if a > os_ and b <= os_:
            out.append((i, "BUY"))
        if a < ob and b >= ob:
            out.append((i, "SELL"))
    return out


def signals_at(bars, idx, want):
    """Tín hiệu của nến idx. bars: list (t, o, h, l, c). want: tập {"ema", "trix", "stoch"}."""
    h = [b[2] for b in bars]
    l = [b[3] for b in bars]
    c = [b[4] for b in bars]
    out = []
    if "ema" in want:
        e34, e80, mac = ema(c, 34), ema(c, 80), macd_line(c, 12, 26)
        out += ["EMA 34/80 " + txt for i, txt in zone_marks(h, l, c, e34, e80, mac) if i == idx]
    if "trix" in want:
        t, s = trix_calc(c)
        out += ["TRIX " + txt for i, txt in trix_marks(t, s) if i == idx]
    if "stoch" in want:
        k, _ = stoch_rsi(c)
        out += ["Stoch RSI " + txt for i, txt in stoch_marks(k) if i == idx]
    return out


# ===== Cấu hình và gửi thông báo =====
TF_SEC = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}


def default_config():
    return {
        "topic": "xike-" + secrets.token_urlsafe(18).replace("_", "x").replace("-", "y"),
        "server": "https://ntfy.sh",
        "price": [],                                     # [{id, symbol, level, dir, note}]
        "signals": {"on": False, "tf": "M15", "ema": True, "trix": True, "stoch": True},
        "positions": True,                               # báo lệnh mở / đóng (SL, TP, tay)
        "news": {"on": True, "before": 30, "impact": "High", "currency": "USD"},   # tin kinh tế mạnh
    }


# ===== Lịch tin kinh tế (ForexFactory) =====
NEWS_URL = os.environ.get("XIKE_NEWS_URL", "https://nfs.faireconomy.media/ff_calendar_thisweek.json")
VN = timezone(timedelta(hours=7))
NEWS_VI = [                                   # tên tiếng Việt cho các tin hay làm vàng nhảy mạnh
    ("Non-Farm", "Bảng lương phi nông nghiệp (NFP)"), ("Unemployment Rate", "Tỷ lệ thất nghiệp"),
    ("Unemployment Claims", "Đơn trợ cấp thất nghiệp"), ("Average Hourly Earnings", "Thu nhập theo giờ"),
    ("Core CPI", "Lạm phát CPI lõi"), ("CPI", "Lạm phát CPI"), ("Core PCE", "Lạm phát PCE lõi"),
    ("PPI", "Giá sản xuất PPI"), ("Federal Funds Rate", "Lãi suất Fed"), ("FOMC", "Fed (FOMC)"),
    ("Fed Chair", "Chủ tịch Fed phát biểu"), ("Powell", "Chủ tịch Fed Powell phát biểu"),
    ("GDP", "Tăng trưởng GDP"), ("Retail Sales", "Doanh số bán lẻ"), ("ISM", "PMI ISM"),
    ("JOLTS", "Việc làm trống JOLTS"), ("ADP", "Việc làm ADP"), ("Consumer Confidence", "Niềm tin tiêu dùng"),
]


def news_vi(title):
    for key, vi in NEWS_VI:
        if key.lower() in title.lower():
            return vi
    return ""


def parse_news(raw):
    """JSON lịch ForexFactory -> [{t, title, vi, country, impact, forecast, previous}], t là giây UTC."""
    out = []
    for e in raw if isinstance(raw, list) else []:
        try:
            t = int(datetime.fromisoformat(str(e["date"])).timestamp())
        except (KeyError, ValueError, TypeError):
            continue
        title = str(e.get("title", "")).strip()
        out.append({"t": t, "title": title, "vi": news_vi(title), "country": str(e.get("country", "")),
                    "impact": str(e.get("impact", "")), "forecast": str(e.get("forecast", "") or ""),
                    "previous": str(e.get("previous", "") or "")})
    out.sort(key=lambda x: x["t"])
    return out


class Alerts:
    def __init__(self, mt5, lock, symbols, path):
        self.mt5, self.lock, self.symbols, self.path = mt5, lock, list(symbols), path
        self.cfg_lock = threading.Lock()
        self.cfg = self._load()
        self.last_error = ""
        self.sent = 0
        self._pos = None          # ticket -> dict, None = chưa đọc lần đầu
        self._sig_bar = {}        # (symbol, tf) -> thời điểm nến đã xét
        self._sig_at = 0.0
        self.news_path = os.path.join(os.path.dirname(path), "canh_bao_tin.json")
        self.news = []            # lịch tin đã tải
        self.news_at = 0.0        # lần tải lịch gần nhất (thành công)
        self.news_try = 0.0       # lần thử tải gần nhất
        self.news_err = ""
        self._news_sent = set()   # (thời điểm, giai đoạn) đã báo
        self._news_chk = 0.0
        try:
            with open(self.news_path, encoding="utf-8") as f:
                c = json.load(f)
            self.news, self.news_at = c.get("events", []), float(c.get("at", 0))
        except (OSError, ValueError):
            pass

    # ----- cấu hình -----
    def _load(self):
        cfg = default_config()
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for k in cfg:
                    if k in saved:
                        cfg[k] = saved[k]
        except (OSError, ValueError):
            pass
        env_topic = os.environ.get("XIKE_NTFY_TOPIC", "").strip()
        if env_topic:
            cfg["topic"] = env_topic
        self._save(cfg)
        return cfg

    def _save(self, cfg=None):
        cfg = cfg or self.cfg
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def public(self):
        with self.cfg_lock:
            out = json.loads(json.dumps(self.cfg))
        out["ok"] = True
        out["sent"] = self.sent
        out["last_error"] = self.last_error
        now = time.time()
        out["news_list"] = [e for e in self._news_wanted(out.get("news") or {}) if now - 3600 <= e["t"] <= now + 7 * 86400][:40]
        out["news_at"] = int(self.news_at)
        out["news_err"] = self.news_err
        return out

    def _news_wanted(self, n):
        """Tin cần theo dõi theo cấu hình: mức ảnh hưởng (High / High+Medium) và đồng tiền (USD / ALL)."""
        levels = {"High"} if n.get("impact", "High") == "High" else {"High", "Medium"}
        cur = n.get("currency", "USD")
        return [e for e in self.news if e.get("impact") in levels and (cur == "ALL" or e.get("country") == cur)]

    def update(self, body, bid_of):
        """Sửa cấu hình theo yêu cầu của app. bid_of(symbol) -> giá bid hiện tại hoặc None."""
        with self.cfg_lock:
            c = self.cfg
            add = body.get("add_price")
            if isinstance(add, dict):
                sym = self._sym(str(add.get("symbol", "")))
                level = float(add.get("level"))
                if not (level > 0):
                    raise ValueError("Mức giá không hợp lệ")
                bid = bid_of(sym)
                if bid is None:
                    raise ValueError("Chưa có giá " + sym + " để đặt cảnh báo")
                c["price"].append({
                    "id": secrets.token_hex(4), "symbol": sym, "level": level,
                    "dir": "up" if level > bid else "down", "note": str(add.get("note", ""))[:60],
                })
                c["price"] = c["price"][-30:]
            if body.get("del_price"):
                c["price"] = [p for p in c["price"] if p.get("id") != body["del_price"]]
            sig = body.get("signals")
            if isinstance(sig, dict):
                s = c["signals"]
                if "on" in sig:
                    s["on"] = bool(sig["on"])
                if sig.get("tf") in TF_SEC:
                    s["tf"] = sig["tf"]
                for k in ("ema", "trix", "stoch"):
                    if k in sig:
                        s[k] = bool(sig[k])
            if "positions" in body:
                c["positions"] = bool(body["positions"])
            nw = body.get("news")
            if isinstance(nw, dict):
                n = c.setdefault("news", default_config()["news"])
                if "on" in nw:
                    n["on"] = bool(nw["on"])
                if "before" in nw:
                    n["before"] = max(5, min(240, int(nw["before"])))
                if nw.get("impact") in ("High", "Medium"):
                    n["impact"] = nw["impact"]
                if nw.get("currency") in ("USD", "ALL"):
                    n["currency"] = nw["currency"]
            if body.get("new_topic"):
                c["topic"] = default_config()["topic"]
            self._save()
        if body.get("test"):
            self.push("XIKE: thử cảnh báo", "Kênh cảnh báo hoạt động. Bạn sẽ nhận thông báo giá, tín hiệu và lệnh tại đây.", 3, "white_check_mark")
        return self.public()

    def _sym(self, s):
        for x in self.symbols:
            if x.lower() == s.lower():
                return x
        return self.symbols[0] if self.symbols else s

    def push(self, title, msg, priority=3, tags=""):
        with self.cfg_lock:
            server, topic = self.cfg["server"].rstrip("/"), self.cfg["topic"]
        data = {"topic": topic, "title": title, "message": msg, "priority": priority}
        if tags:
            data["tags"] = [t for t in tags.split(",") if t]
        req = urllib.request.Request(server + "/", data=json.dumps(data).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
            self.sent += 1
            self.last_error = ""
            return True
        except Exception as e:  # mạng lỗi: thử lại ở lần sau, không làm dừng luồng
            self.last_error = str(e)[:200]
            return False

    # ----- luồng nền -----
    def start(self):
        threading.Thread(target=self._loop, name="xike-alerts", daemon=True).start()

    def _fetch_news(self):
        """Tải lịch tin mỗi giờ; lỗi thì thử lại sau 15 phút, vẫn dùng lịch cũ đã lưu."""
        now = time.time()
        if now - self.news_at < 3600 or now - self.news_try < 900:
            return
        self.news_try = now
        try:
            req = urllib.request.Request(NEWS_URL, headers={"User-Agent": "Mozilla/5.0 (XIKE Bridge)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                events = parse_news(json.loads(r.read().decode("utf-8")))
            if not events:
                raise ValueError("lịch tin rỗng")
            self.news, self.news_at, self.news_err = events, now, ""
            tmp = self.news_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"at": now, "events": events}, f, ensure_ascii=False)
            os.replace(tmp, self.news_path)
        except Exception as e:
            self.news_err = "Không tải được lịch tin: " + str(e)[:150]

    def _check_news(self):
        with self.cfg_lock:
            n = dict(self.cfg.get("news") or {})
        self._fetch_news()
        if not n.get("on"):
            return
        before = int(n.get("before", 30))
        now = time.time()
        groups = {}
        for e in self._news_wanted(n):
            if 0 < e["t"] - now <= before * 60 + 30:
                groups.setdefault(e["t"], []).append(e)
        for t, evs in sorted(groups.items()):
            left = t - now
            stage = "soon" if left <= 5 * 60 + 30 and before > 5 else "before"
            if (t, stage) in self._news_sent or (stage == "soon" and (t, "soon") in self._news_sent):
                continue
            if stage == "before" and (t, "soon") in self._news_sent:
                continue
            self._news_sent.add((t, stage))
            if stage == "soon":
                self._news_sent.add((t, "before"))
            mins = max(1, int(round(left / 60)))
            hhmm = datetime.fromtimestamp(t, VN).strftime("%H:%M")
            names = "; ".join((e["vi"] + " (" + e["title"] + ")" if e["vi"] else e["title"]) + " · " + e["country"] for e in evs)
            detail = "; ".join(e["title"] + ": dự báo " + (e["forecast"] or "—") + ", kỳ trước " + (e["previous"] or "—") for e in evs)
            self.push("XIKE: tin mạnh sau " + str(mins) + " phút (" + hhmm + " VN)",
                      names + ". " + detail + ". Giá vàng có thể nhảy mạnh: cân nhắc không vào lệnh mới, kiểm tra SL lệnh đang mở.",
                      5 if stage == "soon" else 4, "warning,newspaper")

    def _loop(self):
        while True:
            try:
                self.tick()
            except Exception as e:
                self.last_error = "lỗi luồng cảnh báo: " + str(e)[:160]
            time.sleep(2)

    def _ready(self):
        m = self.mt5
        a = m.account_info()
        t = m.terminal_info()
        return bool(a and a.login and t and t.connected)

    def tick(self):
        if time.time() - self._news_chk > 20:      # lịch tin không cần MT5
            self._news_chk = time.time()
            self._check_news()
        with self.lock:
            if not self._ready():
                return
        self._check_prices()
        self._check_positions()
        if time.time() - self._sig_at > 10:
            self._sig_at = time.time()
            self._check_signals()

    def _check_prices(self):
        with self.cfg_lock:
            alerts = list(self.cfg["price"])
        fired = []
        for p in alerts:
            with self.lock:
                tk = self.mt5.symbol_info_tick(p["symbol"])
            if tk is None or not tk.bid:
                continue
            bid = tk.bid
            if (p["dir"] == "up" and bid >= p["level"]) or (p["dir"] == "down" and bid <= p["level"]):
                arrow = "▲ lên" if p["dir"] == "up" else "▼ xuống"
                note = (" · " + p["note"]) if p.get("note") else ""
                if self.push("XIKE: " + p["symbol"] + " chạm " + _fmt(p["level"]),
                             "Giá " + arrow + " tới " + _fmt(bid) + note, 4, "bell"):
                    fired.append(p["id"])
        if fired:
            with self.cfg_lock:
                self.cfg["price"] = [p for p in self.cfg["price"] if p["id"] not in fired]
                self._save()

    def _check_positions(self):
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
        now = {p.ticket: {"symbol": p.symbol, "side": "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL",
                          "volume": p.volume, "price": p.price_open, "sl": p.sl, "tp": p.tp} for p in ps}
        if self._pos is None:         # lần đầu: chỉ ghi nhận, không báo lệnh cũ
            self._pos = now
            return
        with self.cfg_lock:
            on = self.cfg.get("positions", True)
        if on:
            for t, p in now.items():
                if t not in self._pos:
                    self.push("XIKE: mở lệnh " + p["side"] + " " + p["symbol"],
                              f"{p['volume']} lot giá {_fmt(p['price'])} · SL {_fmt(p['sl']) or '—'} · TP {_fmt(p['tp']) or '—'} · #{t}",
                              3, "chart_with_upwards_trend" if p["side"] == "BUY" else "chart_with_downwards_trend")
            for t, p in self._pos.items():
                if t not in now:
                    self._closed(t, p)
        self._pos = now

    def _closed(self, ticket, p):
        m = self.mt5
        with self.lock:
            deals = m.history_deals_get(position=ticket) or ()
        outs = [d for d in deals if d.entry in (m.DEAL_ENTRY_OUT, m.DEAL_ENTRY_INOUT, getattr(m, "DEAL_ENTRY_OUT_BY", -1))]
        net = sum(d.profit + d.swap + d.commission for d in deals)
        last = outs[-1] if outs else None
        reason = "đóng"
        if last is not None:
            if last.reason == getattr(m, "DEAL_REASON_SL", -1):
                reason = "chạm SL"
            elif last.reason == getattr(m, "DEAL_REASON_TP", -1):
                reason = "chạm TP"
            elif last.reason == getattr(m, "DEAL_REASON_SO", -1):
                reason = "bị cắt (stop out)"
        price = (" giá " + _fmt(last.price)) if last is not None else ""
        sign = "+" if net >= 0 else ""
        self.push("XIKE: " + p["side"] + " " + p["symbol"] + " " + reason + " · " + sign + f"{net:.2f}",
                  f"{p['volume']} lot vào {_fmt(p['price'])}{price} · #{ticket}",
                  4 if reason in ("chạm SL", "bị cắt (stop out)") else 3,
                  "moneybag" if net >= 0 else "small_red_triangle_down")

    def _check_signals(self):
        with self.cfg_lock:
            s = dict(self.cfg["signals"])
        if not s.get("on"):
            return
        want = {k for k in ("ema", "trix", "stoch") if s.get(k)}
        tf = s.get("tf", "M15")
        if not want or tf not in TF_SEC:
            return
        m = self.mt5
        for sym in self.symbols:
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 400)
            if rates is None or len(rates) < 120:
                continue
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            idx = len(bars) - 2                          # nến vừa đóng (nến cuối đang chạy)
            key = (sym, tf)
            if self._sig_bar.get(key) is None:          # lần đầu: không báo tín hiệu cũ
                self._sig_bar[key] = bars[idx][0]
                continue
            if bars[idx][0] == self._sig_bar[key]:
                continue
            self._sig_bar[key] = bars[idx][0]
            for txt in signals_at(bars, idx, want):
                up = "BUY" in txt.upper()
                self.push("XIKE " + tf + ": " + txt + " · " + sym,
                          "Nến " + tf + " vừa đóng giá " + _fmt(bars[idx][4]) + ". Chỉ là tín hiệu chỉ báo, tự kiểm tra trước khi vào lệnh.",
                          4, "green_circle" if up else "red_circle")


def _fmt(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return ""
    if not x:
        return ""
    return f"{x:.3f}".rstrip("0").rstrip(".")
