"""Chụp thử từng chế độ trên máy ảo, kiểm tra kích thước và EXIF của ảnh lưu ra."""
import base64, io, re, subprocess, sys, time
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
PKG = "xike.camera"


def adb(*a, raw=False):
    r = subprocess.run(["adb", *a], capture_output=True, timeout=90)
    return r.stdout if raw else r.stdout.decode(errors="replace")


def show(name):
    im = Image.open(io.BytesIO(adb("exec-out", "screencap", "-p", raw=True))).convert("RGB")
    im.thumbnail((400, 900))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=60)
    print(f"SHOT {name} {base64.b64encode(b.getvalue()).decode()}", flush=True)


def nodes():
    for _ in range(5):
        adb("shell", "uiautomator", "dump", "/sdcard/u.xml")
        x = adb("shell", "cat", "/sdcard/u.xml")
        out = {}
        for n in re.findall(r"<node [^>]*>", x):
            t = re.search(r' text="([^"]*)"', n).group(1) or re.search(r'content-desc="([^"]*)"', n).group(1)
            b = list(map(int, re.findall(r"\d+", re.search(r'bounds="([^"]*)"', n).group(1))))
            if t:
                out[t.replace("&#10;", " ")] = ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
        if out:
            return out
        time.sleep(1)
    raise SystemExit("Không đọc được giao diện")


def tap(label):
    n = nodes()
    k = next((k for k in n if k == label or k.startswith(label + " ")), None)
    if k is None:
        raise SystemExit(f"Không thấy nút {label}: {list(n)}")
    adb("shell", "input", "tap", *map(str, n[k]))
    time.sleep(3)


def shoot(name, want=None):
    adb("logcat", "-c")
    tap("Chụp")
    end = time.time() + 120
    while time.time() < end:
        log = adb("logcat", "-d", "-s", "XiKeCamera:*", "AndroidRuntime:E")
        if "Đã lưu" in log or "lỗi" in log or "FATAL" in log:
            break
        time.sleep(1)
    print(name, log, flush=True)
    show(name)
    assert "Đã lưu" in log, f"{name}: không lưu được ảnh"
    f = adb("shell", "ls -t /sdcard/DCIM/XiKeCamera/*.jpg").split()[0]
    data = adb("exec-out", "cat", f, raw=True)
    im = Image.open(io.BytesIO(data))
    im.load()
    print(name, f, im.size, len(data), "EXIF orientation", im.getexif().get(274), flush=True)
    if want:
        assert im.size == want, (im.size, want)
    p = im.convert("RGB")
    p.thumbnail((400, 400))
    b = io.BytesIO()
    p.save(b, "JPEG", quality=70)
    print(f"SHOT {name}-photo {base64.b64encode(b.getvalue()).decode()}", flush=True)


# Máy ảo chậm hay báo ứng dụng hệ thống "isn't responding", che mất app. Lỗi sập của app vẫn được bắt qua logcat.
adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")
adb("install", "-r", sys.argv[1])
adb("shell", "pm", "grant", PKG, "android.permission.CAMERA")
adb("shell", "am", "start", "-n", f"{PKG}/.MainActivity")
time.sleep(12)
show("start")
print(list(nodes()), flush=True)
try:
    tap(next(k for k in nodes() if k.startswith("7680")))
    show("report")
    print([k for k in nodes() if "Camera 0" in k], flush=True)
    tap("ĐÓNG" if "ĐÓNG" in nodes() else "Đóng")
    shoot("8k-4x3")
    tap("4:3")
    shoot("8k-16x9", (7680, 4320))
    # Camera giả lập có thể không cho chỉnh ISO; khi đó app ẩn nút và ta thử EV.
    dial = "ISO" if any(k.startswith("ISO ") for k in nodes()) else "EV"
    tap(dial)
    show("dial-" + dial)
    tap("ẢNH")
    shoot("photo")
    tap("Đổi")
    tap("8K")
    shoot("front")
    if "RAW" in nodes():
        tap("RAW")
        shoot("raw")
        assert ".dng" in adb("shell", "ls", "/sdcard/DCIM/XiKeCamera"), "thiếu DNG"
    if "CẢM BIẾN GỐC" in nodes():
        tap("CẢM BIẾN GỐC")
        shoot("sensor")
        tap("8K")
    adb("shell", "input", "keyevent", "3")
    time.sleep(2)
    adb("shell", "am", "start", "-n", f"{PKG}/.MainActivity")
    time.sleep(5)
    shoot("resume")
except BaseException:
    show("fail")
    print(adb("logcat", "-d", "-t", "400", "*:W")[-12000:])
    raise
