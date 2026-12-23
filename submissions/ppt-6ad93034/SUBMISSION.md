# SUBMISSION.md — 学术 PPT 生成与编辑（ppt-6ad93034）

作品：`deck-editor`（`SKILL.md` + `scripts/edit_deck.py` + `references/`）

## 好任务

**面向的任务**：对一份已有学术演示稿做多轮编辑——压到三条、换受众、换语言、替换图表——并且每一轮都能说清"改了什么、为什么改、怎么退回去"。

**典型输入**：结构化 `deck.json`（每页要点、备注、图表）+ 编辑指令（操作、目标页、参数）。
**期望产出**：带版本链的产物目录：`versions/vN/{deck.json, deck.pptx, diff.json, notes.md}`、`HEAD` 指针、`edit_log.jsonl`。

**明确不处理**：从零生成（用 `paper-to-deck`）、模板继承与版式适配（用 `template-conformant-deck`）、机器翻译。

**为什么值得做**：改稿真正的风险不是改不动，而是改完无法回到上一版、无法证明哪页被改过、为了篇幅把数字删掉却没人发现。把编辑做成"只增不改 + 逐页 diff + 保护信息校验"，才能让多轮迭代在科研场景里可用。

## 好作品

**入口与分工**：`SKILL.md` 定义六步与硬约束；`scripts/edit_deck.py` 实现版本链、四类编辑与 diff；`references/edit-operations.md` 规定每类操作的改写规则与保护信息清单；`references/versioning.md` 规定版本不变量。

**关键设计**：

1. **只增不改**：每次编辑写新版本目录，父版本(`parent`)指针形成线性链；被拒绝的编辑**不创建目录**，版本号不会出现空洞。
2. **压缩保护证据**：先按信息密度排序选点，压缩后复核每个保护信息（样本量、百分比、单位、p 值、限定语）；一旦会丢失，整页**拒绝执行**并指出丢了哪条——因为把"8.4%→3.1%"压成"响应随时间衰减"就抹掉了可核对的事实。
3. **换受众只改备注**：受众提示写进讲稿，不写进要点，避免把"该怎么讲"伪装成"研究发现了什么"。
4. **图表三处同步**：替换图表时同步 `figures.ref`、正文中的图号与备注记录。
5. **逐页 diff**：`diff.json` 列出每页增删与数字变化，`unchanged_pages` 明确承诺哪些页未动。
6. **回退生成新版本**：`--revert vN` 不删除历史，而是产生一个内容等同 vN 的新版本。

## 好效果

**做过的验证**（自备样例 `examples/deck.json`，6 页，含 5 页有数字的要点）：

| 验证项 | 命令 | 结果 |
|---|---|---|
| 初始化 | `--init` | `v1` 建立，6 页 |
| 压缩过度 | `--op compress --targets p4 --to-bullets 3` | **拒绝**，指出 `8.4%` 会丢失；未产生版本目录 |
| 压缩可行 | `--op compress --targets p2,p3 --to-bullets 3` | `v2`，p2 由 4→3 条，其余 4 页未动 |
| 换受众 | `--op retarget --targets p4 --audience reviewer` | `v3`，要点不变，`notes` 增加 reviewer 讲解建议 |
| 换图 | `--op replace_figure --targets p4 --figure spec.json` | `v4`，`图 3 → 图 2`，备注记录替换 |
| 回退 | `--revert v1` | `v5`，`deck.json` 与 `v1` **完全相同**（逐字段比对 True），`v1..v4` 仍可读 |
| 未命中页 | 上述每轮 | 与基线逐字段相同（`pages identical: p1,p2,p3,p5,p6`） |
| 渲染 | 每次编辑 | `deck.pptx` 均可被 python-pptx 重新打开 |

示意输出（**自备样例，不是任何正式案例结果**）：

```json
{"status":"refused","failures":[{"page":"p4","code":"protected_info_would_be_lost","lost":[["percentage","8.4%"]]}]}
{"status":"ok","version":"v2","base":"v1","changed_pages":["p2","p3"],"unchanged_pages":4,"render":"ok"}
{"status":"reverted","version":"v5","content_of":"v1"}
```

**仍会失败或受限的情况**：

- 压缩目标条数装不下全部证据时只能拒绝，需作者选择加页或重写要点；
- 翻译只按词表替换，词表未覆盖的文本保持原文，不做机器翻译；
- 编辑不增减页、不改页序；需要结构性变化应先重新生成 deck；
- 渲染出的 pptx 为通用版式，模板级排版一致性由另一个 Skill 负责。
