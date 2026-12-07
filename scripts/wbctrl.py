"""Windows 浏览器自动化底层库。

提供：窗口定位、强制置前、真实鼠标/键盘注入、剪贴板、屏幕截图。

运行环境要求：
  - Python 3.9+，Windows
  - Pillow（仅截图需要，`pip install pillow`）
  - 不需要 tkinter：剪贴板走 ctypes 直调 Win32

为什么需要这一层：浏览器扩展在带反自动化脚本的站点上会整体失效
（点击无响应、DOM 快照超时），但操作系统级的键鼠事件不会被拦截。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()

# ---- 虚拟键码 ----
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_ESCAPE = 0x1B
VK_HOME = 0x24
VK_END = 0x23
VK_V = 0x56
VK_A = 0x41
VK_C = 0x43
VK_DELETE = 0x2E
VK_F12 = 0x7B

KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


# ---------------- 窗口 ----------------

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT_STRUCT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_uint),
        ("flags", ctypes.c_uint),
        ("showCmd", ctypes.c_uint),
        ("ptMinPosition", POINT),
        ("ptMaxPosition", POINT),
        ("rcNormalPosition", RECT_STRUCT),
    ]


def list_windows(min_size: int = 300) -> list[dict]:
    """枚举所有可见顶层窗口（标题、类名、矩形）。"""
    results: list[dict] = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        if not title.strip():
            return True

        cls_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls_buf, 256)

        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        minimized = bool(user32.IsIconic(hwnd))
        if minimized:
            # 最小化窗口的 GetWindowRect 返回 (-32000,-32000,...)，尺寸不到 200 像素，
            # 会被下面的尺寸过滤整个丢掉——现象是「浏览器明明开着，脚本却报找不到窗口」。
            # 改用窗口还原后的位置来判断。
            plc = WINDOWPLACEMENT()
            plc.length = ctypes.sizeof(WINDOWPLACEMENT)
            if user32.GetWindowPlacement(hwnd, ctypes.byref(plc)):
                nr = plc.rcNormalPosition
                w, h = nr.right - nr.left, nr.bottom - nr.top
        if w < min_size or h < min_size:
            return True

        results.append({
            "hwnd": hwnd,
            "title": title,
            "class": cls_buf.value,
            "rect": (rect.left, rect.top, rect.right, rect.bottom),
            "width": w,
            "height": h,
        })
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return results


def _norm(s: str) -> str:
    """规范化标题：去掉零宽字符与不换行空格。

    Edge 的窗口标题里 "Microsoft" 与 "Edge" 之间常带一个零宽空格（U+200B），
    直接做子串匹配会失败——明明窗口在，却报「找不到浏览器」。
    """
    for ch in ("\u200b", "\u200c", "\u200d", "\ufeff", "\xa0"):
        s = s.replace(ch, "")
    return s.strip().lower()


def find_window(keyword: str = "Edge", min_size: int = 300) -> int | None:
    """按标题关键词查找窗口句柄，返回面积最大的那个。"""
    kw = _norm(keyword)
    cands = [w for w in list_windows(min_size) if kw in _norm(w["title"])]
    if not cands:
        return None
    cands.sort(key=lambda w: -(w["width"] * w["height"]))
    return cands[0]["hwnd"]


def get_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (rect.left, rect.top, rect.right, rect.bottom)


def foreground_title() -> str:
    buf = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 300)
    return buf.value


def activate(hwnd: int, verbose: bool = True) -> bool:
    """把窗口强制置前。

    Windows 有前台锁定：非前台进程直接调 SetForegroundWindow 会被忽略
    （返回成功但没效果）。这里用 AttachThreadInput 把输入队列挂到
    前台线程上再设前台，成功率远高于裸调用。
    """
    # 最快路径先走：已经是前台且没最小化，直接返回，一次系统调用都不做。
    # 原先是先 ShowWindow 再判前台，明明已经在最前面也要白等 0.3~0.7 秒。
    if user32.GetForegroundWindow() == hwnd and not user32.IsIconic(hwnd):
        if verbose:
            print("[activate] 已是前台（跳过）")
        return True

    # 只在最小化时还原：对已最大化的窗口调 SW_RESTORE 会把它变成普通小窗，
    # 越调越小，页面布局跟着乱跳。
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.12)

    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None)
    tgt_thread = user32.GetWindowThreadProcessId(hwnd, None)
    attached = False
    if fg_thread and tgt_thread and fg_thread != tgt_thread:
        attached = bool(user32.AttachThreadInput(fg_thread, tgt_thread, True))

    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.15)

    if attached:
        user32.AttachThreadInput(fg_thread, tgt_thread, False)

    ok = user32.GetForegroundWindow() == hwnd
    if not ok:
        # 兜底：模拟一次 ALT 解除前台锁定后再试
        tap(VK_MENU, 0.05)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.15)
        ok = user32.GetForegroundWindow() == hwnd

    if verbose:
        print(f"[activate] {'成功' if ok else '失败'} 前台={foreground_title()[:40]}")
    return ok


# ---------------- 鼠标 / 键盘 ----------------

def click_at(x: int, y: int, wait: float = 0.35) -> None:
    """在屏幕绝对坐标做一次真实左键单击。"""
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.2)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(wait)


def tap(vk: int, wait: float = 0.4) -> None:
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, KEYUP, 0)
    time.sleep(wait)


def combo(mods: list[int], vk: int, wait: float = 0.4) -> None:
    for m in mods:
        user32.keybd_event(m, 0, 0, 0)
        time.sleep(0.02)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, KEYUP, 0)
    time.sleep(0.02)
    for m in reversed(mods):
        user32.keybd_event(m, 0, KEYUP, 0)
    time.sleep(wait)


def ctrl_key(vk: int, wait: float = 0.4) -> None:
    combo([VK_CONTROL], vk, wait)


def type_string(s: str, char_delay: float = 0.045) -> None:
    """逐字符键入（仅 ASCII 可靠）。

    警告：中文输入法激活时会被 IME 接管，标点会变形
    （'[' -> '【'，'.' -> '。'，'=>' -> '佛rEach'）。
    需要输入代码或中文时**一律改用剪贴板粘贴**。
    """
    for ch in s:
        r = user32.VkKeyScanW(ord(ch))
        if r == -1 or r == 0xFFFF:
            continue
        vk = r & 0xFF
        need_shift = bool(((r >> 8) & 0xFF) & 1)
        if need_shift:
            user32.keybd_event(VK_SHIFT, 0, 0, 0)
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.012)
        user32.keybd_event(vk, 0, KEYUP, 0)
        if need_shift:
            user32.keybd_event(VK_SHIFT, 0, KEYUP, 0)
        time.sleep(char_delay)


# ---------------- 剪贴板 ----------------

# 直接用 Win32 剪贴板 API，不依赖 tkinter。
# 本机默认 Python(3.13) 没编 tkinter，而带 tkinter 的解释器又缺 Pillow，
# 用 ctypes 写剪贴板可以两边都不求人。
kernel32 = ctypes.windll.kernel32
kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32.GlobalFree.argtypes = [ctypes.c_void_p]

user32.OpenClipboard.argtypes = [ctypes.c_void_p]
user32.EmptyClipboard.restype = ctypes.c_bool
user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
user32.SetClipboardData.restype = ctypes.c_void_p
user32.GetClipboardData.argtypes = [ctypes.c_uint]
user32.GetClipboardData.restype = ctypes.c_void_p

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _open_clipboard(retries: int = 12) -> bool:
    """剪贴板是独占资源，别的程序正在用时 OpenClipboard 会失败，需要重试。"""
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.12)
    return False


def set_clipboard(text: str) -> bool:
    """把文本写进系统剪贴板。写入后由系统接管内存，进程退出也不丢。"""
    if not _open_clipboard():
        return False
    try:
        user32.EmptyClipboard()
        data = text.encode("utf-16-le") + b"\x00\x00"
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            return False
        p = kernel32.GlobalLock(h)
        if not p:
            kernel32.GlobalFree(h)
            return False
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            kernel32.GlobalFree(h)
            return False
        # SetClipboardData 成功后内存归系统所有，不能再 GlobalFree
        return True
    finally:
        user32.CloseClipboard()


class Clipper:
    """剪贴板写入器（保持 API 兼容）。

    以前靠 tkinter 持有数据，现在改用 Win32 API，系统直接接管内存，
    所以这个实例其实只是个上下文管理器，close() 什么都不用做。
    """

    def __init__(self, text: str):
        self.text = text
        if not set_clipboard(text):
            print("[!] 写剪贴板失败：可能被杀毒/输入法占用，重试一次")
            time.sleep(0.5)
            set_clipboard(text)
        time.sleep(0.25)

    def close(self) -> None:
        pass


def get_clipboard() -> str:
    """读取当前系统剪贴板文本。

    配合控制台里的 copy() 命令使用——让页面 JS 把结构化结果写进剪贴板，
    再从这里读回来，比截图读控制台输出完整得多（截图会被截断）。
    """
    if not _open_clipboard():
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# ---------------- 截图 ----------------

def screenshot(path: str, crop: tuple[int, int, int, int] | None = None) -> str:
    """全屏截图（可选裁剪），返回保存路径。"""
    from PIL import ImageGrab
    img = ImageGrab.grab(all_screens=True)
    if crop:
        img = img.crop(crop)
    img.save(path)
    return path


if __name__ == "__main__":
    print("=== 可见窗口 ===")
    for w in sorted(list_windows(), key=lambda x: -(x["width"] * x["height"]))[:10]:
        print(f"  hwnd={w['hwnd']:<9} {w['width']}x{w['height']:<6} {w['title'][:50]}")
    print(f"\n前台：{foreground_title()}")
