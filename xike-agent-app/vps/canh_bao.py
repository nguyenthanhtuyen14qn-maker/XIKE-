"""Cảnh báo về điện thoại cho XIKE Bridge (chế độ MT5).

Chạy một luồng nền trên VPS, kể cả khi app trên điện thoại đang tắt:
  - giá chạm mức đã đặt
  - tín hiệu chỉ báo trên nến vừa đóng: EMA 34/80 (BUY/SELL, BUY P/SELL P), TRIX 25/15, Stoch RSI PRO
  - lệnh mới mở, lệnh đóng (chạm SL, chạm TP, đóng tay)
  - lệnh đang chạy: giá sắp chạm TP, chỉ báo cho thấy giá có thể quay đầu (đảo chiều ngược lệnh)
  - tự dời SL (nếu bật): giá đi 1/2 quãng tới TP thì SL còn 1/2 khoảng cách ban đầu,
    đi 2/3 quãng thì SL lên khoá lãi 1/3 TP (các mức chỉnh được trong app, khung Đặt lệnh)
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


REV_WARN, REV_STRONG = 3, 5          # ngưỡng điểm: chú ý / mạnh


def reversal_scores(bars, side, idxs):
    """Điểm "giá có thể quay đầu NGƯỢC lệnh" ở các nến idxs (đã đóng). side: "BUY" | "SELL".
    Chấm theo trạng thái chỉ báo trên nến đó (không chỉ điểm cắt), mỗi dấu hiệu kèm lý do:
      giá đóng qua EMA 34 (1) · MACD qua signal (1) · TRIX qua đường tín hiệu (1)
      Stoch RSI quay đầu từ vùng quá mua/quá bán (1) · EMA 34 qua EMA 80 = xu hướng đã đảo (2)
      nến nhấn chìm (1) · nến rút râu dài tại đỉnh/đáy (1) · tín hiệu SELL P / BUY P ngược lệnh (1)
      giá đóng phá đáy/đỉnh 10 nến gần nhất (1)
    Giá chưa đóng qua EMA 34 thì không vượt ngưỡng báo (nhịp điều chỉnh bình thường trong xu hướng).
    Trả {idx: (điểm, [lý do])}."""
    o = [x[1] for x in bars]
    h = [x[2] for x in bars]
    l = [x[3] for x in bars]
    c = [x[4] for x in bars]
    buy = side == "BUY"
    e34, e80, mac = ema(c, 34), ema(c, 80), macd_line(c, 12, 26)
    sig = ema(mac, 9)
    tr, ts = trix_calc(c)
    k, d = stoch_rsi(c)
    zm = {}
    for i, txt in zone_marks(h, l, c, e34, e80, mac):
        zm.setdefault(i, []).append(txt)
    bad_p = ("SELL" if buy else "BUY") + " P"
    out = {}
    for idx in idxs:
        if idx < 6 or idx >= len(c):
            out[idx] = (0, [])
            continue
        score, why = 0, []

        def add(pts, txt):
            nonlocal score
            score += pts
            why.append(txt)

        def below(x, y):              # x "ngược lệnh" so với y: BUY thì x < y, SELL thì x > y
            return _fin(x) and _fin(y) and (x < y if buy else x > y)
        if below(e34[idx], e80[idx]):
            add(2, "EMA 34 " + ("nằm dưới" if buy else "nằm trên") + " EMA 80 (xu hướng đã đảo)")
        if below(c[idx], e34[idx]):
            add(1, "Giá đóng " + ("dưới" if buy else "trên") + " EMA 34")
        if below(mac[idx], sig[idx]):
            add(1, "MACD " + ("dưới" if buy else "trên") + " signal (động lượng " + ("giảm" if buy else "tăng") + ")")
        if below(tr[idx], ts[idx]):
            add(1, "TRIX " + ("dưới" if buy else "trên") + " đường tín hiệu")
        ks = [x for x in k[idx - 5:idx + 1] if _fin(x)]
        if ks and below(k[idx], d[idx]) and (max(ks) >= 80 if buy else min(ks) <= 20):
            add(1, "Stoch RSI quay " + ("xuống từ vùng quá mua" if buy else "lên từ vùng quá bán"))
        po, pc, co, cc = o[idx - 1], c[idx - 1], o[idx], c[idx]
        if buy and pc > po and cc < co and cc <= po and co >= pc:
            add(1, "Nến nhấn chìm giảm")
        if not buy and pc < po and cc > co and cc >= po and co <= pc:
            add(1, "Nến nhấn chìm tăng")
        rng, body = h[idx] - l[idx], abs(cc - co)
        if rng > 0:
            top, bot = h[idx] - max(co, cc), min(co, cc) - l[idx]
            w0 = max(0, idx - 9)
            if buy and top >= 2 * body and top >= 0.6 * rng and h[idx] >= max(h[w0:idx + 1]):
                add(1, "Nến rút râu dài phía trên tại đỉnh gần nhất")
            if not buy and bot >= 2 * body and bot >= 0.6 * rng and l[idx] <= min(l[w0:idx + 1]):
                add(1, "Nến rút râu dài phía dưới tại đáy gần nhất")
        if bad_p in zm.get(idx, []):
            add(1, "Tín hiệu " + bad_p + " ngược lệnh")
        w0 = max(0, idx - 10)
        if buy and c[idx] < min(l[w0:idx]):
            add(1, "Giá đóng phá đáy 10 nến gần nhất")
        if not buy and c[idx] > max(h[w0:idx]):
            add(1, "Giá đóng phá đỉnh 10 nến gần nhất")
        # Giá còn nằm đúng phía EMA 34 thì thường chỉ là nhịp điều chỉnh: hạ điểm dưới ngưỡng báo
        if not below(c[idx], e34[idx]) and score >= REV_WARN:
            score = REV_WARN - 1
        out[idx] = (score, why)
    return out


def reversal_at(bars, idx, side):
    return reversal_scores(bars, side, [idx])[idx]


def tp_progress(side, entry, tp, price):
    """Lệnh đã đi được bao nhiêu % quãng từ giá vào tới TP (None nếu không có TP)."""
    if not (tp and entry and price) or tp == entry:
        return None
    d = (price - entry) if side == "BUY" else (entry - price)
    return 100.0 * d / abs(tp - entry)


def _gap_text(sym, d):
    """Khoảng cách giá, kèm pip cho vàng (10 giá = 100 pip)."""
    d = abs(d)
    return _fmt(round(d, 3)) + " giá" + (f" ≈ {d * 10:.0f} pip" if "XAU" in sym.upper() else "")


def trail_plan(side, entry, tp, sl0, tc, digits=3):
    """Các bước tự dời SL của một lệnh. tc: cấu hình "trail".
    Bước 1: giá đi s1.at % quãng tới TP -> SL còn s1.sl % khoảng cách SL ban đầu (0 = hoà vốn).
    Bước 2: giá đi s2.at % quãng tới TP -> SL lên khoá lãi s2.lock % quãng TP.
    Trả [{"n", "at_pct", "at", "sl"}] (at = giá kích hoạt), rỗng nếu lệnh thiếu SL hoặc TP."""
    if not (entry and tp and sl0) or tp == entry:
        return []
    g = 1 if side == "BUY" else -1
    d_tp = abs(tp - entry)
    if g * (tp - entry) <= 0 or g * (entry - sl0) <= 0:     # TP sai phía, hoặc SL ban đầu đã ở hoà vốn / khoá lãi
        return [] if g * (tp - entry) <= 0 else _trail_s2(g, entry, d_tp, tc, digits)
    d_sl = abs(entry - sl0)
    out = []
    s1 = tc.get("s1") or {}
    if s1.get("on", True):
        out.append({"n": 1, "at_pct": float(s1.get("at", 50)), "at": round(entry + g * d_tp * float(s1.get("at", 50)) / 100, digits),
                    "sl": round(entry - g * d_sl * float(s1.get("sl", 50)) / 100, digits)})
    return out + _trail_s2(g, entry, d_tp, tc, digits)


def _trail_s2(g, entry, d_tp, tc, digits):
    s2 = tc.get("s2") or {}
    if not s2.get("on", True):
        return []
    return [{"n": 2, "at_pct": float(s2.get("at", 66.7)), "at": round(entry + g * d_tp * float(s2.get("at", 66.7)) / 100, digits),
             "sl": round(entry + g * d_tp * float(s2.get("lock", 33.3)) / 100, digits)}]


def sl_better(side, new, cur, point=0.001):
    """SL mới có an toàn hơn SL hiện tại không (BUY: cao hơn, SELL: thấp hơn). Không bao giờ nới SL."""
    if not cur:
        return True
    return new > cur + point / 2 if side == "BUY" else new < cur - point / 2


# ===== Cấu hình và gửi thông báo =====
TF_SEC = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}


def default_config():
    return {
        "topic": "xike-" + secrets.token_urlsafe(18).replace("_", "x").replace("-", "y"),
        "server": "https://ntfy.sh",
        "price": [],                                     # [{id, symbol, level, dir, note}]
        "signals": {"on": False, "tf": "M15", "ema": True, "trix": True, "stoch": True},
        "positions": True,                               # báo lệnh mở / đóng (SL, TP, tay)
        # theo dõi lệnh đang chạy: sắp chạm TP (đi được tp_pct %), có thể quay đầu (chỉ báo khung tf)
        "watch": {"on": True, "tp": True, "tp_pct": 80, "rev": True, "tf": "M15"},
        # tự dời SL (VPS sửa SL thật trên tài khoản): mặc định tắt, bật trong app (khung Đặt lệnh)
        "trail": {"on": False, "s1": {"on": True, "at": 50, "sl": 50}, "s2": {"on": True, "at": 66.7, "lock": 33.3}},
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
        self._watch_at = 0.0
        self._watch_bar = {}      # (symbol, tf) -> thời điểm nến đã phân tích
        self.watch = {}           # ticket -> {"tp_pct", "tp_sent", "warn": {...}, "last_warn": (bar, điểm)}
        self.trail_path = os.path.join(os.path.dirname(path), "tu_doi_sl.json")
        self._trail = {}          # ticket -> {"sl0": SL ban đầu, "try": lần thử gần nhất, "fail": bước đã báo lỗi}
        self.trail_view = {}      # ticket -> kế hoạch dời SL để app hiện
        try:
            with open(self.trail_path, encoding="utf-8") as f:
                self._trail = {int(k): {"sl0": float(v["sl0"])} for k, v in json.load(f).items()}
        except (OSError, ValueError, KeyError, TypeError):
            self._trail = {}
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
            tr = body.get("trail")
            if isinstance(tr, dict):
                c["trail"] = _trail_cfg(tr, c.get("trail") or default_config()["trail"])
            wt = body.get("watch")
            if isinstance(wt, dict):
                w = c.setdefault("watch", default_config()["watch"])
                for k in ("on", "tp", "rev"):
                    if k in wt:
                        w[k] = bool(wt[k])
                if "tp_pct" in wt:
                    w["tp_pct"] = max(50, min(95, int(wt["tp_pct"])))
                if wt.get("tf") in TF_SEC:
                    w["tf"] = wt["tf"]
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
        self._check_watch()
        self._check_trail()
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

    # ----- lệnh đang chạy: sắp chạm TP, có thể quay đầu -----
    def watch_info(self, ticket):
        """Phân tích gần nhất của một lệnh, để app hiện cạnh lệnh."""
        w = self.watch.get(ticket) or {}
        tv = self.trail_view.get(ticket)
        if not w and not tv:
            return None
        out = {"tp_pct": w.get("tp_pct")}
        warn = w.get("warn")
        if warn and time.time() - warn["t"] < 3 * TF_SEC.get(warn["tf"], 900) + 60:
            out["warn"] = warn
        if tv:
            out["trail"] = tv
        return out

    # ----- tự dời SL -----
    def _trail_save(self):
        tmp = self.trail_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({str(k): {"sl0": v["sl0"]} for k, v in self._trail.items()}, f)
            os.replace(tmp, self.trail_path)
        except OSError:
            pass

    def _sl0_of(self, p):
        """SL ban đầu của lệnh: SL ghi trong lệnh mở (lịch sử MT5), không có thì SL hiện tại."""
        m = self.mt5
        try:
            with self.lock:
                hist = m.history_orders_get(position=p.ticket) or ()
            first = sorted(hist, key=lambda o: (getattr(o, "time_setup_msc", 0) or getattr(o, "time_setup", 0)))
            if first and first[0].sl:
                return float(first[0].sl)
        except Exception:
            pass
        return float(p.sl or 0)

    def _check_trail(self):
        with self.cfg_lock:
            tc = json.loads(json.dumps(self.cfg.get("trail") or default_config()["trail"]))
        m = self.mt5
        with self.lock:
            ps = m.positions_get()
        if ps is None:                                   # MT5 lỗi: không xoá SL gốc đã lưu
            return
        live = {p.ticket for p in ps}
        gone = [t for t in self._trail if t not in live]
        for t in gone:
            self._trail.pop(t, None)
        for t in [t for t in self.trail_view if t not in live]:
            self.trail_view.pop(t, None)
        if not tc.get("on"):
            self.trail_view.clear()
            if gone:
                self._trail_save()
            return
        changed = bool(gone)
        for p in ps:
            side = "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL"
            rec = self._trail.get(p.ticket)
            if rec is None:
                if not p.sl:                             # chưa có SL: chưa có gì để dời
                    continue
                rec = self._trail[p.ticket] = {"sl0": self._sl0_of(p)}
                changed = True
            with self.lock:
                info = m.symbol_info(p.symbol)
            digits = getattr(info, "digits", 3) if info else 3
            point = getattr(info, "point", 0.001) if info else 0.001
            plan = trail_plan(side, p.price_open, p.tp, rec["sl0"], tc, digits)
            pct = tp_progress(side, p.price_open, p.tp, p.price_current)
            self.trail_view[p.ticket] = {"sl0": rec["sl0"], "steps": [dict(st, done=not sl_better(side, st["sl"], p.sl, point)) for st in plan]}
            if pct is None:
                continue
            due = [st for st in plan if pct >= st["at_pct"] and sl_better(side, st["sl"], p.sl, point)]
            if not due or time.time() - rec.get("fail_at", 0) < 30:   # MT5 vừa từ chối: 30 giây sau thử lại
                continue
            st = max(due, key=lambda x: x["n"])          # giá đã vượt cả 2 mức: lên thẳng bước 2
            self._trail_move(p, side, st, info, point)
        if changed:
            self._trail_save()

    def _trail_move(self, p, side, st, info, point):
        m = self.mt5
        stops = (getattr(info, "trade_stops_level", 0) or 0) * point if info else 0
        if (side == "BUY" and st["sl"] >= p.price_current - stops) or (side == "SELL" and st["sl"] <= p.price_current + stops):
            return                                       # giá đã lùi sát mức SL mới: chờ lần sau
        old_sl, tp = p.sl, p.tp
        with self.lock:
            r = m.order_send({"action": m.TRADE_ACTION_SLTP, "symbol": p.symbol, "position": p.ticket,
                              "sl": st["sl"], "tp": tp, "magic": 14014})
        rec = self._trail.get(p.ticket, {})
        what = ("bước 1: rủi ro còn " + _gap_text(p.symbol, p.price_open - st["sl"]) if st["n"] == 1
                else "bước 2: khoá lãi " + _gap_text(p.symbol, st["sl"] - p.price_open))
        if r is not None and r.retcode == m.TRADE_RETCODE_DONE:
            rec.pop("fail", None)
            rec.pop("fail_at", None)
            self.push("XIKE 🛡️ Đã dời SL " + side + " " + p.symbol,
                      f"SL {_fmt(old_sl) or '—'} → {_fmt(st['sl'])} ({what}). Giá {_fmt(p.price_current)} đã qua mốc {st['at_pct']:g}% quãng tới TP {_fmt(tp)}. · #{p.ticket}",
                      4, "shield")
            return
        rec["fail_at"] = time.time()
        if rec.get("fail") != st["n"]:                   # báo lỗi một lần cho mỗi bước, vẫn tự thử lại sau 30 giây
            rec["fail"] = st["n"]
            code = getattr(r, "retcode", "?")
            self.push("XIKE ⚠️ Chưa dời được SL " + side + " " + p.symbol,
                      f"Muốn dời SL {_fmt(old_sl) or '—'} → {_fmt(st['sl'])} ({what}) nhưng MT5 từ chối (mã {code} {getattr(r, 'comment', '') or ''}). "
                      "VPS sẽ tự thử lại; kiểm tra nút Algo Trading trên VPS hoặc tự dời SL trong app. · #" + str(p.ticket),
                      4, "warning")

    def _check_watch(self):
        with self.cfg_lock:
            wc = dict(self.cfg.get("watch") or default_config()["watch"])
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
        live = {p.ticket for p in ps}
        for t in [t for t in self.watch if t not in live]:
            self.watch.pop(t, None)                      # lệnh đã đóng
        if not ps or not wc.get("on"):
            return
        for p in ps:
            side = "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL"
            w = self.watch.setdefault(p.ticket, {})
            pct = tp_progress(side, p.price_open, p.tp, p.price_current)
            w["tp_pct"] = None if pct is None else round(pct)
            if pct is None or not wc.get("tp"):
                continue
            goal = float(wc.get("tp_pct", 80))
            if pct >= goal and w.get("tp_sent") != p.tp:
                w["tp_sent"] = p.tp
                self.push("XIKE 🎯 " + side + " " + p.symbol + " sắp chạm TP",
                          f"Đã đi {pct:.0f}% tới TP {_fmt(p.tp)} (còn {_gap_text(p.symbol, p.tp - p.price_current)}). "
                          f"Giá {_fmt(p.price_current)} · lãi {p.profit:+.2f}. "
                          + ("Gợi ý: dời SL lên khoá lãi hoặc chốt một phần nếu giá chững lại." if not _sl_locked(side, p) else
                             "SL đã khoá lãi: có thể để lệnh chạy tới TP.") + f" · #{p.ticket}",
                          4, "dart")
            elif pct < goal - 30 and w.get("tp_sent") == p.tp:
                w["tp_sent"] = None                      # giá lùi xa: lần sau chạm lại thì báo lại
        if wc.get("rev") and time.time() - self._watch_at > 10:
            self._watch_at = time.time()
            self._check_reversal(ps, wc.get("tf", "M15"))

    def _check_reversal(self, ps, tf):
        if tf not in TF_SEC:
            return
        m = self.mt5
        by_sym = {}
        for p in ps:
            by_sym.setdefault(p.symbol, []).append(p)
        for sym, plist in by_sym.items():
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 300)
            if rates is None or len(rates) < 120:
                continue
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            idx = len(bars) - 2                          # nến vừa đóng
            key = (sym, tf)
            if self._watch_bar.get(key) == bars[idx][0]:
                continue
            first = key not in self._watch_bar
            self._watch_bar[key] = bars[idx][0]
            for p in plist:
                side = "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL"
                if p.time > bars[idx][0] + TF_SEC[tf]:   # lệnh mở sau khi nến này đóng: chưa xét
                    continue
                sc = reversal_scores(bars, side, [idx - 1, idx])
                score, why = sc[idx]
                prev = sc[idx - 1][0]
                w = self.watch.setdefault(p.ticket, {})
                if score < REV_WARN:
                    w["warn"] = None
                    continue
                level = "mạnh" if score >= REV_STRONG else "chú ý"
                warn = {"id": f"{p.ticket}-{bars[idx][0]}", "t": time.time(), "bar": bars[idx][0], "tf": tf,
                        "score": score, "level": level, "reasons": why, "price": bars[idx][4]}
                w["warn"] = warn
                # chỉ báo khi điểm vừa vượt ngưỡng (chú ý → mạnh cũng báo), không báo lặp mỗi nến
                crossed = (prev < REV_WARN) or (score >= REV_STRONG > prev)
                last = w.get("last_warn")
                n_bars = (bars[idx][0] - last[0]) / TF_SEC[tf] if last else 99
                if first or not crossed or (n_bars < 3 and score <= last[1]):
                    continue
                w["last_warn"] = (bars[idx][0], score)
                if p.profit >= 0:
                    tip = ("SL đã khoá lãi, theo dõi thêm." if _sl_locked(side, p) else
                           f"Gợi ý: dời SL về hoà vốn {_fmt(p.price_open)} hoặc chốt một phần.")
                else:
                    tip = f"Lệnh đang lỗ: giữ đúng SL {_fmt(p.sl) or '—'}, không dời SL xa thêm; cân nhắc đóng sớm nếu nến sau xác nhận."
                self.push("XIKE ⚠️ " + side + " " + sym + " có thể quay đầu (" + tf + ", " + level + ")",
                          "Dấu hiệu: " + "; ".join(why) + f". Giá {_fmt(bars[idx][4])} · lãi {p.profit:+.2f}. " + tip
                          + " Mở app bấm 🤖 AI để phân tích kỹ. · #" + str(p.ticket),
                          5 if score >= REV_STRONG else 4, "warning")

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


def _trail_cfg(tr, cur):
    """Kiểm tra cấu hình tự dời SL gửi từ app. Lỗi thì báo ValueError (tiếng Việt)."""
    out = json.loads(json.dumps(cur))
    if "on" in tr:
        out["on"] = bool(tr["on"])
    for k, keys in (("s1", ("at", "sl")), ("s2", ("at", "lock"))):
        src = tr.get(k)
        if not isinstance(src, dict):
            continue
        if "on" in src:
            out[k]["on"] = bool(src["on"])
        for x in keys:
            if x in src:
                out[k][x] = round(float(src[x]), 1)
    s1, s2 = out["s1"], out["s2"]
    if s1["on"] and not (10 <= s1["at"] <= 95):
        raise ValueError("Bước 1: mức kích hoạt phải từ 10% tới 95% quãng TP")
    if s1["on"] and not (0 <= s1["sl"] <= 90):
        raise ValueError("Bước 1: SL còn lại phải từ 0% (hoà vốn) tới 90% khoảng SL ban đầu")
    if s2["on"] and not (10 <= s2["at"] <= 99):
        raise ValueError("Bước 2: mức kích hoạt phải từ 10% tới 99% quãng TP")
    if s2["on"] and not (0 <= s2["lock"] <= s2["at"] - 10):
        raise ValueError("Bước 2: mức khoá lãi phải thấp hơn mức kích hoạt ít nhất 10% (để SL không sát giá)")
    if s1["on"] and s2["on"] and s2["at"] <= s1["at"]:
        raise ValueError("Bước 2 phải kích hoạt xa hơn bước 1")
    return out


def _sl_locked(side, p):
    """SL đã ở hoà vốn hoặc khoá lãi chưa."""
    if not p.sl:
        return False
    return p.sl >= p.price_open if side == "BUY" else p.sl <= p.price_open


def _fmt(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return ""
    if not x:
        return ""
    return f"{x:.3f}".rstrip("0").rstrip(".")
