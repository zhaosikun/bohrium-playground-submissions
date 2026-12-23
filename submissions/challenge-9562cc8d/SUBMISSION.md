# SUBMISSION.md — 科研数据可视化（challenge-9562cc8d）

作品：`publication-figure-pipeline`（`SKILL.md` + `scripts/plot.py` + `references/`）

## 好任务

**面向的任务**：把一份科研数据表做成"可以直接进投稿或正式报告"的图件，并同时交出绘图规格、图注和逐项对账结果。

**典型输入**：CSV/SQLite 查询结果 + 数值列 + 分组列或双变量列 + 单位说明 + 目标栏宽。
**期望产出**：矢量图（SVG，可导出 300dpi PNG/PDF）、`figure_spec.json`（选型理由与编码映射）、`caption.md`（可独立阅读）、`figure_audit.json`（图件要素与源数据对账）。

**明确不处理**：实验设计、统计方法创新、论文写作、图像后期美化。

**为什么值得做**：图件最容易"看起来对、实际上错"——截断基线放大差异、误差线不写是 SD 还是 SE、色盲读者分不清系列、图注数字与源数据不一致。这些都不是审美问题，而是把结论悄悄改掉的错误。把图件要素与源数据逐项对账，是本课题真正稀缺的一步。

## 好作品

**入口与分工**：`SKILL.md` 定义五步流程与硬规则；`scripts/plot.py` 用标准库直接生成矢量 SVG（不依赖 matplotlib，也不需要安装任何绘图包）；`references/chart-selection.md` 是选型与禁用理由表；`references/export-specs.md` 是栏宽/字号/字体/格式规格；`docs/USAGE.md` 是参数与故障处置。

**关键设计**：

1. **选型必须写理由**：`figure_spec.json.chart_selection` 同时记录推荐图型、理由、以及被拒绝的图型和原因（例如"饼图：角度难比较""截断基线条：放大差异"）。
2. **误差线含义显式化**：默认 95% CI 并在图注声明；`n<3` 不出误差线；绝不默认 SD 而写成 SE。
3. **色盲 + 灰度双校验**：默认 Okabe–Ito 调色板，并计算相对亮度检查灰度可辨，写入 audit。
4. **图注独立可读**：n、均值、误差线定义、单位、缺失处理、配色说明、导出降级全部进图注。
5. **自检即交付门槛**：`figure_audit.json` 从源数据重算 n / 均值 / 误差线半宽并与 `caption.md` 中的数字比对，任一失败退出码 1。
6. **不伪造导出**：PNG/PDF 需要 `cairosvg`，缺失时只记 `export_degraded`，不生成空占位文件。

## 好效果

**做过的验证**（自备样例 `examples/groups.csv`，20 行两组）：

| 项 | 典型捷径（直接画柱状图 + SD） | 本 Skill | 结果 |
|---|---|---|---|
| 图型 | 默认柱状图 | `group_dot_ci`（散点+均值+95% CI），并记录拒绝饼图/截断基线的理由 | 选型可查 |
| 统计 | 均值写死在标题里 | n=10/10，均值 12.46 / 15.29，95% CI ±0.370 / ±0.517，全部由源数据重算 | 12 项审计全 pass |
| 误差线 | 未声明含义 | 图注写明 "Error bars: 95% CI" | 可复核 |
| 配色 | 任意红蓝 | Okabe–Ito，灰度亮度 0.163 / 0.299 可区分 | 色盲/灰度校验通过 |
| 导出 | 只有低清 PNG | 2008×1365 px SVG（170mm @300dpi）；PNG/PDF 缺失时如实降级 | 矢量可编辑 |

复现：

```bash
python scripts/plot.py --input examples/groups.csv --outcome concentration \
    --group-column group --units-json examples/units.json --out ./out
# 输出：{"chart": "group_dot_ci", "checks": 12, "audit_pass": true, ...}
```

**仍会失败或受限的情况**：

- 运行环境无 `cairosvg` 时不能导出 PNG/PDF，只交付 SVG（已在图注与 spec 中标注）；
- 单位与分组语义无法从数据推断，必须由输入提供，否则图注强制提示人工确认；
- 类别 > 6 时建议分面而非自动生成多面板图（分面布局需按案例版面要求配置）；
- 时间序列与生存曲线未实现专门图型，只提供折线/散点基础能力。
