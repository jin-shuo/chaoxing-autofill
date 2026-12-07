"""离线自检：不碰真作业、不联网、不占鼠标键盘。

两组测试 + 一组静态检查：

1. 作业页（假卷子）：验证 dump_compact.js 的导出形状，
   以及 fill_verify.js 的幂等填写与复核（含"从错选项纠正回来"）。
2. 课程页（假目录）：验证 sweep_collect.js 能遍历小节去重收链接、
   sweep_fire.js 能把链接逐个塞进隐藏 iframe。
3. 长度合规：所有 js 压成单行后必须 < 1000 字符（控制台会截断长代码）。

用法：
    python scripts/selftest.py
"""

from __future__ import annotations

import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).parent
MAX_LEN = 1000
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

HW_PAGE = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<div id="paper">
  <div class="questionLi">
    <div class="TiMu">1. （单项选择题）以下哪一项不属于人工智能的典型应用领域?
      <div class="answerBg" aria-checked="false"><span class="num_option">A</span><div class="ans">教育</div></div>
      <div class="answerBg" aria-checked="false"><span class="num_option">B</span><div class="ans">医疗</div></div>
      <div class="answerBg" aria-checked="false"><span class="num_option">C</span><div class="ans">制造</div></div>
      <div class="answerBg" aria-checked="false"><span class="num_option">D</span><div class="ans">手工农业</div></div>
    </div>
  </div>
  <div class="questionLi">
    <div class="TiMu">2. （单项选择题）AI 在教育中的主要作用是:</div>
    <div class="answerBg" aria-checked="true"><span class="num_option check_answer">A</span><div class="ans">取消课堂</div></div>
    <div class="answerBg" aria-checked="false"><span class="num_option">B</span><div class="ans">提供个性化学习支持</div></div>
    <div class="answerBg" aria-checked="false"><span class="num_option">C</span><div class="ans">增加考试难度</div></div>
    <div class="answerBg" aria-checked="false"><span class="num_option">D</span><div class="ans">取代教材</div></div>
  </div>
  <div class="questionLi">
    <div class="TiMu">3. （简答题）简述人机协同的意义</div>
    <textarea></textarea><iframe srcdoc="&lt;p&gt;&lt;br&gt;&lt;/p&gt;"></iframe>
  </div>
</div>
<pre id="out"></pre>
<script>
window.copy=function(s){window.__c=s};
document.addEventListener('click',function(e){
  var s=e.target;
  while(s&&s!==document.body&&!(s.tagName==='SPAN'&&String(s.className).indexOf('num_option')>-1)){s=s.parentNode}
  if(!s||s===document.body)return;
  var q=s.closest('.questionLi');
  q.querySelectorAll('span.num_option').forEach(function(x){x.className='num_option'});
  q.querySelectorAll('.answerBg').forEach(function(x){x.setAttribute('aria-checked','false')});
  s.className='num_option check_answer';
  s.closest('.answerBg').setAttribute('aria-checked','true');
});
</script>
<script>__DUMP__</script>
<script>window.__d1=window.__c;</script>
<script>window.__ANS={1:'D',2:'B'};</script>
<script>__FILL__</script>
<script>window.__f1=window.__c;</script>
<script>__FILL__</script>
<script>window.__f2=window.__c;</script>
<script>__DUMP__</script>
<script>window.__d2=window.__c;
document.getElementById('out').textContent=JSON.stringify({
  dump1:JSON.parse(window.__d1),fill1:window.__f1,fill2:window.__f2,dump2:JSON.parse(window.__d2)
});
</script>
</body></html>"""

COURSE_PAGE = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<ul id="nav">
  <li role="option" title="1章节内容索引"></li>
  <li role="option" title="2AIGC生成PPT工具"></li>
</ul>
<div id="content"></div>
<pre id="out"></pre>
<script>
window.copy=function(s){window.__c=s};
window.__CX_D=30;
var LINKS={
  '1章节内容索引':[],
  '2AIGC生成PPT工具':[
    'https://mooc1.chaoxing.com/course-ans/outlink/redirect?linkUrl=https%3A%2F%2Fa.com&businessId=mooc',
    'https://mooc1.chaoxing.com/course-ans/outlink/redirect?linkUrl=https%3A%2F%2Fb.com&businessId=mooc'
  ]
};
document.querySelectorAll('#nav li').forEach(function(li){
  li.addEventListener('click',function(){
    document.getElementById('content').innerHTML=
      LINKS[li.title].map(function(u){return '<a href="'+u+'">打开链接</a>'}).join('');
  });
});
</script>
<script>
var __c1=function(){return __COLLECT__};
var __c2=function(){return __FIRE__};
</script>
<script>
(async function(){
  await __c1();
  window.__g1=window.__c;
  __c2();
  window.__g2=window.__c;
  var fired=[].slice.call(document.querySelectorAll('iframe')).filter(function(f){
    return String(f.getAttribute('src')||'').indexOf('outlink/redirect')>-1;
  }).length;
  document.getElementById('out').textContent=JSON.stringify({
    collect:window.__g1,fire:window.__g2,fired:fired,links:(window.__CX||{}).links||[]
  });
})();
</script>
</body></html>"""


