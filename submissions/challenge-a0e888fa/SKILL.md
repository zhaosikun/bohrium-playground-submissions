---
name: research-data-cleaning-audit
description: 科研表格清洗与质量审计流水线。当需要把仪器导出/数据库导出的原始科研表格清洗为可统计的数据集，或需要处理缺失值、异常值、重复记录、格式与单位转换、并生成与被清洗表逐项对账的质量报告时使用。触发词：数据清洗、缺失值、异常值、去重、单位换算、数据质量报告、data cleaning、QC report。
---

# 科研数据清洗与质量审计（research-data-cleaning-audit）

## 这个 Skill 解决什么问题

科研表格进入统计之前通常要经过一次"脏路"：缺失值混用空格与 `-999`、同一记录在多个表重复出现、单位一处 mg/L 一处 μg/mL、日期被转成文本、异常值无法区分真实高值与录入错误、质量报告的数字与结果表对不上。

本 Skill 把这段过程固定成一条**规则外置、逐字段记账、可复跑**的流水线，产出三样东西：

1. 清洗后的数据表（CSV，保留原值列与来源列）；
2. 一份**字段级**质量报告（Markdown + JSON），其中每个数字都从结果表重算，而不是手写；
3. 一致性自检结果（`consistency_check`），报告与结果表对不上就明确失败。

## 什么时候用 / 什么时候不要用

**用**：结构化表格（CSV/TSV/Excel 导出为 CSV/SQLite 查询结果）的清洗、缺失与异常标记、去重、单位与编码规范化、质量报告。

**不要用**：
- 统计建模、假设检验（交给统计 Skill）；
- 图形美化与出版级排版；
- 数据库权限治理与运维；
- 需要推断源数据真实分布的插补（本 Skill 默认**不插补**，只标记；插补必须显式开启并写明依据）。

## 输入

调用方应提供以下任意组合，缺失项会在报告里标为 `unknown` 而不是猜：

| 输入 | 说明 | 必需 |
|---|---|---|
| 数据文件 | `.csv` / `.tsv` / `.xlsx`（用 openpyxl 读，需另装）；编码自动探测 UTF-8/GB18030 | 是 |
| 数据字典 | `dictionary.csv` 或 `dictionary.json`：字段名、语义、单位、量纲、合法范围、缺失码、必填 | 否，但强烈建议 |
| 清洗工单 | `workorder.json`：本批必须完成的处理项与阈值 | 否 |
| 主键 | `--primary-key sample_id` 或字典里的 `key: true` | 否 |

## 输出（`output_contract`）

运行 `scripts/clean.py` 后，在 `--out` 目录生成：

```
clean.csv                 # 清洗后主表；保留 <col>__raw 原值列、_row_id、_dup_group、_qc_flags
quality_report.md         # 人读报告（字段级问题清单 + 处理动作 + 影响范围）
quality_report.json       # 机读报告；每个字段的 missing_rate / outlier_n / duplicate_groups / conversions
consistency_check.json    # 报告数字 vs 结果表重算的逐项对账结果
rules_applied.json        # 本次实际生效的规则（字典+内置默认合并后的最终值）
run_log.txt               # 输入哈希、版本、时间、行数变化轨迹
```

`result.json` 由 Skill 使用者在 `/app/output/result.json` 汇总，`case_id` 与 `output_contract` 字段必须来自案例输入，不要改写字段名。

## 处理流程（按顺序执行，不要跳步）

### 第 0 步：先读字典，再动数据

打开数据字典，为每个字段记录 `semantic / unit / range / missing_codes / key`。**字典没有覆盖的字段，一律进 `unknown_semantics` 清单并在报告里点名**，不得自行假设单位。

### 第 1 步：读入与编码探测

- 依次尝试 `utf-8-sig`、`utf-8`、`gb18030`；解码失败**不要**静默替换字符，记录到 `encoding_issues`。
- 分隔符按候选 `, ; \t` 逐个试，取列数稳定的那个。
- 列名去掉首尾空格与 BOM，并保留 `original_header` 映射（可逆，写入 `rules_applied.json`）。

### 第 2 步：缺失值分层（关键规则）

不要把"未检测""低于检出限""录入缺失""真值 0"混成一个 `NaN`。按以下优先级判定：

| 原始写法 | 归类 | 处理 |
|---|---|---|
| 空串、纯空格、`NA`,`N/A`,`NaN`,`null`,`None`,`-` | `missing_unrecorded` | 置空 + 标记 |
| `-999`,`-9999`,`9999`,`ND`,`n.d.`,`未检出`,`未测`,`—` | `missing_below_detection`（若字典声明为检出限码则用字典） | 置空 + 标记，**保留原值在 `__raw`** |
| `0`,`0.0` 且字段语义为浓度/含量 | `true_zero` | **保留 0**，不置空 |
| 字典声明 `range` 且值越界 | `out_of_range` | 保留原值 + 标记，交由第 3 步判定 |

