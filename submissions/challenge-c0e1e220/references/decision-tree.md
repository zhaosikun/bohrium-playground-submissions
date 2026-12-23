# 选型决策树与拒绝规则（references/decision-tree.md）

本文件是 `scripts/analyze.py` 的选型契约。所有分支都会写入 `stats_report.json → method_selection.reason`。

## 0. 前置：什么情况下**拒绝计算**

| 条件 | 状态 | 理由 |
|---|---|---|
| 分组列无可识别类别 | `needs_human_confirmation` | 不知道组是什么，算出来也没意义 |
| 某组 n < 3 | `insufficient_n` | 方差不可估计 |
| 配对设计中完整受试者 < 3 | `insufficient_n` | 配对差值的分布不可估计 |
| 配对设计且组数 > 2 | `needs_human_confirmation` | 需要重复测量 ANOVA，本 Skill 不实现，**不用近似方法假装算过** |
| 组内方差为 0 | `zero_variance` | 拒绝 t 检验，不输出 inf/nan 冒充结果 |
| 单位不明 | 照算但标 `unit_unknown` | 不做单位换算，不猜量纲 |

## 1. 两组

```
配对?
├── 是 → Anderson-Darling A²*(差值)
│        ├── p ≥ α  → paired t        + dz + CI
│        └── p < α  → Wilcoxon 符号秩 + 秩二列相关 r
└── 否 → Anderson-Darling A²*(两组) & Levene
         ├── 任一非正态 → Mann-Whitney U + r（自助法区间）
         ├── 正态但方差不齐 → Welch t + Hedges g + CI
         └── 正态且方差齐   → 学生 t + Hedges g + CI
```

## 2. 多组（独立）

```
Anderson-Darling A²*(每组) & Levene
├── 全部正态               → 单因素 ANOVA + η²/ω²
├── 正态但方差不齐         → Welch ANOVA + Games-Howell（本 Skill 只报总体，不代算两两）
└── 任一非正态             → Kruskal-Wallis + ε²
```

总体检验不显著时**不**跑两两比较；显著时才提示"如需两两比较，请声明校正族"。

## 3. 变量关系

```
两个连续变量 → Anderson-Darling A²*(x) & A²*(y)
├── 均正态 → Pearson r + Fisher z 区间
└── 否则   → Spearman ρ + 自助法区间
两个分类变量 → 期望频数 ≥ 5 → 卡方；否则 Fisher 精确
```

## 4. 多重比较

默认 `holm`（控制族错误率且比 Bonferroni 有更高功效）。可选 `bonferroni`、`fdr_bh`、`none`。
报告的 `family` 必须写明范围（例如"该因子各水平两两比较，共 3 个比较"），且校正前后 p 值都保留。

## 5. 效应量与区间的绑定规则

- 有 p 值必须有效应量；效应量必须有区间（样本量不足时标注"区间不可靠"而不是省略）。
- 效应量方向必须与均值差方向一致，符号不可丢。
- 换个方法凑显著是禁止的：方法由**数据与设计**决定，不由 p 值决定。报告须保留曾经做过的假设检验结果，便于复核方法不是挑出来的。

## 6. 本 Skill 明确不做

- 复杂混合效应模型、生存分析、贝叶斯推断、因果识别（IV/DiD/中介）；
- 样本量与功效计算；
- 多重插补（缺失分析只做可用样本，并报告缺失率）。
