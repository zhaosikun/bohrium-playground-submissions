# 阶段契约（references/stage-contracts.md）

每个阶段的输入、产物、检查点与失败码。`00_manifest.json` 是唯一的状态来源，`--resume` 依据它跳过已完成阶段。

## 1 ingest — 导入与字段对齐

| 项 | 内容 |
|---|---|
| 输入 | `--input`、`--outcome`、`--group`、`--subject` |
| 产物 | `01_ingest/field_map.json`、`01_ingest/ingest_log.txt` |
| 检查点 | 指定列全部存在；每列推断类型（numeric/text） |
| 失败码 | `input_unreadable`、`empty_input`、`missing_columns` |

`field_map.json` 记录输入 sha256、列清单、行数、字段映射与列类型，供后续阶段和复核者对齐口径。

## 2 clean — 清洗

| 项 | 内容 |
|---|---|
| 输入 | 原始文件（**不覆盖**）、可选数据字典 |
| 产物 | `02_clean/clean.csv`、`quality_report.json`（单点 Skill 可用时还有 `consistency_check.json`、`run_log.txt`） |
| 检查点 | `consistency_check.all_pass == true` |
| 失败码 | `consistency_failed` |

未安装单点清洗 Skill 时使用内置回退：只删除整行完全相同的重复行、保留所有原始值、**不插补**，并在 `quality_report.json` 标注 `mode: fallback_exact_dedup`。

## 3 stats — 统计

| 项 | 内容 |
|---|---|
| 输入 | `02_clean/clean.csv`（优先）或原始文件 |
| 产物 | `03_stats/stats_report.json`、`stats_report.md` |
| 检查点 | 状态为 `ok`；每个 p 值都伴随效应量与区间 |
| 失败码 | `stats_skill_missing`、`insufficient_n`、`needs_human_confirmation`、`zero_variance` |

缺 `--outcome`/`--group` 时不让猜，直接 `needs_human_confirmation`。

## 4 figures — 可视化

| 项 | 内容 |
|---|---|
| 输入 | 清洗后数据 + 单位映射 + 误差线定义 |
| 产物 | `04_figures/figure.svg`、`caption.md`、`figure_spec.json`、`figure_audit.json` |
| 检查点 | `figure_audit.all_pass == true` |
| 失败码 | `plot_skill_missing`、`figure_failed`、`figure_audit_failed` |

## 5 report — 报告生成

| 项 | 内容 |
|---|---|
| 输入 | 前述各阶段产物 |
| 产物 | `05_report/report.md`、`numbers.json`、`report_backfill_check.json` |
| 检查点 | 模板占位符全部有定义；正文数字全部可在 `numbers.json` 找到 |
| 失败码 | `undefined_placeholder`、`nan_in_report`、`backfill_check_failed` |

## 状态机

```
ingest: running -> done | failed
clean   : 仅当 ingest=done 才运行
stats   : 仅当 clean=done 才运行（缺参数时记 needs_human_confirmation）
figures : 仅当 stats 有产物才运行
report  : 总是尝试运行，用已有产物尽量成文；上游失败会在正文如实标注
```

任何阶段 `failed` 时：保留该阶段已写出的中间产物，**不覆盖输入**，`00_manifest.json` 记录错误码与细节，退出码 2。

## 回退与重跑

- `--resume`：跳过 `state=done` 的阶段，从第一个非 done 阶段继续。
- `--stage 3`：只跑第 3 步（调试用），其余阶段产物保持不变。
- 重跑前若担心产物被覆盖，可先复制整个 `run/` 目录——所有产物路径都在 run 内，不落外部位置。
