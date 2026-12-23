# SUBMISSION.md — 论文转学术 PPT（ppt-c7b80f0d）

作品：`paper-to-deck`（`SKILL.md` + `scripts/build_deck.py` + `references/`）

## 好任务

**面向的任务**：把一篇论文/研究材料变成一份可以讲的学术汇报：主线清楚、每页一个主张、每个数字能回溯原文、模板不被破坏、导出后可编辑。

**典型输入**：论文（Markdown/文本/PDF）+ 可选 pptx 模板 + 受众/语言/页数约束。
**期望产出**：可编辑 `deck.pptx`（含讲稿备注与页码）、`deck_plan.json`（页级主张与取舍记录）、`evidence_map.json`（每页证据定位）、`checks.json`（回读校验）、可选的 `deck.pdf` 预览。

**明确不处理**：论文精读与文献综述、数据可视化算法本身、文字润色、PPT 软件本身开发。

**为什么值得做**：把论文变成幻灯片的价值不在复制段落，而在取舍——哪些结果独占一页、方法压到几条、图 3 和图 4 谁先出现。同时，"关键数字抄错""备注只是复述页面""模板被覆盖"是这类交付最常见的可信度杀手。本作品把取舍与证据追溯都变成可检查的产物。

## 好作品

**入口与分工**：`SKILL.md` 定义"证据→主张→页→讲稿→校验"六步；`scripts/build_deck.py` 解析材料、规划页角色、用 python-pptx 生成并**回读校验**；`references/slide-patterns.md` 规定页角色与字数预算；`references/deck-checks.md` 定义失败码与处置。

**关键设计**：

1. **先说清主线再排页**：`deck_plan.json` 给每页分配角色（封面/背景/方法/结果/讨论/结论）与一个 `claim`，超页数时按角色优先级裁剪并记录被裁内容。
2. **数字可回溯**：每个数字带 `{value, unit, quote}`，`evidence_map.json` 逐页登记；校验时回读幻灯片文本，任何多位数/小数都必须能回到该页证据，页码除外。
3. **备注是讲稿不是复述**：备注按角色写"为什么这页重要"，并有 `notes_not_equal_body` 校验防止复制正文。
4. **模板只填空**：提供模板时继承母版与版式，不修改主题字体与配色；无模板时用内置学术版式。
5. **不缩字号硬塞**：页容量用要点数（≤5）、估算行数（≤14）、文字量（≤900 字符）和最小字号（12 pt）四道闸门，超了就拆页。
6. **诚实降级**：无 LibreOffice 时不出 PDF 预览而记 `render_degraded`；PDF 无文字层返回 `needs_ocr` 而不是编造内容。

## 好效果

**做过的验证**（自备样例 `examples/paper_excerpt.md`：含引言/方法/结果/讨论/结论五节，10 个带单位的数字）：

| 验证项 | 结果 |
|---|---|
| 页结构 | 6 页：封面 / Introduction / Methods / Results / Discussion / Conclusion；重复封面被自动剔除并记录 |
| 数字可追溯 | 页面上 11 处数字全部可回到该页证据（`numbers_traceable: pass`） |
| 备注 | 每页都有讲稿备注，且与正文不同（`notes_on_every_slide`、`notes_not_equal_body` 通过） |
| 字号 | 正文最小字号 18–20 pt，不低于 12 pt 下限 |
| 回读校验 | 6 项全部 pass，`all_pass: true`，退出码 0 |
| 产物 | `deck.pptx` 45 KB，可被 python-pptx 重新打开；无 LibreOffice 时如实记 `render_degraded` |

示意输出（**自备样例，不是任何正式案例结果**）：

```json
{"status":"ok","pages":6,"bullets":11,"evidence_entries":6,"checks":6,"all_pass":true,"failed":[]}
```

**仍会失败或受限的情况**：

- 页面角色靠章节标题关键词判断，标题不规范时会归到"背景"，需人工复核 `deck_plan.json`；
- 未实现从 PDF 抽取原图，因此只引用图号与题注结论，不嵌入图片；
- 溢出检测基于字数/行数估算而非真实渲染，最终需用 `deck.pdf` 目视复核；
- 无 LibreOffice 环境时没有 PDF/PNG 预览，只交付可编辑 pptx。
