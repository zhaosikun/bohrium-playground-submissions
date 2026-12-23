# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9，**仅标准库**：`csv json math os sys datetime hashlib argparse statistics random`。
- 可选 `scipy`：安装后仅对 Anderson–Darling 的 p 值做交叉验证写入 `p_scipy`，不安装也不影响任何主流程。
- 版本：SKILL v1.0.0，脚本 `scripts/analyze.py`，决策树 `references/decision-tree.md`。

## 2. 调用方式

```bash
# 两组独立比较（默认 Holm 校正、可用样本分析）
python scripts/analyze.py --input data.csv --outcome concentration --group treatment --out ./out

# 配对前后比较 + 分组编码映射
python scripts/analyze.py --input data.csv --outcome score --group time \
    --paired-by subject_id --label-map labels.json --out ./out

# 相关分析
python scripts/analyze.py --input data.csv --x height --y weight --out ./out

# 显式指定校正方法与缺失处理策略
python scripts/analyze.py --input data.csv --outcome y --group grp \
    --multiple-comparison fdr_bh --dropna complete --out ./out
```

| 参数 | 说明 |
|---|---|
| `--input` | UTF-8 CSV；非数值/空/`-999`/`ND` 视为缺失，不填 0 |
| `--outcome` / `--group` | 因变量列与分组列（两组或多组） |
| `--paired-by` | 受试者/样品标识；提供后走配对设计 |
| `--x` / `--y` | 走相关分析分支 |
| `--label-map` | 分组编码到人读名称的 JSON；未提供时原样用编码，且在解读中要求人工确认 |
| `--alpha` | 默认 0.05 |
| `--multiple-comparison` | `holm`（默认）/ `bonferroni` / `fdr_bh` / `none` |
| `--dropna` | `available`（默认，可用样本）/ `complete`（整行完整案例） |

## 3. 输出

| 文件 | 内容 |
|---|---|
| `stats_report.json` | `input`(sha256)、`data_quality`、`descriptives`、`assumption_checks`、`method_selection`、`test`、`effect_size`、`interpretation`、`warnings`、`status` |
| `stats_report.md` | 表格版：描述统计 → 假设检验 → 方法选型 → 检验结果 → 效应量与区间 → 解读 → 需人工确认 |
| `run_log.txt` | 时间、Python 版本、固定随机种子 `20250101`、最终状态 |

## 4. 接入 `result.json`（Harbor 约定）

运行时先读 `/input/case.json` 的 `output_contract`，把 `stats_report.json` 的对应字段按契约名称回填到 `/app/output/result.json`（含 `case_id`）。契约字段名与本表不同时以契约为准，并在 `notes` 写明映射；不确定的字段标 `status: partial`，不填假值。

## 5. 适用与边界

- **适用**：实验/临床/问卷/组学表格的组间比较与相关分析，尤其适合需要"结论 + 幅度 + 确定性"三段式报告的场景。
- **不适用**：因果识别、混合效应/生存/贝叶斯模型、样本量估算、配对设计 >2 组（明确返回 `needs_human_confirmation` 而不近似）。

## 6. 数值可靠性

核心分布函数（不完全 Beta、t 上尾与分位数、F 上尾、χ² 上尾）全部以标准统计表值做过对照验证；Anderson–Darling 正态性使用 D'Agostino & Stephens 的 A²* 临界值表插值，scipy 可用时交叉验证。方法选择只依赖假设检验结果，不依赖 p 值是否显著。
