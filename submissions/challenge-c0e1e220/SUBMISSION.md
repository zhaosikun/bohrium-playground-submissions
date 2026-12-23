# SUBMISSION.md — 统计分析与结果解读（challenge-c0e1e220）

作品：`stats-inference-auditor`（`SKILL.md` + `scripts/analyze.py` + `references/decision-tree.md`）

## 好任务

**面向的任务**：把一份带缺失、异常和重复记录的科研数据，推进到描述统计、假设检验、效应量、置信区间和科研人员可读的结论，并且每一个数字都能回算。

**典型输入**：CSV 数据表 + 因变量/分组/配对标识 + 可选数据字典与标签映射。
**期望产出**：方法选型依据 + 假设检验结果 + 统计量/p/自由度 + 效应量与 95% CI + 四段式解读 + 异常说明。

**明确不处理**：因果推断、混合效应/生存/贝叶斯模型、样本量估算、配对 >2 组（明确拒绝而不近似）。

**为什么值得做**：统计软件给出 p 值很容易，难的是"为什么用这个检验""差异有多大""这个结论有多确定"。基础 Agent 常见的错误不是算错一个减法，而是把三组塞进两样本 t 检验、不查假设、只报 p 值、把 p=0.04 写成"证明有效"。把选型和解释变成留痕的流程，比多写几个检验函数更有价值。

## 好作品

**入口与分工**：`SKILL.md` 定义六步流程与拒绝规则；`scripts/analyze.py` 是纯标准库实现（核心分布函数用标准统计表值逐一核对）；`references/decision-tree.md` 是选型契约；`references/interpretation.md` 是可写/禁用措辞表；`docs/USAGE.md` 说明参数与复用。

**关键流程**：

1. **口径先于计算**：确认分组编码含义、单位、缺失与重复行数；编码不明时返回 `needs_human_confirmation` 而不是硬算。
2. **先检验假设再选方法**：Anderson–Darling A²* 查正态性、Levene 查方差齐性；独立性由设计决定，不假装能从数据里检验。所有分支写入 `method_selection.reason`。
3. **按设计选分支**：两组独立 → t / Welch t / Mann–Whitney U；配对 → 配对 t / Wilcoxon；多组 → ANOVA / Kruskal–Wallis；连续变量 → Pearson / Spearman。
4. **效应量与区间绑定**：Hedges g / dz / η² / ω² / r_rb / ε² / Pearson r，附 95% CI；硬规则是"有 p 值就有效应量与区间"。
5. **结果解释四段式**：统计结论 → 原始单位幅度 → 确定性（n、缺失率、假设、校正）→ 限制（不显著 ≠ 无差异；显著 ≠ 重要）。
6. **多重比较**：默认 Holm，保留校正前后 p 值并声明比较族。

**算法可靠性自检**：不完全 Beta（中点变换积分）、t 上尾与分位数、F/χ² 上尾共 16 项对照标准统计表值，全部通过（详见 `docs/USAGE.md`）。正常使用不需要 scipy；检测到 scipy 时交叉验证正态性 p 值。

## 好效果

**做过的验证**（自备样例 `examples/lab_groups.csv`，20 行、两组、含 1 个 `-999` 缺失）：

| 项 | 基础做法（无条件学生 t + 只报 p） | 本 Skill | 差异 |
|---|---|---|---|
| 方法选择 | 无条件套学生 t | 先做 Anderson–Darling + Levene，记录 `normal and equal variances` | 依据留痕 |
| p 值 | 2.181e-07 | 2.181e-07 | 核心检验交叉一致 |
| 效应量 | 无 | Hedges g = −3.645 | 幅度可判断 |
| 95% CI | 无 | [−5.272, −2.019] | 确定性可判断 |
| 缺失口径 | 静默丢行，未报缺失率 | 报缺失率 5.0%、各组 n=10/10、可用样本分析 | 可复核 |

复现：

```bash
python benchmarks/compare_baseline.py --input examples/lab_groups.csv \
    --outcome concentration --group group --label-map examples/label_map.json --out ./bench_out
```

**非正态分支验证**：自备长尾数据（Pareto 分布，两组各 10 例）上，Anderson–Darling 拒绝正态后正确切换到 Mann–Whitney U（p=1.57e-04，r_rb=0.845），而基础做法仍会套用 t 检验。**以上均为样例实测，不代表任何正式案例或评分结果。**

**仍会失败或受限的情况**：

- 配对设计 >2 组与混合效应模型不在能力范围内，如实返回 `needs_human_confirmation`；
- 缺失率 >30% 时仍计算但强制加稳健性警告，需要人工判断是否做完整案例分析；
- 单位与分组编码含义不明时拒绝硬算；
- 两两比较需先有显著总体检验，本 Skill 不代跑未声明校正族的事后比较。
