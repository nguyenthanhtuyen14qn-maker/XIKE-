"""🛡️ Canh gác XIKE Bridge trên VPS Windows.

Windows chạy file này mỗi 5 phút (Task Scheduler, tác vụ "XIKE canh gac" do cai_dat.ps1 tạo), bằng pythonw nên không
hiện cửa sổ. Việc làm:
  - Hỏi cầu nối (http://127.0.0.1:PORT/ping). Không trả lời 2 lần liên tiếp (cách 45 giây) thì cầu nối đã tắt hoặc treo:
    tắt hẳn rồi mở lại chay.bat, báo về điện thoại qua kênh ntfy. Mở lại tối đa 3 lần mỗi giờ.
  - MT5 (terminal64.exe) không chạy thì mở lại.
  - VPS vừa khởi động lại (Windows Update, nhà cung cấp VPS bảo trì...) thì báo một lần.
Nhật ký: C:\\xike\\canh_gac.log. Chạy thử: python canh_gac.py --thu (chỉ kiểm tra, không mở lại gì).
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                          # C:\xike
LOG = os.path.join(ROOT, "canh_gac.log")
STATE = os.path.join(ROOT, "canh_gac.json")
BAT = os.path.join(HERE, "chay.bat")
NO_WIN = 0x08000000                                    # CREATE_NO_WINDOW


def note(t):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + t
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 512 * 1024:
            os.replace(LOG, LOG + ".cu")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_state(st):
    try:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except OSError:
        pass


def bat_value(name, default=""):
    try:
        with open(BAT, encoding="utf-8", errors="replace") as f:
            m = re.search(r"(?m)^set " + name + r"=(.*)$", f.read())
        return m.group(1).strip() if m else default
    except OSError:
        return default


def push(title, msg, priority=4, tags="warning"):
    cfg = load(os.path.join(HERE, "canh_bao.json"), {})
    if not cfg.get("topic") or not (cfg.get("health") or {}).get("on", True):
        return False
    data = {"topic": cfg["topic"], "title": title, "message": msg, "priority": priority, "tags": tags.split(",")}
    req = urllib.request.Request(cfg.get("server", "https://ntfy.sh").rstrip("/") + "/", data=json.dumps(data).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        return True
    except Exception as e:
        note("LOI gui ntfy: " + str(e)[:150])
        return False


def bridge_alive(port, token):
    """True khi cầu nối trả lời (kể cả báo lỗi; bản cầu nối cũ chưa có /ping trả 404 cũng tính là còn chạy).
    False khi không kết nối được / quá 20 giây. Sự cố MT5 do cầu nối tự báo."""
    req = urllib.request.Request("http://127.0.0.1:" + port + "/ping", headers={"X-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def ps(cmd):
    """Chạy lệnh PowerShell ẩn, trả chữ in ra."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                           capture_output=True, text=True, timeout=60, creationflags=NO_WIN)
        return (r.stdout or "").strip()
    except Exception as e:
        note("LOI powershell: " + str(e)[:150])
        return ""


def bridge_procs():
    return ps("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
              "Where-Object { $_.CommandLine -match 'server\\.py' } | ForEach-Object { $_.ProcessId }").split()


