"""填简答题：逐题把答案写进 UEditor，并回读校验。

为什么逐题而不是一次性塞进去：控制台的粘贴对长度敏感，
一段 1900 字符的脚本会被截断成半截，反而更难排查。每题约 500 字符，稳。

用法：
    python fill_essay.py            # 按内置答案填 17-20
    python fill_essay.py --dry      # 只打印将要执行的代码
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from wbctrl import (  # noqa: E402
    VK_RETURN,
    VK_V,
    activate,
    ctrl_key,
    find_window,
    get_clipboard,
    set_clipboard,
    tap,
)

# 每段一个 <p>，段落之间换行的写法更像学生自己答的，也更好读
ANS: dict[int, list[str]] = {
    17: [
        "当前我国国土安全面临的主要风险有四个方面：",
        "一、陆地边界方向，中印边界争端尚未彻底解决，边境地区“三股势力”分裂破坏风险依然存在；",
        "二、海洋方向，黄海、东海钓鱼岛和南海岛礁海域存在争端，域外大国频繁在南海挑衅；",
        "三、台海方向，祖国尚未完全统一，“台独”势力谋独挑衅与外部干涉风险突出；",
        "四、边境地区管控难度加大，跨境违法犯罪等非传统安全压力上升。",
    ],
    18: [
        "内部方面：党内存在“四大危险”，即精神懈怠、能力不足、脱离群众、消极腐败的危险；历史虚无主义等错误思潮冲击主流价值观，网络上出现解构英雄烈士的现象；意识形态领域噪音杂音增多，凝聚共识难度加大。",
        "外部方面：境外势力通过网络渗透，争夺意识形态“制脑权”；对青年群体开展价值观渗透，推行“和平演变”；外部势力打“台湾牌”，“台独”势力持续谋独挑衅，冲击我国政治安全。",
    ],
    19: [
        "《国家安全法》把国家安全领域划分为传统安全领域和新型领域安全两大类。",
        "传统安全领域主要包括政治安全、国土安全、军事安全、经济安全、文化安全、社会安全等；",
        "新型领域安全主要包括网络信息、太空、深海极地、生物、人工智能与数据安全等。",
    ],
    20: [
        "有利条件：我国经济体量位居世界第二，拥有超大规模国内市场；产业体系完整、配套能力强；高水平对外开放持续推进；宏观调控体系健全，政策工具充足。",
        "主要挑战：大国博弈背景下关键核心技术“卡脖子”问题突出，产业链供应链风险上升；粮食、能源对外依存度较高，地缘冲突冲击资源供给；守住不发生系统性金融风险底线的任务艰巨。",
    ],
}


def build_js(n: int, paras: list[str]) -> str:
    """生成一题的执行代码，压成单行。"""
    html = "".join(f"<p>{p}</p>" for p in paras)
    html = json.dumps(html, ensure_ascii=False)  # 转成 JS 双引号字符串，转义由它负责
    return (
        "(()=>{"
        f"const q=document.querySelectorAll('.questionLi')[{n - 1}];"
        "const f=q.querySelector('iframe');"
        "const e=Object.values(UE.instants).find(x=>x.iframe===f);"
        f"const h={html};"
        "if(e){e.setContent(h)}else{f.contentDocument.body.innerHTML=h}"
        "copy(f.contentDocument.body.innerText);"
        "return 'ok'"
        "})()"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="作业作答")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only", type=int, default=0, help="只填某一题")
    args = ap.parse_args()

    hwnd = find_window(args.window)
    if not hwnd:
        print("[!] 找不到作业窗口")
        return 3

    todo = {args.only: ANS[args.only]} if args.only else ANS
    for n in sorted(todo):
        code = build_js(n, todo[n])
        print(f"[{n}] 代码 {len(code)} 字符")
        if args.dry:
            print("   ", code[:160], "...")
            continue

        activate(hwnd, verbose=False)
        time.sleep(0.35)
        set_clipboard(code)
        time.sleep(0.3)
        ctrl_key(VK_V)
        time.sleep(0.9)
        tap(VK_RETURN)
        time.sleep(2.2)
        back = get_clipboard()
        head = back.strip().replace("\n", " ")[:60]
        # 回读里能找到首段开头，就说明内容确实进了编辑器
        ok = todo[n][0][:12] in back
        print(f"   回读 {len(back)} 字：{head}...")
        if not ok:
            print("   [!] 回读异常，停下")
            return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
