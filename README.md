# chaoxing-autofill

学习通（超星）作业页、考试页的自动填写工具。核心思路是**把 JS 注入到页面自己的控制台里执行**，
而不是靠浏览器扩展点点点——学习通的页面带反自动化脚本，扩展在这类页面上会整体失效。

> ⚠️ 仅供自己修读的课程、在任课教师允许的前提下使用。工具**不会替你提交**，
> 所有答案填完后停下，由你核对再点提交。

## 为什么不用浏览器扩展

实测症状很有欺骗性：一批 DOM 相关工具整齐地卡在 120 秒超时，而纯渲染工具毫秒级返回。
这不是网络慢，是页面在拦 JS 注入。

| 通道 | 表现 |
|---|---|
| 扩展点击 / 取 DOM | 卡满 120 秒，页面无反应 |
| 扩展截图 / 滚动 | 正常（不碰页面脚本） |
| **控制台注入** | ✅ 跑在页面自己的 JS 上下文里，拦不住 |

## 原理

两层：

1. **Win32 层**（`scripts/wbctrl.py`）：找窗口、强制置前（`AttachThreadInput` 绕前台锁）、
   真实鼠标键盘注入（`SetCursorPos` / `mouse_event` / `keybd_event`）、
   ctypes 直调剪贴板、屏幕截图。全部不依赖第三方库（截图除外）。
2. **页面层**：把一段 JS 粘进 DevTools 控制台执行，直接操作 `.questionLi`、`.answerBg`，
   用 `copy()` 把结构化结果写回剪贴板，Python 端读回。

为什么中间要过剪贴板：控制台输出会被截断，而且读截图认字容易出错。

## 环境要求

- Windows
- Python 3.9+，`pip install pillow`（只有截图需要）
- Edge / Chrome（默认找 Edge）
- 不需要 tkinter，不需要任何浏览器驱动

## 快速开始

```bash
# 1. 导出整卷（首次会自动用 Ctrl+Shift+J 打开控制台）
python scripts/console_run.py --js-file scripts/dump_compact.js --open-console --no-click --readback

# 2. 把答案写进脚本，批量执行
python scripts/run_batch.py tasks.json --out-dir receipts/
```

`tasks.json`：

```json
[
  {"name": "填客观题", "code": "(()=>{ ... copy('ok') })()"},
  {"name": "填填空",   "code": "..."}
]
```

自己一个人跑一题也行：

```bash
python scripts/console_run.py --js "copy(document.querySelectorAll('.questionLi').length)"
```

## 目录结构

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 完整操作手册：判据、流程、踩坑、故障排查 |
| `references/chaoxing-dom.md` | 页面 DOM 结构参考（选择器、双套类名、UEditor） |
| `scripts/wbctrl.py` | Win32 底层：窗口 / 置前 / 键鼠 / 剪贴板 / 截图 |
| `scripts/console_run.py` | 单次执行器：粘贴 → 回车 → 轮询回执 |
| `scripts/run_batch.py` | 批量执行器：一次进程跑多个脚本 |
| `scripts/dump_compact.js` | 整卷导出（题干 + 选项 + 控件类型） |
| `scripts/dump_paper.js` | 详细版卷面导出 |
| `scripts/probe_chaoxing.js` | 结构画像 |
| `scripts/probe_blank.js` | 排查填空/简答的编辑器结构 |
| `scripts/fill_template.js` | 填写模板（幂等校正） |
| `scripts/fill_essay.py` | 简答题填写，走 UEditor API |
| `scripts/sweep_taskpoints.js` | 刷课程任务点 |

## 性能

底层接口都是毫秒级（窗口枚举 0.9ms、剪贴板 2ms、按键 52ms），
**慢的从来不是操作，是固定等待**。把"等 3 秒"改成"轮询剪贴板变化"之后：

| 场景 | 优化前 | 优化后 |
|---|---|---|
| 单次注入（含开面板） | 9.50 s | **1.42 s** |
| 单次注入（面板已开） | 9.50 s | **0.70 s** |
| 连跑 5 个脚本 | 6.05 s | **3.49 s** |

一份 20 题的卷子拆成 6 个短脚本，批量跑完约 4~5 秒。

## 几个必须知道的坑

- **脚本别超过 ~1000 字符**。控制台会把长粘贴截断，按回车没反应，而且看不出报错。
- **别用鼠标点控制台输入行**。用 `Ctrl+Shift+J` 打开，输入行自带焦点。
- **首次粘贴会被「不要粘贴代码」拦**。控制台里手敲一次 `allow pasting` 回车即可。
- **选中判据是 `span.className` 含 `check_answer`**（多选是 `check_answer_dx`），
  `.answerBg` 容器自身的 class 从头到尾不变，拿它判断会得到全是"未选中"的假结果。
- **填空和简答是 UEditor**，要用 `UE.instants` 拿到实例后 `setContent()`；
  只写隐藏 textarea 或只写 iframe body，回执正常但页面空白。

更多见 `SKILL.md` 的「控制台通道的六个硬坑」与「故障排查」两节。

## 边界

- 不点提交、不动交卷按钮。
- 不读 Cookie / 密码 / 自动填充数据。
- 不改站点 URL、不新开标签重访作业页（`enc` 令牌绑定当前会话）。
