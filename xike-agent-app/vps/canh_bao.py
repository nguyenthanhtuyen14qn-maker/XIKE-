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
import glob
import json
import math
import os
import queue
import re
import secrets
import smtplib
import ssl
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import bao_cao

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


MACD_PCT_N = 200


def macd_power(hist, i, n=MACD_PCT_N):
    """Sức mạnh xu hướng theo cột MACD (hist = MACD − đường tín hiệu), giống macdPower trong app.
    pct: cột ở nến i cao hơn hoặc bằng bao nhiêu % số cột (so độ cao, không kể màu) trong n nến gần nhất.
    grow 1 = cột cao dần, -1 = thấp dần, 0 = vừa cắt / bằng cột trước; run = số nến liền cao dần / thấp dần;
    age = số nến MACD đã ở phía này. Trả None nếu chưa đủ 20 cột."""
    if i < 1 or i >= len(hist) or not _fin(hist[i]):
        return None
    h = hist[i]
    a = abs(h)
    d = 1 if h > 0 else -1
    tot = le = 0
    for j in range(max(0, i - n + 1), i + 1):
        v = hist[j]
        if not _fin(v):
            continue
        tot += 1
        if abs(v) <= a:
            le += 1
    if tot < 20:
        return None
    pct = int(math.floor(100 * le / tot + 0.5))
    age = 1
    while i - age >= 0 and _fin(hist[i - age]) and (1 if hist[i - age] > 0 else -1) == d:
        age += 1
    grow = run = 0
    if age > 1:
        p = abs(hist[i - 1])
        grow = 1 if a > p else -1 if a < p else 0
        if grow:
            run = 1
            while run < age - 1:
                x, y = abs(hist[i - run]), abs(hist[i - run - 1])
                if (x > y) if grow > 0 else (x < y):
                    run += 1
                else:
                    break
    # So với các cột trước trong cùng đợt và đợt ngay trước (giống macdPower trong app)
    peak, peak_ago = a, 0
    for k in range(1, age):
        x = abs(hist[i - k])
        if x > peak:
            peak, peak_ago = x, k
    of_peak = int(round(a / peak * 100)) if peak > 0 else 100
    prev_shrink = 0
    j0 = i - age
    if j0 >= 1 and _fin(hist[j0]):
        pd = 1 if hist[j0] > 0 else -1
        while (j0 - prev_shrink - 1 >= 0 and _fin(hist[j0 - prev_shrink - 1]) and (1 if hist[j0 - prev_shrink - 1] > 0 else -1) == pd
               and abs(hist[j0 - prev_shrink]) < abs(hist[j0 - prev_shrink - 1])):
            prev_shrink += 1
    return {"pct": pct, "dir": d, "grow": grow, "run": run, "age": age, "peak_ago": peak_ago, "of_peak": of_peak, "prev_shrink": prev_shrink}


def macd_force(w):
    """Lực mua / bán so với các cột MACD trước (giống macdForce trong app): mạnh lên, yếu đi, vừa bắt đầu.
    Trả {state: up / down / new / flat, tag, text} hoặc None."""
    if not w:
        return None
    s, o = ("mua", "bán") if w["dir"] > 0 else ("bán", "mua")
    hi, lo = ("cao", "thấp") if w["dir"] > 0 else ("sâu", "nông")
    if w["age"] == 1:
        return {"state": "new", "tag": "Lực " + s + " vừa bắt đầu",
                "text": "MACD vừa cắt " + ("lên" if w["dir"] > 0 else "xuống") + " đường tín hiệu"
                        + (", trước đó lực " + o + " yếu dần " + str(w.get("prev_shrink", 0)) + " nến liền" if w.get("prev_shrink", 0) >= 2 else "")}
    if w["grow"] > 0:
        return {"state": "up", "tag": "Lực " + s + " đang mạnh lên",
                "text": ("cột " + hi + " dần " + str(w["run"]) + " nến liền" if w["run"] > 1 else "cột " + hi + " hơn cột trước")
                        + (", mạnh nhất từ đầu đợt " + s + " (" + str(w["age"]) + " nến)" if w.get("peak_ago", 0) == 0 else
                           ", bằng " + str(w.get("of_peak", 100)) + "% cột mạnh nhất của đợt (" + str(w.get("peak_ago", 0)) + " nến trước)")}
    if w["grow"] < 0:
        return {"state": "down", "tag": "Lực " + s + " đang yếu đi",
                "text": ("cột " + lo + " dần " + str(w["run"]) + " nến liền" if w["run"] > 1 else "cột " + lo + " hơn cột trước")
                        + ", còn " + str(w.get("of_peak", 100)) + "% so với cột mạnh nhất của đợt (" + str(w.get("peak_ago", 0)) + " nến trước)"
                        + (": coi chừng MACD cắt ngược" if w["run"] >= 3 else "")}
    return {"state": "flat", "tag": "Lực " + s + " giữ nguyên", "text": "cột bằng cột trước"}


def sr_state(k):
    """Trạng thái Stoch RSI K từng nến theo luật của bạn, tính lần lượt từ nến đầu (giống srState trong app):
     2 = K từ 80 trở lên: lực mua mạnh
    -1 = đã lên từ 80 rồi xuống dưới 80: đang bán (giữ tới khi K lại từ 80 hoặc tới 20)
    -2 = K tới 20 trở xuống: lực bán mạnh
    -3 = từ dưới 20 đã lên nhưng chưa qua 50: chưa phải đang mua
     1 = từ dưới 20 lên qua 50: đang mua (giữ tới khi K lại tới 20 hoặc từ 80)
     0 = chưa đủ nến để biết
    Với Kết quả: dấu âm chặn MUA, dấu dương chặn BÁN; 2 / -2 cùng chiều MACD là MUA MẠNH / BÁN MẠNH."""
    out, cur = [0] * len(k), 0
    for j, x in enumerate(k):
        if _fin(x):
            if x >= 80:
                cur = 2
            elif x <= 20:
                cur = -2
            elif cur == 2:
                cur = -1
            elif cur in (-2, -3):
                cur = 1 if x > 50 else -3
        out[j] = cur
    return out


def sr_run(st, i):
    r = 1
    while i - r >= 0 and st[i - r] == st[i]:
        r += 1
    return r


SR_WORD = {2: "mua mạnh", 1: "đang mua", 0: "chưa rõ", -1: "đang bán", -2: "bán mạnh", -3: "chưa qua 50"}


def sr_text(c, run):
    v = run == 1
    if c == 2:
        return ("vừa vượt lên trên 80" if v else "trên 80 được " + str(run) + " nến") + ": lực mua mạnh"
    if c == -2:
        return ("vừa xuống dưới 20" if v else "dưới 20 được " + str(run) + " nến") + ": lực bán mạnh"
    if c == -1:
        return ("từ trên 80 vừa xuống dưới 80" if v else "từ trên 80 xuống dưới 80 được " + str(run) + " nến") + ": đang bán"
    if c == 1:
        return ("từ dưới 20 vừa lên qua 50" if v else "từ dưới 20 lên qua 50 được " + str(run) + " nến") + ": đang mua"
    if c == -3:
        return "từ dưới 20 đã lên nhưng chưa qua 50: chưa phải đang mua"
    return "chưa đủ nến để biết"


def pow_word(p):
    return "mạnh" if p >= 70 else "vừa" if p >= 40 else "yếu"


def pow_text(w):
    if not w:
        return ""
    f = macd_force(w)
    return (("tăng " if w["dir"] > 0 else "giảm ") + str(w["pct"]) + "% (" + pow_word(w["pct"]) + ")"
            + (" · " + f["tag"].lower() + ": " + f["text"] if f else ""))


def grow_text(w):
    hi = "cao" if w["grow"] > 0 else "thấp"
    return ("cột " + hi + " dần " + str(w["run"]) + " nến liền") if w["run"] > 1 else ("cột " + hi + " hơn cột trước")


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


def sl_effect(side, entry, sl, sym=""):
    """Giá chạm SL thì lệnh còn gì: "khoá lãi X giá", "hoà vốn" hay "vẫn lỗ X giá" (chưa gồm phí, swap, trượt giá)."""
    d = (sl - entry) if side == "BUY" else (entry - sl)
    if abs(d) < abs(entry) * 1e-6:
        return "hoà vốn"
    return ("khoá lãi " if d > 0 else "vẫn lỗ ") + _gap_text(sym, d)


def be_note(side, entry, cur, sl, sym=""):
    """Giá hoà vốn của một lệnh đang mở, kèm vùng SL khoá được lãi: để AI không phải tự suy ra."""
    buy = side == "BUY"
    gain = (cur - entry) if buy else (entry - cur)
    out = "hoà vốn " + _fmt(entry) + " · SL phải " + ("CAO" if buy else "THẤP") + " HƠN " + _fmt(entry) + " mới khoá lãi"
    if gain > 0:
        lo, hi = sorted((entry, cur))
        out += " (đang lời " + _gap_text(sym, gain) + ": vùng SL khoá lãi " + _fmt(lo) + " – " + _fmt(hi) + ")"
    else:
        out += " (lệnh đang lỗ " + _gap_text(sym, gain) + ": lúc này dời SL chưa khoá lãi được)"
    return out + " · " + ("chạm SL hiện tại " + _fmt(sl) + ": " + sl_effect(side, entry, sl, sym) if sl else "KHÔNG CÓ SL")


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
# Đồng thuận nhiều khung: 2 khung lớn hơn của mỗi khung (giống app)
HTF2 = {"M1": ("M5", "M15"), "M5": ("M15", "H1"), "M15": ("H1", "H4"), "M30": ("H1", "H4"), "H1": ("H4", "D1"), "H4": ("D1",)}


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
        "news": {"on": True, "before": 30, "impact": "High", "currency": "USD", "actual": True},   # tin kinh tế mạnh; actual: báo số liệu khi tin ra
        "health": {"on": True},                          # báo khi MT5 mất kết nối, tắt Algo Trading, giá đứng yên...
        # báo khi Kết quả XIKE (giống bảng Chỉ báo XIKE trong app) vừa đổi sang MUA / BÁN trên nến vừa đóng
        "verdict": {"on": False, "tf": "M30", "block": True, "news": True, "rule": 3},
        # ⚡ cảnh báo đặc biệt khi các chỉ báo cùng chiều trên nến vừa đóng: MACD + Stoch RSI (bậc 2), thêm TRIX hoặc EMA 34/80 (bậc 3),
        # cả 4 (bậc 4). min: báo từ bậc này trở lên. Mỗi đợt cùng chiều chỉ báo khi lên bậc cao hơn.
        "combo": {"on": True, "tf": "M30", "min": 2},
        # 🔺🔻 thông báo đặc biệt khi giá chạm dải trên / dải dưới BOLL 20/2: báo ngay lúc chạm (nến đang chạy), mỗi đợt chạm một lần. Chỉ khung M30 (BOLL_TF)
        "boll": {"on": True, "tf": "M30"},
        # 📉 lực mua / lực bán theo cột MACD đang yếu đi (cột thấp dần) và tụt về pct % trở xuống: báo một lần mỗi đợt MACD
        # ema: bỏ qua khi EMA 34 và EMA 80 đi sát nhau (cách nhau dưới ema × ATR, giá đi ngang); 0 = không lọc; atr: chu kỳ ATR
        # zone: không BUY khi cả cây nến nằm trên vùng EMA 34–80, không SELL khi cả cây nến nằm dưới vùng
        # trend: nến nằm trong vùng EMA 34–80 thì không SELL khi EMA 34 trên EMA 80, không BUY khi EMA 80 trên EMA 34
        # pct_buy: lực MUA yếu về ≤ % này → SELL; pct_sell: lực BÁN yếu về ≤ % này → BUY (pct: mức chung của bản cũ)
        "mweak": {"on": True, "tf": "M30", "pct": 46, "pct_buy": 46, "pct_sell": 46, "ema": 0.5, "atr": 14, "zone": True, "trend": True},
        # cuối tuần: off = tắt, remind = nhắc trước 60 và 15 phút, close = nhắc và tự đóng lệnh trước close_min phút
        "weekend": {"mode": "remind", "close_min": 10, "orders": False},
        # 📊 báo cáo tuần (bao_cao.py): day 5 = thứ Bảy, 6 = Chủ nhật; hour = giờ VN
        "report": {"on": True, "day": 5, "hour": 6, "rv": 2},   # mặc định 6:00 sáng thứ Bảy (sau khi thị trường đóng cửa tuần)
        # gửi thêm qua Gmail: level all = mọi thông báo, high = chỉ tin quan trọng (mức 4, 5). Mật khẩu ứng dụng lưu riêng.
        "email": {"on": False, "from": "", "to": "", "level": "all"},
    }


# ===== Gửi thư qua Gmail (mật khẩu ứng dụng) =====
SMTP_HOST = os.environ.get("XIKE_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("XIKE_SMTP_PORT", "465"))
SMTP_PLAIN = os.environ.get("XIKE_SMTP_PLAIN") == "1"         # chỉ để thử trên máy: máy chủ thư không TLS
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}")


def send_mail(sender, password, to, subject, body, timeout=30):
    """Gửi một thư. Lỗi thì ném ValueError có lời giải thích tiếng Việt."""
    msg = EmailMessage()
    msg["Subject"] = subject[:200]
    msg["From"] = "XIKE <" + sender + ">"
    msg["To"] = ", ".join(to)
    msg.set_content(body + "\n\n— XIKE Bridge trên VPS")
    try:
        if SMTP_PLAIN:
            srv = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=timeout)
        else:
            srv = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=timeout, context=ssl.create_default_context())
        with srv:
            srv.login(sender, password)
            srv.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("Gmail từ chối đăng nhập: kiểm tra địa chỉ Gmail và mật khẩu ứng dụng 16 chữ "
                         "(không phải mật khẩu đăng nhập Gmail; phải bật Xác minh 2 bước mới tạo được).")
    except (OSError, smtplib.SMTPException) as e:
        if isinstance(e, (TimeoutError, ConnectionError)) or "timed out" in str(e):
            raise ValueError("VPS không kết nối được " + SMTP_HOST + " cổng " + str(SMTP_PORT) +
                             ": nhà cung cấp VPS có thể chặn gửi thư.")
        raise ValueError("Gửi thư lỗi: " + str(e)[:200])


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


# ===== Số liệu thực tế khi tin ra (lịch ForexFactory miễn phí không có, lấy từ lịch kinh tế TradingView) =====
ACT_URL = os.environ.get("XIKE_ACTUAL_URL", "https://economic-calendar.tradingview.com/events")
CUR_CC = {"USD": "US", "EUR": "EU", "GBP": "GB", "JPY": "JP", "AUD": "AU", "NZD": "NZ", "CAD": "CA", "CHF": "CH", "CNY": "CN"}
_MULT = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
_TOK_ALIAS = {"m/m": "mom", "y/y": "yoy", "q/q": "qoq", "mm": "mom", "yy": "yoy", "qq": "qoq", "cpi": "inflation", "nonfarm": "payrolls", "non-farm": "payrolls",
              "employment": "payrolls", "jobless": "unemployment", "fomc": "fed", "federal": "fed"}
_TOK_SKIP = {"the", "of", "s", "a", "us", "and", "change", "index", "final", "prelim", "flash", "sa", "nsa", "adv", "advance",
             "rate", "growth", "decision", "funds", "initial"}
_PERIODS = {"mom", "yoy", "qoq"}