def find_edge() -> str | None:
    for p in EDGE_CANDIDATES:
        if pathlib.Path(p).exists():
            return p
    return None


def collapsed(name: str) -> str:
    raw = (HERE / name).read_text(encoding="utf-8")
    return " ".join(line.strip() for line in raw.splitlines() if line.strip())


def run_edge(edge: str, page: str, budget: int = 6000) -> str:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="cxselftest-"))
    f = tmp / "page.html"
    f.write_text(page, encoding="utf-8")
    proc = subprocess.run(
        [edge, "--headless=new", "--disable-gpu", "--no-first-run",
         f"--virtual-time-budget={budget}", "--dump-dom", f.as_uri()],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    return proc.stdout or ""


def parse_out(dom: str, tag: str) -> dict:
    m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
    if not m:
        raise SystemExit(f"[!] {tag}: 页面没有产出 #out，脚本没跑起来\n" + dom[:600])
    return json.loads(html.unescape(m.group(1)))


def test_homework(edge: str, ck) -> None:
    dump = collapsed("dump_compact.js")
    fill = collapsed("fill_verify.js")
    page = HW_PAGE.replace("__DUMP__", dump).replace("__FILL__", fill)
    data = parse_out(run_edge(edge, page), "作业页")
    d1, d2 = data["dump1"], data["dump2"]

    ck("题数=3", len(d1) == 3, f"实际 {len(d1)}")
    ck("题型识别 obj/obj/essay",
       [x["k"] for x in d1] == ["obj", "obj", "essay"], str([x["k"] for x in d1]))
    ck("题干与选项已分离",
       "典型应用领域" in d1[0]["s"] and "手工农业" not in d1[0]["s"], d1[0]["s"][:40])
    ck("选项去掉字母前缀",
       d1[0]["o"] == ["教育", "医疗", "制造", "手工农业"], str(d1[0]["o"]))
    ck("读到原有选择 A", d1[1]["cur"] == 0, f"cur={d1[1]['cur']}")
    ck("两题全部填对", data["fill1"] == "Q3 ans2 ok2 bad0", data["fill1"])
    ck("重复填写幂等", data["fill2"] == "Q3 ans2 ok2 bad0", data["fill2"])
    ck("Q1 落点 D", d2[0]["cur"] == 3, f"cur={d2[0]['cur']}")
    ck("Q2 从 A 纠正到 B", d2[1]["cur"] == 1, f"cur={d2[1]['cur']}")


def test_course(edge: str, ck) -> None:
    collect = collapsed("sweep_collect.js")
    fire = collapsed("sweep_fire.js")
    page = COURSE_PAGE.replace("__COLLECT__", collect).replace("__FIRE__", fire)
    data = parse_out(run_edge(edge, page, budget=9000), "课程页")

    ck("遍历小节收集去重", data["collect"] == "tabs2 links2 1:0/0 2:2/2", data["collect"])
    ck("链接进入全局暂存", len(data["links"]) == 2, f"{len(data['links'])} 条")
    ck("逐个塞进隐藏 iframe", data["fire"] == "fire2/2", data["fire"])
    ck("iframe 真的挂上了", data["fired"] == 2, f"fired={data['fired']}")


def main() -> int:
    checks: list[tuple[str, bool, str]] = []

    def ck(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    for p in sorted(HERE.glob("*.js")):
        n = len(collapsed(p.name))
        ck(f"长度合规 {p.name}", n < MAX_LEN, f"{n} 字符 ≥ {MAX_LEN}")

    edge = find_edge()
    if not edge:
        print("[!] 找不到 msedge.exe，跳过行为测试")
        ok = all(c[1] for c in checks)
        return 0 if ok else 1

    test_homework(edge, ck)
    test_course(edge, ck)

    print("=== 自检结果 ===")
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   [{detail}]" if detail and not ok else ""))
    bad = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(bad)}/{len(checks)} 通过")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
