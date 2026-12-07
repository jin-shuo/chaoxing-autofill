"""一次进程连续执行多个控制台脚本，省掉反复启动和反复置前。

为什么要这个：单次注入已经压到 0.7~1.4 秒，但「每次调用都重新起一个 Python、
重新找窗口、重新置前」这件事本身要 0.4~0.7 秒；填一份 20 题的卷子要发 5~8 次，
往返成本就盖过了执行成本。这里把 N 个脚本塞进同一次调用。

用法：

    python run_batch.py tasks.json --open-console
    python run_batch.py tasks.json                 # 面板已开着

tasks.json 格式（数组，按顺序执行）：

    [
      {"name": "导出卷面", "code": "(()=>{...copy(...)...})()"},
      {"name": "填客观题", "code": "..."}
    ]

也可以直接给若干 .js 文件：

    python run_batch.py a.js b.js c.js --open-console

输出：每个任务一行耗时，末尾打印总耗时；每个任务的回执写进 out_dir/<序号>-<名字>.txt。
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from wbctrl import (  # noqa: E402
    Clipper,
    activate,
    combo,
    ctrl_key,
    find_window,
    get_clipboard,
    get_rect,
    tap,
    VK_CONTROL,
    VK_RETURN,
    VK_SHIFT,
    VK_V,
)
from console_run import resolve_window, type_allow_pasting, wait_clip_change  # noqa: E402


def load_tasks(args: argparse.Namespace) -> list[dict]:
    tasks: list[dict] = []
    for path in args.files:
        p = pathlib.Path(path)
        if p.suffix.lower() == ".json":
            for item in json.loads(p.read_text(encoding="utf-8")):
                tasks.append({"name": item.get("name") or p.stem,
                              "code": item["code"]})
        else:
            tasks.append({"name": p.stem,
                          "code": p.read_text(encoding="utf-8")})
    for i, t in enumerate(tasks, 1):
        t["code"] = " ".join(line.strip() for line in t["code"].splitlines() if line.strip())
        if not t.get("name"):
            t["name"] = f"task{i}"
    return tasks


def main() -> int:
    ap = argparse.ArgumentParser(description="批量执行控制台脚本")
    ap.add_argument("files", nargs="+", help="tasks.json 或若干 .js 文件")
    ap.add_argument("--open-console", action="store_true", help="先按 Ctrl+Shift+J 打开控制台")
    ap.add_argument("--window", default=None, help="窗口标题关键词")
    ap.add_argument("--out-dir", default=None, help="把每个任务的回执写成文件")
    ap.add_argument("--wait", type=float, default=2.5, help="单任务等回执上限（秒）")
    ap.add_argument("--verify-channel", action="store_true",
                    help="先跑一条 copy('P'+2) 验证粘贴通路，不通就中止（省得白跑一整批）")
    ap.add_argument("--stop-on-fail", action="store_true", help="某个任务失败就停下")
    args = ap.parse_args()

    tasks = load_tasks(args)
    if not tasks:
        print("[!] 没有任务")
        return 2

    t_all = time.monotonic()
    hwnd, matched = resolve_window(args.window)
    if not hwnd:
        print("[!] 找不到浏览器窗口")
        return 3
    left, top, right, bottom = get_rect(hwnd)
    print(f"[i] 窗口「{matched}」 hwnd={hwnd}，共 {len(tasks)} 个任务")

    t0 = time.monotonic()
    if not activate(hwnd, verbose=False):
        print("[!] 置前失败")
        return 4
    t_act = (time.monotonic() - t0) * 1000

    if args.open_console:
        combo([VK_CONTROL, VK_SHIFT], 0x4A, 0.05)
        time.sleep(1.0)
        print("[i] 已按 Ctrl+Shift+J")

    out_dir = pathlib.Path(args.out_dir) if args.out_dir else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    if args.verify_channel:
        probe = "copy('P'+2)"
        t_probe = time.monotonic()
        clip = Clipper(probe)
        got = ""
        try:
            for attempt in (1, 2, 3):
                ctrl_key(VK_V, 0)
                time.sleep(0.3)
                tap(VK_RETURN, 0)
                ok, data = wait_clip_change(probe, 2.0)
                if ok and data.strip() == "P2":
                    got = data.strip()
                    break
                type_allow_pasting()
                tap(VK_RETURN, 0.05)
                time.sleep(0.45)
        finally:
            clip.close()
        dt_probe = (time.monotonic() - t_probe) * 1000
        if got != "P2":
            print(f"[!] 通道校验失败（{dt_probe:.0f} ms）：控制台没接住粘贴。"
                  f"先确认面板已打开且能手动粘贴，别急着跑正式脚本。")
            return 5
        print(f"[i] 通道校验通过（{dt_probe:.0f} ms）")

    total_payload = sum(len(t["code"]) for t in tasks)
    print(f"[i] 置前 {t_act:.0f} ms，代码合计 {total_payload} 字符\n")

    rows: list[tuple[str, float, str]] = []
    for idx, task in enumerate(tasks, 1):
        code = task["code"]
        name = re.sub(r"[\\/:*?\"<>|]", "_", task["name"])[:40]
        t1 = time.monotonic()
        expect_copy = "copy(" in code
        clip = Clipper(code)
        data, hit = "", False
        try:
            for attempt in (1, 2, 3):
                ctrl_key(VK_V, 0)
                time.sleep(0.26 if len(code) < 800 else 0.45)
                tap(VK_RETURN, 0)
                if not expect_copy:
                    time.sleep(min(args.wait, 1.2))
                    break
                ok, data = wait_clip_change(code, args.wait)
                if ok and data != code:
                    hit = True
                    break
                if attempt == 1:
                    type_allow_pasting()
                    tap(VK_RETURN, 0.05)
                    time.sleep(0.45)
        finally:
            clip.close()
        dt = (time.monotonic() - t1) * 1000

        status = "OK" if (hit or not expect_copy) else "无回执"
        rows.append((task["name"], dt, status))
        print(f"[{idx}/{len(tasks)}] {task['name']:<16s} {dt:7.0f} ms  {status}"
              + (f"  回执 {len(data)} 字符" if data else ""))
        if out_dir and data:
            (out_dir / f"{idx:02d}-{name}.txt").write_text(data, encoding="utf-8")
        if status == "无回执" and args.stop_on_fail:
            print("[!] 按 --stop-on-fail 中止")
            break

    total = (time.monotonic() - t_all) * 1000
    print("\n--- 汇总 ---")
    for name, dt, status in rows:
        print(f"  {name:<16s} {dt:7.0f} ms  {status}")
    print(f"  合计 {total/1000:.2f} 秒（其中置前 {t_act:.0f} ms，"
          f"平均每任务 {sum(r[1] for r in rows)/max(len(rows),1):.0f} ms）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