def restart_bridge():
    # Tắt python server.py và cửa sổ chay.bat cũ (đang treo hoặc dừng ở "Press any key")
    ps("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'server\\.py' } | "
       "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; "
       "Get-CimInstance Win32_Process -Filter \"Name='cmd.exe'\" | Where-Object { $_.CommandLine -match 'chay\\.bat' } | "
       "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    time.sleep(3)
    subprocess.Popen(["cmd", "/c", "start", "XIKE Bridge", "/D", HERE, BAT], cwd=HERE, creationflags=NO_WIN)


def mt5_running():
    return bool(ps("Get-Process terminal64 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Id"))


def start_mt5():
    path = os.environ.get("MT5_PATH") or bat_value("MT5_PATH")
    if not path or not os.path.exists(path):
        found = ps("Get-ChildItem 'C:\\Program Files\\*\\terminal64.exe' -ErrorAction SilentlyContinue | "
                   "Select-Object -First 1 -ExpandProperty FullName")
        path = found.splitlines()[0] if found else ""
    if path:
        subprocess.Popen([path], cwd=os.path.dirname(path))
        return True
    return False


def uptime():
    try:
        return ctypes.windll.kernel32.GetTickCount64() / 1000.0
    except Exception:
        return 1e9


def main(test=False):
    st = load(STATE, {})
    now = time.time()
    port = bat_value("XIKE_PORT", "8787") or "8787"
    token = bat_value("XIKE_TOKEN", "")

    # 1) VPS vừa khởi động lại
    up = uptime()
    boot = int(now - up)
    if up < 20 * 60 and abs(boot - st.get("boot", 0)) > 120:
        st["boot"] = boot
        save_state(st)
        note("VPS vua khoi dong lai")
        if not test:
            push("XIKE 🔄 VPS vừa khởi động lại",
                 "Lúc " + time.strftime("%H:%M %d/%m", time.localtime(boot)) + " (giờ VPS). MT5 và cầu nối đang tự mở lại; "
                 "trong lúc VPS tắt không có cảnh báo, không tự dời SL. Mở app kiểm tra lệnh đang chạy.", 4, "arrows_counterclockwise")
        if up < 3 * 60:
            return                                       # vừa đăng nhập: khoi_dong.ps1 đang mở MT5 và cầu nối

    # 2) MT5 tắt hẳn
    if not mt5_running():
        st["mt5_down"] = st.get("mt5_down", 0) + 1
        note("MT5 khong chay (lan " + str(st["mt5_down"]) + ")")
        if st["mt5_down"] >= 2 and not test:                # 2 lần liên tiếp (5 phút) mới mở lại, phòng lúc người dùng đang cập nhật MT5
            ok = start_mt5()
            note("Mo lai MT5: " + ("xong" if ok else "khong tim thay terminal64.exe"))
            push("XIKE 🚨 MT5 trên VPS đã tắt", "Canh gác " + ("đã tự mở lại MT5." if ok else "không tìm thấy MT5 để mở lại: vào VPS mở MT5.")
                 + " Kiểm tra MT5 đã đăng nhập và nút Algo Trading đang bật.", 5, "rotating_light")
            st["mt5_down"] = 0
    else:
        st["mt5_down"] = 0

    # 3) Cầu nối XIKE
    if bridge_alive(port, token):
        st.pop("gave_up", None)
        save_state(st)
        return
    time.sleep(45)
    if bridge_alive(port, token):
        save_state(st)
        return
    procs = bridge_procs()
    what = "bị treo (không trả lời)" if procs else "đã tắt"
    note("Cau noi " + ("treo" if procs else "tat") + ", pid: " + ",".join(procs))
    if test:
        print("Cau noi " + ("treo" if procs else "tat") + " (che do thu: khong mo lai)")
        return
    tries = [t for t in st.get("restarts", []) if now - t < 3600]
    if len(tries) >= 3:
        if not st.get("gave_up"):
            st["gave_up"] = now
            push("XIKE 🚨 Cầu nối XIKE không chạy được",
                 "Đã tự mở lại 3 lần trong 1 giờ mà vẫn không chạy. Vào VPS xem cửa sổ XIKE Bridge báo lỗi gì (chụp màn hình, che token).",
                 5, "rotating_light")
        st["restarts"] = tries
        save_state(st)
        return
    restart_bridge()
    tries.append(now)
    st["restarts"] = tries
    st.pop("gave_up", None)
    save_state(st)
    ok = False
    for _ in range(12):                                  # chờ tối đa 2 phút
        time.sleep(10)
        if bridge_alive(port, token):
            ok = True
            break
    note("Mo lai cau noi: " + ("chay lai binh thuong" if ok else "van chua tra loi"))
    push("XIKE 🚨 Cầu nối XIKE " + what + ", đã tự mở lại",
         ("Cầu nối đã chạy lại bình thường." if ok else "Cầu nối vẫn chưa trả lời sau 2 phút, canh gác sẽ thử lại sau 5 phút.")
         + " Trong lúc cầu nối dừng không có cảnh báo và không tự dời SL; SL/TP đã đặt vẫn nằm trên sàn.", 5, "rotating_light")


if __name__ == "__main__":
    try:
        main("--thu" in sys.argv)
    except Exception as e:
        note("LOI canh gac: " + repr(e)[:300])
