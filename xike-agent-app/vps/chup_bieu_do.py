"""Chụp biểu đồ XIKE trên VPS bằng trình duyệt chạy ngầm (Playwright + Chrome).

Mở chính trang AI XIKE (xike_chart.html = bản sao web/ai_1.html, cai_dat.ps1 chép sang), nạp nến MT5
và lệnh đang mở, rồi gọi aiSnapshot() của biểu đồ: được ảnh biểu đồ, bảng số liệu chỉ báo và thang giá
giống hệt lúc bấm nút 🤖 AI trong app. App dùng thang giá đó để vẽ entry/SL/TP lên ảnh.

Cần: pip install playwright, và Chrome đã cài (hoặc python -m playwright install chromium).
"""
import os
import pathlib
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.environ.get("XIKE_CHART_PAGE", os.path.join(HERE, "xike_chart.html"))
CHROME = os.environ.get("XIKE_CHROME", "")          # đường dẫn chrome.exe nếu muốn chỉ định

# Trang AI XIKE gọi app Android qua window.AndroidBridge; trên VPS không có app nên giả lập trả rỗng
FAKE_BRIDGE = """
window.AndroidBridge = { call(m, a, id) {
  const data = m === 'getSettings' ? { hasGemini: true } : m === 'listRules' ? { rules: [], imageCount: 0 } : '';
  setTimeout(() => { if (window.__resolve) window.__resolve(id, JSON.stringify({ ok: true, data })); }, 5);
} };
"""

SNAP_JS = """
({ bars, tf, name, positions }) => {
  setBase(bars, name);
  S.tf = tf;
  fitView();
  S.anchor = series(S.tf).bars.length - 1 + 6;
  clampAnchor();
  acctLast.positions = positions;
  acctLast.at = Date.now();
  resize();
  const s = aiSnapshot();
  if (s.error) return { error: s.error };
  return { text: s.text, image: s.image, axis: s.axis, last_x: s.last_x, pane: s.pane, now: s.now, tf: s.tf };
}
"""


class ChartError(Exception):
    pass


def _launch(p):
    if CHROME:
        return p.chromium.launch(executable_path=CHROME, headless=True)
    try:
        return p.chromium.launch(channel="chrome", headless=True)   # Chrome đã cài trên VPS
    except Exception:
        return p.chromium.launch(headless=True)                     # bản chromium của playwright


def snapshot(bars, tf, symbol, positions, timeout_ms=45000):
    """bars: [{t,o,h,l,c,v}] cũ -> mới (t giây UTC). Trả {text, image (data URL jpeg), axis, last_x, pane, now, tf}."""
    if not os.path.exists(PAGE):
        raise ChartError("Thiếu trang biểu đồ " + PAGE + " (chạy lại cai_dat.ps1)")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ChartError("Chưa cài playwright (chạy lại cai_dat.ps1)")
    with sync_playwright() as p:
        browser = _launch(p)
        try:
            ctx = browser.new_context(viewport={"width": 540, "height": 980}, device_scale_factor=2)
            ctx.set_default_timeout(timeout_ms)
            # Không tải gì từ Internet (font...), chỉ đọc trang trên máy
            ctx.route(re.compile(r"^https?://"), lambda route: route.abort())
            ctx.add_init_script(FAKE_BRIDGE)
            page = ctx.new_page()
            page.goto(pathlib.Path(PAGE).resolve().as_uri())
            page.wait_for_function("() => { const f = document.getElementById('xauFrame');"
                                   " return f && f.contentWindow && typeof f.contentWindow.aiSnapshot === 'function'; }")
            page.evaluate("() => show('chart')")
            page.wait_for_timeout(600)
            frame = next((f for f in page.frames if f != page.main_frame), None)
            if frame is None:
                raise ChartError("Không mở được khung biểu đồ")
            out = frame.evaluate(SNAP_JS, {"bars": bars, "tf": tf, "name": "Live Exness/MT5 qua VPS " + symbol,
                                           "positions": positions})
        finally:
            browser.close()
    if not out or out.get("error"):
        raise ChartError((out or {}).get("error") or "Biểu đồ không trả ảnh")
    return out
