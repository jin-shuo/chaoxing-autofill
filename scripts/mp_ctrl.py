# -*- coding: utf-8 -*-
"""mp_ctrl.py —— 微信 PC 小程序 / 无 DevTools 窗口的截图与点击工具

为什么需要它：微信 4.1 封了 --remote-debugging-port（带参数启动会自杀），
UIA 读不到 Chromium 的 DOM，wxapkg 是 V1MMWX 加密。剩下唯一可走的路是
「客户区截图 -> 视觉判读 -> 模拟点击」。

子命令：
  shot  [--title 关键词] [--out shot.png]
        置顶窗口，按客户区截图，把坐标基准写进 window_meta.json
  click X Y [X Y ...] [--wait 1.2] [--out shot.png]
        依次点击客户区坐标（每点间隔 0.55s，可用 --gap 调），最后截图
  scan  [--mode blue|green|gray] [--y0 900] [--out N]
        在截图里扫色块，输出候选按钮的中心坐标（用于校准）
  info  [--title 关键词]
        只列窗口句柄/矩形，不截图

关键约定：
  * 所有坐标都是「客户区坐标」——原点在窗口去掉标题栏和边框后的左上角，
    和截图左上角一一对应。屏幕坐标 = 客户区坐标 + client_screen 原点。
  * 进程启动即声明 DPI 感知，否则 125%/150% 缩放会让点击整体偏移。
  * 点击走 SendInput 绝对坐标（归一化到 65535），比 SetCursorPos+mouse_event 稳。
"""
import ctypes
import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

# ---- DPI 感知：必须在任何窗口坐标 API 之前 ----
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE_V2
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import win32gui
import win32con
from PIL import ImageGrab, Image

BASE = os.path.dirname(os.path.abspath(__file__))
META = os.path.join(BASE, "window_meta.json")

# ---------- Win32 输入 ----------
PUL = ctypes.POINTER(ctypes.c_ulong)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", PUL),
    ]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("kb", ctypes.c_byte * 24)]

    _anonymous_ = ("i",)
    _fields_ = [("type", ctypes.c_ulong), ("i", _I)]


MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

SW = ctypes.windll.user32.GetSystemMetrics(0)
SH = ctypes.windll.user32.GetSystemMetrics(1)


def _send_mouse(flags, nx=0, ny=0):
    inp = INPUT()
    inp.type = 0
    inp.mi = MOUSEINPUT(nx, ny, 0, flags, 0, None)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def click_screen(sx, sy, gap=0.05):
    nx = int(sx * 65535 / max(SW - 1, 1))
    ny = int(sy * 65535 / max(SH - 1, 1))
    _send_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, nx, ny)
    time.sleep(gap)
    _send_mouse(MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.04)
    _send_mouse(MOUSEEVENTF_LEFTUP)


# ---------- 窗口 ----------
def find_windows(keyword):
    hits = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if title and (not keyword or keyword in title):
            hits.append((hwnd, title))
        return

    win32gui.EnumWindows(cb, None)
    return hits


def pick_window(keyword):
    """按关键词找窗口；多个命中时取客户区面积最大的。"""
    hits = find_windows(keyword)
    if not hits:
        return None, None
    best = None
    for hwnd, title in hits:
        try:
            cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
            area = (cr - cl) * (cb - ct)
        except Exception:
            area = 0
        if best is None or area > best[0]:
            best = (area, hwnd, title)
    return best[1], best[2]


def client_box(hwnd):
    """客户区在屏幕上的矩形 (x0, y0, x1, y1)"""
    cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
    x0, y0 = win32gui.ClientToScreen(hwnd, (cl, ct))
    x1, y1 = win32gui.ClientToScreen(hwnd, (cr, cb))
    return x0, y0, x1, y1


def bring_front(hwnd):
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass


def grab(hwnd, out_name):
    x0, y0, x1, y1 = client_box(hwnd)
    img = ImageGrab.grab(bbox=(x0, y0, x1, y1), all_screens=True)
    path = os.path.join(BASE, out_name)
    img.save(path)
    return path, img.size


def load_meta():
    if not os.path.exists(META):
        sys.exit("[X] 缺少 window_meta.json，先跑 `mp_ctrl.py shot`")
    with open(META, encoding="utf-8") as f:
        return json.load(f)


