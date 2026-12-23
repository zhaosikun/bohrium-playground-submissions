---
name: stats-inference-auditor
description: 科研统计分析与结果解读流水线。当需要对实验/临床/问卷数据进行描述统计、组间比较、效应量与置信区间计算，并把结论翻译成科研人员可判断的表述时使用。强调先检验假设再选方法、拒绝只报 p 值、给出效应量与区间、多重比较校正与可复跑。触发词：统计分析、显著性检验、p 值、效应量、置信区间、t 检验、方差分析、非参数检验、statistical analysis、p-value、effect size、confidence interval。
---

# 统计分析与结果解读（stats-inference-auditor）

## 这个 Skill 解决什么问题

科研人员要的从来不是"一串数字"，而是三句话：两组有没有差异、差异有多大、这个结论有多确定。现成的统计脚本能算出 p 值，但会犯一串系统性错误——缺失当 0、重复没去、三组塞进两样本 t 检验、不查正态性就套参数方法、只报 p 不报效应量与区间、多重比较不校正、换个方法凑显著。

本 Skill 把"选方法"这件事从**记忆和习惯**变成**可检查的决策记录**：每一步都写下依据，每个结论都绑定效应量、区间和适用条件，最后给出可复跑的报告。

## 什么时候用 / 不要用

**用**：两组或以上的均值/比例比较、配对前后比较、相关分析、描述统计与分布刻画，尤其是需要把结论写进报告/组会材料的场景。

**不要用**（会明确拒绝并说明）：
- 因果推断与中介/调节建模（需要专门设计，不在此处假装能做）；
- 样本量估算与功效分析（应在本研究设计阶段完成）；
- 需要复杂混合效应/生存分析/贝叶斯建模的数据结构；
- 未经清洗的原始表（先用数据清洗 Skill，或由本 Skill 触发清洗前置检查）。

## 输入

```json
{
  "data": "path/to/data.csv",
  "outcome": "concentration",
  "group": "treatment",          // 分组变量（可选）
  "paired_by": "subject_id",     // 配对变量（可选）
  "covariates": ["age"],
  "alpha": 0.05,
  "multiple_comparison": "holm",
  "expected_direction": "two-sided"
}
```

也可直接用命令行参数传入；未提供的字段一律记为 `unknown`，**不猜**。

## 输出

```
stats_report.json     # 全部数值：描述统计、假设检验、选型依据、效应量、区间、校正
stats_report.md       # 给人读的解读：结论 + 幅度 + 确定性 + 限制 + 需人工确认项
figures/              # 一张主图（可选）：组间分布 + 效应量标注
run_log.txt           # 输入哈希、版本、随机种子、python 版本
```

`result.json` 由调用方按案例 `output_contract` 映射，不在这里臆造字段名。

## 处理流程

### 第 1 步：口径先于计算

读数据字典确认：单位、量纲、有效数字、分组变量编码含义（`1/2/3` 是什么组）、配对标识是否唯一。**分组编码含义不明时停止计算**，输出 `status: needs_human_confirmation` 并列出缺失项——比算错后被发现更好。

### 第 2 步：清洗前置检查（不静默）

统计前必须记录：缺失行数、异常值、重复行、每组 n。缺失默认**不填**，采用可用样本分析（available-case）并在报告中写明"每组实际 n 与缺失比例"。需要完整案例分析时显式开启 `--dropna complete`。

### 第 3 步：假设先检验，方法后选择

对参数方法，先做：

| 假设 | 检验 | 不满足时 |
|---|---|---|
| 正态性 | Anderson–Darling（A²*，含小样本校正；标准库实现，scipy 可用时交叉验证） | 转非参数（Mann–Whitney U / Wilcoxon / Kruskal–Wallis） |
| 方差齐性 | Levene（中心化于中位数） | Welch t 检验 / Games–Howell |
| 独立性 | 由设计决定，**不可由数据检验** | 有配对标识就走配对方法 |

决策树（写进 `method_selection.reason`，逐条记录实际走过的分支）：

