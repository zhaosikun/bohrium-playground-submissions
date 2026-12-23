# 规则表与判定阈值（references/rules.md）

本文件是 `scripts/clean.py` 的行为契约。改阈值必须同步改这里和 `rules_applied.json` 的输出。

## 1. 缺失值分层

| 归一化后（小写、去空格） | 归类 | 是否置空 | 计数键 |
|---|---|---|---|
| `""` `na` `n/a` `nan` `null` `none` `-` `--` `?` `空缺` `缺失` | 录入缺失 | 是 | `missing_unrecorded` |
| `-999` `-9999` `-999.0` `-9999.0` `nd` `n.d.` `未检出` `未测` `未检测` `低于检出限` `bdl` `<lod` `—` | 低于检出限/未检出 | 是（原值留在 `<col>__raw`） | `missing_below_detection` |
| 字典 `missing_codes` 中列出的任意写法 | 按字典归类为"低于检出限" | 是 | `missing_below_detection` |
| `0` `0.0` `0.00` `0e0` 且字段语义含 concentration/content | 真值 0 | **否** | `true_zero` |

优先级：字典 `missing_codes` > 内置检出限码 > 内置缺失码 > 数值解析。

**禁止**：默认均值/中位数插补。只有 `--impute mean|median` 显式开启才填补，并写入 `imputation_basis`（含行号、所用样本量、方法）。

## 2. 异常值

- 物理界限：字典 `range: [lo, hi]`，越界标 `physical_violation`，**保留原值**。
- Tukey 栅栏：`Q1 - 1.5·IQR` 与 `Q3 + 1.5·IQR`（`statistics.quantiles(..., n=4, method="inclusive")`，样本 ≥ 4 才计算）。
- 稳健 z：`|x − median| / (1.4826 · MAD) > 3.5`。
- 命中任一即标 `statistical_outlier`。
- 默认 `decision = keep`；`cap` / `exclude` 必须显式声明并在报告中给出理由。

## 3. 重复记录

- 主键：`--primary-key` > 字典中 `key: true` > 首列（并标 `key_inferred: true`）。
- 归一化：小写、去所有空白与零宽字符、去前导零。
- `duplicate_exact`：同组内所有列完全一致。
- `duplicate_approx`：主键归一化后相同但其余列有差异 → **近似重复**。
- 无可用主键时，退回"整行完全一致"分组。
- 保留策略 `--keep first|last|most_complete`（默认 `most_complete`），平局取最早行；被丢弃行完整写入 `dropped_rows.csv`。

## 4. 格式与单位

- 数值：千分位 `1,234.5` → `1234.5`；科学计数法原样保留精度；`float` 往返误差 > 1e-12 记 `precision_loss`。
- 日期：`YYYY/MM/DD`、`DD/MM/YYYY`、`MM/DD/YYYY`、`YYYY.MM.DD` → ISO 8601；解析失败进 `unparsed_dates`，**不猜**。
- 单位：仅做可逆、精确系数换算。浓度维度 `mg/L ≡ μg/mL`（系数 1）。无法换算时剥离单位文本并标 `unit_suffix_stripped`，不改数值含义。

## 5. 一致性自检（`consistency_check.json`）

| 检查 | 期望 |
|---|---|
| `rows_out_equals_written` | 内存行数 == 报告行数 |
| `rows_in_minus_dropped` | 输入 − 丢弃 == 输出 |
| `clean_csv_row_count` | 实际写入行数 == 输出行数 |
| `missing_n[field]` | 回读 `clean.csv` 的缺失数 == 报告缺失数（+ 已插补数） |

任一项 `FAIL` → 退出码 1，报告顶部标注 `CONSISTENCY_FAILED`。
