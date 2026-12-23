---
name: publication-figure-pipeline
description: 科研数据可视化与发表级图件生成流水线。当需要从原始数据表/SQLite 查询出发，完成清洗与统计口径确认、图型选择、视觉编码、规范标注（坐标轴/单位/图例/误差线/n/图注）、色盲友好与灰度可读性检查、以及 SVG/PDF/300dpi PNG 导出时使用。触发词：科研绘图、数据可视化、发表级图、图注、误差线、色盲友好、300dpi、publication figure。
---

# 科研数据可视化（publication-figure-pipeline）

## 这个 Skill 解决什么问题

科研图件不是"画张图"，而是从原始表到可投稿图件的完整链条：数据口径 → 统计摘要 → 图型选择 → 视觉编码 → 标注 → 可读性检查 → 导出。链条任一环出错，图看起来仍漂亮，结论却可能被改变。

本 Skill 输出的不只是图，还有**图件要素与源数据的逐项对账**：图上每一个刻度、系列、误差线、图注数字都能回到源数据。

## 什么时候用 / 不要用

**用**：实验/临床/组学表格的分布、组间比较、相关与趋势图；需要交付可投稿或正式报告图件、绘图代码与图注的场景。

**不要用**：实验设计与统计方法创新（统计部分调用 `stats-inference-auditor` 的决策规则）；论文写作与图像后期美化；需要交互式仪表盘的场景。

## 输出

```
figures/{chart_id}.svg          # 矢量主图（文本保留，字体可嵌入）
figures/{chart_id}.png          # 300 dpi 位图（当 Pillow/cairosvg 可用时）
figures/{chart_id}.pdf          # 矢量 PDF（当 reportlab 可用时）
figure_spec.json                # 图型决策、编码映射、统计摘要、标注清单
caption.md                      # 可独立阅读的图注
figure_audit.json               # 一致性自检：刻度/系列/误差线/图注 vs 源数据
run_log.txt                     # 输入哈希、版本、随机种子、降级记录
```

## 流程

### 第 0 步：先读数据字典与任务要求

确认每个字段的单位、量纲、分组编码含义、目标期刊/栏宽、期望误差线类型（SD/SE/95% CI）。**误差线含义不明时标 `error_bar_unknown` 并在图注里写明**，绝不默认画 SD 却写 SE。

### 第 1 步：数据口径与统计摘要

- 缺失默认不填，按可用样本统计并报每组 n。
- 重复行按主键识别并报去重数。
- 每组计算 n、均值、中位数、SD、SE、95% CI（t 分布），异常值按 Tukey 栅栏标记并在图注里说明是否保留。

### 第 2 步：图型决策（写进 `figure_spec.json.chart_selection`）

| 数据类型与分析目的 | 推荐 | 不推荐及原因 |
|---|---|---|
| 无序分类 + 均值比较 | 点图/蜂群+误差线、条形图（零基线） | 饼图：角度难比较；截断基线条：放大差异 |
| 连续变量分布 | 直方图、箱线图、小提琴图 | 单均值柱：隐藏分布与多峰 |
| 时间序列 | 折线图（连续时间轴） | 并列柱：掩盖趋势 |
| 两连续变量关系 | 散点图 + 回归/相关标注 | 双轴折线：易制造伪相关 |
| 多组多指标 | 分面小图（small multiples） | 单图塞 8 种颜色：色盲不可读 |

决策理由与禁用理由都要写进 `figure_spec.json`，不能只给一个图名。

### 第 3 步：视觉编码

- 位置/长度优先，颜色仅作辅助；类别 > 6 时分面而不是硬加颜色。
- 配色用 **Okabe–Ito 色盲友好调色板**，同时保证灰度可辨（用亮度差校验）。
- 坐标轴含标目与单位；零基线用于条形图；对数轴必须显式标注。
- 误差线含义（SD / SE / 95% CI）写在图例与图注里；样本量 n 标注在图上或图注里。

### 第 4 步：可读性检查

- 字号阶梯：标题 ≥14pt、轴标 ≥11pt、刻度 ≥9pt；线宽 ≥1pt。
- 导出尺寸按栏宽（单栏 85mm / 双栏 170mm）计算，300 dpi。
- 中文与特殊符号检查字体可用性；缺失字体记 `font_substitution` 而不静默忽略。

### 第 5 步：一致性自检（`figure_audit.json`）

回读 `figure_spec.json` 与源数据，逐项核对：

1. 每个系列的 n / 均值 / 误差线与源数据重算结果一致（容差 1e-6）；
2. 图注中所有数字都能在 `figure_spec.json` 找到；
3. 坐标轴范围包含全部数据点；
4. 图型与 `chart_selection.recommended` 一致；
5. 调色板通过色盲/灰度检查。

任一项失败 → `audit.all_pass = false`，退出码 1，不得交付。

## 使用方法

```bash
python scripts/plot.py --input data.csv --outcome concentration --group treatment \
    --error-bar ci95 --palette okabe-ito --out ./out --format svg,png

python scripts/plot.py --input data.csv --x dose --y response --out ./out --chart scatter
```

仅依赖 Python 标准库生成 SVG（矢量、可编辑、无外部绘图库依赖）；PNG/PDF 在 Pillow / cairosvg / reportlab 可用时自动导出，缺失时记 `export_degraded` 而不是伪造文件。

## 异常与边界

| 情况 | 行为 |
|---|---|
| 分组编码含义不明 | 图仍可出，但 `caption.md` 与 `status` 中显式要求人工确认 |
| 每组 n < 3 | 不画误差线，标 `insufficient_n_for_errorbar` |
| 误差线类型未指定 | 默认 `ci95` 并在图注声明；不静默选 SD |
| 类别 > 6 | 自动建议分面，并在 `figure_spec.json` 写明 |
| 字体缺失 | 记 `font_substitution`，退到通用 sans-serif |
| 中文乱码 | 检测并改 Latin-1/英文标注，记 `cjk_fallback` |

## 最小调用示例（示意输出，非正式案例结果）

`examples/groups.csv` → `python scripts/plot.py --input examples/groups.csv --outcome concentration --group treatment --out ./out`

`figure_spec.json` 摘要：`{"chart": "group_dot_ci", "reason": "categorical comparison with small n; dot+95% CI avoids truncated-bar distortion", "palette": "okabe-ito", "series": [{"group": "control", "n": 10, "mean": 12.52, "ci95": [12.01, 13.03]}, ...]}`

## 自查清单

- [ ] 图型有推荐理由与禁用理由
- [ ] 坐标轴有标目与单位，条形图零基线
- [ ] 误差线类型与 n 已明确声明
- [ ] 图注能独立于正文读懂
- [ ] 配色色盲友好且灰度可辨
- [ ] `figure_audit.json` 全部 `pass`

## 参考资料

- `references/chart-selection.md`：图型决策表与禁用理由
- `references/export-specs.md`：栏宽、字号、字体与导出规格