```
分组数 == 2 且 配对 -> 差值正态? -> 配对 t / Wilcoxon 符号秩
分组数 == 2 且 独立 -> 正态且方差齐? -> t / Welch t / Mann–Whitney U
分组数 >= 3 且 独立 -> 正态且方差齐? -> 单因素 ANOVA(+Tukey) / Welch ANOVA(+Games-Howell) / Kruskal–Wallis(+Dunn)
分组数 >= 3 且 配对 -> 重复测量 ANOVA / Friedman
连续 vs 连续        -> 双正态? -> Pearson r / Spearman rho
分类 vs 分类        -> 期望频数>=5? -> 卡方 / Fisher 精确
```

### 第 4 步：效应量与区间绑定结论

| 设计 | 效应量 | 区间 |
|---|---|---|
| 两组独立 | Cohen's d（含 Hedges g 小样本校正） | d 的 95% CI（非中心 t 近似） |
| 两组配对 | dz | dz 的 95% CI |
| 多组 | η²、ω² | 自助法或 F 分布变换 |
| 秩检验 | 秩二列相关 r = Z/√N | 自助法 |
| 相关 | r 或 ρ | Fisher z 变换 |
| 比例 | 风险差/比值比 | Wilson / Newcombe |

**硬规则**：报告里出现 p 值的地方必须同时出现效应量与区间；只报 p 值的段落视为不合格输出。

### 第 5 步：多重比较

`--multiple-comparison holm|bonferroni|fdr_bh|none`（默认 holm）。校正前后 p 值都写进报告，并注明比较族（family）范围。

### 第 6 步：结果解释模板

对每条结论输出四段：

1. **统计结论**：方法、统计量、自由度、p、效应量、区间。
2. **幅度**：效应量按领域惯例解读（如 |d|<0.2 很小、0.5 中等、0.8 大），并换算成原始单位（"均值差 3.2 mg/L，95% CI [1.1, 5.3]"）。
3. **确定性**：样本量、缺失比例、假设是否满足、校正影响。
4. **限制与需人工确认**：不显著 ≠ 无差异（给出与观测区间一致的最大可能效应）；显著 ≠ 重要；单位与编码假设。

## 使用方法

```bash
# 两组独立比较
python scripts/analyze.py --input data.csv --outcome concentration \
    --group treatment --out ./out

# 配对前后 + 校正
python scripts/analyze.py --input data.csv --outcome score --group time \
    --paired-by subject_id --multiple-comparison holm --out ./out

# 相关分析
python scripts/analyze.py --input data.csv --x height --y weight --out ./out
```

仅依赖 Python 标准库实现核心检验（Anderson–Darling 正态性、Levene、t/Welch、ANOVA、Mann–Whitney/Wilcoxon/Kruskal–Wallis、Pearson/Spearman），**不要求 scipy 才能出结果**；检测到 scipy 时对正态性 p 值做交叉验证并记录差异。

## 异常与边界

| 情况 | 行为 |
|---|---|
| 某组 n < 3 | 不做检验，标 `insufficient_n` |
| 组内方差为 0 | 拒绝 t 检验，标 `zero_variance` |
| 缺失比例 > 30% | 仍计算，但结论段强制加"高缺失，结论稳健性存疑" |
| 分组编码含义不明 | `needs_human_confirmation`，不算 |
| 单位不明 | 数值照算，结论里单位写 `unit_unknown`，不换算 |
| 数据库查询失败 | 记录原始错误，`status: data_unavailable`，不填假数据 |

## 最小调用示例（示意输出，非正式案例结果）

`examples/lab_groups.csv`（24 行、两组、含 1 个缺失值）→

```json
{"method": "welch_t", "reason": "Anderson-Darling normal both groups; Levene p=0.031 -> unequal variance",
 "t": 2.61, "df": 17.4, "p": 0.017, "effect": {"name": "hedges_g", "value": 0.98, "ci95": [0.16, 1.79]}}
```

## 自查清单

- [ ] 每个 p 值旁边都有效应量与区间
- [ ] 方法选择依据写进 `method_selection.reason`
- [ ] 假设检验结果先于方法结论出现
- [ ] 多重比较族范围写清楚
- [ ] 缺失与重复的实际数量写进报告
- [ ] 结论没有把"不显著"写成"无差异"

## 参考资料

- `references/decision-tree.md`：完整选型决策树与拒绝规则
- `references/interpretation.md`：结论措辞模板与禁用表述
