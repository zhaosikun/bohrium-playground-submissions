# SUBMISSION.md — 科研绘图·系列图的素材与风格统一（challenge-c6011c12）

作品：`figure-style-unifier`（`SKILL.md` + `scripts/render_figures.py` + `assets.json`/`style.json` 配置）

## 好任务

**面向的任务**：一篇论文/汇报里多张示意图的对象画法、图标、配色、字体必须统一，且新增或替换一张图时要**自动沿用**已确认的素材与样式，而不是重新对一遍视觉细节。

**典型输入**：图稿清单与每张图的科学内容（对象、关系、面板编号、须保留内容）；可选既有图稿作为结构参照。
**期望产出**：统一风格的矢量图稿 + 可继续复用的 `assets.json`（素材→对象映射）与 `style.json`（样式配置）+ 一致性自检结果。

**明确不处理**：写实渲染、海报级美术效果、位图后期处理；也不负责发明科学内容——对象与关系必须来自输入。

**为什么值得做**：系列图不一致不是审美问题。同一对象在两张图里画成不同颜色或形状，读者会误以为它们是不同实体；换一张图就要重调字号和配色，则每次改稿都在引入新的不一致风险。本作品把"风格"变成机器可读配置，使统一性可被**验证**而不只是被声明。

## 好作品

**入口与分工**：`SKILL.md` 定义六步流程与硬规则；`scripts/render_figures.py` 从 `case.json` + `assets.json` + `style.json` 渲染 SVG 并自检；`references/style-guide.md` 规定语义色角色、形状语义、字号阶梯；`references/consistency-checks.md` 定义自检项与失败处置；`docs/USAGE.md` 说明如何新增/替换图稿。

**关键设计**：

1. **素材唯一定义**：每个对象 id 在 `assets.json` 只定义一次（角色、形状、图标）；渲染时按 id 取用，跨图不可能出现两种画法。
2. **样式外置并冻结**：配色、字体栈、字号阶梯、线宽、画布全在 `style.json`，带 `version`；图稿不得硬编码颜色。
3. **回读产物做自检**：不是检查内存配置，而是解析生成的 SVG，抽取每个对象的 `fill`/`stroke-width`、字体栈、字号、画布尺寸、对象与连线数量，逐项与配置和案例要求比对。
4. **科学内容保真**：案例声明的对象数量、必须保留的术语、连线方向与标签都进入 `figure_manifest.json` 并参与自检；缺一项即失败。
5. **新增/替换是显式路径**：新增图只追加 `case.json` 条目并引用既有对象；替换图只换数据。两种情况都必须 `--all` 重跑自检，因为一致性是全局属性。

## 好效果

**做过的验证**（自备样例 `examples/case.json`：两张机制图，共享 3 个对象，图 a 另有 1 个混杂因素）：

| 验证项 | 结果 |
|---|---|
| 两张图生成 | `mech_overview.svg`（4 对象 / 3 连线）、`mechanism_detail.svg`（3 对象 / 2 连线） |
| 对象画法一致 | 同一 `exposure`/`mechanism`/`outcome` 在两图中颜色与边框宽度完全一致（`object_appearance_consistent` 通过） |
| 配色来自配置 | 所有 fill 均在 Okabe–Ito 语义角色内，无硬编码杂色（`palette_consistent` 通过） |
| 字体与字号 | 每图字体栈唯一且含 CJK 字体；节点字号集合恰为 12（`font_not_fallback`、`node_font_size` 通过） |
| 案例要求落实 | 图 a 指定 4 个对象 → 实际 4 个；两图"Exposure/Outcome"等必保留术语均在图中 |
| 自检总数 | **18 项全部 pass** |

示意输出（**自备样例，不是任何正式测试案例结果**）：

```json
{"status":"ok","figures":["mech_overview","mechanism_detail"],"checks":18,"all_pass":true,"failed":[]}
```

**仍会失败或受限的情况**：

- 运行环境无 `cairosvg` 时不导出 PNG 预览，只交付 SVG（manifest 记 `export_degraded`）；
- 中文字体缺失时只能按字体栈回退，无法保证字形完全一致；
- 布局为确定性的单行/换行网格，节点极多时会标 `layout_overflow_risk`，不自动生成分层构图；
- 对象在两张图中被赋予不同语义角色时直接报 `role_conflict` 并拒绝生成，需要人工裁定——这是刻意的失败，而不是悄悄取一个"近似"颜色。
