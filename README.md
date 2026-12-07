# 在线答题自动化 · Auto Answer Automation

面向**在线答题/作业页面**的自动化工具集。核心思路是先判断载体，再选最快的一条路：

- **能对页面执行 JS**（学习通网页、可注入的答题站）→ 走浏览器控制台注入，整卷 4~5 秒跑完
- **不能执行 JS**（微信 PC 小程序、无 DevTools 的页面）→ 走截图 + OCR + 题库匹配 + 模拟点击，每题 3~6 秒

题库命中率越高，越接近全自动。

> 仅用于**已获授权**的课程作业辅助与个人知识复习。使用者需自行确认所在平台的使用条款。

---

## 两条技术路线

| | 路线 A：控制台注入 | 路线 B：截图 + OCR |
|---|---|---|
| 固定成本 | 30~60 秒（开 DevTools、验通路、拆脚本） | 约 10 秒（建坐标基准） |
| 边际成本 | ≈ 0（20 题和 45 题一个价） | 3~6 秒/题 |
| 适用 | 学习通网页、可注入站点 | 微信小程序、无 DevTools 页面 |

**第 4 题左右是交叉点**：5 题以上注入更快，3 题以内直接点更快。

---

## 路线 B：微信小程序答题（无 DevTools）

### 为什么只能走截图

| 尝试 | 结果 |
|---|---|
| `--remote-debugging-port` 启动微信 | 微信 4.1 主动退出，每次试都要重启 |
| 解包 `.wxapkg` 拿题库 | 4.1 用 `V1MMWX` + AES 加密，社区方案失效 |
| UI Automation 读 DOM | Chromium 未开无障碍，只能拿到 20 个空节点 |

### 完整链路

```
PrintWindow 截图 → 裁剪题目区 → RapidOCR → 解析题干与选项
   → 题库匹配 → 计算坐标 → 点击选项 → 点击提交 → 下一题
```

### 快速开始

```bash
# 1) 装依赖（numpy 必须锁 1.x，否则 onnxruntime 崩）
pip install "numpy==1.26.4" "onnxruntime==1.16.3" rapidocr_onnxruntime
pip install "numpy==1.26.4" --force-reinstall   # rapidocr 会把它顶回 2.x

# 2) 离线回放验证：用截图确认 OCR 与匹配是否正确
python scripts/auto_answer.py --image sample.png --bank scripts/aids_bank.json --dry-run

# 3) 实机运行（需要目标窗口句柄）
python scripts/auto_answer.py --hwnd <句柄> --bank scripts/aids_bank.json --total 25 --interactive
```

`--interactive` 会在题库未命中时暂停，等人工输入答案后继续。

### 三个关键实现细节

1. **截图用 `PrintWindow`，不用 `ImageGrab`**。后者抓屏幕区域，窗口被遮挡就抓到别人。
2. **选项圆圈在 OCR bbox 左边 +6px**。OCR 把圆圈识别成字母「O」，直接点 bbox 中心会点空。
3. **提交按钮位置随选项数变化**：2 项≈858、3 项≈908、4 项≈958、5 项≈1009（1920×1128 下）。
   不要硬编码，用橙色区域扫描现算。

---

## 路线 A：学习通网页（控制台注入）

```bash
python scripts/console_run.py --js-file scripts/dump_compact.js --open-console --no-click --readback
```

- 脚本控制在 900 字符内（控制台粘贴超长会被截断）
- 用 `Ctrl+Shift+J` 开面板，输入行自带焦点，**不要点鼠标**
- 填写是幂等的：先读当前状态再比对，只切换不一致的项

---

## 目录结构

```
├── SKILL.md                    # 完整操作手册（分流决策、踩坑、性能数据）
├── references/
│   └── chaoxing-dom.md         # 学习通页面 DOM 结构说明
└── scripts/
    ├── auto_answer.py          # 路线 B 全自动引擎（截图→OCR→匹配→点击）
    ├── match_bank.py           # 题干匹配器（抗空格/标点/题号干扰）
    ├── mp_ctrl.py              # 窗口截图、批量点击、色块定位
    ├── aids_bank.json          # 题库样本（100 题，格式参考）
    ├── wbctrl.py               # 底层：找窗口、键鼠、剪贴板
    ├── console_run.py          # 路线 A 执行器
    ├── run_batch.py            # 批量执行器
    ├── dump_compact.js         # 整卷导出
    ├── fill_verify.js          # 填写 + 复核
    └── sweep_*.js              # 课程任务点收集与触发
```

---

## 实测数据

| 场景 | 题量 | 结果 | 速度 |
|---|---|---|---|
| 校园安全知识竞赛（小程序，无题库） | 45 题 / 15 分钟 | 91 分 | 约 28 秒/题 |
| 防艾知识竞赛（小程序，100 题题库） | 25 题 / 25 分钟 | **100 分** | 约 28 秒/题（未用 OCR 档） |
| OCR 引擎离线验证 | 5 张真实截图 | 匹配 5/5，相似度 1.0 | OCR 1.8~3.5 秒/张 |

题库覆盖决定难度：防艾那场 15/25 命中题库，剩下的靠常识判断，最终满分。

---

## 依赖

- Python 3.9+
- `Pillow`、`pywin32`、`openpyxl`
- 路线 B 额外需要：`onnxruntime==1.16.3`、`rapidocr_onnxruntime`、`numpy<2`

---

## License

MIT
