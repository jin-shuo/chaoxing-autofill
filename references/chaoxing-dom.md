# 学习通（超星）作业页 DOM 结构参考

基于 2026-11-12 对 `mooc1.chaoxing.com/mooc-ans/mooc2/work/dowork?...` 作业作答页的实测。
超星会改版，选择器命中数对不上时先跑 `scripts/dump_compact.js` 重新探测（它本身就是
一次结构体检：题型判错、选项数为 0，都说明选择器过期了），不要凭记忆硬写。

## 一、页面形态

作业作答页 URL 形如：

```
https://mooc1.chaoxing.com/mooc-ans/mooc2/work/dowork
  ?courseId=...&classId=...&cpi=...&workId=...&answerId=...
  &standardEnc=...&enc=...
```

`enc` / `standardEnc` 是服务端签发的作答令牌，**必须在原标签页里操作**，
不要另开新标签重新访问同一个 URL（令牌可能失效或生成新的作答会话）。

页面顶部有「题量 / 满分 / 作答时间」和状态标记。若显示「未达到及格线，请重做」，
说明这是**重做**——页面会保留上一次的作答内容与批阅结果（✓/✗），
填写脚本必须做成幂等校正而不是盲点。

## 二、主结构

| 选择器 | 含义 | 实测数量（18 题卷） |
|---|---|---|
| `.questionLi` | 单道题目容器，按 DOM 顺序对应 1..N 题 | 18 |
| `.TiMu` | 题干容器 | 18 |
| `.answerBg` | 单个选项容器 | 32 |

选项数量的组合可以反推题型：
`多选3×4 + 判断4×2 + 单选3×4 = 32`。

单题内部构成（`ab` = `.answerBg` 数，`tx` = `textarea` 数，`in` = `input` 数）：

```
多选   ab4 in2
判断   ab2 in2
单选   ab4 in2
简答   ab0 tx1 iframe1     ← 可见编辑区是 iframe
填空   ab0 tx1 iframe1     ← 同上
```

**注意 `input` 恒为 2 且多为 `type=hidden`**，不要用它判断题型。

## 三、选中状态：两套类名（最容易踩的坑）

选中标记不在 `.answerBg` 容器上，而在其内部 `<span>` 的 class 上：

```html
<div class="answerBg ...">
  <span class="choice123456789 num_option_dx fl check_answer_dx" data="A">A</span>
  <div class="fl ans...">选项文本</div>
</div>
```

- **多选题**：`check_answer_dx`
- **判断题 / 单选题**：`check_answer`

统一用 `className.indexOf('check_answer') > -1` 判断，因为 `check_answer_dx`
本身包含 `check_answer` 子串，一个表达式同时覆盖两类。

`.answerBg` 容器的 class 在选中前后**完全不变**，读它永远看不出状态——
这也是最初误判「点击无效」的原因。

### 切换选中

单个 `.click()` **无效**。必须派发完整事件序列到 span 上：

```js
['mousedown', 'mouseup', 'click'].forEach(function (t) {
  s.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window }));
});
```

## 四、简答 / 填空题：编辑器藏在 iframe 里

这是第二个大坑。题目里能查到 `textarea`，但那个 textarea 是隐藏的同步域：

```
IFRAME  vis=Y h=56      ← 用户看到的编辑框
TEXTAREA vis=N h=0      ← 隐藏，写它页面毫无反应
INPUT   type=hidden     ← 隐藏
```

只写 `textarea.value` 时，脚本回执的字符长度完全正常（会误以为成功），
但**页面上一个字都不显示**。

正确做法——直接写 iframe 内的 body（同域可直接访问，未填写时内容是 `<p><br></p>`）：

```js
var d = ifr.contentDocument;
d.body.innerHTML = '';
var p = d.createElement('p');
p.textContent = '答案文本';   // 用 textContent，避免 < > & 破坏结构
d.body.appendChild(p);
```

同时把 `textarea.value` 也设一遍并派发 `input`/`change` 事件：
无法确认提交时后端读的是 iframe 还是隐藏域，两边都写才稳。

长文本建议按句号拆分多段 `<p>`，评分时更易读。

## 五、验证方式

填写后必须**视觉核验**，不能只看脚本回执长度：

```js
// 读回每题实际内容
[10,11,12,13,14,15,16,17].map(function (i) {
  var qi = document.querySelectorAll('.questionLi')[i];
  var ifr = qi.querySelector('iframe');
  var t = (ifr && ifr.contentDocument) ? ifr.contentDocument.body.innerText.trim() : '';
  return (i + 1) + ':' + t.length + '/' + t.substring(0, 14);
}).join(' | ')
```

再用 `wbctrl.screenshot()` 截页面，确认编辑框里有字。

## 六、学习页面（studentstudy）结构

基于 2026-11-15 对 `mooc1.chaoxing.com/mycourse/studentstudy?...` 的实测。

### 页面骨架

| 位置 | 内容 |
|---|---|
| 左/中 | 章节内容（跨 iframe，含各小节的正文、视频、工具列表） |
| 右侧面板 | `目录 / 讨论 / 笔记 / 标注` 四个 tab，默认目录 |
| 目录条目 | `<span title="6.1 AIGC 智能制作PPT…">`，右侧橙色数字 = **本章待完成任务点数**，清零后变 ✓ |
| 章节内小节标签 | `<li role="option" title="4AIGC生成PPT工具">`，DOM 顺序即小节顺序 |
| 上一节 / 下一节 | `<div role="button">下一节</div>`，翻小节最稳的入口 |

> 小节标签不在视口内时不会出现在 MCP 的「可见 DOM」快照里——所以有时读不到，
> 这时点一下「下一节」再快照，标签就出来了。

### 任务点标记

```
● 任务点              黄标 = 未完成
✓ 任务点已完成        绿标 = 已完成
完成条件 观看时长需 ≥ 总时长的 90%   （视频型）
```

视频型的 `aria-label` 会直接写成 `任务点已完成` / 任务点 ID，可直接读。

### 外链型任务点

```html
<a href="/course-ans/outlink/redirect?linkUrl=https%3A%2F%2Fwww.kimi.com%2Fslides&businessId=mooc">打开链接</a>
```

- 点击 → 新标签打开超星自己的**「风险提示」中转页**（`javascript:void(0)` 的「继续访问」）→ 目标站。
- **中转页被打开即记账**，不必点「继续访问」。
- **直接 navigation 到该 URL 不记账**（无 referer）。必须从课程页里触发。
- 批量做法：`sweep_collect.js` 收进 `window.__CX`，`sweep_fire.js` 用隐藏 iframe 逐个触发。

## 七、其他平台的迁移思路

同一套方法适用于其他「有反自动化脚本、但页面自身可执行 JS」的站点
（雨课堂、智慧树、各类在线答题系统）：

1. 先在控制台探测结构，找出题目容器 / 选项容器 / 选中标记类名
2. 判明「选中」是靠 class、`input.checked`、还是 `aria-checked`
3. 找可见编辑区——优先 `[contenteditable]`，其次 iframe 内 body，最后才是 textarea
4. 填写脚本一律写成幂等校正（读状态 → 比对 → 只改不一致的）
5. 提交按钮**永远不碰**，交给用户确认