规则：**缺什么标什么，绝不默认用列均值/中位数填补**。若调用方显式要求插补，使用 `--impute mean|median` 并在报告 `imputation_basis` 里写明所用列、样本与被插补行号。

### 第 3 步：异常值

同时使用两个判据并分别记录：

1. **物理上下限**（字典 `range`）：越界即 `physical_violation`，一律保留原值并标记，不自动删除。
2. **分布诊断**：对每列有效数值计算 Tukey 栅栏（`Q1-1.5IQR`, `Q3+1.5IQR`）与稳健 z 分数（`|x-median|/1.4826*MAD > 3.5`）。命中者标 `statistical_outlier`。

对每条异常给出 `decision`：`keep`（默认，真实高值可能合法）、`cap`（显式开启）、`exclude`（仅在物理不可能或字典明示时）。`decision` 与理由必须写进报告——**不要静默删行**。

### 第 4 步：重复记录

- 精确重复：全列相同 → `duplicate_exact`。
- 近似重复：按主键归一化（去空格、小写、统一单位写法、去除零宽字符）后相同 → `duplicate_approx`。
- 若无主键，退回"其余列全同、仅时间戳不同"的候选键，并在报告里标注 `key_inferred: true`。
- 保留策略：`--keep first|last|most_complete`（默认 `most_complete`：非空字段最多者，平局取最早行）。被丢弃行写入 `dropped_rows.csv`，**保留完整原值**。

### 第 5 步：格式与单位

- 数值：去千分位、识别科学计数法、把 `1,2` 与 `1.2` 的歧义按字典小数分隔符处理；转换前后比对 `float(x)` 误差，超过 1e-12 记为 `precision_loss`。
- 日期：统一 ISO 8601 并记录原时区；文本日期解析失败进 `unparsed_dates`，不猜。
- 单位：只做**可逆**换算（`μg/mL ↔ mg/L` 系数 1），写入 `unit_map`（原值→新值→系数）。

### 第 6 步：重算报告并自检

报告里所有数字（缺失率、异常条数、重复组数、转换条数）必须由 `quality_report.json` 从 `clean.csv` **重新计算**得出，再由 `consistency_check.json` 与 `clean.csv` 逐项比对。任何一项不一致，退出码非零并在报告顶部写 `CONSISTENCY_FAILED`。

## 使用方法

```bash
# 最小调用
python scripts/clean.py --input data.csv --out ./out

# 带字典与工单、指定主键与保留策略
python scripts/clean.py --input data.csv --dictionary dictionary.json \
  --workorder workorder.json --out ./out \
  --primary-key sample_id --keep most_complete

# 只看规则合并结果，不写文件
python scripts/clean.py --input data.csv --out ./out --dry-run
```

脚本仅依赖 Python 标准库（`csv`、`json`、`statistics`、`datetime`、`hashlib`）；读到 `.xlsx` 时才需要 `openpyxl`，缺失时给出明确提示而不是崩溃。

## 异常与边界（必须如实报告）

| 情况 | 行为 |
|---|---|
| 空表 / 只有表头 | 写出空 `clean.csv` 与报告，`status: empty_input`，不报成功 |
| 某列整列缺失 | 保留列，`missing_rate=1.0`，标注 `all_missing`，不删除列 |
| 编码乱码（U+FFFD 比例高） | 记 `encoding_suspect`，建议用 GB18030 重试，不静默替换 |
| 单位不明 | 数值保留原样，标 `unit_unknown`，跳过换算 |
| 主键冲突且无法判定保留哪条 | 全部保留 + 标记 `key_conflict_unresolved`，交人工确认 |
| 文件损坏 / 无权限 | 记录 `status: input_unreadable` 与原始错误信息，不伪造结果 |

## 最小调用示例（示意输出，非正式案例结果）

输入 `examples/sample_messy.csv`（6 行、含 `-999` 缺失码、一条近似重复、一处单位写成 μg/mL）：

```bash
python scripts/clean.py --input examples/sample_messy.csv --out examples/out
```

示意输出（节选，**示例数据，不是任何正式案例的答案**）：

```json
{"field": "pH", "missing_rate": 0.1667, "missing_kind": {"missing_below_detection": 1},
 "outlier_n": 1, "duplicate_groups": 0, "conversions": 0}
```

## 自查清单（交付前逐项确认）

- [ ] 每个字段都有处理规则，或明确列为 `unknown_semantics`
- [ ] 原值列齐全（`<col>__raw`），可逆
- [ ] 缺失四类没有被合并成一种
- [ ] 异常没有被静默删除
- [ ] 重复丢弃行有独立文件保存
- [ ] `consistency_check.json` 全部 `pass`
- [ ] `run_log.txt` 记录输入哈希与行数变化

## 参考资料

- `references/rules.md`：规则表与判定阈值
- `references/report-template.md`：质量报告模板
- `docs/USAGE.md`：完整接口、参数、字段与复用说明
