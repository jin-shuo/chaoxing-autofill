# -*- coding: utf-8 -*-
"""题干匹配：把页面上抓到的题去题库里找答案

用法（被答题脚本 import）：
    from match_aids import Bank
    bank = Bank()
    hit = bank.match(stem, options)   # -> {"id":12,"answer":"A","score":0.98}
"""
import json
import os
import re
import sys
from difflib import SequenceMatcher

BASE = os.path.dirname(os.path.abspath(__file__))
BANK_PATH = os.path.join(BASE, "aids_bank.json")

# 需要抹掉的标点/空白（保留字母数字和汉字）
_PUNCT = "（）()【】[]{}《》<>，,。.．、；;：:！!？?\"“”'‘’·—－-_~～|/\\ \u3000\t\n"

_TRANS = str.maketrans({c: None for c in _PUNCT})


def norm(s):
    """归一化：去标点空白，全角字母数字转半角，统一小写"""
    if not s:
        return ""
    s = str(s)
    # 全角转半角
    out = []
    for ch in s:
        code = ord(ch)
        if code == 0x3000:
            code = 32
        elif 0xFF01 <= code <= 0xFF5E:
            code -= 0xFEE0
        out.append(chr(code))
    s = "".join(out)
    s = s.translate(_TRANS)
    return s.lower()


def ratio(a, b):
    return SequenceMatcher(None, a, b).ratio()


class Bank:
    def __init__(self, path=BANK_PATH):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.items = data["questions"]
        for it in self.items:
            it["_n"] = norm(it["stem"])
            it["_o"] = [norm(o) for o in it["options"]]

    def match(self, stem, options=None, threshold=0.80):
        """返回最佳匹配；score 低于阈值返回 None"""
        ns = norm(stem)
        if not ns:
            return None

        best = None
        best_score = 0.0
        for it in self.items:
            # 题干相似度
            s = ratio(ns, it["_n"])
            # 一方包含另一方（页面加了题号/前缀时常见）
            if s < 1.0:
                if it["_n"] and (it["_n"] in ns or ns in it["_n"]):
                    short, long_ = sorted((len(ns), len(it["_n"])))
                    if short / max(long_, 1) > 0.6:
                        s = max(s, 0.92)
            if s > best_score:
                best_score, best = s, it

        # 题干不够像时，用选项集合兜底
        if best is None or best_score < 0.95:
            if options:
                no = [norm(o) for o in options if str(o).strip()]
                cand = None
                cand_score = 0.0
                for it in self.items:
                    if len(it["_o"]) != len(no):
                        continue
                    # 逐项最佳配对，取平均
                    total = 0.0
                    for o in no:
                        total += max((ratio(o, x) for x in it["_o"]), default=0.0)
                    sc = total / max(len(no), 1)
                    if sc > cand_score:
                        cand_score, cand = sc, it
                if cand is not None and cand_score > cand_score * 0 and cand_score >= 0.86:
                    if best is None or cand_score > best_score - 0.08:
                        if cand_score >= best_score - 0.08:
                            best, best_score = cand, max(best_score, cand_score)

        if best is None or best_score < threshold:
            return None
        return {"id": best["id"], "answer": best["answer"],
                "type": best["type"], "score": round(best_score, 4),
                "stem": best["stem"]}


def _selftest():
    bank = Bank()
    print(f"题库载入: {len(bank.items)} 题")
    ok = 0
    bad = []
    for it in bank.items:
        hit = bank.match(it["stem"], it["options"])
        if hit and hit["id"] == it["id"]:
            ok += 1
        else:
            bad.append((it["id"], hit["id"] if hit else None))
    print(f"自匹配: {ok}/{len(bank.items)} 通过")
    if bad:
        print(f"未通过: {bad[:10]}")

    # 容错测试：加空格、去标点、加题号
    print("\n--- 容错测试 ---")
    samples = [
        ("第12题  HIV核酸检测的窗口期大约在感染后多长时间", 12),
        ("关于“多病共防” 下列理解最准确的是", 1),
        ("艾滋病是一种不可治愈的严重传染病吗", 29),
        ("如果两个人都感染了HIV那就没必要戴安全套了", 84),
        ("输入被艾滋病病毒污染的血液或血液制品，使用未经严格消毒的手术、注射、针灸、拔牙、美容等进入人体的器械，都有可能传播艾滋病病毒", 93),
    ]
    for s, expect in samples:
        hit = bank.match(s)
        flag = "OK " if hit and hit["id"] == expect else "MISS"
        got = hit["answer"] if hit else "-"
        sid = hit["id"] if hit else "-"
        print(f"  {flag} 期望#{expect} 得到#{sid} 答案{got}  「{s[:28]}」")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest()
