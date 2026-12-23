---
name: multistep-analysis-orchestrator
description: 科研多步骤数据分析编排。当一条任务需要从原始表依次完成数据导入与字段对齐、清洗、统计、可视化、报告生成，且每一步都必须留下可复核产物与回退点（检查点）时使用。触发词：多步骤分析、分析流水线、数据导入、字段对齐、报告生成、端到端分析、analysis pipeline、end-to-end analysis。
---

# 科研多步骤数据分析编排（multistep-analysis-orchestrator）

## 这个 Skill 解决什么问题

科研人员给 Agent 的往往不是一道干净的编程题，而是一批原始表格加一句需求："这份实验记录里缺失值和重复记录怎么处理，几组有没有差异，结果画成什么图，最后给我一份能放进组会材料的说明。"

这条链条有五个环节，每一步都依赖上一步的产物。现有做法常见的失败不是某一步算错，而是**链条断在中间却不自知**：任务边界不清、换一份同结构的数据就跑不动、清洗掉了多少行说不清、失败后只能从头再来、报告里的数字与图表对不上。

本 Skill 把五步固定成带**检查点（checkpoint）与可回退**的编排：每步产出结构化产物，任何一步失败都能定位到具体环节并保留现场。

## 什么时候用 / 不要用

**用**：需要端到端交付"清洗结果 + 统计结论 + 图件 + 可读报告"的分析任务，尤其是要交给别人复核或反复重跑的课题。

**不要用**：只做单点任务（那就直接用 `research-data-cleaning-audit` / `stats-inference-auditor` / `publication-figure-pipeline`）；需要复杂建模（混合效应、生存分析、因果识别）；需要自动写论文正文。

## 五步流程与检查点

| 步骤 | 产出 | 检查点 | 失败时 |
|---|---|---|---|
| 1 导入与字段对齐 | `01_ingest/field_map.json`、`ingest_log.txt` | 必填列存在、类型可解析、跨表主键可对齐 | `stage_failed:ingest`，列缺失清单 |
| 2 清洗 | `02_clean/clean.csv`、`quality_report.json` | 一致性自检 `all_pass` | `stage_failed:clean`，保留原表不动 |
| 3 统计 | `03_stats/stats_report.json` | 每个 p 值都有效应量与区间 | `stage_failed:stats` |
| 4 可视化 | `04_figures/figure.svg`、`caption.md` | `figure_audit.json` 全 pass | `stage_failed:figures`，仍交付前序产物 |
| 5 报告生成 | `05_report/report.md`、`numbers.json` | 正文每个数字都能在 `numbers.json` 中找到 | `stage_failed:report` |

**关键规则**：第 5 步的正文数字**只允许从 `numbers.json` 回填**，不允许手写。`numbers.json` 由前三步产物汇总生成，报告生成时逐条嵌入并登记来源行号。

## 输入

```json
{
  "data": "path/to/data.csv",
  "field_map": {"outcome": "concentration", "group": "treatment", "subject": "sample_id"},
  "units": {"concentration": "mg/L"},
  "questions": ["组间是否有差异", "浓度分布是否偏态"],
  "report_audience": "group_meeting",
  "error_bar": "ci95"
}
```

字段含义不明时记录 `needs_human_confirmation`，**不猜**。

## 输出结构

```
run/
  00_manifest.json      # 输入 sha256、版本、步骤状态机、每步耗时
  01_ingest/
  02_clean/
  03_stats/
  04_figures/
  05_report/
  run_log.txt
```

`00_manifest.json` 是回退的依据：每步开始前写入 `state=running`，成功后 `state=done` 并记录产物哈希；失败时 `state=failed` 并记录错误类型与位置。

## 报告回填规则（最容易出错的一步）

1. 先由 `scripts/orchestrate.py` 汇总 `numbers.json`：每个条目 `{key, value, source_file, source_path}`。
2. 报告模板只含占位符 `{{key}}`，由脚本替换；未定义的占位符 → 构建失败，**不输出 `NaN` 或空字符串**。
3. 报告生成后做反向检查：从正文正则提取所有数字，逐个确认存在于 `numbers.json`（容差 0.5%）。

## 使用方法

```bash
python scripts/orchestrate.py --input data.csv --out ./run \
    --outcome concentration --group treatment --subject sample_id \
    --units-json units.json --error-bar ci95
```

`--resume` 从 `00_manifest.json` 记录的最后成功检查点继续，不重跑已完成步骤；`--stage 3` 只跑单步。

复用方式：把三个单点 Skill 的脚本目录加入 `--skill-dirs`，编排器只负责调度与产物校验，不重复实现算法。

## 异常与边界

| 情况 | 行为 |
|---|---|
| 列缺失/类型不符 | 停在 ingest，列出缺失列与期望类型 |
| 空表 | 停在 ingest，`empty_input` |
| 清洗自检失败 | 停在 clean，保留中间产物供排查 |
| 分组只有一类 | 跳过统计并标注 `no_comparison`，图与报告仍产出 |
| 除零/方差为 0 | 统计步返回 `zero_variance`，不写 inf/nan |
| 图件审计失败 | 停在 figures，报告里标注图件未通过 |
| 权限不足/文件损坏 | 记录原始错误，不覆盖已有产物 |

## 最小调用示例（示意输出，非正式案例结果）

```json
{"status": "ok", "stages": {"ingest": "done", "clean": "done", "stats": "done",
 "figures": "done", "report": "done"}, "numbers": 14, "report_backfill_check": "pass"}
```

## 自查清单

- [ ] `00_manifest.json` 中五步状态齐全
- [ ] 清洗一致性自检 pass
- [ ] 每个 p 值都有效应量与区间
- [ ] 图件审计 pass
- [ ] 报告数字全部来自 `numbers.json`
- [ ] 失败时保留了现场，未覆盖输入

## 参考资料

- `references/stage-contracts.md`：每步输入输出与失败码
- `references/report-backfill.md`：报告回填与反向校验细则