# ---------- 子命令 ----------
def cmd_info(args):
    keyword = _opt(args, "--title", "")
    hits = find_windows(keyword)
    if not hits:
        print(f"[X] 没有标题含 {keyword!r} 的可见窗口")
        return 1
    for hwnd, title in hits:
        x0, y0, x1, y1 = client_box(hwnd)
        print(f"hwnd={hwnd}  title={title!r}  client=({x0},{y0})-({x1},{y1})  {x1-x0}x{y1-y0}")
    return 0


def cmd_shot(args):
    keyword = _opt(args, "--title", "")
    out = _opt(args, "--out", "shot.png")
    hwnd, title = pick_window(keyword)
    if not hwnd:
        print(f"[X] 没有标题含 {keyword!r} 的窗口")
        return 1
    bring_front(hwnd)
    time.sleep(0.7)          # 置顶后给页面一点时间重绘，太短会截到上一帧
    x0, y0, x1, y1 = client_box(hwnd)
    path, size = grab(hwnd, out)
    meta = {
        "hwnd": hwnd,
        "title": title,
        "client_screen": [x0, y0, x1, y1],
        "size": list(size),
    }
    with open(META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"[OK] {title!r}  客户区({x0},{y0})-({x1},{y1})  {size[0]}x{size[1]}")
    print(f"[OK] 截图 {path}")
    return 0


def cmd_click(args):
    wait = float(_opt(args, "--wait", "1.2"))
    gap = float(_opt(args, "--gap", "0.55"))
    out = _opt(args, "--out", "shot.png")
    nums = [a for a in args if not a.startswith("--")]
    # 允许 "x1,y1;x2,y2" 或 "x1 y1 x2 y2" 两种写法
    coords = []
    for seg in nums:
        for part in seg.split(";"):
            part = part.strip()
            if part:
                coords.append(part)
    flat = []
    for c in coords:
        flat.extend(int(v) for v in c.replace(" ", ",").split(",") if v != "")
    if len(flat) % 2:
        sys.exit("[X] 坐标个数必须是偶数")
    pairs = [(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]

    meta = load_meta()
    hwnd = meta["hwnd"]
    ox, oy = meta["client_screen"][0], meta["client_screen"][1]
    if not win32gui.IsWindow(hwnd):
        sys.exit("[X] 窗口句柄失效，重新跑 shot")
    bring_front(hwnd)
    time.sleep(0.2)

    for (cx, cy) in pairs:
        click_screen(ox + cx, oy + cy)
        print(f"  click ({cx},{cy})")
        time.sleep(gap)

    time.sleep(wait)
    path, size = grab(hwnd, out)
    print(f"[OK] 截图 {path}  {size[0]}x{size[1]}")
    return 0


def cmd_scan(args):
    mode = _opt(args, "--mode", "blue")
    y0 = int(_opt(args, "--y0", "0"))
    img_name = _opt(args, "--img", "shot.png")
    path = os.path.join(BASE, img_name)
    if not os.path.exists(path):
        sys.exit(f"[X] 找不到 {path}")
    img = Image.open(path).convert("RGB")
    W, H = img.size
    px = img.load()

    def is_hit(c):
        r, g, b = c
        if mode == "blue":   # 微信主按钮蓝
            return 60 <= r <= 110 and 120 <= g <= 175 and 225 <= b <= 255
        if mode == "green":  # 弹窗确认绿
            return r < 100 and g > 150 and b < 150
        if mode == "gray":   # 次级按钮浅灰
            return all(235 <= v <= 250 for v in c)
        return False

    rows = []
    for y in range(max(y0, 0), H, 2):
        cnt = sum(1 for x in range(0, W, 6) if is_hit(px[x, y]))
        if cnt > 40:
            rows.append(y)
    if not rows:
        print(f"[X] 未找到 {mode} 色块")
        return 1
    top, bot = min(rows), max(rows)
    mid = (top + bot) // 2
    xs = [x for x in range(W) if is_hit(px[x, mid])]
    if not xs:
        print("[X] 中间行没有连续色块")
        return 1
    print(f"色块 y={top}..{bot}  x={min(xs)}..{max(xs)}")
    print(f"[推荐点击] ({ (min(xs)+max(xs))//2 }, {mid})")
    return 0


def _opt(args, name, default):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1]
    return default


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd, rest = sys.argv[1], sys.argv[2:]
    table = {"shot": cmd_shot, "click": cmd_click, "scan": cmd_scan, "info": cmd_info}
    if cmd not in table:
        print(f"[X] 未知子命令 {cmd}")
        return 1
    return table[cmd](rest)


if __name__ == "__main__":
    sys.exit(main())