def num_of(v, scale=""):
    """'0.3%' / '180K' / '-1.2B' / 0.3 -> số đã nhân đơn vị K, M, B (None nếu không có số)."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        x = float(v)
        return x * _MULT.get(str(scale or "").upper()[:1], 1.0) if math.isfinite(x) else None
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    if not m:
        return None
    suf = str(v)[m.end():].strip().upper()[:1]
    return float(m.group(0)) * _MULT.get(suf, 1.0)


# Tên dài (mã lịch MT5 kiểu "producer-price-index-ex-food-energy-mm", tên TradingView) -> tên ngắn như ForexFactory,
# để PPI và PPI lõi (cùng số kỳ trước) không bị ghép tráo số cho nhau
_TOK_PHRASES = [(re.compile(a), b) for a, b in (
    (r"\bproducer price index\b", "ppi"), (r"\bconsumer price index\b", "cpi"),
    (r"\bpersonal consumption expenditures?\b", "pce"), (r"\bgross domestic product\b", "gdp"),
    (r"\bpurchasing managers?(?: index)?\b", "pmi"),
    (r"\b(?:ex|excluding|excl) food,? (?:and |& )?energy\b", "core"), (r"\b(?:ex|excluding|excl) autos?\b", "core"))]


def _news_toks(title):
    out = set()
    t = re.sub(r"\s+", " ", title.lower())
    for rx, to in _TOK_PHRASES:
        t = rx.sub(to, t)
    for w in re.findall(r"[a-z]+(?:[/-][a-z]+)?", t):
        w = _TOK_ALIAS.get(w, w)
        if w not in _TOK_SKIP:
            out.add(w)
    return out


def _fmt_like(raw, sample, tv):
    """Viết số thực tế theo kiểu của ForexFactory (cùng đơn vị %, K, B và số chữ số lẻ với dự báo / kỳ trước)."""
    m = re.search(r"-?\d+(?:\.(\d+))?\s*([%KMBT]?)", sample or "")
    if m:
        dec, suf = len(m.group(1) or ""), m.group(2)
        val = tv["v"] if suf == "%" or not suf else raw / _MULT[suf]
        if suf == "" and tv["unit"] == "%":
            suf = "%"
        return ("%." + str(dec) + "f") % val + suf
    s = ("%.3f" % tv["v"]).rstrip("0").rstrip(".")
    return s + (tv["scale"] if tv["scale"] in _MULT else "") + ("%" if tv["unit"] == "%" else "")


def parse_tv_cal(raw):
    """JSON lịch TradingView -> [{t, cur, title, v, raw, scale, unit, f, p}] chỉ các tin đã có số thực tế."""
    res = raw.get("result") if isinstance(raw, dict) else raw
    out = []
    for e in res if isinstance(res, list) else []:
        try:
            if e.get("actual") is None or e.get("actual") == "":
                continue
            t = int(datetime.fromisoformat(str(e["date"]).replace("Z", "+00:00")).timestamp())
            v = float(e["actual"])
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        scale = str(e.get("scale") or "")
        out.append({"t": t, "cur": str(e.get("currency") or "").upper(), "title": str(e.get("title") or e.get("indicator") or ""),
                    "v": v, "raw": num_of(v, scale), "scale": scale, "unit": str(e.get("unit") or ""),
                    "f": num_of(e.get("forecast"), scale), "p": num_of(e.get("previous"), scale)})
    return out


def _same(a, b):
    return a is not None and b is not None and abs(a - b) <= max(1e-9, 0.006 * max(abs(a), abs(b)))


def gold_hint(title, actual, forecast, previous, cur):
    """So số thực tế với dự báo (không có thì với kỳ trước). Trả (so, vàng): so = 'hi' / 'lo' / 'eq' / '';
    vàng = -1 (thường bất lợi cho vàng), 1 (thường có lợi), 0 (không rõ). Chỉ đoán cho tin USD:
    số cao hơn thường làm USD mạnh lên → vàng giảm; riêng thất nghiệp / đơn trợ cấp thì ngược lại."""
    a = num_of(actual)
    base = num_of(forecast)
    if base is None:
        base = num_of(previous)
    if a is None or base is None:
        return "", 0
    cmp_ = "eq" if _same(a, base) else ("hi" if a > base else "lo")
    if cmp_ == "eq" or cur != "USD":
        return cmp_, 0
    inverse = any(k in title.lower() for k in ("unemployment", "jobless", "claims"))
    usd_up = (cmp_ == "hi") != inverse
    return cmp_, (-1 if usd_up else 1)


def act_note(e):
    """'cao hơn dự báo → thường làm USD mạnh lên, vàng dễ giảm' (rỗng nếu không so được)."""
    vs = e.get("act_vs") or ""
    if not vs:
        return ""
    ref = "dự báo" if e.get("forecast") else "kỳ trước"
    s = {"hi": "cao hơn ", "lo": "thấp hơn ", "eq": "đúng "}[vs] + ref
    g = e.get("gold", 0)
    if g < 0:
        s += " → thường làm USD mạnh lên, vàng dễ giảm"
    elif g > 0:
        s += " → thường làm USD yếu đi, vàng dễ tăng"
    return s


def act_line(e):
    """Một câu cho thông báo: 'Core CPI m/m: thực tế 0.4% (dự báo 0.3%, kỳ trước 0.3%): cao hơn dự báo → ...'."""
    s = e["title"] + " · " + e.get("country", "") + ": thực tế " + e.get("actual", "—") + " (dự báo " + (e.get("forecast") or "—") + \
        ", kỳ trước " + (e.get("previous") or "—") + ")"
    note = act_note(e)
    return s + (": " + note if note else "") + "."


def _variants(tv):
    """Một tin lịch có thể có 2 cách hiểu đơn vị (lịch MT5: số đã nhân K/M/B hay chưa): thử cả hai."""
    yield tv, 0.0
    if tv.get("alt"):
        yield dict(tv, **tv["alt"]), 0.1           # cách hiểu phụ: trừ nhẹ để hoà thì lấy cách chính


def src_note(e):
    """' (Nguồn: lịch MT5, có số sau 4 giây.)' cho thông báo."""
    name = {"MT5": "lịch MT5", "TV": "lịch TradingView"}.get(e.get("src", ""), "")
    if not name:
        return ""
    d = int(e.get("act_at", 0)) - int(e["t"])
    return " (Nguồn: " + name + (", có số sau " + str(max(0, d)) + " giây" if 0 <= d < 900 or -60 < d < 0 else "") + ".)"


def merge_actuals(events, tv_list, src="TV", now=None):
    """Ghép số thực tế (lịch MT5 hoặc TradingView) vào tin ForexFactory: cùng giờ (±2 phút), cùng đồng tiền,
    giống tên / dự báo / kỳ trước. Sửa trực tiếp events, trả danh sách tin vừa có số thực tế."""
    now = time.time() if now is None else now
    used, got = set(), []
    for e in events:
        if e.get("actual") or not (e.get("forecast") or e.get("previous")):
            continue
        toks, ef, ep = _news_toks(e["title"]), num_of(e.get("forecast")), num_of(e.get("previous"))
        per = toks & _PERIODS
        best, bs = None, 0.0
        for i, tv0 in enumerate(tv_list):
            if tv0.get("v") is None or tv0.get("key", i) in used or abs(tv0["t"] - e["t"]) > 120 or tv0["cur"] != e.get("country"):
                continue
            tt = _news_toks(tv0["title"])
            tper = tt & _PERIODS
            if per and tper and not (per & tper):
                continue                       # tháng / năm / quý khác nhau: không phải cùng một tin
            a, b = toks - _PERIODS, tt - _PERIODS
            name = 2.0 * len(a & b) / max(1, len(a)) - 0.5 * len(b - a) / max(1, len(b))   # tên giống; chữ thừa bị trừ nhẹ
            for tv, pen in _variants(tv0):
                sc = 3.0 * (_same(ep, tv["p"]) or _same(ep, tv.get("p2"))) + 2.0 * _same(ef, tv["f"]) + name - pen
                if sc > bs:
                    best, bs = (i, tv), sc
        if best is None or bs < 2.0:
            continue
        i, tv = best
        used.add(tv.get("key", i))
        e["actual"] = _fmt_like(tv["raw"], e.get("forecast") or e.get("previous"), tv)
        e["act_vs"], e["gold"] = gold_hint(e["title"], e["actual"], e.get("forecast"), e.get("previous"), e.get("country", ""))
        e["src"], e["act_at"] = src, int(now)
        got.append(e)
    return got


# ===== Lịch kinh tế có sẵn trong MT5 (dịch vụ XikeLich ghi file xike_lich.json mỗi khi có số mới, thường vài giây sau giờ ra tin) =====
MT5_MULT = {"CALENDAR_MULTIPLIER_THOUSANDS": "K", "CALENDAR_MULTIPLIER_MILLIONS": "M",
            "CALENDAR_MULTIPLIER_BILLIONS": "B", "CALENDAR_MULTIPLIER_TRILLIONS": "T"}


def find_cal_file():
    """File chung của MT5: %APPDATA%\\MetaQuotes\\Terminal\\Common\\Files\\xike_lich.json (lấy file mới nhất nếu có nhiều)."""
    p = os.environ.get("XIKE_MT5_CAL", "")
    if p:
        return p if os.path.exists(p) else None
    c = []
    if os.environ.get("APPDATA"):
        c.append(os.path.join(os.environ["APPDATA"], "MetaQuotes", "Terminal", "Common", "Files", "xike_lich.json"))
    c += glob.glob(r"C:\Users\*\AppData\Roaming\MetaQuotes\Terminal\Common\Files\xike_lich.json")
    c = [x for x in c if os.path.exists(x)]
    return max(c, key=os.path.getmtime) if c else None


def parse_mt5_cal(raw):
    """JSON của XikeLich -> [{t, cur, title, v, raw, scale, unit, f, p, p2, key, alt}] (v = None nếu chưa có số thực tế).
    Không rõ lịch MT5 lưu 256 (đơn vị K) hay 256000, nên có thêm cách hiểu phụ 'alt' (không nhân đơn vị)."""
    out = []
    for e in (raw.get("events") if isinstance(raw, dict) else None) or []:
        try:
            t = int(e["t"])
            a, f, p, rp = (None if e.get(k) is None else float(e[k]) for k in ("a", "f", "p", "rp"))
        except (KeyError, ValueError, TypeError):
            continue
        scale = MT5_MULT.get(str(e.get("mult", "")), "")
        unit = "%" if str(e.get("unit", "")).endswith("PERCENT") else ""
        code = str(e.get("code") or "")
        out.append({"t": t, "cur": str(e.get("cur", "")).upper(), "title": code.replace("-", " ") if code else str(e.get("name", "")),
                    "v": a, "raw": num_of(a, scale), "scale": scale, "unit": unit,
                    "f": num_of(f, scale), "p": num_of(p, scale), "p2": num_of(rp, scale), "key": e.get("id", len(out)),
                    "alt": {"raw": a, "scale": "", "f": f, "p": p, "p2": rp} if scale else None})
    return out


def cal_shift(cal, news):
    """Lịch MT5 ghi theo giờ máy chủ sàn; XikeLich đã đổi về UTC. Phòng khi đổi sai: thử lệch 0, ±15 phút ... ±14 giờ,
    đếm số tin có cùng đồng tiền + cùng số kỳ trước, lệch nào khớp nhiều hơn hẳn lệch 0 thì dùng lệch đó."""
    ff = {}
    for e in news:
        pv = num_of(e.get("previous"))
        if pv is not None:
            ff.setdefault(e.get("country"), []).append((e["t"], pv))
    cnt = {}
    for c in cal:
        ps = [x for x in (c.get("p"), c.get("p2"), (c.get("alt") or {}).get("p"), (c.get("alt") or {}).get("p2")) if x is not None]
        seen = set()
        for t, pv in ff.get(c["cur"], ()):
            d = t - c["t"]
            r = int(round(d / 900.0)) * 900
            if abs(r) > 14 * 3600 or abs(d - r) > 120 or r in seen or not any(_same(pv, x) for x in ps):
                continue
            seen.add(r)
            cnt[r] = cnt.get(r, 0) + 1
    if not cnt:
        return 0
    r, n = max(cnt.items(), key=lambda kv: (kv[1], -abs(kv[0])))
    return r if r and n >= 3 and n >= 2 * cnt.get(0, 0) + 1 else 0


# ===== Giờ thị trường vàng (giờ New York, tự tính giờ mùa hè Mỹ; chưa tính ngày lễ) =====
def _nth_sunday(y, m, n):
    first = datetime(y, m, 1).weekday()            # thứ Hai = 0 ... Chủ nhật = 6
    return 1 + (6 - first) % 7 + 7 * (n - 1)


def ny_offset(ts):
    """Giờ New York lệch UTC (giây): -4 giờ từ 2:00 Chủ nhật thứ hai của tháng 3 tới 2:00 Chủ nhật đầu tháng 11, còn lại -5 giờ."""
    t = datetime.fromtimestamp(ts, timezone.utc)
    y = t.year
    start = datetime(y, 3, _nth_sunday(y, 3, 2), 7, tzinfo=timezone.utc)
    end = datetime(y, 11, _nth_sunday(y, 11, 1), 6, tzinfo=timezone.utc)
    return -4 * 3600 if start <= t < end else -5 * 3600


def ny_clock(ts):
    """Giờ New York dạng datetime (ghi trong múi UTC cho dễ tính)."""
    return datetime.fromtimestamp(ts + ny_offset(ts), timezone.utc)


def gold_open(ts):
    """Vàng giao dịch từ 18:00 Chủ nhật tới 17:00 thứ Sáu (giờ New York), nghỉ 17:00–18:00 mỗi ngày."""
    n = ny_clock(ts)
    wd, h = n.weekday(), n.hour
    if wd == 5:
        return False
    if wd == 6:
        return h >= 18
    if wd == 4:
        return h < 17
    return h != 17


def week_close(ts):
    """Lúc thị trường đóng cửa cuối tuần sắp tới (17:00 thứ Sáu giờ New York), giây UTC."""
    n = ny_clock(ts)
    wall = n.replace(hour=17, minute=0, second=0, microsecond=0) + timedelta(days=(4 - n.weekday()) % 7)
    if wall <= n:
        wall += timedelta(days=7)
    guess = wall.timestamp() - ny_offset(ts)
    return int(wall.timestamp() - ny_offset(guess))


def week_open(ts):
    """Lúc thị trường mở lại sau lần đóng cửa cuối tuần (18:00 Chủ nhật giờ New York), giây UTC."""
    c = week_close(ts)
    wall = ny_clock(c) + timedelta(days=2, hours=1)
    guess = wall.timestamp() - ny_offset(c)
    return int(wall.timestamp() - ny_offset(guess))


def vn_text(ts):
    """Giờ VN kèm thứ, vd "04:00 thứ Bảy 07/12"."""
    days = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"]
    d = datetime.fromtimestamp(ts, VN)
    return d.strftime("%H:%M") + " " + days[d.weekday()] + " " + d.strftime("%d/%m")


def _dur(sec):
    m = int(sec // 60)
    return (str(m // 60) + " giờ " + str(m % 60) + " phút") if m >= 60 else (str(max(1, m)) + " phút")


# ===== Kết quả XIKE (MUA / BÁN / ĐỨNG NGOÀI): chép từ btDirs / xkVerdict của biểu đồ =====
BT_WARM, BT_HOLD = 150, 100


def atr14(bars):
    tr = []
    for i, b in enumerate(bars):
        if i == 0:
            tr.append(b[2] - b[3])
        else:
            pc = bars[i - 1][4]
            tr.append(max(b[2] - b[3], abs(b[2] - pc), abs(b[3] - pc)))
    return rma(tr, 14)


SRX_EPS, SRX_WIDE, SRX_TIGHT = 0.5, 6, 5
SL_FIX, TP_FIX = 20.0, 20.0                    # luật đặt lệnh: SL 20 giá (200 pip vàng), TP 20 giá (giống ORD_SL_FIX, ORD_TP_FIX trong app)


def sr_cross(k, d, i):
    """Stoch RSI K và D cắt nhau (giống srCross trong app): cắt rồi tách rộng = đảo chiều ("wide"),
    cắt rồi đi ngang sát nhau = giá đi ngang ("tight"). Trả {kind, dir, gap, age}."""
    out = {"kind": "", "dir": 0, "gap": NAN, "age": -1}
    if i < 6 or not all(_fin(x) for x in (k[i], d[i], k[i - 1], d[i - 1])):
        return out

    def sgn(j):
        x = k[j] - d[j] if _fin(k[j]) and _fin(d[j]) else 0.0
        return 1 if x > SRX_EPS else -1 if x < -SRX_EPS else 0
    last, cross = 0, -1
    for j in range(i - 6, i + 1):
        s = sgn(j)
        if not s:
            continue
        if last and s != last:
            cross = j
        last = s
    gap, gap0 = abs(k[i] - d[i]), abs(k[i - 1] - d[i - 1])
    out["gap"] = gap
    out["age"] = i - cross if cross >= 0 else -1
    if cross < 0:
        return out
    dr = sgn(i)
    if dr and i - cross <= 2 and gap >= SRX_WIDE and gap > gap0 and dr * (k[i] - k[i - 1]) >= 3:
        out.update(kind="wide", dir=dr)
        return out
    win = range(i - 3, i + 1)
    if not all(_fin(k[j]) and _fin(d[j]) for j in win):
        return out
    gmax = max(abs(k[j] - d[j]) for j in win)
    lo, hi = min(k[j] for j in win), max(k[j] for j in win)
    if i - cross <= 5 and gmax <= SRX_TIGHT and hi - lo <= 12 and 20 < k[i] < 80:
        out["kind"] = "tight"
    return out


def sr_cross_dir(cx, kk, trend, weak):
    """Cắt rộng lên từ vùng 20 (K ≤ 35) mà MACD mua hoặc lực bán MACD yếu đi → 1; cắt rộng xuống từ vùng 80 (K ≥ 65)
    mà MACD bán hoặc lực mua MACD yếu đi → -1 (giống srCrossDir trong app)."""
    if not cx or cx["kind"] != "wide":
        return 0
    if cx["dir"] > 0 and kk <= 35 and (trend > 0 or weak):
        return 1
    if cx["dir"] < 0 and kk >= 65 and (trend < 0 or weak):
        return -1
    return 0


XK_RULE = 4                 # 4: MACD và Stoch RSI cùng chiều (3: cần thêm TRIX). App đọc để biết VPS đã theo quy tắc mới chưa


def _sgn(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def verdict_dirs(bars, detail_from=None):
    """Hướng Kết quả trên từng nến đã đóng: 1 Mua, -1 Bán, 0 đứng ngoài (chưa tính tin mạnh). Giống bảng Chỉ báo XIKE (xk4At trong app).
    Quy tắc của bạn (23/12): MACD (trên / dưới đường tín hiệu) và Stoch RSI theo sr_state (đang mua, mua mạnh = Mua; đang bán,
    bán mạnh = Bán; chưa qua 50, chưa rõ = chưa có chiều) cùng chiều là MUA / BÁN.
    Stoch RSI ở vùng 80 / 20 cùng chiều là MUA MẠNH / BÁN MẠNH (vẫn là 1 / -1, info["strong"]).
    TRIX, EMA 34/80 chỉ tham khảo: info["trix"], info["ema"], info["clear"] (EMA cùng chiều tín hiệu: xu hướng đã rõ).
    bars: [(t, o, h, l, c), ...] cũ → mới. detail_from: chỉ số nến bắt đầu ghi chi tiết (để viết thông báo)."""
    n = len(bars)
    c = [b[4] for b in bars]
    e34, e80 = ema(c, 34), ema(c, 80)
    mac = macd_line(c, 12, 26)
    sg = ema(mac, 9)
    t, s = trix_calc(c, 25, 15)
    k, _kd = stoch_rsi(c, 14, 14, 3, 3)
    dirs, info = [0] * n, {}
    st = sr_state(k)
    hs = [x - y if _fin(x) and _fin(y) else NAN for x, y in zip(mac, sg)] if detail_from is not None else None
    for i in range(BT_WARM, n):
        ev, hist, tv = e34[i] - e80[i], mac[i] - sg[i], t[i] - s[i]
        if not (_fin(ev) and _fin(hist) and _fin(tv)):
            continue
        sc = st[i]
        al = [_sgn(ev), _sgn(hist), _sgn(tv), 1 if sc in (1, 2) else -1 if sc in (-1, -2) else 0]
        d = al[1] if al[1] and al[3] == al[1] else 0
        dirs[i] = d
        if detail_from is not None and i >= detail_from:
            info[i] = {"hist": hist, "macd": al[1], "trix": al[2], "ema": al[0], "al": al, "trend": al[1], "k": k[i], "sst": sc,
                       "srun": sr_run(st, i), "strong": bool(d and sc == 2 * d), "clear": bool(d and al[0] == d),
                       "pow": macd_power(hs, i), "flip": False, "cross": "", "cdir": 0}
    return dirs, info


COMBO_LOOK = {2: ("⚡", "zap", 3), 3: ("⚡⚡", "fire", 4), 4: ("⚡⚡⚡", "rotating_light", 5)}   # bậc -> (dấu tiêu đề, biểu tượng ntfy, mức ưu tiên)


def combo_tier(al):
    """⚡ Cảnh báo đặc biệt (giống comboOf trong app). al = [EMA 34/80, MACD, TRIX, Stoch RSI] (1 Mua / -1 Bán / 0 chưa có chiều).
    MACD và Stoch RSI cùng chiều: bậc 2; thêm TRIX và / hoặc EMA 34/80 cùng chiều đó: bậc 3; cả 4 cùng chiều: bậc 4.
    Trả (hướng, bậc, tên các chỉ báo cùng chiều); chưa đủ thì (0, 0, [])."""
    e, m, t, r = (list(al or []) + [0, 0, 0, 0])[:4]
    if not m or r != m:
        return 0, 0, []
    parts = ["MACD", "Stoch RSI"] + (["TRIX"] if t == m else []) + (["EMA 34/80"] if e == m else [])
    return m, len(parts), parts


def atr_n(bars, n=14):
    """ATR chu kỳ n (Wilder / RMA), giống atr14 khi n = 14."""
    tr = []
    for i, b in enumerate(bars):
        if i == 0:
            tr.append(b[2] - b[3])
        else:
            pc = bars[i - 1][4]
            tr.append(max(b[2] - b[3], abs(b[2] - pc), abs(b[3] - pc)))
    return rma(tr, int(n))


def mweak_scan(bars, idx, thr, ema_k=0.0, atr_len=14):
    """Đợt MACD đang chạy tới nến idx (đã đóng): lực theo % cột (macd_power) có vừa yếu về thr % trở xuống không.
    thr: một mức chung, hoặc (mức lực mua → SELL, mức lực bán → BUY) theo phía của đợt MACD.
    Đạt khi cột đang thấp dần (grow < 0), % cột ≤ thr, và trước đó trong cùng đợt đã có cột > thr.
    filt: EMA 34 và EMA 80 ở nến idx đi sát nhau (cách nhau dưới ema_k × ATR chu kỳ atr_len) thì bỏ (ema_k = 0: không lọc).
    zfilt: nhãn BUY (lực bán yếu) mà cả cây nến nằm trên vùng EMA 34–80 (đáy nến > EMA cao hơn), hoặc nhãn SELL (lực mua yếu)
    mà cả cây nến nằm dưới vùng (đỉnh nến < EMA thấp hơn).
    tfilt: nến nằm trong vùng (chạm hoặc nằm giữa hai EMA) mà SELL khi EMA 34 trên EMA 80, hoặc BUY khi EMA 80 trên EMA 34.
    Trả {pw, wave (giờ nến đầu đợt), peak, peak_ago, hit (đạt ở nến idx), before (đã đạt ở nến trước trong đợt), filt, gap, gap_atr}
    hoặc None."""
    c = [b[4] for b in bars]
    mac = macd_line(c, 12, 26)
    sg = ema(mac, 9)
    hs = [x - y if _fin(x) and _fin(y) else NAN for x, y in zip(mac, sg)]
    pw = macd_power(hs, idx)
    if not pw:
        return None
    if isinstance(thr, (tuple, list)):
        thr = thr[0] if pw["dir"] > 0 else thr[1]
    s0 = idx - pw["age"] + 1
    pws = [macd_power(hs, j) for j in range(s0, idx + 1)]
    peak, peak_j, before = -1, s0, False
    for j, p in zip(range(s0, idx + 1), pws):
        ok = bool(p and p["grow"] < 0 and p["pct"] <= thr and peak > thr)
        if j < idx:
            before = before or ok
        else:
            hit = ok
        if p and p["pct"] > peak and j < idx:
            peak, peak_j = p["pct"], j
    e34, e80, at = ema(c, 34), ema(c, 80), atr_n(bars, atr_len)
    gap = abs(e34[idx] - e80[idx]) if _fin(e34[idx]) and _fin(e80[idx]) else None
    gap_atr = gap / at[idx] if gap is not None and _fin(at[idx]) and at[idx] > 0 else None
    filt = bool(ema_k and gap_atr is not None and gap_atr < ema_k)
    zfilt = tfilt = False
    pos, e_up = None, None
    if gap is not None:
        top, bot = max(e34[idx], e80[idx]), min(e34[idx], e80[idx])
        zfilt = bars[idx][3] > top if pw["dir"] < 0 else bars[idx][2] < bot
        pos = "above" if bars[idx][3] > top else "below" if bars[idx][2] < bot else "in"
        e_up = e34[idx] > e80[idx]
        tfilt = pos == "in" and ((pw["dir"] > 0 and e34[idx] > e80[idx]) or (pw["dir"] < 0 and e80[idx] > e34[idx]))
    return {"pw": pw, "wave": bars[s0][0], "peak": max(peak, 0), "peak_ago": idx - peak_j, "hit": hit, "before": before,
            "thr": thr, "filt": filt, "zfilt": zfilt, "tfilt": tfilt, "pos": pos, "e_up": e_up, "gap": gap, "gap_atr": gap_atr, "atr_n": int(atr_len)}


def vd_wait(d):
    """Vì sao đứng ngoài khi MACD, Stoch RSI chưa cùng chiều, vd "MACD Mua, Stoch RSI Bán (chưa cùng chiều)"."""
    al = d.get("al") or [0, 0, 0, 0]

    def w(x):
        return "Mua" if x > 0 else "Bán" if x < 0 else "chưa có chiều"
    return "MACD " + w(al[1]) + ", Stoch RSI " + w(al[3]) + " (chưa cùng chiều)"


BOLL_N, BOLL_K, BOLL_LOOK = 20, 2, 120


def boll_arr(c, n=BOLL_N, k=BOLL_K):
    """BOLL giống bollArr trong app: đường giữa SMA n, hai dải cách k lần độ lệch chuẩn. Trả (giữa, trên, dưới)."""
    mid = sma(c, n)
    up, lo = [NAN] * len(c), [NAN] * len(c)
    for i in range(n - 1, len(c)):
        m = mid[i]
        if not _fin(m):
            continue
        s2 = 0.0
        for j in range(i - n + 1, i + 1):
            s2 += (c[j] - m) * (c[j] - m)
        sd = math.sqrt(s2 / n)
        up[i], lo[i] = m + k * sd, m - k * sd
    return mid, up, lo


def boll_at(bars, i, arr=None):
    """BOLL 20/2 ở nến i (giống bollAt trong app), chỉ tham khảo. dir: 1 trên / -1 dưới đường giữa; pos: 2 đóng trên dải trên,
    1 chạm dải trên, -1 chạm dải dưới, -2 đóng dưới dải dưới, 0 trong dải; tight: dải bó hẹp; wide: dải đang mở rộng."""
    if arr is None:                                     # chỉ tính trên đoạn cần dùng
        a = max(0, i - BOLL_LOOK - BOLL_N - 5)
        bars, i = bars[a:i + 1], i - a
        arr = boll_arr([b[4] for b in bars])
    mid, up, lo = arr
    u, m, l_ = up[i], mid[i], lo[i]
    if not (_fin(u) and _fin(m) and _fin(l_)):
        return None
    w = u - l_
    ws = [up[j] - lo[j] for j in range(max(0, i - BOLL_LOOK), i) if _fin(up[j]) and _fin(lo[j])]
    rank = int(math.floor(sum(1 for x in ws if x < w) / len(ws) * 100 + 0.5)) if len(ws) >= 50 else None
    w5 = up[i - 5] - lo[i - 5] if i >= 5 else NAN
    _t, _o, h, low, c = bars[i][:5]
    d = _sgn(c - m)
    hi_t, lo_t = h >= u, low <= l_
    pos = 2 if c > u else -2 if c < l_ else 1 if hi_t and (not lo_t or d >= 0) else -1 if lo_t else 0
    return {"u": u, "m": m, "l": l_, "w": w, "dir": d, "pos": pos, "rank": rank,
            "tight": rank is not None and rank <= 20, "wide": bool(_fin(w5) and w5 > 0 and w >= 1.2 * w5)}


def boll_tag(q):
    return {2: "Vượt dải trên", 1: "Chạm dải trên", -1: "Chạm dải dưới", -2: "Thủng dải dưới"}.get(q["pos"]) \
        or ("Nửa trên" if q["dir"] > 0 else "Nửa dưới" if q["dir"] < 0 else "Ở giữa")


BOLL_STEP, BOLL_FLAT = 5, 0.3      # đo độ dốc đường giữa qua 5 nến; dốc dưới 0,3 độ lệch chuẩn coi là đi ngang


def boll_trend(bars, i):
    """Xu hướng theo BOLL ở nến i (cho Agent, không đổi Kết quả). Trả {"d": 1 tăng / -1 giảm / 0 chưa có, "strong", "flat", "slope", "text"}, None khi thiếu nến.
    Tăng: đường giữa dốc lên và giá trên đường giữa; giảm: ngược lại; dốc một đằng giá một nẻo: đang đổi chiều. Mạnh: dải mở rộng và giá ở nửa ngoài của dải."""
    a = max(0, i - BOLL_LOOK - BOLL_N - BOLL_STEP)
    bs, k = bars[a:i + 1], i - a
    c = [b[4] for b in bs]
    arr = boll_arr(c)
    q = boll_at(bs, k, arr)
    mid = arr[0]
    if not q or k < BOLL_STEP or not _fin(mid[k - BOLL_STEP]):
        return None
    sd = (q["u"] - q["m"]) / BOLL_K
    slope = q["m"] - mid[k - BOLL_STEP]
    s = 0 if sd <= 0 or abs(slope) < BOLL_FLAT * sd else _sgn(slope)
    d = s if s and s == q["dir"] else 0
    strong = bool(d and q["wide"] and (c[k] - q["m"]) * d >= sd)
    side = sum(1 for j in range(k - BOLL_STEP + 1, k + 1) if _fin(mid[j]) and _sgn(c[j] - mid[j]) == q["dir"])
    word = ("TĂNG" if d > 0 else "GIẢM") + (" MẠNH" if strong else "") if d else "ĐANG ĐỔI CHIỀU" if s else "ĐI NGANG"
    where = "trên" if q["dir"] > 0 else "dưới" if q["dir"] < 0 else "ngay"
    out = [("đường giữa dốc " + ("lên " if s > 0 else "xuống ") + _fmt(round(abs(slope), 2)) + " giá trong " + str(BOLL_STEP) + " nến") if s else "đường giữa gần như nằm ngang",
           "giá " + where + " đường giữa " + _fmt(round(q["m"], 2)) + (" (" + str(side) + "/" + str(BOLL_STEP) + " nến gần nhất)" if q["dir"] else ""),
           "dải đang mở rộng" if q["wide"] else "dải bó hẹp, chờ giá phá dải" if q["tight"] else "dải bình thường"]
    if s and not d:
        out.append("đà " + ("tăng" if s > 0 else "giảm") + " yếu đi, chờ đường giữa quay " + ("xuống" if s > 0 else "lên") + " hoặc giá về lại " + ("trên" if s > 0 else "dưới") + " đường giữa")
    return {"d": d, "strong": strong, "flat": not s, "slope": slope, "m": q["m"], "word": word, "text": word + " · " + " · ".join(out)}


BOLL_TF = "M30"                     # thông báo chạm dải chỉ theo khung M30 (người dùng yêu cầu), không đổi được từ app
BOLL_GAP = 3                        # đủ 3 nến liền không chạm (hoặc giá đã về đường giữa) thì lần chạm sau là đợt mới


def boll_hit(bars, arr, j, s):
    """Nến j có chạm dải trên (s = 1) / dải dưới (s = -1) không."""
    band = arr[1][j] if s > 0 else arr[2][j]
    return bool(_fin(band) and arr[1][j] > arr[2][j] and (bars[j][2] >= band if s > 0 else bars[j][3] <= band))


def boll_fresh(bars, arr, j, s, last):
    """Lần chạm dải phía s ở nến j có phải đợt mới không; last = giờ mở của nến chạm gần nhất cùng phía (None = chưa có).
    Giá bám dải nhiều nến liền là một đợt; đợt mới khi đã về tới đường giữa hoặc đủ BOLL_GAP nến không chạm."""
    k = next((x for x in range(j, -1, -1) if bars[x][0] == last), None) if last else None
    if k is None:
        return not last or last < bars[0][0]
    if j - k > BOLL_GAP or (k < j and _fin(arr[0][k]) and (bars[k][4] - arr[0][k]) * s <= 0):      # chạm rồi đóng nến bên kia đường giữa: đợt cũ đã hết
        return True
    return any(_fin(arr[0][x]) and (bars[x][3] <= arr[0][x] if s > 0 else bars[x][2] >= arr[0][x]) for x in range(k + 1, j))


def boll_read(bt, s):
    """Chạm dải phía s (1 trên, -1 dưới) nên hiểu thế nào theo xu hướng BOLL bt (boll_trend)."""
    up = s > 0
    if not bt:
        return ""
    if bt["d"] == s and bt["strong"]:
        return ("Xu hướng BOLL " + bt["word"] + ", dải đang mở rộng: giá có thể bám dải đi tiếp, đừng " + ("bán đón đỉnh" if up else "mua bắt đáy") + " chỉ vì chạm dải.")
    if bt["d"] == s:
        return ("Xu hướng BOLL " + bt["word"] + ": thuận chiều nhưng giá đã đi xa đường giữa, " + ("mua" if up else "bán") + " đuổi lúc này dễ gặp nhịp hồi về đường giữa.")
    if bt["d"] == -s:
        return ("Xu hướng BOLL còn " + bt["word"] + ": cú chạm này ngược xu hướng, có thể chỉ là nhịp hồi, chờ nến đóng cửa để xác nhận.")
    return ("BOLL " + ("đi ngang" if bt["flat"] else "đang đổi chiều") + ", chưa có xu hướng: giá có thể quay về đường giữa, hoặc phá dải nếu nến đóng cửa "
            + ("trên dải trên" if up else "dưới dải dưới") + ".")


def boll_note(q, side):
    """Lưu ý BOLL cho tín hiệu side (1 Mua / -1 Bán), giống lưu ý trong thẻ Kết quả của app. Trả danh sách câu."""
    out = []
    if q and side and q["pos"] * side > 0:
        out.append("Giá đang " + ("vượt ra ngoài" if q["pos"] * side == 2 else "chạm") + " dải BOLL " + ("trên" if side > 0 else "dưới")
                   + " (" + _fmt(round(q["u"] if side > 0 else q["l"], 2)) + "): dễ hồi về đường giữa " + _fmt(round(q["m"], 2)) + ", cân nhắc chờ.")
    if q and side and q["tight"]:
        out.append("BOLL đang bó hẹp: giá đi ngang, dễ có tín hiệu giả, chờ giá phá dải thì chắc hơn.")
    return out


def candle_pat(bars, i, A):
    """Mẫu nến ở nến i (giống candlePat trong app), A = ATR 14 ở nến i. bars: [(t, o, h, l, c), ...]. Trả [(tên, hướng)]."""
    if i < 2 or i >= len(bars):
        return []
    _, bo, bh, bl, bc = bars[i]
    _, po, ph, pl, pc = bars[i - 1]
    _, qo, qh, ql, qc = bars[i - 2]
    R = bh - bl
    if not (R > 0):
        return []
    B, upw, low = abs(bc - bo), bh - max(bo, bc), min(bo, bc) - bl
    sized = not (A > 0) or R >= 0.5 * A
    pb, qb = abs(pc - po), abs(qc - qo)
    out = []
    if sized and bc > bo and pc < po and bc >= po and bo <= pc and B > pb:
        out.append(("Nhấn chìm tăng", 1))
    if sized and bc < bo and pc > po and bo >= pc and bc <= po and B > pb:
        out.append(("Nhấn chìm giảm", -1))
    if sized and low >= 2 * B and low >= 0.55 * R and upw <= max(B, 0.15 * R):
        out.append(("Búa / pin bar tăng (râu dưới dài)", 1))
    if sized and upw >= 2 * B and upw >= 0.55 * R and low <= max(B, 0.15 * R):
        out.append(("Sao băng / pin bar giảm (râu trên dài)", -1))
    if qc < qo and qb >= 0.5 * (qh - ql) and pb <= 0.35 * (ph - pl) and bc > bo and bc > (qo + qc) / 2 and B >= 0.5 * R:
        out.append(("Sao mai (3 nến đảo chiều tăng)", 1))
    if qc > qo and qb >= 0.5 * (qh - ql) and pb <= 0.35 * (ph - pl) and bc < bo and bc < (qo + qc) / 2 and B >= 0.5 * R:
        out.append(("Sao hôm (3 nến đảo chiều giảm)", -1))
    if not out and sized and B >= 0.8 * R and A > 0 and R >= A:
        out.append(("Nến tăng thân dài", 1) if bc > bo else ("Nến giảm thân dài", -1))
    if not out and B <= 0.1 * R:
        out.append(("Doji (do dự)", 0))
    if not out and bh <= ph and bl >= pl:
        out.append(("Nến trong (tích luỹ)", 0))
    return out


SR_TAG = {2: "Mua mạnh", 1: "Đang mua", 0: "Chưa rõ", -1: "Đang bán", -2: "Bán mạnh", -3: "Chưa qua 50"}


def sig_table(bars, idx, tf, when="", info=None):
    """Bảng tín hiệu các chỉ báo ở nến idx, giống bảng hiện khi chạm vào nến trong app: Kết quả (MACD, Stoch RSI
    cùng chiều; chưa tính tin mạnh), MACD (cột %, lực), Stoch RSI (trạng thái, K); TRIX, EMA 34/80, BOLL và mẫu nến (tham khảo).
    info: chi tiết verdict_dirs ở nến idx nếu đã có. Trả chuỗi nhiều dòng, rỗng nếu chưa đủ nến."""
    if info is None:
        info = verdict_dirs(bars, detail_from=idx)[1].get(idx)
    if not info:
        return ""
    e, m, t, sd = info.get("al") or [0, 0, 0, 0]
    d = m if m and sd == m else 0
    if d:
        res = ("MUA" if d > 0 else "BÁN") + (" MẠNH" if info.get("strong") else "")
    else:
        res = "ĐỨNG NGOÀI · " + vd_wait(info)
    pw = info.get("pow")
    f = macd_force(pw)
    k = info.get("k", NAN)
    cps = candle_pat(bars, idx, atr14(bars)[idx])
    bo = boll_at(bars, idx)
    return "\n".join([
        "📋 Bảng tín hiệu " + tf + (" · " + when if when else "") + ":",
        "Kết quả: " + res,
        "• MACD: " + ("Mua" if m > 0 else "Bán") + (" · cột " + str(pw["pct"]) + "%" if pw else "")
        + (" · " + f["tag"].replace(" đang ", " ").lower() if f else ""),
        "• Stoch RSI: " + SR_TAG.get(info.get("sst", 0), "Chưa rõ") + (" · K " + str(round(k)) if _fin(k) else ""),
        "• TRIX: " + ("Mua" if t > 0 else "Bán") + " · " + ("trên" if t > 0 else "dưới") + " đường tín hiệu, tham khảo",
        "• EMA 34/80: " + ("Tăng" if e > 0 else "Giảm") + " · xu hướng, tham khảo"]
        + (["• BOLL: " + boll_tag(bo) + " · " + _fmt(round(bo["l"], 2)) + " – " + _fmt(round(bo["u"], 2)) + ", giữa " + _fmt(round(bo["m"], 2))
            + (" · bó hẹp" if bo["tight"] else " · mở rộng" if bo["wide"] else "") + " · tham khảo"] if bo else []) + [
        "• Mẫu nến: " + (cps[0][0].split(" (")[0].split(" / ")[0] if cps else "Không rõ") + " · tham khảo"])


def win_sim(bars, atr, dirs, side, k_sl, k_tp, sp):
    """Tỉ lệ thắng nếu vào lệnh ở mọi nến (giống thẻ Tỉ lệ thắng trong khung Đặt lệnh của app).
    Vào ở giá mở nến kế tiếp, SL = k_sl × ATR, TP = k_tp × ATR; nến là giá Bid, Mua vào ở Ask = Bid + spread.
    Một nến chạm cả SL lẫn TP thì tính thua. Gom theo hướng XIKE lúc vào: 1 cùng hướng, 0 chưa rõ, -1 ngược hướng."""
    g = {1: [0, 0], 0: [0, 0], -1: [0, 0]}         # [thắng, thua]
    n = len(bars)
    for i in range(BT_WARM, n - 1):
        A = atr[i]
        if not (A > 0):
            continue
        o = bars[i + 1][1]
        sl_d, tp_d = k_sl * A, k_tp * A
        if side > 0:
            sl_l, tp_l = o + sp - sl_d, o + sp + tp_d
        else:
            sl_l, tp_l = o + sl_d - sp, o - tp_d - sp
        res, k = 0, i + 1
        while k < n and k - i <= BT_HOLD:
            _, bo, bh, bl, _c = bars[k][:5]
            if k > i + 1:                                # mở cửa nhảy qua SL / TP
                if (bo <= sl_l) if side > 0 else (bo >= sl_l):
                    res = -1
                    break
                if (bo >= tp_l) if side > 0 else (bo <= tp_l):
                    res = 1
                    break
            if (bl <= sl_l) if side > 0 else (bh >= sl_l):
                res = -1
                break
            if (bh >= tp_l) if side > 0 else (bl <= tp_l):
                res = 1
                break
            k += 1
        if not res:
            continue                                     # hết giờ giữ hoặc chưa đủ nến: không tính thắng/thua
        g[(dirs[i] * side) or 0][0 if res > 0 else 1] += 1
    out = {}
    for key, (w, l) in g.items():
        out[key] = {"w": w, "l": l, "n": w + l, "p": (w / (w + l)) if w + l else None}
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
        self._sigtab = {}         # (symbol, tf) -> (nến đã đóng, bảng tín hiệu) gửi kèm thông báo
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
        self.act_try = 0.0        # lần hỏi số liệu thực tế gần nhất
        self.act_at = 0.0         # lần hỏi thành công gần nhất
        self.act_err = ""
        self._news_lock = threading.Lock()   # 2 nguồn số thực tế chạy cùng lúc (lịch MT5 + TradingView chạy nền) cùng sửa self.news
        self._tv_busy = False                # đang hỏi TradingView (luồng nền)
        self._tv_got = []                    # tin vừa có số từ TradingView, chờ vòng sau báo về điện thoại
        self._cal_file, self._cal_find = None, 0.0   # file lịch MT5 (dịch vụ XikeLich ghi)
        self._cal_mtime = self._cal_used = None
        self._cal_list = []
        self.cal_at = 0.0         # lần XikeLich ghi file gần nhất (giờ UTC của VPS)
        self.cal_n = 0            # số tin trong file
        self.cal_err = 0          # mã lỗi lịch MT5 (0 = không lỗi)
        self.cal_shift = 0        # lệch giờ tự dò (giây), thường 0
        self._news_sent = set()   # (thời điểm, giai đoạn) đã báo
        self._news_chk = 0.0
        self._hot = False         # đang có tin sắp / vừa ra chưa có số: vòng lặp chạy 1 giây / lần
        self.reconnect = None     # server.py gán: mở lại kết nối MT5 (gọi khi đang giữ lock)
        self.closer = None        # server.py gán: đóng lệnh theo ticket -> (thành công, chữ)
        self.canceller = None     # server.py gán: huỷ lệnh chờ theo ticket -> (thành công, chữ)
        self.on_open = None       # anh_lenh.py gán: có lệnh mới mở (ticket, thông tin)
        self.on_close = None      # anh_lenh.py gán: lệnh vừa đóng (ticket, thông tin, deal đóng)
        self._health_at = 0.0
        self._hp = {}             # sự cố đang có: mã -> {since, sent, title, detail}
        self._reconn_at = 0.0
        self._tick_seen = {}      # mã -> (time_msc của tick, lúc thấy tick đổi)
        self.started = time.time()
        self._vd_at = 0.0
        self._vd_bar = {}         # (mã, khung) -> nến đã xét
        self._vd_last = {}        # (mã, khung) -> (kết quả cuối cùng, hướng chỉ báo, lý do đứng ngoài, MẠNH)
        self._vd_leg = {}                           # (mã, khung) -> [hướng MACD, đã báo MUA/BÁN, đã báo MẠNH trong đợt này]
        self.verdict_now = {}     # mã -> kết quả gần nhất để app hiện
        self._vd_sent = {}        # (mã, khung) -> (nến, hướng) của lần báo 🧭 gần nhất: ⚡ bậc 2 cùng nến không báo lại
        self._cb_at = 0.0
        self._cb_bar = {}         # ⚡ (mã, khung) -> nến đã xét
        self._cb_run = {}         # ⚡ (mã, khung) -> đợt cùng chiều {dir, max (bậc cao nhất đã báo), on (nến cùng chiều gần nhất)}
        self.combo_now = {}       # ⚡ mã -> bậc trên nến vừa đóng (app hiện)
        self._bb_run = {}         # 🔺🔻 (mã, khung) -> {1: nến chạm dải trên gần nhất, -1: dải dưới, "bar": nến đóng đã xét, "back": đã về đường giữa chưa}
        self.boll_now = {}        # 🔺🔻 mã -> ba dải và lần chạm gần nhất (app hiện)
        self._mw_bar = {}         # (mã, khung) -> nến đã xét cho báo lực MACD yếu đi
        self._mw_state = {}       # (mã, khung) -> {"wave": giờ nến đầu đợt MACD, "sent": đã báo trong đợt}
        self.mweak_now = {}       # mã -> lực MACD trên nến vừa đóng để app hiện
        self._mw_at = 0.0
        self._wd = {}             # (mã, khung) -> (nến đã đóng, hướng, chi tiết): Kết quả XIKE cho widget
        self._htf = {}            # (mã, khung lớn) -> (lúc tính, {tf, d, strong}): đồng thuận nhiều khung
        self._wk_at = 0.0
        self._wk_sent = set()     # (lúc đóng cửa, giai đoạn) đã nhắc
        self._wk_try = {}         # ticket -> số lần thử tự đóng
        self.offset = None        # server.py gán: giờ server MT5 lệch UTC (giây), gọi khi đang giữ lock
        self._rp_at = 0.0
        self._rp_busy = threading.Lock()
        self.rp_path = os.path.join(os.path.dirname(path), "bao_cao_tuan.json")
        try:
            with open(self.rp_path, encoding="utf-8") as f:
                self._rp = json.load(f)
            if not isinstance(self._rp, dict):
                raise ValueError
        except (OSError, ValueError):
            self._rp = {}         # {"sent_week": tuần đã gửi theo lịch, "last": {title, text, at, week, n}}
        self.mail_path = os.path.join(os.path.dirname(path), "email_khoa.json")
        self._mail_pass = ""
        try:
            with open(self.mail_path, encoding="utf-8") as f:
                self._mail_pass = str(json.load(f).get("pass", ""))
        except (OSError, ValueError, AttributeError):
            self._mail_pass = ""
        self._mail_q = queue.Queue(maxsize=200)
        self._mail_seen = {}      # (tiêu đề, nội dung) -> lúc gửi: ntfy lỗi rồi gửi lại thì không gửi thư hai lần
        self.mail_sent = 0
        self.mail_err = ""
        threading.Thread(target=self._mail_loop, name="xike-mail", daemon=True).start()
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
        vd = cfg.get("verdict")
        if isinstance(vd, dict) and vd.get("rule") != 3:     # quy tắc mới (MACD, TRIX, Stoch RSI cùng chiều): tính trên khung M30
            vd["tf"], vd["rule"] = "M30", 3
        if isinstance(cfg.get("boll"), dict):
            cfg["boll"]["tf"] = BOLL_TF
        rp = cfg.get("report")
        if isinstance(rp, dict) and rp.get("rv") != 2:       # bạn yêu cầu: báo cáo tuần gửi 6:00 sáng thứ Bảy (đổi 1 lần, sau đó chỉnh trong app vẫn giữ)
            rp["day"], rp["hour"], rp["rv"] = 5, 6, 2
        mw = cfg.get("mweak")
        if isinstance(mw, dict) and ("rv" in mw or any(k in mw for k in ("buy_lo", "buy_hi", "sell_lo", "sell_hi", "buy_set", "sell_set"))):
            # cài đặt của các bản thử khoảng % / dãy số %: quay về luật gốc, mức 46% cho cả lực mua và lực bán
            for k in ("rv", "buy_lo", "buy_hi", "sell_lo", "sell_hi", "buy_set", "sell_set"):
                mw.pop(k, None)
            mw["pct"] = mw["pct_buy"] = mw["pct_sell"] = 46
        if isinstance(mw, dict) and any(k in mw for k in ("mv", "set_buy", "set_sell")):
            # bản thử dãy số % / "đúng 46–48%": bạn chọn bỏ dãy số, về luật gốc ≤ mức đặt (mức 0 của bản đó → 46%)
            for k in ("mv", "set_buy", "set_sell"):
                mw.pop(k, None)
            for k in ("pct", "pct_buy", "pct_sell"):
                if not 5 <= int(mw.get(k) or 0) <= 95:
                    mw[k] = 46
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
        lst = [e for e in self._news_wanted(out.get("news") or {}) if now - 86400 <= e["t"] <= now + 7 * 86400]
        out["news_list"] = [e for e in lst if e["t"] < now][-15:] + [e for e in lst if e["t"] >= now][:30]   # tin đã ra 24 giờ qua (có số thực tế) + tin sắp ra
        out["news_at"] = int(self.news_at)
        out["news_err"] = self.news_err
        out["news_act_at"] = int(self.act_at)
        out["news_act_err"] = self.act_err
        out["news_cal_at"] = int(self.cal_at)          # lịch MT5 (XikeLich): 0 = chưa thấy file
        out["news_cal_n"] = self.cal_n
        out["news_cal_err"] = self.cal_err
        out["news_cal_shift"] = self.cal_shift
        out["news_cal_live"] = self._cal_live(now)
        out["health_now"] = [{"code": k, "title": h["title"], "detail": h.get("detail", ""), "since": int(h["since"]),
                              "sent": bool(h["sent"])} for k, h in list(self._hp.items())]
        out["health_checked"] = int(self._health_at)
        out["market_open"] = gold_open(now)
        out["week_close"] = week_close(now)
        out["week_open"] = week_open(now)
        out["verdict_now"] = dict(self.verdict_now)
        out["combo_now"] = dict(self.combo_now)
        out["boll_now"] = dict(self.boll_now)
        out["mweak_now"] = dict(self.mweak_now)
        out.setdefault("mweak", dict(default_config()["mweak"]))
        out["mweak"].setdefault("ema", default_config()["mweak"]["ema"])
        out["mweak"].setdefault("pct_buy", out["mweak"].get("pct", 46))
        out["mweak"].setdefault("pct_sell", out["mweak"].get("pct", 46))
        out["mweak"].setdefault("atr", default_config()["mweak"]["atr"])
        out["mweak"].setdefault("zone", default_config()["mweak"]["zone"])
        out["mweak"].setdefault("trend", default_config()["mweak"]["trend"])
        out.setdefault("report", dict(default_config()["report"]))
        out["report_last"] = self._rp.get("last")
        r = out["report"]
        ws = bao_cao.week_start(now)
        due = bao_cao.due_at(ws, r.get("day", 5), r.get("hour", 6))
        if self._rp.get("sent_week") == ws or now >= ws + 7 * 86400:
            due = bao_cao.due_at(ws + 7 * 86400, r.get("day", 5), r.get("hour", 6))
        out["report_next"] = due if r.get("on", True) else 0
        out.setdefault("email", dict(default_config()["email"]))
        out["email"]["has_pass"] = bool(self._mail_pass)          # mật khẩu không bao giờ trả về app
        out["email"]["sent"] = self.mail_sent
        out["email"]["err"] = self.mail_err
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
                if "actual" in nw:
                    n["actual"] = bool(nw["actual"])
            hl = body.get("health")
            if isinstance(hl, dict) and "on" in hl:
                c.setdefault("health", default_config()["health"])["on"] = bool(hl["on"])
            vd = body.get("verdict")
            if isinstance(vd, dict):
                v = c.setdefault("verdict", default_config()["verdict"])
                for k in ("on", "block", "news"):
                    if k in vd:
                        v[k] = bool(vd[k])
                if vd.get("tf") in TF_SEC and vd["tf"] != "D1":
                    v["tf"] = vd["tf"]
                v.pop("htf", None)                       # bản cũ có lọc khung lớn, giờ không dùng
                self._vd_bar.clear()
                self._vd_last.clear()
                self._vd_leg.clear()
            cbo = body.get("combo")
            if isinstance(cbo, dict):
                w = c.setdefault("combo", default_config()["combo"])
                if "on" in cbo:
                    w["on"] = bool(cbo["on"])
                if cbo.get("tf") in TF_SEC and cbo["tf"] != "D1":
                    w["tf"] = cbo["tf"]
                if "min" in cbo:
                    v = int(cbo["min"])
                    if v not in (2, 3, 4):
                        raise ValueError("Bậc cảnh báo đặc biệt phải là 2, 3 hoặc 4")
                    w["min"] = v
                self._cb_bar.clear()
                self._cb_run.clear()
                self.combo_now = {}
            bb = body.get("boll")
            if isinstance(bb, dict):
                w = c.setdefault("boll", default_config()["boll"])
                if "on" in bb:
                    w["on"] = bool(bb["on"])
                w["tf"] = BOLL_TF                        # app bản cũ còn gửi khung khác: bỏ qua
                self._bb_run.clear()
                self.boll_now = {}
            mw = body.get("mweak")
            if isinstance(mw, dict):
                w = c.setdefault("mweak", default_config()["mweak"])
                if "on" in mw:
                    w["on"] = bool(mw["on"])
                if mw.get("tf") in TF_SEC and mw["tf"] != "D1":
                    w["tf"] = mw["tf"]
                if "pct" in mw:                          # app bản cũ: một mức cho cả hai phía
                    v = int(round(float(mw["pct"])))
                    if not 5 <= v <= 95:
                        raise ValueError("Mức % cột MACD phải từ 5 đến 95")
                    w["pct"] = w["pct_buy"] = w["pct_sell"] = v
                for k, nm in (("pct_buy", "lực mua"), ("pct_sell", "lực bán")):
                    if k in mw:
                        v = int(round(float(mw[k])))
                        if not 5 <= v <= 95:
                            raise ValueError("Mức % " + nm + " MACD phải từ 5 đến 95")
                        w[k] = v
                if "ema" in mw:
                    v = round(float(mw["ema"] or 0), 2)
                    if not 0 <= v <= 5:
                        raise ValueError("Mức lọc EMA 34/80 đi sát nhau phải từ 0 đến 5 ATR (0 = không lọc)")
                    w["ema"] = v
                if "zone" in mw:
                    w["zone"] = bool(mw["zone"])
                if "trend" in mw:
                    w["trend"] = bool(mw["trend"])
                if "atr" in mw:
                    v = int(round(float(mw["atr"])))
                    if not 2 <= v <= 100:
                        raise ValueError("Chu kỳ ATR phải từ 2 đến 100 nến")
                    w["atr"] = v
                self._mw_bar.clear()
                self._mw_state.clear()
                self.mweak_now = {}
            wk = body.get("weekend")
            if isinstance(wk, dict):
                w = c.setdefault("weekend", default_config()["weekend"])
                if wk.get("mode") in ("off", "remind", "close"):
                    w["mode"] = wk["mode"]
                if "close_min" in wk:
                    m = int(wk["close_min"])
                    if m not in (5, 10, 15, 30):
                        raise ValueError("Tự đóng trước 5, 10, 15 hoặc 30 phút")
                    w["close_min"] = m
                if "orders" in wk:
                    w["orders"] = bool(wk["orders"])
            rp = body.get("report")
            if isinstance(rp, dict):
                r = c.setdefault("report", default_config()["report"])
                if "on" in rp:
                    r["on"] = bool(rp["on"])
                if "day" in rp:
                    d = int(rp["day"])
                    if d not in (5, 6):
                        raise ValueError("Ngày gửi báo cáo: thứ Bảy hoặc Chủ nhật")
                    r["day"] = d
                if "hour" in rp:
                    h = int(rp["hour"])
                    if not 5 <= h <= 22:
                        raise ValueError("Giờ gửi báo cáo từ 5 tới 22 (giờ VN)")
                    r["hour"] = h
            if body.get("new_topic"):
                c["topic"] = default_config()["topic"]
            em = body.get("email")
            if isinstance(em, dict):
                e = c.setdefault("email", default_config()["email"])
                if "from" in em:
                    f = str(em["from"]).strip()
                    if f and not EMAIL_RE.fullmatch(f):
                        raise ValueError("Địa chỉ Gmail gửi không đúng dạng")
                    e["from"] = f
                if "to" in em:
                    to = [x.strip() for x in re.split(r"[,;\s]+", str(em["to"])) if x.strip()][:3]
                    for x in to:
                        if not EMAIL_RE.fullmatch(x):
                            raise ValueError("Địa chỉ nhận không đúng dạng: " + x[:60])
                    e["to"] = ", ".join(to)
                if em.get("level") in ("all", "high"):
                    e["level"] = em["level"]
                if em.get("pass"):
                    pw = re.sub(r"\s+", "", str(em["pass"]))            # Google hiện mật khẩu ứng dụng thành 4 nhóm 4 chữ
                    if not re.fullmatch(r"[A-Za-z]{16}", pw):
                        raise ValueError("Mật khẩu ứng dụng Gmail luôn là 16 chữ cái (dạng abcd efgh ijkl mnop), không phải mật khẩu "
                                         "đăng nhập Gmail. Tạo ở myaccount.google.com/apppasswords (bật Xác minh 2 bước trước).")
                    self._mail_pass = pw
                    tmp = self.mail_path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump({"pass": pw}, f)
                    os.replace(tmp, self.mail_path)
                if "on" in em:
                    on = bool(em["on"])
                    if on and not (e.get("from") and self._mail_pass):
                        raise ValueError("Nhập Gmail gửi và mật khẩu ứng dụng trước khi bật")
                    e["on"] = on
                self.mail_err = ""
            self._save()
        if isinstance(body.get("email"), dict) and body["email"].get("test"):
            e = dict(self.cfg.get("email") or {})
            if not (e.get("from") and self._mail_pass):
                raise ValueError("Nhập Gmail gửi và mật khẩu ứng dụng trước")
            send_mail(e["from"], self._mail_pass, self._mail_to(e), "XIKE: thử gửi thư",
                      "Gmail hoạt động. VPS sẽ gửi thêm thông báo XIKE vào hộp thư này.", timeout=10)   # app chờ tối đa 15 giây
            self.mail_sent += 1
            self.mail_err = ""
        if body.get("report_now"):
            self.report_send(manual=True)
        if body.get("test"):
            self.push("XIKE: thử cảnh báo", "Kênh cảnh báo hoạt động. Bạn sẽ nhận thông báo giá, tín hiệu và lệnh tại đây.", 3, "white_check_mark")
        return self.public()

    # ----- sao lưu / khôi phục (chuyển sang VPS mới) -----
    def backup(self):
        """Cấu hình + mật khẩu ứng dụng Gmail để app cất (mã hoá) trên điện thoại. Chỉ cổng /backup dùng."""
        with self.cfg_lock:
            return json.loads(json.dumps(self.cfg)), self._mail_pass

    def restore(self, cfg, mail_pass=""):
        """Ghi lại cấu hình từ bản sao lưu của app. Kiểm tra từng phần như khi app sửa; trả danh sách phần lỗi."""
        if not isinstance(cfg, dict):
            raise ValueError("Bản sao lưu cảnh báo không hợp lệ")
        errs = []

        def part(name, fn):
            try:
                fn()
            except (TypeError, ValueError, KeyError) as e:
                errs.append(name + ": " + (str(e) or "không hợp lệ")[:160])

        nobid = lambda s: None                                           # noqa: E731
        for k in ("signals", "positions", "trail", "watch", "news", "health", "verdict", "combo", "boll", "mweak", "weekend", "report"):
            if k in cfg:
                part(k, lambda k=k: self.update({k: cfg[k]}, nobid))
        pw = re.sub(r"\s+", "", str(mail_pass or ""))
        if pw and not re.fullmatch(r"[A-Za-z]{16}", pw):
            errs.append("email: mật khẩu ứng dụng trong bản sao lưu không đúng dạng")
            pw = ""
        em = cfg.get("email")
        if isinstance(em, dict):
            e = {k: em[k] for k in ("from", "to", "level") if k in em}
            if pw:
                e["pass"] = pw
            e["on"] = bool(em.get("on")) and bool(str(em.get("from") or "").strip()) and bool(pw or self._mail_pass)
            part("email", lambda: self.update({"email": e}, nobid))

        def keep_topic():
            t, srv = str(cfg.get("topic", "")).strip(), str(cfg.get("server", "")).strip().rstrip("/")
            with self.cfg_lock:
                if t:
                    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", t):
                        raise ValueError("tên kênh không hợp lệ")
                    self.cfg["topic"] = t
                if srv:
                    if not re.fullmatch(r"https?://[A-Za-z0-9.-]{1,190}(:[0-9]{1,5})?", srv):
                        raise ValueError("máy chủ ntfy không hợp lệ")
                    self.cfg["server"] = srv
                self._save()

        def keep_price():
            out = []
            for p in (cfg.get("price") or [])[-30:]:
                if not isinstance(p, dict):
                    continue
                level = float(p.get("level"))
                if not (level > 0) or p.get("dir") not in ("up", "down"):
                    continue
                pid = str(p.get("id", ""))
                out.append({"id": pid if re.fullmatch(r"[0-9a-f]{1,16}", pid) else secrets.token_hex(4),
                            "symbol": self._sym(str(p.get("symbol", ""))), "level": level, "dir": p["dir"],
                            "note": str(p.get("note", ""))[:60]})
            with self.cfg_lock:
                self.cfg["price"] = out
                self._save()

        part("topic", keep_topic)
        if isinstance(cfg.get("price"), list):
            part("price", keep_price)
        return errs

    def _sym(self, s):
        for x in self.symbols:
            if x.lower() == s.lower():
                return x
        return self.symbols[0] if self.symbols else s

    @staticmethod
    def _mail_to(e):
        return [x.strip() for x in str(e.get("to") or "").split(",") if x.strip()] or [e["from"]]

    def _mail_loop(self):
        while True:
            title, msg = self._mail_q.get()
            with self.cfg_lock:
                e = dict(self.cfg.get("email") or {})
            if not (e.get("on") and e.get("from") and self._mail_pass):
                continue
            try:
                send_mail(e["from"], self._mail_pass, self._mail_to(e), title, msg)
                self.mail_sent += 1
                self.mail_err = ""
            except Exception as ex:      # lỗi gửi thư không làm dừng cảnh báo khác
                self.mail_err = str(ex)[:300]

    def _mail(self, title, msg, priority, force=False):
        with self.cfg_lock:
            e = dict(self.cfg.get("email") or {})
        if not e.get("on") or (e.get("level") == "high" and priority < 4 and not force):
            return
        now, key = time.time(), (title, msg)
        self._mail_seen = {k: t for k, t in self._mail_seen.items() if now - t < 600}
        if key in self._mail_seen:
            return
        self._mail_seen[key] = now
        try:
            self._mail_q.put_nowait((title, msg))
        except queue.Full:
            self.mail_err = "Hàng đợi thư đầy: bỏ bớt thư"

    def push(self, title, msg, priority=3, tags="", mail_all=False, via_agent=False):
        hook = getattr(self, "on_push", None)              # 🧠 AI Agent trực 24/7: nhận bản sao cảnh báo để tự thức dậy (chỉ xếp hàng)
        if hook is not None and not via_agent:
            try:
                if hook(title, msg, priority, tags) is True:   # chế độ chỉ nhận bản tin Agent: Agent gửi thay (lỗi thì Agent gửi lại bản gốc)
                    return True
            except Exception:
                pass
        self._mail(title, msg, priority, mail_all)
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
            with self._news_lock:
                old = {(e["t"], e["title"], e.get("country")): e for e in self.news if e.get("actual")}
                for e in events:                   # giữ số thực tế đã lấy được trước đó
                    o = old.get((e["t"], e["title"], e.get("country")))
                    if o:
                        e.update({k: o[k] for k in ("actual", "act_vs", "gold", "src", "act_at") if k in o})
                self.news, self.news_at, self.news_err = events, now, ""
                self._save_news()
        except Exception as e:
            self.news_err = "Không tải được lịch tin: " + str(e)[:150]

    def _save_news(self):
        try:
            tmp = self.news_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"at": self.news_at, "events": self.news}, f, ensure_ascii=False)
            os.replace(tmp, self.news_path)
        except OSError:
            pass

    def _read_cal(self):
        """Đọc file lịch MT5 khi file đổi. Trả danh sách tin (có thể rỗng)."""
        now = time.time()
        if not self._cal_file or now - self._cal_find > 60:
            self._cal_file, self._cal_find = find_cal_file(), now
        if not self._cal_file:
            return []
        try:
            mt = os.stat(self._cal_file).st_mtime
            if mt == self._cal_mtime:
                return self._cal_list
            with open(self._cal_file, encoding="utf-8-sig") as f:
                raw = json.load(f)
        except (OSError, ValueError):            # XikeLich đang ghi dở / file vừa bị xoá: lần sau đọc lại
            self._cal_find = 0.0 if not os.path.exists(self._cal_file) else self._cal_find
            return self._cal_list
        self._cal_mtime = mt
        self.cal_at = float(raw.get("at", 0) or 0)
        self.cal_err = int(raw.get("err", 0) or 0)
        self._cal_list = parse_mt5_cal(raw)
        self.cal_n = len(self._cal_list)
        return self._cal_list

    def _cal_live(self, now=None):
        """XikeLich đang chạy: file được ghi trong 2 phút gần đây (nó ghi lại mỗi 30 giây) và có tin."""
        now = time.time() if now is None else now
        return bool(self.cal_n) and now - self.cal_at <= 120

    def _pending(self, now):
        return [e for e in self.news if not e.get("actual") and e.get("impact") in ("High", "Medium")
                and (e.get("forecast") or e.get("previous")) and now - 7 * 86400 <= e["t"] <= now - 1
                and e.get("country") in CUR_CC]

    def _news_hot(self):
        """Tin bạn theo dõi sắp ra (≤ 1 phút) hoặc vừa ra (≤ 10 phút) mà chưa có số: đọc lịch MT5 mỗi giây."""
        with self.cfg_lock:
            n = dict(self.cfg.get("news") or {})
        now = time.time()
        return any(not e.get("actual") and (e.get("forecast") or e.get("previous")) and now - 600 <= e["t"] <= now + 60
                   for e in self._news_wanted(n))

    def _fetch_actuals(self, n):
        """Số liệu thực tế cho tin đã ra mà chưa có số: hỏi cả 2 nguồn cùng lúc, bên nào có số trước thì lấy bên đó
        (bên sau không ghi đè; tab Tin tức ghi nguồn và số giây có số).
        1) Lịch MT5 (dịch vụ XikeLich): đọc file mỗi khi file đổi, lúc ra tin thì 1 giây / lần.
        2) Lịch TradingView, hỏi trong luồng nền nên không làm chậm việc đọc lịch MT5. Tin bạn theo dõi: từ giây thứ 5 sau giờ
           ra tin, 10 giây / lần trong 3 phút đầu, 30 giây / lần tới 10 phút, 45 giây / lần tới 30 phút. Tin khác: sau 20 giây
           (2,5 phút nếu XikeLich đang chạy). Sau đó 5 phút / lần tới 6 giờ, rồi 1 giờ / lần (tới 7 ngày)."""
        now = time.time()
        with self._news_lock:
            got, self._tv_got = self._tv_got, []
        cal = self._read_cal()
        live = self._cal_live(now)
        if live and self._cal_used != (self._cal_mtime, self.news_at) and self._pending(now):
            with self._news_lock:
                self._cal_used = (self._cal_mtime, self.news_at)
                self.cal_shift = cal_shift(cal, self.news)
                lst = [dict(c, t=c["t"] + self.cal_shift) for c in cal] if self.cal_shift else cal
                news = [dict(e) for e in self.news]     # sửa trên bản sao rồi thay cả danh sách (app đang đọc danh sách cũ)
                g = merge_actuals(news, lst, "MT5", now)
                if g:
                    self.news = news
                    self._save_news()
            got += g
        key = lambda e: (e["t"], e["title"], e.get("country"))
        want = {key(e) for e in self._news_wanted(n)}
        pend = [e for e in self._pending(now) if now - e["t"] >= (5 if key(e) in want else 150 if live else 20)]
        if not pend or self._tv_busy:
            return got
        hot = [e for e in pend if key(e) in want and now - e["t"] <= 180]
        if hot:
            gap = 10
        elif any(key(e) in want and now - e["t"] <= 600 for e in pend):
            gap = 30
        elif any(key(e) in want and now - e["t"] <= 1800 for e in pend):
            gap = 45
        elif any(now - e["t"] <= 6 * 3600 for e in pend):
            gap = 300
        else:
            gap = 3600
        if self.act_err:
            gap = max(gap, 30 if hot else 120)
        if now - self.act_try < gap:
            return got
        self.act_try = now
        ask = hot or pend                      # tin vừa ra: chỉ hỏi đúng các tin đó (trả lời gọn, nhanh)
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        q = urllib.parse.urlencode({"from": iso(min(e["t"] for e in ask) - 600), "to": iso(max(e["t"] for e in ask) + 600),
                                    "countries": ",".join(sorted({CUR_CC[e["country"]] for e in ask}))})
        self._tv_busy = True
        try:
            threading.Thread(target=self._tv_fetch, args=(q,), daemon=True).start()
        except Exception:
            self._tv_busy = False
        return got

    def _tv_fetch(self, q):
        """Hỏi lịch TradingView (luồng nền), ghép số vào tin còn chưa có số (tin đã có số từ lịch MT5 thì giữ nguyên)."""
        try:
            req = urllib.request.Request(ACT_URL + ("&" if "?" in ACT_URL else "?") + q, headers={
                "User-Agent": "Mozilla/5.0 (XIKE Bridge)", "Origin": "https://www.tradingview.com",
                "Referer": "https://www.tradingview.com/", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=15) as r:
                tv = parse_tv_cal(json.loads(r.read().decode("utf-8")))
            self.act_at, self.act_err = time.time(), ""
            with self._news_lock:
                news = [dict(e) for e in self.news]
                g2 = merge_actuals(news, tv, "TV", time.time())
                if g2:
                    self.news = news
                    self._save_news()
                    self._tv_got.extend(g2)
        except Exception as e:
            self.act_err = "Không lấy được số liệu thực tế: " + str(e)[:150]
        finally:
            self._tv_busy = False

    def _check_news(self):
        with self.cfg_lock:
            n = dict(self.cfg.get("news") or {})
        self._fetch_news()
        got = self._fetch_actuals(n)
        if not n.get("on"):
            return
        before = int(n.get("before", 30))
        now = time.time()
        if got and n.get("actual", True):
            want = {(e["t"], e["title"], e.get("country")) for e in self._news_wanted(n)}
            fresh = [e for e in got if (e["t"], e["title"], e.get("country")) in want and now - e["t"] <= 1800
                     and (e["t"], "act", e["title"]) not in self._news_sent]
            for e in fresh:
                self._news_sent.add((e["t"], "act", e["title"]))
            if fresh:
                head = fresh[0]["vi"] or fresh[0]["title"]
                self.push("XIKE 📰 Tin vừa ra: " + head + (" +" + str(len(fresh) - 1) + " tin" if len(fresh) > 1 else ""),
                          " ".join(act_line(e) for e in fresh) + " Vài phút đầu giá có thể giật mạnh hai chiều: chờ nến đóng rồi hãy tính." +
                          src_note(fresh[0]),
                          4, "newspaper")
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
            time.sleep(1 if self._hot else 2)

    def _ready(self):
        m = self.mt5
        a = m.account_info()
        t = m.terminal_info()
        return bool(a and a.login and t and t.connected)

    def tick(self):
        self._hot = self._news_hot()
        if time.time() - self._news_chk > (0.9 if self._hot else 20):      # lịch tin không cần MT5; lúc ra tin: mỗi giây
            self._news_chk = time.time()
            self._check_news()
        if time.time() - self._health_at > 15:
            self._health_at = time.time()
            self._check_health()
        with self.lock:
            if not self._ready():
                return
        if time.time() - self._wk_at > 20:
            self._wk_at = time.time()
            self._check_weekend()
        if time.time() - self._rp_at > 60:
            self._rp_at = time.time()
            self._check_report()
        if time.time() - self._vd_at > 10:
            self._vd_at = time.time()
            self._check_verdict()
        if time.time() - self._cb_at > 10:
            self._cb_at = time.time()
            self._check_combo()
        if time.time() - self._mw_at > 10:
            self._mw_at = time.time()
            self._check_mweak()
        self._check_boll()
        self._check_prices()
        self._check_positions()
        self._check_watch()
        self._check_trail()
        if time.time() - self._sig_at > 10:
            self._sig_at = time.time()
            self._check_signals()

    def _when(self, t):
        """'nến 20:30 13/12 (giờ VN)' từ giờ server MT5 của nến. Gọi khi KHÔNG giữ lock."""
        off = 0
        try:
            with self.lock:
                off = int(self.offset() or 0) if self.offset else 0
        except Exception:
            off = 0
        return "nến " + datetime.fromtimestamp(t - off, VN).strftime("%H:%M %d/%m") + " (giờ VN)"

    def _sig_block(self, sym, tf=None):
        """Bảng tín hiệu nến vừa đóng để gửi kèm thông báo (khung Kết quả XIKE, mặc định M30): "\n\n" + bảng, lỗi thì "".
        Gọi khi KHÔNG giữ lock."""
        try:
            if tf is None:
                with self.cfg_lock:
                    tf = (self.cfg.get("verdict") or {}).get("tf", "M30")
            if tf not in TF_SEC:
                tf = "M30"
            m = self.mt5
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 400)
            if rates is None or len(rates) < 120:
                return ""
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            idx = len(bars) - 2
            hit = self._sigtab.get((sym, tf))
            if hit and hit[0] == bars[idx][0]:
                return hit[1]
            txt = sig_table(bars, idx, tf, self._when(bars[idx][0]))
            txt = "\n\n" + txt if txt else ""
            self._sigtab[(sym, tf)] = (bars[idx][0], txt)
            return txt
        except Exception:
            return ""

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
                             "Giá " + arrow + " tới " + _fmt(bid) + note + self._sig_block(p["symbol"]), 4, "bell"):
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
                          "volume": p.volume, "price": p.price_open, "sl": p.sl, "tp": p.tp, "time": int(p.time)} for p in ps}
        if self._pos is None:         # lần đầu: chỉ ghi nhận, không báo lệnh cũ
            self._pos = now
            return
        with self.cfg_lock:
            on = self.cfg.get("positions", True)
        for t, p in now.items():
            if t not in self._pos:
                if on:
                    self.push("XIKE: mở lệnh " + p["side"] + " " + p["symbol"],
                              f"{p['volume']} lot giá {_fmt(p['price'])} · SL {_fmt(p['sl']) or '—'} · TP {_fmt(p['tp']) or '—'} · #{t}"
                              + self._sig_block(p["symbol"]),
                              3, "chart_with_upwards_trend" if p["side"] == "BUY" else "chart_with_downwards_trend")
                if self.on_open:
                    self._hook(self.on_open, t, p)
        for t, p in self._pos.items():
            if t not in now:
                self._closed(t, p, on)
        self._pos = now

    def _hook(self, fn, *args):
        try:
            fn(*args)
        except Exception as e:     # ảnh lệnh lỗi không được làm dừng cảnh báo
            self.last_error = "lỗi chụp ảnh lệnh: " + str(e)[:150]

    def _closed(self, ticket, p, notify=True):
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
            try:                                         # lý do thật: VPS tự đóng trước cuối tuần, SL hoà vốn
                import bao_cao
                k = bao_cao.exit_kind({"reason": int(getattr(last, "reason", -1)), "cmt": str(getattr(last, "comment", "") or ""),
                                       "pin": float(p.get("price") or 0), "pout": float(last.price or 0),
                                       "side": 1 if p.get("side") == "BUY" else -1})
                if k in ("be", "weekend", "ext"):
                    reason = bao_cao.EXIT_VI[k]
            except Exception:
                pass
        price = (" giá " + _fmt(last.price)) if last is not None else ""
        sign = "+" if net >= 0 else ""
        if self.on_close:
            self._hook(self.on_close, ticket, p, {"price": last.price if last is not None else 0,
                                                  "time": int(last.time) if last is not None else 0,
                                                  "net": round(net, 2), "reason": reason})
        if not notify:
            return
        self.push("XIKE: " + p["side"] + " " + p["symbol"] + " " + reason + " · " + sign + f"{net:.2f}",
                  f"{p['volume']} lot vào {_fmt(p['price'])}{price} · #{ticket}" + self._sig_block(p["symbol"]),
                  4 if reason in ("chạm SL", "bị cắt (stop out)") else 3,
                  "moneybag" if net >= 0 else "small_red_triangle_down")

    # ----- sự cố VPS / MT5 -----
    def _health_problems(self):
        """Sự cố đang có: {mã: (tiêu đề, chi tiết)}."""
        m = self.mt5
        out = {}
        now = time.time()
        with self.lock:
            t = m.terminal_info()
            if t is None and self.reconnect and now - self._reconn_at > 60:
                self._reconn_at = now                    # thử mở lại MT5 mỗi phút
                try:
                    self.reconnect()
                except Exception:
                    pass
                t = m.terminal_info()
            a = m.account_info() if t is not None else None
            ticks = {}
            if t is not None and t.connected:
                for sym in self.symbols:
                    try:
                        ticks[sym] = m.symbol_info_tick(sym)
                    except Exception:
                        ticks[sym] = None
        if t is None:
            out["mt5"] = ("MT5 không chạy", "Cầu nối XIKE không nối được MT5 (MT5 bị tắt hoặc treo). Cầu nối tự thử mở lại mỗi phút; "
                          "vẫn báo thì vào VPS mở MT5 và đăng nhập. Lệnh đang mở vẫn còn SL/TP trên sàn.")
            return out
        if a is None or not a.login:
            out["login"] = ("MT5 chưa đăng nhập tài khoản", "Vào app → Cài đặt → Tài khoản để đăng nhập lại, hoặc đăng nhập trong MT5 trên VPS.")
        if not t.connected:
            out["conn"] = ("MT5 mất kết nối tới sàn", "MT5 trên VPS không nối được server sàn (mạng VPS lỗi hoặc sàn bảo trì). "
                           "Trong lúc này VPS không đặt, đóng hay tự dời SL được; SL/TP đã đặt vẫn nằm trên sàn.")
        if not t.trade_allowed:
            out["algo"] = ("Nút Algo Trading trong MT5 đang tắt", "VPS không đặt, đóng hay tự dời SL được. Vào VPS, bấm nút Algo Trading "
                           "trên thanh công cụ MT5 cho xanh lại.")
        if a is not None and a.login:
            if not getattr(a, "trade_allowed", True):
                out["acct"] = ("Tài khoản MT5 không được giao dịch", "Có thể đang đăng nhập bằng mật khẩu chỉ xem (investor) hoặc tài khoản bị khoá.")
            elif not getattr(a, "trade_expert", True):
                out["expert"] = ("Sàn không cho đặt lệnh tự động", "Tài khoản này không cho Expert Advisor / Python đặt lệnh. Liên hệ sàn.")
        # Giá đứng yên: thị trường đang mở (đã mở ít nhất 10 phút) mà tick không đổi 5 phút
        for sym, tk in ticks.items():
            if tk is None:
                continue
            msc = getattr(tk, "time_msc", 0) or getattr(tk, "time", 0)
            seen = self._tick_seen.get(sym)
            if seen is None or (msc and msc != seen[0]):
                seen = self._tick_seen[sym] = (msc, now)
            quiet = now - seen[1]
            if gold_open(now) and gold_open(now - 600) and now - self.started > 300 and quiet > 300:
                out["stale_" + sym] = ("Giá " + sym + " đứng yên " + _dur(quiet),
                                       "Thị trường đang mở mà MT5 không nhận giá mới. Có thể MT5 treo, mạng VPS chập chờn, hoặc hôm nay là ngày lễ. "
                                       "Vào VPS kiểm tra MT5 (Market Watch).")
        return out

    def _check_health(self):
        with self.cfg_lock:
            on = (self.cfg.get("health") or {}).get("on", True)
        probs = self._health_problems()
        now = time.time()
        for code, (title, detail) in probs.items():
            h = self._hp.get(code)
            if h is None:
                h = self._hp[code] = {"since": now, "sent": 0.0}
            h["title"], h["detail"] = title, detail
            # chờ 90 giây (MT5 hay mất kết nối vài giây rồi tự nối lại); chưa hết thì nhắc lại mỗi 2 giờ
            due = (now - h["since"] >= 90) if not h["sent"] else (now - h["sent"] >= 2 * 3600)
            if on and due:
                again = " (đã " + _dur(now - h["since"]) + ")" if h["sent"] else ""
                if self.push("XIKE 🚨 " + title + again, detail, 5, "rotating_light"):
                    h["sent"] = now
        for code in list(self._hp):
            if code not in probs:
                h = self._hp.pop(code)
                if h["sent"] and on:
                    self.push("XIKE ✅ Hết sự cố: " + h["title"].split(" đứng yên")[0] + (" đã chạy lại" if code.startswith("stale_") else ""),
                              "Đã bình thường lại sau " + _dur(now - h["since"]) + ".", 3, "white_check_mark")

    # ----- Kết quả XIKE đổi sang MUA / BÁN -----
    def _news_hard(self, now):
        """Tin mạnh trong khoảng 30 phút tới hoặc vừa ra 15 phút (Kết quả trong app ĐỨNG NGOÀI lúc này)."""
        with self.cfg_lock:
            n = dict(self.cfg.get("news") or {})
        evs = [e for e in self._news_wanted(n) if e.get("impact") == "High" and now - 900 <= e["t"] <= now + 1800]
        return min(evs, key=lambda e: e["t"]) if evs else None

    def _check_verdict(self):
        with self.cfg_lock:
            v = dict(self.cfg.get("verdict") or {})
        if not v.get("on"):
            self.verdict_now = {}
            return
        tf = v.get("tf", "M30")
        if tf not in TF_SEC:
            return
        m = self.mt5
        for sym in self.symbols:
            key = (sym, tf)
            with self.lock:
                head = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 2)
            if head is None or len(head) < 2:
                continue
            closed = int(head[0]["time"])
            if self._vd_bar.get(key) == closed:
                continue
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 1000)
                tk = m.symbol_info_tick(sym)
            if rates is None or len(rates) < BT_WARM + 50:
                self._vd_bar[key] = closed
                continue
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            if bars[-2][0] != closed:
                continue                                 # nến mới vừa mở giữa hai lần đọc: lần sau đọc lại
            idx = len(bars) - 2
            dirs, info = verdict_dirs(bars, detail_from=idx)
            lean = dirs[idx]
            now = time.time()
            stand = ""
            news = self._news_hard(now) if lean and v.get("news", True) else None
            if news:
                stand = "tin mạnh " + (news_vi(news["title"]) or news["title"])
            d = info.get(idx) or {}
            if not lean and d.get("al"):
                stand = vd_wait(d)
            final = 0 if stand else lean
            strong = 1 if final and d.get("strong") else 0
            pw = d.get("pow") or {}
            self.verdict_now[sym] = {"tf": tf, "rule": XK_RULE, "bar": bars[idx][0], "final": final, "lean": lean, "trend": d.get("trend", 0),
                                     "strong": bool(lean and d.get("strong")), "sst": d.get("sst", 0),
                                     "al": d.get("al") or [0, 0, 0, 0], "clear": bool(d.get("clear")),
                                     "pct": pw.get("pct"), "grow": pw.get("grow", 0),
                                     "stand": stand, "t": int(now)}
            first = key not in self._vd_last
            prev = self._vd_last.get(key, (0, 0, "", 0))
            self._vd_bar[key] = closed
            self._vd_last[key] = (final, d.get("trend", 0), stand, strong)
            leg = self._vd_leg.get(key)
            if leg is None or leg[0] != d.get("trend", 0) or len(leg) < 4:   # MACD đổi hướng: đợt mới [hướng, đã báo MUA/BÁN, đã báo MẠNH, nến MUA/BÁN gần nhất]
                leg = self._vd_leg[key] = [d.get("trend", 0), False, False, 0]
            last_on = leg[3]
            if final:
                leg[3] = closed
            if first:                                    # lần đầu sau khi mở: chỉ ghi nhận, không báo điều đang diễn ra
                leg[1] = leg[1] or bool(final)
                leg[2] = leg[2] or bool(strong)
                continue
            if not final:
                continue
            became = strong and not (prev[3] and prev[0] == final)
            if became and not leg[2]:                    # Stoch RSI vừa vượt 80 / xuống 20 cùng chiều MACD: MUA MẠNH / BÁN MẠNH
                leg[1] = leg[2] = True
                self._verdict_push(sym, tf, bars, idx, dirs, d, final, prev, tk, True)
            elif final != prev[0]:
                if leg[1] and prev[1] == final and not prev[2].startswith("tin mạnh") and last_on and closed - last_on <= 3 * TF_SEC[tf]:
                    continue                             # cùng đợt MACD, chỉ đứng ngoài 1–2 nến (Stoch RSI nhấp nháy) rồi về lại: không báo lại
                leg[1] = True
                self._verdict_push(sym, tf, bars, idx, dirs, d, final, prev, tk, bool(strong))

    def _check_combo(self):
        """⚡ Cảnh báo đặc biệt trên nến vừa đóng: MACD và Stoch RSI cùng chiều (bậc 2), thêm TRIX / EMA 34/80 cùng chiều (bậc 3),
        cả 4 cùng chiều (bậc 4). Một đợt cùng chiều (MACD và Stoch RSI giữ cùng một hướng) chỉ báo khi lên bậc cao hơn bậc đã báo,
        từ bậc đặt trong app. Lệch 1–2 nến rồi về lại cùng chiều vẫn tính là đợt cũ (không báo lại)."""
        with self.cfg_lock:
            w = dict(self.cfg.get("combo") or {})
        if not w.get("on"):
            self.combo_now = {}
            return
        tf = w.get("tf", "M30")
        lo = int(w.get("min", 2) or 2)
        if tf not in TF_SEC:
            return
        m = self.mt5
        for sym in self.symbols:
            key = (sym, tf)
            with self.lock:
                head = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 2)
            if head is None or len(head) < 2:
                continue
            closed = int(head[0]["time"])
            if self._cb_bar.get(key) == closed:
                continue
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 1000)
            if rates is None or len(rates) < BT_WARM + 50:
                self._cb_bar[key] = closed
                continue
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            if bars[-2][0] != closed:
                continue                                 # nến mới vừa mở giữa hai lần đọc: lần sau đọc lại
            idx = len(bars) - 2
            self._cb_bar[key] = closed
            _dirs, info = verdict_dirs(bars, detail_from=idx)
            d = info.get(idx) or {}
            side, tier, parts = combo_tier(d.get("al"))
            self.combo_now[sym] = {"tf": tf, "bar": bars[idx][0], "dir": side, "tier": tier, "parts": parts, "t": int(time.time())}
            run = self._cb_run.get(key)
            if run is None:                              # lần đầu sau khi mở: chỉ ghi nhận, không báo điều đang diễn ra
                self._cb_run[key] = {"dir": side, "max": tier, "on": closed if side else 0}
                continue
            if not side:
                continue
            if run["dir"] != side or closed - run["on"] > 3 * TF_SEC[tf]:
                run = self._cb_run[key] = {"dir": side, "max": 0, "on": closed}
            run["on"] = closed
            if tier > run["max"] and tier >= lo:
                run["max"] = tier
                if tier == 2 and self._vd_sent.get(key) == (closed, side):
                    continue                             # 🧭 Kết quả vừa báo đúng tín hiệu này (đã ghi bậc ⚡): không báo hai lần
                self._combo_push(sym, tf, bars, idx, d, side, tier, parts)

    def _combo_push(self, sym, tf, bars, idx, d, side, tier, parts):
        buy = side > 0
        word = "MUA" if buy else "BÁN"
        icon, tag, pr = COMBO_LOOK[tier]
        al = list(d.get("al") or [0, 0, 0, 0])
        arrow = lambda x: "▲" if x > 0 else "▼" if x < 0 else "–"     # noqa: E731
        state = " · ".join(n + " " + arrow(al[i]) for i, n in ((1, "MACD"), (3, "Stoch RSI"), (2, "TRIX"), (0, "EMA 34/80")))
        miss = [n for i, n in ((2, "TRIX"), (0, "EMA 34/80")) if al[i] != side]
        lines = ["Nến " + tf + " " + self._when(bars[idx][0])[4:] + " đóng " + _fmt(bars[idx][4]) + ".",
                 ("Cả 4 chỉ báo" if tier == 4 else str(tier) + "/4 chỉ báo") + " cùng " + ("Mua" if buy else "Bán") + ": " + " + ".join(parts) + ".",
                 state + "."]
        if miss:
            lines.append("Chưa cùng chiều: " + ", ".join(miss) + ("" if tier < 3 else " (lên đủ 4 sẽ báo tiếp)") + ".")
        kk = d.get("k", math.nan)
        lines.append("Stoch RSI" + (" K " + str(round(kk)) if _fin(kk) else "") + " " + sr_text(d.get("sst", 0), d.get("srun", 1)) + ".")
        pw = d.get("pow")
        if pw:
            lines.append(pow_word(pw["pct"]) + ": cột MACD cao hơn " + str(pw["pct"]) + "% số cột trong " + str(MACD_PCT_N) + " nến gần nhất.")
        lines += boll_note(boll_at(bars, idx), side)
        lines.append("MACD và Stoch RSI cùng chiều là tín hiệu vào lệnh theo Kết quả XIKE. Bạn tự quyết: kiểm tra tin mạnh và SL trước khi vào.")
        tab = sig_table(bars, idx, tf, self._when(bars[idx][0]), info=d)
        if tab:
            lines += ["", tab]
        title = icon + " XIKE ĐẶC BIỆT " + tf + ": " + ("CẢ 4 CÙNG " + word if tier == 4 else " + ".join(parts) + " cùng " + word) + " · " + sym
        self.push(title, "\n".join(lines), pr, tag)

    def _check_boll(self):
        """🔺🔻 Giá chạm dải trên / dải dưới BOLL 20/2: báo ngay khi giá đang chạy tới dải (dải tính cả nến đang chạy, giống biểu đồ).
        Râu nến chạm giữa hai lần đọc thì báo lúc nến đóng. Giá bám dải nhiều nến chỉ báo một lần (boll_fresh)."""
        with self.cfg_lock:
            w = dict(self.cfg.get("boll") or {})
        tf = BOLL_TF
        if not w.get("on"):
            self.boll_now = {}
            return
        m = self.mt5
        for sym in self.symbols:
            key = (sym, tf)
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, BOLL_N + 30)
            if rates is None or len(rates) < BOLL_N + 5:
                continue
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            arr, i = boll_arr([b[4] for b in bars]), len(bars) - 1
            px, run, fire = bars[i][4], self._bb_run.get(key), []
            if run is None:                              # lần đầu sau khi mở: ghi nhận đợt chạm đang có, không báo lại
                run = self._bb_run[key] = {s: next((bars[j][0] for j in range(i, BOLL_N - 1, -1) if boll_hit(bars, arr, j, s)), None) for s in (1, -1)}
                run["bar"], run["back"] = bars[i - 1][0], {1: False, -1: False}
            back = run["back"]                           # đã thấy giá về đường giữa sau lần chạm gần nhất (kể cả trong cùng nến)
            for s in (1, -1):
                if run["bar"] != bars[i - 1][0] and boll_hit(bars, arr, i - 1, s) and (run[s] or 0) < bars[i - 1][0]:
                    if back[s] or boll_fresh(bars, arr, i - 1, s, run[s]):
                        fire.append((s, i - 1))
                    run[s], back[s] = bars[i - 1][0], False
                band = arr[1][i] if s > 0 else arr[2][i]
                if arr[1][i] > arr[2][i] and (px - band) * s >= 0:
                    if (back[s] and run[s] != bars[i][0]) or boll_fresh(bars, arr, i, s, run[s]):
                        fire.append((s, i))
                    run[s], back[s] = bars[i][0], False
                elif run[s] and (px - arr[0][i]) * s <= 0:
                    back[s] = True
            run["bar"] = bars[i - 1][0]
            self.boll_now[sym] = {"tf": tf, "u": round(arr[1][i], 2), "m": round(arr[0][i], 2), "l": round(arr[2][i], 2), "px": px,
                                  "up": run[1], "dn": run[-1], "t": int(time.time())}
            for s, j in fire:
                self._boll_push(sym, tf, bars, arr, j, s, j == i)

    def _boll_push(self, sym, tf, bars, arr, j, s, live):
        up = s > 0
        name, band, px = "dải " + ("trên" if up else "dưới"), arr[1][j] if up else arr[2][j], bars[-1][4]
        f2 = lambda x: format(x, ".2f")                              # noqa: E731
        if live:
            lines = ["Giá " + f2(px) + " vừa chạm " + name + " BOLL 20/2 (" + f2(band) + "), nến " + tf + " đang chạy."]
        else:
            lines = ["Nến " + tf + " " + self._when(bars[j][0])[4:] + " đã chạm " + name + " BOLL 20/2 (" + f2(band) + "), đóng " + f2(bars[j][4]) + "."]
        lines.append("Dải trên " + f2(arr[1][j]) + " · giữa " + f2(arr[0][j]) + " · dưới " + f2(arr[2][j]) + ". Giá cách đường giữa " + f2(abs(px - arr[0][j])) + " giá.")
        try:
            with self.lock:
                rates = self.mt5.copy_rates_from_pos(sym, getattr(self.mt5, "TIMEFRAME_" + tf), 0, 400)
            full = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            lines.append(boll_read(boll_trend(full, len(full) - 2), s))
        except Exception:
            pass
        lines.append("Chạm dải BOLL chưa phải tín hiệu vào lệnh: vẫn theo Kết quả XIKE (MACD và Stoch RSI cùng chiều), kiểm tra tin mạnh và SL trước khi vào.")
        self.push(("🔺" if up else "🔻") + " XIKE ĐẶC BIỆT " + tf + ": BOLL CHẠM " + ("DẢI TRÊN " if up else "DẢI DƯỚI ") + f2(band) + " · " + sym,
                  "\n".join(x for x in lines if x) + self._sig_block(sym, tf), 4, "bell")

    def _check_mweak(self):
        """📉 Lực mua / bán theo cột MACD (giống "cột X% · lực ... yếu đi" trong bảng tín hiệu): trên nến vừa đóng, cột đang thấp dần
        và % cột tụt về mức đặt (mặc định 46%) trở xuống, sau khi trong cùng đợt MACD đã từng cao hơn mức đó: báo một lần mỗi đợt."""
        with self.cfg_lock:
            w = dict(self.cfg.get("mweak") or {})
        if not w.get("on"):
            self.mweak_now = {}
            return
        tf, ek = w.get("tf", "M30"), float(w.get("ema", 0.5) or 0)
        thr = (int(w.get("pct_buy", w.get("pct", 46))), int(w.get("pct_sell", w.get("pct", 46))))   # (lực mua → SELL, lực bán → BUY)
        an = int(w.get("atr", 14) or 14)
        zon = bool(w.get("zone", True))
        trd = bool(w.get("trend", True))
        if tf not in TF_SEC:
            return
        m = self.mt5
        for sym in self.symbols:
            key = (sym, tf)
            with self.lock:
                head = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 2)
            if head is None or len(head) < 2:
                continue
            closed = int(head[0]["time"])
            if self._mw_bar.get(key) == closed:
                continue
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 600)
            if rates is None or len(rates) < 150:
                self._mw_bar[key] = closed
                continue
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            if bars[-2][0] != closed:
                continue                                 # nến mới vừa mở giữa hai lần đọc: lần sau đọc lại
            idx = len(bars) - 2
            self._mw_bar[key] = closed
            res = mweak_scan(bars, idx, thr, ek, an)
            if res is None:
                continue
            pw = res["pw"]
            old = self.mweak_now.get(sym) or {}
            self.mweak_now[sym] = {"tf": tf, "bar": bars[idx][0], "pct": pw["pct"], "dir": pw["dir"], "grow": pw["grow"],
                                   "run": pw["run"], "peak": res["peak"], "thr": res["thr"], "thr_buy": thr[0], "thr_sell": thr[1], "ema": ek, "atr": an, "gap_atr": res["gap_atr"],
                                   "zone": zon, "trend": trd, "skip": old.get("skip"), "t": int(time.time())}
            st = self._mw_state.get(key)
            if st is None or st["wave"] != res["wave"]:
                # lần đầu thấy đợt này (vừa mở VPS / đợt MACD mới): đã chạm mức ở nến trước trong đợt thì coi như đã báo
                st = self._mw_state[key] = {"wave": res["wave"], "sent": res["before"]}
            if st["sent"] or not res["hit"]:
                continue
            st["sent"] = True                            # lần chạm mức đầu tiên của đợt quyết định: lọc thì bỏ cả đợt
            why = "ema" if res["filt"] else "zone" if zon and res["zfilt"] else "trend" if trd and res["tfilt"] else ""
            if why:
                self.mweak_now[sym]["skip"] = {"bar": bars[idx][0], "dir": pw["dir"], "pct": pw["pct"], "gap_atr": res["gap_atr"], "why": why}
                continue
            res["zone_on"] = zon or trd
            self._mweak_push(sym, tf, bars, idx, res, res["thr"])

    def _mweak_push(self, sym, tf, bars, idx, res, thr):
        pw = res["pw"]
        buy = pw["dir"] > 0
        s = "mua" if buy else "bán"
        lo = "thấp" if buy else "nông"
        txt = ("Nến " + tf + " đóng " + _fmt(bars[idx][4]) + " (" + self._when(bars[idx][0]) + "). Cột MACD " + ("Mua" if buy else "Bán")
               + " giảm về " + str(pw["pct"]) + "% (mức báo ≤ " + str(thr) + "%), đỉnh đợt " + str(res["peak"]) + "% cách đây "
               + str(res["peak_ago"]) + " nến; cột " + lo + " dần " + str(max(1, pw["run"])) + " nến liền, còn "
               + str(pw.get("of_peak", 100)) + "% so với cột mạnh nhất của đợt"
               + (". EMA 34/80 cách nhau " + format(res["gap"], ".2f") + " giá (" + format(res["gap_atr"], ".1f") + " ATR" + str(res.get("atr_n", 14)) + "), không đi sát nhau. "
                  if res["gap_atr"] is not None else ". ")
               + (("Nến " + {"above": "nằm trên", "below": "nằm dưới", "in": "nằm trong"}.get(res.get("pos"), "chạm") + " vùng EMA 34–80, EMA 34 "
                   + ("trên" if res.get("e_up") else "dưới") + " EMA 80 (lọc vùng EMA: đạt). ") if res.get("zone_on") and res.get("pos") else "")
               + ("Lực mua yếu đi: cẩn thận giá chững hoặc quay xuống; lệnh MUA đang lời thì cân nhắc chốt bớt hoặc dời SL."
                  if buy else "Lực bán yếu đi: cẩn thận giá hồi lên; lệnh BÁN đang lời thì cân nhắc chốt bớt hoặc dời SL."))
        self.push("XIKE 📉 " + ("SELL" if buy else "BUY") + " · lực " + s + " MACD yếu còn " + str(pw["pct"]) + "% · " + tf + " " + sym,
                  txt + self._sig_block(sym, tf), 4, "chart_with_downwards_trend" if buy else "chart_with_upwards_trend")

    def htf_dirs(self, sym, tf):
        """Kết quả trên 2 khung lớn hơn tf (nến đã đóng gần nhất, MACD, Stoch RSI cùng chiều, chưa tính tin):
        [{tf, d: 1 / -1 / 0 / None (chưa đủ nến), strong}]. Mỗi khung tính lại tối đa 1 lần mỗi phút. Gọi khi KHÔNG giữ lock."""
        out, now, m = [], time.time(), self.mt5
        for h in HTF2.get(tf, ()):
            c = self._htf.get((sym, h))
            if not c or now - c[0] > 60:
                r = None
                try:
                    with self.lock:
                        rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + h), 0, 400)
                    if rates is not None and len(rates) >= BT_WARM + 10:
                        bars = [(int(x["time"]), float(x["open"]), float(x["high"]), float(x["low"]), float(x["close"])) for x in rates]
                        idx = len(bars) - 2
                        dirs, info = verdict_dirs(bars, detail_from=idx)
                        r = {"tf": h, "d": dirs[idx], "strong": bool(dirs[idx] and (info.get(idx) or {}).get("strong"))}
                except Exception:
                    r = None
                c = self._htf[(sym, h)] = (now, r)
            out.append(c[1] or {"tf": h, "d": None, "strong": False})
        return out

    @staticmethod
    def htf_text(htf, side):
        """Chữ đồng thuận nhiều khung cho thông báo, vd "H1 MUA ✓ · H4 BÁN ✗ (thuận 1/2 khung lớn)"."""
        parts, ok, n, opp = [], 0, 0, 0
        for h in htf:
            d = h.get("d")
            if d is None:
                continue
            w = ("MUA" if d > 0 else "BÁN" if d < 0 else "ĐỨNG NGOÀI") + (" MẠNH" if d and h.get("strong") else "")
            mark = " ✓" if side and d == side else " ✗" if side and d == -side else ""
            parts.append(h["tf"] + " " + w + mark)
            if side:
                n += 1
                ok += d == side
                opp += d == -side
        if not parts:
            return ""
        tail = (" (thuận cả " + str(n) + " khung lớn)" if ok == n else " (ngược cả " + str(n) + " khung lớn)" if opp == n else
                " (ngược khung lớn)" if not ok and opp else " (khung lớn đứng ngoài)" if not ok else
                " (thuận " + str(ok) + "/" + str(n) + " khung lớn)") if side and n else ""
        return " · ".join(parts) + tail

    def verdict_for(self, sym, tf=None):
        """Kết quả XIKE trên nến vừa đóng cho widget màn hình chính (cùng cách bảng Chỉ báo XIKE, kể cả tin mạnh).
        Mỗi nến chỉ tính một lần. Gọi khi KHÔNG giữ lock. Trả dict gọn hoặc None khi chưa đủ nến."""
        with self.cfg_lock:
            v = dict(self.cfg.get("verdict") or {})
        tf = tf or (v.get("tf") if v.get("tf") in TF_SEC else "M30")
        m, key = self.mt5, (sym, tf)
        with self.lock:
            head = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 2)
        if head is None or len(head) < 2:
            return None
        closed = int(head[0]["time"])
        c = self._wd.get(key)
        if not c or c[0] != closed:
            with self.lock:
                rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 1000)
            if rates is None or len(rates) < BT_WARM + 50:
                return None
            bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
            if bars[-2][0] != closed:
                return c[2] if c else None              # nến mới vừa mở giữa hai lần đọc: dùng kết quả cũ
            idx = len(bars) - 2
            dirs, info = verdict_dirs(bars, detail_from=idx)
            c = (closed, dirs[idx], info.get(idx) or {}, None)
            self._wd[key] = c
        lean, d = c[1], c[2]
        now = time.time()
        stand = ""
        news = self._news_hard(now) if lean and v.get("news", True) else None
        if news:
            stand = "tin mạnh"
        if not lean and d.get("al"):
            al = d["al"]                                 # ngắn cho vừa widget: "MACD ▲ RSI ▼"
            stand = " ".join(n + " " + ("▲" if x > 0 else "▼" if x < 0 else "–") for n, x in (("MACD", al[1]), ("RSI", al[3])))
        final = 0 if stand else lean
        pw = d.get("pow") or {}
        return {"tf": tf, "final": final, "strong": bool(final and d.get("strong")), "trend": d.get("trend", 0),
                "al": d.get("al") or [0, 0, 0, 0], "clear": bool(final and d.get("clear")),
                "pct": pw.get("pct"), "stand": stand, "bar": closed, "htf": self.htf_dirs(sym, tf)}

    def _verdict_push(self, sym, tf, bars, idx, dirs, d, side, prev, tk, strong=False):
        self._vd_sent[(sym, tf)] = (bars[idx][0], side)
        buy = side > 0
        word = ("MUA" if buy else "BÁN") + (" MẠNH" if strong else "")
        atr = atr14(bars)
        A = atr[idx]
        bid, ask = (getattr(tk, "bid", 0) or 0), (getattr(tk, "ask", 0) or 0)
        px = (ask if buy else bid) or bars[idx][4]
        sp = (ask - bid) if bid and ask and ask > bid else 0.3
        pw = d.get("pow")
        why = []                                         # trong ngoặc: % cột MACD, hist
        if pw:
            why.append(pow_word(pw["pct"]) + ": cột MACD cao hơn " + str(pw["pct"]) + "% số cột trong " + str(MACD_PCT_N) + " nến gần nhất")
        if _fin(d.get("hist", math.nan)):
            why.append("hist " + format(d["hist"], ".2f"))
        try:
            htf = self.htf_text(self.htf_dirs(sym, tf), side)
        except Exception:
            htf = ""
        al = d.get("al") or [0, 0, 0, 0]
        kk = d.get("k", math.nan)
        tab = sig_table(bars, idx, tf, self._when(bars[idx][0]), info=d)
        lines = ["Nến " + tf + " đóng " + _fmt(bars[idx][4]) + "."] + ([tab, ""] if tab else []) + [
                 "MACD và Stoch RSI cùng " + ("Mua" if buy else "Bán") + ": Stoch RSI"
                 + (" K " + str(round(kk)) if _fin(kk) else "") + " " + sr_text(d.get("sst", 0), d.get("srun", 1))
                 + (" · cột MACD " + ", ".join(why) if why else "") + ".",
                 ("EMA 34/80 cùng chiều (EMA 34 " + ("trên" if buy else "dưới") + " EMA 80): xu hướng đã rõ.") if al[0] == side else
                 ("EMA 34/80 còn ngược chiều (xu hướng " + ("giảm" if buy else "tăng") + "): xu hướng chưa rõ, nên đánh lot nhỏ.")]
        lines.append("TRIX cùng chiều: tín hiệu chắc hơn." if al[2] == side else
                     "TRIX còn ngược chiều: tín hiệu sớm, nên đánh lot nhỏ hoặc chờ TRIX cắt " + ("lên" if buy else "xuống") + ".")
        lines += boll_note(boll_at(bars, idx), side)
        _cs, tier, parts = combo_tier(al)
        if tier:
            lines.append(COMBO_LOOK[tier][0] + " Bậc " + str(tier) + "/4: " + " + ".join(parts) + " cùng " + ("Mua" if buy else "Bán") + ".")
        if htf:
            lines.append("Khung lớn: " + htf + ".")
        f = macd_force(pw)
        if f:
            lines.append(f["tag"] + ": " + f["text"] + ".")
        if pw and pw["pct"] < 40:
            lines.append("Cột MACD còn thấp (" + str(pw["pct"]) + "%): xu hướng yếu, dễ đi ngang hoặc đảo, nên đánh lot nhỏ.")
        if strong and prev[0] == side:
            lines.append("Kết quả đã là " + ("MUA" if buy else "BÁN") + " từ trước, giờ Stoch RSI " + ("vượt 80" if buy else "xuống 20") + ": " + word + ".")
        elif prev[0] == -side:
            lines.append("Đảo chiều: trước đó Kết quả là " + ("BÁN" if buy else "MUA") + ".")
        elif prev[2]:
            lines.append("Nến trước đứng ngoài vì " + prev[2] + ".")
        if px > 0:                                       # luật đặt lệnh: SL 20 giá (200 pip), TP 20 giá
            sl = px - SL_FIX if buy else px + SL_FIX
            tp = px + TP_FIX if buy else px - TP_FIX
            lines.append("Gợi ý: vào ~" + _fmt(round(px, 2)) + " · SL " + _fmt(round(sl, 2)) + " · TP " + _fmt(round(tp, 2))
                         + " (SL " + format(SL_FIX, "g") + " giá, TP " + format(TP_FIX, "g") + " giá).")
            try:
                st = win_sim(bars[:-1], [1.0] * (len(bars) - 1), dirs[:-1], side, SL_FIX, TP_FIX, sp)[1]
                if st["n"] >= 30:
                    lines.append("Thống kê " + str(len(bars) - 1) + " nến " + tf + ": vào " + ("Mua" if buy else "Bán")
                                 + " lúc XIKE cùng hướng, SL/TP như trên thắng " + str(round(st["p"] * 100)) + "% ("
                                 + str(st["n"]) + " lần), hoà vốn cần " + str(round(100 * SL_FIX / (SL_FIX + TP_FIX))) + "%.")
            except Exception:
                pass
        lines.append("Chỉ là gợi ý: mở app xem biểu đồ trước khi vào lệnh.")
        head = (word + " (Stoch RSI " + ("vượt 80" if buy else "xuống 20") + ")") if strong and prev[0] == side else "Kết quả đổi sang " + word
        self.push("XIKE " + ("🟢" if buy else "🔴") + " " + tf + ": " + head + " · " + sym,
                  "\n".join(lines), 4, "green_circle" if buy else "red_circle")

    # ----- cuối tuần: nhắc / tự đóng lệnh trước khi thị trường nghỉ -----
    # ----- 📊 báo cáo tuần -----
    def report_make(self, ws, to):
        """Báo cáo của tuần bắt đầu ws, tính tới lúc to (giây UTC). Trả (tiêu đề, nội dung, số lệnh)."""
        m = self.mt5
        with self.lock:
            off = int(self.offset() or 0) if self.offset else 0
            a = m.account_info()
        if a is None:
            raise ValueError("Chưa đọc được tài khoản MT5")
        trades, cash = bao_cao.fetch(m, self.lock, ws, to, off)
        prev, _ = bao_cao.fetch(m, self.lock, ws - 7 * 86400, ws, off)
        with self.cfg_lock:
            v = dict(self.cfg.get("verdict") or {})
        tf = v.get("tf", "M30") if v.get("tf") in TF_SEC else "M30"
        try:
            xk = bao_cao.xike_at(m, self.lock, trades, off, tf, TF_SEC[tf], verdict_dirs, BT_WARM)
        except Exception:
            xk = {}                                      # thiếu nến: bỏ phần Kết quả XIKE, vẫn gửi báo cáo
        nk = None
        hook = getattr(self, "report_extra", None)        # 📓 Nhật Ký gấp thếp (agent_vps.Agent.journal_week)
        if hook:
            try:
                nk = hook(ws, to, float(a.balance), a.currency, trades, cash)
            except Exception:
                nk = None                                # lỗi phần Nhật Ký: vẫn gửi báo cáo
        title, text = bao_cao.build(trades, prev, float(a.balance), a.currency, cash, ws, to, xk, tf, nk)
        return title, text, len(trades)

    def report_send(self, manual=False):
        """Gửi báo cáo tuần này (tính tới bây giờ). Bấm gửi ngay lúc đầu tuần chưa có lệnh nào: gửi báo cáo tuần trước."""
        if not self._rp_busy.acquire(blocking=False):
            raise ValueError("Đang làm báo cáo, chờ một chút")
        try:
            with self.lock:
                if not self._ready():
                    raise ValueError("MT5 trên VPS chưa sẵn sàng, chưa làm được báo cáo")
            now = time.time()
            ws = bao_cao.week_start(now)
            title, text, n = self.report_make(ws, now)
            if manual and n == 0:
                title, text, n = self.report_make(ws - 7 * 86400, ws)
                ws -= 7 * 86400
            sent = self.push(title, text, 3, "bar_chart", mail_all=True)
            self._rp["last"] = {"title": title, "text": text, "at": int(now), "week": ws, "n": n}
            if not manual:
                # ntfy lỗi: thử lại mỗi phút, tối đa 5 lần (thư Gmail không gửi lặp nhờ chống trùng 10 phút)
                self._rp_tries = 0 if sent else getattr(self, "_rp_tries", 0) + 1
                if sent or self._rp_tries >= 5:
                    self._rp["sent_week"] = bao_cao.week_start(now)
                    self._rp_tries = 0
            try:
                tmp = self.rp_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self._rp, f, ensure_ascii=False)
                os.replace(tmp, self.rp_path)
            except OSError:
                pass
            if manual and not sent:
                raise ValueError("Đã làm báo cáo nhưng chưa gửi được qua ntfy: " + (self.last_error or "lỗi mạng"))
        finally:
            self._rp_busy.release()

    def _check_report(self):
        with self.cfg_lock:
            r = dict(self.cfg.get("report") or {})
        if not r.get("on", True):
            return
        now = time.time()
        ws = bao_cao.week_start(now)
        if self._rp.get("sent_week") == ws or now < bao_cao.due_at(ws, r.get("day", 5), r.get("hour", 6)):
            return
        try:                                             # VPS tắt đúng giờ gửi: gửi khi chạy lại, miễn còn trong tuần
            self.report_send()
        except ValueError:
            pass

    def _check_weekend(self):
        with self.cfg_lock:
            w = dict(self.cfg.get("weekend") or {})
        mode = w.get("mode", "remind")
        now = time.time()
        if mode == "off" or not gold_open(now):
            return
        close = week_close(now)
        left = close - now
        cmin = int(w.get("close_min", 10))
        if left > 61 * 60:
            return
        m = self.mt5
        with self.lock:
            ps = list(m.positions_get() or ())
            od = list(m.orders_get() or ())
        if mode == "close" and left <= cmin * 60 + 5:
            self._weekend_close(ps, od, w, close)
            return
        if not ps and not od:
            return
        stage = "15" if left <= 15 * 60 + 30 else "60"
        if mode == "close" and stage == "15" and cmin >= 15:
            return                                       # sắp tự đóng rồi, khỏi nhắc thêm
        if (close, stage) in self._wk_sent or (stage == "60" and (close, "15") in self._wk_sent):
            return
        self._wk_sent.add((close, stage))
        mins = max(1, int(round(left / 60)))
        rows = []
        for p in ps[:6]:
            side = "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL"
            rows.append(side + " " + _fmt(p.volume) + " " + p.symbol + " " + f"{p.profit + p.swap:+.2f}"
                        + " (SL " + (_fmt(p.sl) or "—") + " · TP " + (_fmt(p.tp) or "—") + ")")
        if len(ps) > 6:
            rows.append("… và " + str(len(ps) - 6) + " lệnh nữa")
        msg = ("Đang mở " + str(len(ps)) + " lệnh, tổng " + f"{sum(p.profit + p.swap for p in ps):+.2f}" + ": " + "; ".join(rows) + ". ") if ps else ""
        if od:
            msg += "Có " + str(len(od)) + " lệnh chờ. "
        msg += "Thị trường đóng lúc " + vn_text(close) + ", mở lại " + vn_text(week_open(now)) + " (giờ VN). Giữ qua cuối tuần, giá mở cửa có thể nhảy qua SL. "
        if mode == "close":
            msg += "VPS sẽ tự đóng hết lệnh đang mở lúc còn " + str(cmin) + " phút" + (" và huỷ lệnh chờ" if w.get("orders") else "") + "."
        else:
            msg += "Cân nhắc chốt bớt, dời SL hoặc đóng hẳn."
        self.push("XIKE ⏰ Còn " + str(mins) + " phút thị trường nghỉ cuối tuần", msg, 5 if stage == "15" else 4, "alarm_clock")

    def _weekend_close(self, ps, od, w, close):
        if not self.closer:
            return
        m = self.mt5
        done, fail = [], []
        for p in ps:
            n = self._wk_try.get(p.ticket, 0)
            if n >= 3:
                continue
            self._wk_try[p.ticket] = n + 1
            side = "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL"
            okk, txt = self.closer(p.ticket)
            label = side + " " + _fmt(p.volume) + " " + p.symbol + " #" + str(p.ticket)
            if okk:
                done.append(label + " " + f"{p.profit + p.swap:+.2f}")
            elif n + 1 >= 3:
                fail.append(label + ": " + txt)
        cancelled = 0
        if w.get("orders") and self.canceller:
            for o in od:
                n = self._wk_try.get(-o.ticket, 0)
                if n >= 3:
                    continue
                self._wk_try[-o.ticket] = n + 1
                if self.canceller(o.ticket)[0]:
                    cancelled += 1
        if done or cancelled:
            msg = ("Đã đóng " + str(len(done)) + " lệnh: " + "; ".join(done) + ". ") if done else ""
            if cancelled:
                msg += "Đã huỷ " + str(cancelled) + " lệnh chờ. "
            msg += "Thị trường mở lại " + vn_text(week_open(time.time())) + " (giờ VN)."
            self.push("XIKE ⏰ Đã tự đóng lệnh trước cuối tuần", msg, 4, "alarm_clock")
        if fail:
            self.push("XIKE 🚨 Không tự đóng được lệnh trước cuối tuần", "; ".join(fail) + ". Vào app đóng tay ngay.", 5, "rotating_light")
        if len(self._wk_try) > 200:
            self._wk_try = {}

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
                             "SL đã khoá lãi: có thể để lệnh chạy tới TP.") + f" · #{p.ticket}" + self._sig_block(p.symbol),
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
                          + " Mở app bấm 🤖 AI để phân tích kỹ. · #" + str(p.ticket)
                          + "\n\n" + sig_table(bars, idx, tf, self._when(bars[idx][0])),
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
            tab = ""
            for txt in signals_at(bars, idx, want):
                up = "BUY" in txt.upper()
                if not tab:
                    tab = sig_table(bars, idx, tf, self._when(bars[idx][0]))
                self.push("XIKE " + tf + ": " + txt + " · " + sym,
                          "Nến " + tf + " vừa đóng giá " + _fmt(bars[idx][4]) + ". Chỉ là tín hiệu chỉ báo, tự kiểm tra trước khi vào lệnh."
                          + ("\n\n" + tab if tab else ""),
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
