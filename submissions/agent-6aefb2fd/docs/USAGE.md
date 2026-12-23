# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9，**仅标准库**（`csv json math os sys re hashlib statistics datetime argparse subprocess`）。
- 编排器自身不实现算法：清洗、统计、绘图分别调用同仓库的三个单点 Skill 脚本；找不到时按 `references/stage-contracts.md` 的说明降级或明确失败。
- 版本：SKILL v1.0.0，入口 `scripts/orchestrate.py`。

## 2. 调用

```bash
python scripts/orchestrate.py \
    --input data.csv --out ./run \
    --outcome concentration --group treatment --subject sample_id \
    --units-json units.json --error-bar ci95 \
    --skill-dirs ../challenge-a0e888fa/scripts ../challenge-c0e1e220/scripts ../challenge-9562cc8d/scripts

# 从上次检查点继续
python scripts/orchestrate.py --input data.csv --out ./run --outcome y --group g --resume

# 只重跑统计步
python scripts/orchestrate.py --input data.csv --out ./run --outcome y --group g --stage 3
```

| 参数 | 说明 |
|---|---|
| `--input` | 原始 CSV；**始终只读**，不会被覆盖 |
| `--out` | 运行目录，五步产物都在其中 |
| `--outcome` / `--group` / `--subject` | 字段映射；缺失时统计步返回 `needs_human_confirmation` |
| `--dictionary` | 清洗数据字典（透传给清洗步） |
| `--units-json` | 列名到单位的映射 |
| `--error-bar` | `ci95` / `sd` / `se` |
| `--skill-dirs` | 单点 Skill 的 `scripts` 目录，可多个 |
| `--resume` | 依据 `00_manifest.json` 跳过已完成阶段 |
| `--stage` | 只跑 1–5 中的某一步 |

## 3. 输出

```
run/
  00_manifest.json           # 状态机 + 产物哈希
  01_ingest/field_map.json
  02_clean/{clean.csv,quality_report.json}
  03_stats/{stats_report.json,stats_report.md}
  04_figures/{figure.svg,caption.md,figure_spec.json,figure_audit.json}
  05_report/{report.md,numbers.json,report_backfill_check.json}
  run_log.txt
```

终端输出一段 JSON：`status`、每阶段状态、各阶段细节与最后几行日志。

## 4. 接入 `result.json`

按 `/input/case.json` 的 `output_contract` 把 `05_report/report.md`、`04_figures/figure.svg`、`03_stats/stats_report.json`、`02_clean/clean.csv`、`00_manifest.json` 映射到契约字段并写入 `case_id`；部分阶段失败时在 `result.json` 中如实写 `partial` 与失败阶段。

## 5. 边界

- 不做复杂建模（混合效应、生存分析、因果识别）。
- 不自动生成结论性因果表述；结论措辞由模板与源数字决定。
- 报告反向校验的白名单有限（0–5、95），正文若需其他结构性编号，应在模板中改为文字。

## 6. 失败处置

| 失败码 | 含义 | 处置 |
|---|---|---|
| `missing_columns` | 指定列不存在 | 用 `field_map.json` 核对列名后重跑 |
| `empty_input` | 无数据行 | 检查导出流程 |
| `consistency_failed` | 清洗自检不一致 | 打开 `02_clean/consistency_check.json` 定位字段 |
| `insufficient_n` | 组内样本不足 | 减少分组或改用描述统计 |
| `figure_audit_failed` | 图件与源数据不符 | 查看 `figure_audit.json` 的失败项 |
| `backfill_check_failed` | 正文出现无法追溯的数字 | 修改模板，仅使用 `numbers.json` 的键 |
| `undefined_placeholder` | 模板引用了未记录的键 | 在 `collect_numbers` 补充来源 |
