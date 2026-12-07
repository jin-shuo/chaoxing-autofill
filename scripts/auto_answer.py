# -*- coding: utf-8 -*-
"""auto_answer.py —— 微信小程序答题全自动/半自动引擎

链路：窗口截图(PrintWindow，不怕遮挡) -> 裁剪题目区 -> OCR -> 解析题干与选项
      -> 题库匹配 -> 计算坐标 -> 点击选项 -> 点击提交 -> 下一题

相比「截图 + 人工读图 + 模拟点击」的方式，每题从约 28 秒降到 3~6 秒，
因为读题和判断全部在脚本内完成，不需要模型往返。

依赖：
    pip install "numpy==1.26.4" "onnxruntime==1.16.3" rapidocr_onnxruntime
    注意：rapidocr 安装时会把 numpy 升到 2.x，装完必须再降回 1.26.4，否则 onnxruntime 崩。

用法：
    # 自动模式：整卷跑完，遇到题库外的题会暂停并把题干打到屏幕
    python auto_answer.py --hwnd 28117642 --bank aids_bank.json --total 25

    # 半自动：遇到未匹配的题，停下来等人工给答案
    python auto_answer.py --hwnd 28117642 --bank aids_bank.json --total 25 --interactive

    # 试跑：只识别不点击，验证 OCR 与匹配是否正确
    python auto_answer.py --hwnd 28117642 --bank aids_bank.json --dry-run
"""
import argparse
import ctypes
import json
import os
import re
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import win32con
import win32gui
import win32ui
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ---------------- 截图：PrintWindow，窗口被遮挡也能取到内容 ----------------
def capture_window(hwnd):
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    w, h = r - l, b - t
    if w <= 0 or h <= 0:
        raise RuntimeError("窗口尺寸为 0，可能已最小化")

    hwndDC = win32gui.GetWindowDC(hwnd)
    mfcDC = win32ui.CreateDCFromHandle(hwndDC)
    saveDC = mfcDC.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(mfcDC, w, h)
    saveDC.SelectObject(bmp)
    try:
        res = ctypes.windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 2)
        if not res:
            # 退回屏幕抓取
            from PIL import ImageGrab
            img = ImageGrab.grab(bbox=(l, t, r, b), all_screens=True)
        else:
            info = bmp.GetInfo()
            bits = bmp.GetBitmapBits(True)
            img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]),
                                   bits, "raw", "BGRX", 0, 1)
    finally:
        win32gui.DeleteObject(bmp.GetHandle())
        saveDC.DeleteDC()
        mfcDC.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwndDC)
    return img


# ---------------- 点击 ----------------
PUL = ctypes.POINTER(ctypes.c_ulong)


class MI(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]


class IN(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("mi", MI), ("kb", ctypes.c_byte * 24)]

    _anonymous_ = ("i",)
    _fields_ = [("type", ctypes.c_ulong), ("i", _I)]


SW = ctypes.windll.user32.GetSystemMetrics(0)
SH = ctypes.windll.user32.GetSystemMetrics(1)


def click_screen(sx, sy):
    nx = int(sx * 65535 / max(SW - 1, 1))
    ny = int(sy * 65535 / max(SH - 1, 1))
    i = IN()
    i.type = 0
    i.mi = MI(nx, ny, 0, 0x0001 | 0x8000, 0, None)
    ctypes.windll.user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(IN))
    time.sleep(0.08)
    i.mi = MI(0, 0, 0, 0x0002, 0, None)
    ctypes.windll.user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(IN))
    time.sleep(0.04)
    i.mi = MI(0, 0, 0, 0x0004, 0, None)
    ctypes.windll.user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(IN))


def client_origin(hwnd):
    cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
    x0, y0 = win32gui.ClientToScreen(hwnd, (cl, ct))
    return x0, y0, cr - cl, cb - ct


def bring_front(hwnd):
    try:
        win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0,
                              win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW)
    except Exception:
        pass
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass


# ---------------- OCR 解析 ----------------
OPT_RE = re.compile(r"^[\sOo口○〇Q]*([A-E])\s*[.．、,，]\s*(.+)$")
STEM_NO_RE = re.compile(r"^\s*\d+\s*[.、．,，]\s*")
SUBMIT_WORDS = {"提交", "确认答案", "下一题", "立即交卷", "交卷"}


def parse_ocr(res, crop_top):
    """把 OCR 结果拆成 题干 + 选项，返回 (stem, options, submit_text)
    options: [{'letter':'A','text':'…','cx':…,'cy':…,'left':…}]
    """
    items = []
    for box, text, score in res:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append({
            "text": text.strip(),
            "cy": sum(ys) / 4 + crop_top,
            "cx": sum(xs) / 4,
            "left": min(xs),
            "top": min(ys) + crop_top,
        })
    items.sort(key=lambda d: d["cy"])

    options, stems, submit_text = [], [], None
    for it in items:
        t = it["text"]
        if not t:
            continue
        if t in SUBMIT_WORDS or any(w in t for w in ("提交", "交卷")):
            submit_text = t
            continue
        m = OPT_RE.match(t)
        if m:
            options.append({
                "letter": m.group(1),
                "text": m.group(2).strip(),
                "cx": it["cx"], "cy": it["cy"], "left": it["left"],
            })
        else:
            stems.append(t)

    stem = "".join(stems)
    stem = STEM_NO_RE.sub("", stem).strip()
    return stem, options, submit_text


