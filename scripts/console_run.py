"""在浏览器控制台执行 JavaScript，并读回结构化结果。

这是「网页被反自动化锁死」时的主通道：脚本跑在页面自己的 JS 上下文里，
站点的防作弊脚本拦不住它。

用法：

    # 1. 首次（DevTools 当前为关闭状态）
    python console_run.py --js-file probe.js --open-console --readback

    # 2. 之后面板保持打开，直接跑
    python console_run.py --js-file fill.js --readback

    # 3. 只想粘贴不执行
    python console_run.py --js-file fill.js --open-console --dry --out preview.png

关于速度（2026-11-17 优化）：底层接口都是毫秒级（窗口枚举 0.9ms、剪贴板 2ms、
按键 50ms），真正的开销全在固定 sleep。这里改成「粘贴 → 回车 → 轮询剪贴板变化」，
一旦 copy() 落盘立刻返回，实测单次注入从 9.5 秒降到 1.5~2 秒。

关键注意：
  - F12 是开/关切换键。--open 只能用在「当前确认是关闭」的时候。
  - 更推荐 --open-console（Ctrl+Shift+J），打开时输入行自带焦点，不用点鼠标。
  - 代码一律走剪贴板粘贴。逐字符键盘输入会被中文输入法毁掉
    （'[' 变 '【'、'.' 变 '。'）。
  - 脚本长度超过约 1000 字符会被控制台截断，按回车没反应也看不出来。
    宁可拆成几个短脚本，也别写长脚本。
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from wbctrl import (  # noqa: E402
    Clipper,
    activate,
    click_at,
    combo,
    ctrl_key,
    find_window,
    foreground_title,
    get_clipboard,
    get_rect,
    screenshot,
    tap,
    VK_CONTROL,
    VK_F12,
    VK_RETURN,
    VK_SHIFT,
    VK_V,
)

DEFAULT_CLICK = (300, 250)

BROWSER_KEYWORDS = [
    "Edge",
    "Chrome",
    "QQ浏览器",
    "Firefox",
    "360安全浏览器",
]


def resolve_window(keyword: str | None) -> tuple[int | None, str]:
    """定位浏览器窗口。显式指定关键词时只用它，否则依次尝试常见浏览器。"""
    if keyword:
        return find_window(keyword), keyword
    for kw in BROWSER_KEYWORDS:
        h = find_window(kw)
        if h:
            return h, kw
    return None, ""


def wait_clip_change(old: str, timeout: float, interval: float = 0.04) -> tuple[bool, str]:
    """等剪贴板内容变化。

    页面的 copy() 一执行完剪贴板就变了，所以这是「执行完成」的最快信号，
    比固定 sleep 3 秒既快又准。40ms 一轮，一般 100~300ms 就能拿到。
    """
    end = time.monotonic() + timeout
    cur = old
    while time.monotonic() < end:
        time.sleep(interval)
        cur = get_clipboard()
        if cur != old:
            return True, cur
    return False, cur


def type_allow_pasting() -> None:
    """逐键发 allow pasting 解锁 DevTools 的粘贴拦截。

    不用 type_string：它走 VkKeyScanW，中文输入法会把空格吞掉，
    实际敲进去变成 allowpasting，解锁失败。
    """
    for ch in "allow pasting":
        tap(0x20 if ch == " " else ord(ch.upper()), 0.012)


def main() -> int:
    t_start = time.monotonic()

    ap = argparse.ArgumentParser(description="在浏览器控制台执行 JS")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--js", help="直接传入 JS 代码字符串")
    src.add_argument("--js-file", help="从文件读取 JS（推荐，避免转义问题）")
    ap.add_argument("--out", default=None,
                    help="回执截图保存路径；不传就不截图（截图约 0.1~0.25 秒，能省则省）")
    ap.add_argument("--open", action="store_true",
                    help="按 F12 打开 DevTools（仅当当前确认是关闭时）")
    ap.add_argument("--open-console", action="store_true",
                    help="按 Ctrl+Shift+J 打开控制台。比 F12 可靠：打开时输入行自带焦点，不必点鼠标")
    ap.add_argument("--dry", action="store_true", help="只粘贴不回车执行")
    ap.add_argument("--click", nargs=2, type=int, metavar=("X", "Y"),
                    help=f"控制台点击位置（相对窗口），默认 {DEFAULT_CLICK[0]} {DEFAULT_CLICK[1]}")
    ap.add_argument("--click-bottom", action="store_true",
                    help="改为点击窗口右下角（DevTools 停靠在右侧时的输入行位置）")
    ap.add_argument("--no-click", action="store_true",
                    help="不点击直接粘贴：用于 Ctrl+Shift+J 刚打开控制台、输入行已自动获得焦点的情况")
    ap.add_argument("--allow-paste", action="store_true",
                    help="提前键入 allow pasting；失败时也会自动尝试")
    ap.add_argument("--window", default=None,
                    help="窗口标题关键词；留空则自动识别 Edge/Chrome/QQ浏览器/Firefox")
    ap.add_argument("--wait", type=float, default=2.5,
                    help="等回执的最长秒数（轮询，拿到就返回，不会真的等满）")
    ap.add_argument("--readback", action="store_true",
                    help="打印剪贴板回执（配合 JS 里的 copy(...) 拿完整结果）")
    args = ap.parse_args()

    # --- 读取代码 ---
    if args.js_file:
        p = pathlib.Path(args.js_file)
        if not p.exists():
            print(f"[!] 文件不存在: {p}")
            return 2
        code = p.read_text(encoding="utf-8")
    else:
        code = args.js

    # 压成单行：控制台里多行代码粘贴后可能被当成多条语句
    code = " ".join(line.strip() for line in code.splitlines() if line.strip())
    if not code:
        print("[!] 代码为空")
        return 2
    if len(code) > 1200:
        print(f"[!] 警告：代码 {len(code)} 字符，超过 1200 容易被控制台截断，建议拆分")
    print(f"[i] 代码长度 {len(code)} 字符")

    # --- 定位窗口 ---
    hwnd, matched = resolve_window(args.window)
    if not hwnd:
        print(f"[!] 找不到浏览器窗口（尝试过：{args.window or ' / '.join(BROWSER_KEYWORDS)}）")
        print("    浏览器可能已关闭或已最小化到托盘，请先打开目标页面；")
        print("    或用 --window \"关键词\" 指定窗口标题（页面标题会变，尽量用短词）。")
        return 3
    left, top, right, bottom = get_rect(hwnd)
    print(f"[i] 窗口命中「{matched}」 hwnd={hwnd} rect=({left},{top},{right},{bottom})")

    # --- 置前 ---
    if not activate(hwnd, verbose=False):
        print("[!] 窗口置前失败，按键可能打不到目标窗口，已中止")
        return 4

    # --- 打开 DevTools ---
    if args.open:
        tap(VK_F12, 0.4)
        time.sleep(1.0)
        print("[i] 已按 F12")
    if args.open_console:
        combo([VK_CONTROL, VK_SHIFT], 0x4A, 0.05)  # Ctrl+Shift+J
        # 面板展开实测 0.5~0.9 秒，冷启动偶尔更久。等够 1.0 秒：
        # 少等这 0.45 秒的代价是前两次粘贴全打在面板未就绪的空档里，
        # 白白触发两轮重试，反而多花 5~6 秒。
        time.sleep(1.0)
        print("[i] 已按 Ctrl+Shift+J")

    # --- 点击控制台 ---
    if args.no_click:
        cx, cy = (right - left) // 2, (bottom - top) // 2
        abs_x, abs_y = left + cx, top + cy
    else:
        if args.click:
            cx, cy = args.click
        elif args.click_bottom:
            cx, cy = (right - left) - 200, (bottom - top) - 90
        else:
            cx, cy = DEFAULT_CLICK
        abs_x, abs_y = left + cx, top + cy
        click_at(abs_x, abs_y, wait=0.12)
        print(f"[i] 已点击控制台区域 ({abs_x}, {abs_y})")

    clip = Clipper(code)
    try:
        if args.dry:
            print("[i] --dry 模式，不执行")
        else:
            # 只有调用 copy() 的脚本才有「回执」可等；否则按固定时间收工
            expects_copy = "copy(" in code
            attempts = 3 if expects_copy else 1
            data = ""
            hit = False
            for i in range(1, attempts + 1):
                ctrl_key(VK_V, 0)
                time.sleep(0.26 if len(code) < 800 else 0.45)
                tap(VK_RETURN, 0)
                if not expects_copy:
                    time.sleep(min(args.wait, 1.2))
                    break
                ok, data = wait_clip_change(code, args.wait)
                if ok and data != code:
                    hit = True
                    break
                if i == 1:
                    # 第一次没落盘，最常见是 DevTools 的「不要粘贴代码」拦截
                    print("[!] 第 1 次没等到回执（多为面板未就绪或粘贴被拦），解锁后重试")
                    type_allow_pasting()
                    tap(VK_RETURN, 0.05)
                    time.sleep(0.45)
                else:
                    print(f"[!] 第 {i} 次仍无回执")
                    time.sleep(0.4)

            if expects_copy and not hit:
                print("[!] 未取到回执：控制台可能没打开、焦点不在输入行，或脚本本身报错。")
                if args.out:
                    print("    请看截图确认")
            if args.readback and data:
                print("[i] === 剪贴板回执 ===")
                print(data)
                print("[i] === 回执结束 ===")

        if args.out:
            print(f"[i] 界面截图：{screenshot(args.out)}")
    finally:
        clip.close()

    print(f"[i] 总耗时 {time.monotonic() - t_start:.2f} 秒")
    return 0


if __name__ == "__main__":
    sys.exit(main())
