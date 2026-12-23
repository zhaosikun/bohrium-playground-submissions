# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9，**仅标准库**：`csv json math os re statistics datetime hashlib argparse sys`。
- 无需 pip 安装；不写网络请求；不依赖作者的本地路径。
- 版本：SKILL v1.0.0，脚本 `scripts/clean.py`，规则表 `references/rules.md`。

## 2. 调用方式

```bash
python scripts/clean.py --input DATA --out OUTDIR \
    [--dictionary DICT.json] [--workorder WORKORDER.json] \
    [--primary-key FIELD] [--keep first|last|most_complete] \
    [--impute none|mean|median] [--dry-run]
```

| 参数 | 必需 | 说明 |
|---|---|---|
| `--input` | 是 | 数据文件；UTF-8/UTF-8-BOM/GB18030 自动探测，分隔符自动识别 `, ; \t \|` |
| `--out` | 是 | 输出目录，不存在则创建 |
| `--dictionary` | 否 | 数据字典 JSON：`{field: {semantic, unit, range, key, missing_codes}}`；也接受 `{"fields": {...}}` 或数组 |
| `--workorder` | 否 | 清洗工单，原样记录进 `rules_applied.json`，供人核对本批要求 |
| `--primary-key` | 否 | 覆盖字典中的主键 |
| `--keep` | 否 | 重复组保留策略，默认 `most_complete` |
| `--impute` | 否 | 默认 `none`（只标记不填补） |
| `--dry-run` | 否 | 只在终端输出摘要，不写任何文件 |

退出码：`0` 一致性通过；`1` 一致性失败（需核对）；`2` 输入不可读。

## 3. 输出字段

| 文件 | 内容 |
|---|---|
| `clean.csv` | 主表 + `<col>__raw` 原值列 + `_row_id` + `_dup_group` + `_qc_flags` |
| `dropped_rows.csv` | 被判为重复而丢弃的行（完整原值，可回滚） |
| `quality_report.json` | `input`(sha256/编码/分隔符/列/行数)、`output`、`primary_key`、`fields`（每字段 `missing_n` `missing_rate` `missing_kind` `outlier_n` `tukey_bounds` `dtype` `all_missing` `imputed`）、`duplicates`、`conversions`、`unknown_semantics`、`issues`、`status` |
| `quality_report.md` | 同内容的表格版，字段级问题清单 + 处理动作 + 影响范围 + 一致性明细 |
| `consistency_check.json` | `all_pass` + 逐项 `actual/expected/pass` |
| `rules_applied.json` | 本次生效的全部阈值与字典字段 |
| `run_log.txt` | 时间、输入哈希、编码、行数变化、一致性结论 |

## 4. 接入 `result.json`（Harbor 约定）

平台要求 `/app/output/result.json` 含 `case_id` 与案例 `output_contract` 的全部字段。本 Skill 不臆造字段名：运行时先读 `/input/case.json` 的 `output_contract`，再按下面的映射回填——

```
output_contract.cleaned_table      -> out/clean.csv（路径或内容，按契约要求）
output_contract.quality_report     -> out/quality_report.json
output_contract.rules_applied      -> out/rules_applied.json
output_contract.consistency        -> out/consistency_check.json
```

若契约字段名与本表不同，以契约名称为准，并在 `result.json.notes` 中写明映射关系；不确定的字段标 `status: partial` 并说明原因，不填假值。

## 5. 适用与不适用

**适用**：实验室仪器导出表、数据库查询结果导出、问卷/随访导出表的清洗与质量审计。

**不适用**：需要统计推断的场景（改用统计分析 Skill）；需要恢复"被清洗掉的真实分布"的场景（本 Skill 只标记不插补）；PDF 扫描件（先做 OCR，再做清洗）。

## 6. 常见失败与处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `status: input_unreadable` | 路径不存在/无权限 | 检查挂载与路径，不要伪造结果 |
| `ragged_rows:[6, 7]` | 分隔符或引号不配对 | 确认源文件；脚本已按表头宽度补齐并记录 |
| `encoding_suspect` | 源文件非 UTF-8/GB18030 | 用原始工具另存为 UTF-8，再重跑 |
| `unit_unknown` | 字典未声明单位 | 补字典，不要自行换算 |
| `key_conflict_unresolved` | 主键冲突且无法判定 | 人工确认保留规则后重跑 |
| `consistency_check.all_pass = false` | 报告与结果表不一致 | **不得交付**，按 `checks` 定位到字段 |

## 7. 复用步骤（新案例）

1. 把新案例的字典复制为 `dictionary.json`（字段名逐字复制，不改写语义）。
2. 先 `--dry-run` 看行数、编码、重复组数与转换条数，确认口径。
3. 正式运行，检查 `consistency_check.all_pass == true`。
4. 按第 4 节映射写 `result.json`。
