# SUBMISSION.md — 科研多步骤数据分析 Skill（agent-6aefb2fd）

作品：`multistep-analysis-orchestrator`（`SKILL.md` + `scripts/orchestrate.py` + `references/`）

## 好任务

**面向的任务**：一条"从原始表到可交回报告"的完整分析链——导入与字段对齐 → 清洗 → 统计 → 可视化 → 报告生成，并且每一步都留下可复核产物与检查点。

**典型输入**：CSV 原始表 + 字段映射（结果列/分组列/受试者列）+ 单位 + 误差线定义 + 目标读者。
**期望产出**：带状态机的运行目录（`00_manifest.json` 到 `05_report/`），含清洗表与质量报告、统计报告、矢量图与图注、正文数字可逐项追溯的报告。

**明确不处理**：单点任务（直接用三个单点 Skill 更快）；复杂建模；自动撰写论文正文。

**为什么值得做**：这条链最难的不是任何一步的算法，而是"链条是否真的串通、失败能否定位、数字是否同源"。科研人员拿到一份报告时，真正需要的是能复核——清洗掉了哪些行、用了什么检验、图上误差线是什么、正文的 12.46 从哪来。

## 好作品

**入口与分工**：`SKILL.md` 定义五步与检查点；`scripts/orchestrate.py` 只做调度、产物校验与回填，不重复实现算法（复用另外三个单点 Skill）；`references/stage-contracts.md` 是每步输入输出与失败码；`references/report-backfill.md` 是回填与反向校验细则。

**关键设计**：

1. **检查点状态机**：每步 `running → done/failed` 写入 `00_manifest.json`，并记录产物 sha256；`--resume` 从最后成功点继续，`--stage N` 可单步调试。
2. **不覆盖输入**：所有产物写入 `run/` 内，原始文件只读。
3. **降级但诚实**：找不到单点 Skill 时，清洗步降级为"只删整行重复、不插补"，并在 `quality_report.json` 标 `mode: fallback_exact_dedup`；找不到分析脚本则明确 `stats_skill_missing` 而不是伪造结果。
4. **报告只回填**：正文模板只含占位符，数字全部来自 `numbers.json`（每条带 `source_file`）；生成后再做反向校验，正文每个数字都要能在 `numbers.json` 找到，否则构建失败。
5. **失败定位到阶段**：错误码（`missing_columns`、`consistency_failed`、`figure_audit_failed`、`backfill_check_failed`…）直接指向出问题的环节与文件。

## 好效果

**做过的验证**（自备样例 20 行两组数据 `examples` 路复用 `challenge-9562cc8d/examples/groups.csv`）：

| 验证项 | 命令/条件 | 结果 |
|---|---|---|
| 端到端五步 | 正常输入 + 三个单点 Skill | `status: ok`，五阶段全 `done`，回填 15 个数字，反向校验 pass |
| 断点续跑 | 对同一运行目录 `--resume` | 五阶段保持 `done`，无重复计算，状态机一致 |
| 字段错误定位 | `--outcome not_a_column` | 停在 ingest，`missing_columns: ["outcome"]`，退出码 2，未产生后续脏产物 |
| 报告一致性 | p 值 `< 0.001` 约定写法 | 反向校验识别上限写法，仍 pass |
| 统计口径 | 复用统计 Skill | Anderson–Darling + Levene → t 检验，Hedges g = −3.736，95% CI [−5.337, −2.136] |

示意输出（**自备样例，不是任何正式案例结果**）：

```json
{"status":"ok","stages":{"ingest":"done","clean":"done","stats":"done","figures":"done","report":"done"},
 "details":{"report":{"ok":true,"numbers":15}}}
```

**仍会失败或受限的情况**：

- 单点 Skill 未安装时无法产出统计与图件，只交出清洗与阶段报告（状态为 `partial` 并写明缺哪一段）；
- 报告反向校验的白名单有限，正文出现结构性编号需改为文字表述；
- 只支持两组或多组比较的主路径，配对设计与复杂模型不在能力范围内；
- 图件导出依赖 `cairosvg`，缺失时只有 SVG。