def find_submit_button(img, y_start_ratio=0.65):
    """在截图中找橙色提交按钮，返回 (cx, cy) 或 None（坐标为窗口内坐标）"""
    px = img.convert("RGB").load()
    W, H = img.size

    def is_orange(c):
        r, g, b = c
        return r > 200 and 130 < g < 205 and b < 110

    rows = []
    for y in range(int(H * y_start_ratio), H, 2):
        c = sum(1 for x in range(0, W, 4) if is_orange(px[x, y]))
        if c > 30:
            rows.append(y)
    if not rows:
        return None
    top, bot = min(rows), max(rows)
    mid = (top + bot) // 2
    xs = [x for x in range(W) if is_orange(px[x, mid])]
    if not xs:
        return None
    return ((min(xs) + max(xs)) // 2, mid)


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hwnd", type=int, help="目标窗口句柄（用 --image 时可省略）")
    ap.add_argument("--bank", default="aids_bank.json", help="题库 JSON")
    ap.add_argument("--total", type=int, default=25, help="总题数（用于进度显示）")
    ap.add_argument("--dry-run", action="store_true", help="只识别不点击")
    ap.add_argument("--image", help="离线回放：用静态截图代替实时窗口截图（配合 --dry-run 做验证）")
    ap.add_argument("--interactive", action="store_true", help="未匹配时暂停等人工输入答案")
    ap.add_argument("--gap", type=float, default=0.55, help="点选项到点提交的间隔")
    ap.add_argument("--wait", type=float, default=1.9, help="提交后等页面刷新的秒数")
    ap.add_argument("--out-dir", default=".", help="过程截图保存目录")
    args = ap.parse_args()

    from rapidocr_onnxruntime import RapidOCR
    from match_bank import Bank

    bank = Bank(args.bank if os.path.isabs(args.bank) else os.path.join(HERE, args.bank))
    ocr = RapidOCR()

    if args.image:
        hwnd = None
        x0, y0 = 0, 0
        print(f"[配置] 离线回放模式  题库 {len(bank.items)} 题")
    else:
        if not args.hwnd:
            ap.error("实时模式需要 --hwnd；离线验证请用 --image")
        hwnd = args.hwnd
        bring_front(hwnd)
        x0, y0, cw, ch = client_origin(hwnd)
        print(f"[配置] 窗口客户区 {cw}x{ch} @ ({x0},{y0})  题库 {len(bank.items)} 题")

    answered = 0
    seen_stems = set()
    stuck = 0

    while answered < args.total and stuck < 4:
        t0 = time.time()
        if args.image:
            img = Image.open(args.image).convert("RGB")
        else:
            img = capture_window(hwnd)

        # 裁剪题目区（跳过顶部导航与提示条）
        crop_top = int(img.height * 0.42)
        crop_bottom = int(img.height * 0.96)
        crop = img.crop((0, crop_top, img.width, crop_bottom))

        res, _ = ocr(crop)
        if not res:
            print("[!] OCR 未识别到文字，可能已到成绩页或页面异常，退出")
            break

        stem, options, submit_text = parse_ocr(res, crop_top)
        if not stem:
            print("[!] 未解析出题干，退出")
            break

        # 防死循环：同一道题连续出现说明提交没生效
        key = stem[:40]
        if key in seen_stems:
            stuck += 1
            print(f"[!] 同一题重复出现（第 {stuck} 次），提交可能没生效")
            if stuck >= 2:
                print("    中止，请人工检查页面")
                break
        seen_stems.add(key)

        print(f"\n--- 第 {answered+1} 题  OCR {time.time()-t0:.2f}s ---")
        print(f"    题干: {stem[:70]}")
        print(f"    选项: {[o['letter'] for o in options]}  提交按钮: {submit_text}")

        hit = bank.match(stem, [o["text"] for o in options])
        if hit:
            answer = hit["answer"]
            print(f"    匹配: #{hit['id']}  答案 {answer}  相似度 {hit['score']}")
        else:
            print(f"    [未匹配] 题库里没有这道题")
            if args.interactive:
                answer = input("    请输入答案（如 B 或 ABCD，回车跳过）: ").strip().upper()
                if not answer:
                    print("    跳过本题（不会提交，需要人工处理）")
                    break
            else:
                print("    非交互模式，停止。请人工处理这道题后重跑。")
                break

        # 计算点击坐标
        letters = set(o["letter"] for o in options)
        targets = [ch_ for ch_ in answer if ch_ in letters]
        if not targets:
            print(f"    [X] 答案 {answer} 不在选项 {sorted(letters)} 内，跳过")
            break

        clicks = []
        for ch_ in targets:
            opt = next(o for o in options if o["letter"] == ch_)
            # OCR 把选项圆圈识别成 "O"，bbox 左边缘就是圈的外沿。
            # 圈直径约 18px，中心 ≈ left + 9；取 +6 落在圈内偏左，实测最稳。
            # （2026-12-07 实测：点 left-18 会跑到圈外，页面不认）
            cx = int(opt["left"]) + 6
            cy = int(opt["cy"])
            clicks.append((cx, cy))
            print(f"      选 {ch_} -> ({cx},{cy})")

        submit_pos = find_submit_button(img)
        if not submit_pos:
            print("    [X] 没找到提交按钮，跳过")
            break
        clicks.append(submit_pos)
        print(f"      提交 -> {submit_pos}")

        if args.dry_run or args.image:
            print("    [dry-run] 不点击，验证到此为止")
            break

        for cx, cy in clicks:
            click_screen(x0 + cx, y0 + cy)
            time.sleep(args.gap if (cx, cy) != clicks[-1] else 0)

        answered += 1
        elapsed = time.time() - t0
        print(f"    [完成] 本题 {elapsed:.1f}s")
        time.sleep(args.wait)

    print(f"\n===== 结束：已答 {answered}/{args.total} =====")


if __name__ == "__main__":
    main()
