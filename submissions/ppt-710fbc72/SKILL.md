---
name: template-conformant-deck
description: 学术 PPT 模板与格式适配。当需要把论文/图表内容套进一份指定 pptx 模板（母版、版式、主题字体与主题色、页脚页码），保证继承关系真实发生、版式不溢出、图表等比缩放、批量多页一致，并输出逐页偏差与导出记录时使用。触发词：模板套用、模板继承、版式适配、主题字体、版式约束、批量一致性、PPT 模板。
---

# 学术 PPT 模板与格式适配（template-conformant-deck）

## 这个 Skill 解决什么问题

研究人员需要把同一份研究材料套进不同会议/单位的模板。常见失败是：内容整段粘进默认模板，母版与版式根本没被继承；文本框溢出后靠把字号压到不可读；图表被拉伸变形、图号与正文引用错位；只修了封面和前几页，其余仍是旧模板；导出 PDF 后字体被替换、图片丢失。

本 Skill 把"套模板"变成**可验证的继承**：先读模板的母版/版式/主题字体/主题色，记录为 `template_profile.json`；生成后回读 pptx，逐项比对继承关系是否真的成立，并输出逐页偏差记录。

## 适用与不适用

**用**：给定 pptx 模板（含母版与版式）的学术汇报排版；需要批量多页一致、需要逐页偏差可复核的场景。

**不用**：没有模板的从零设计（用 `paper-to-deck`）；PPT 软件本身开发；内容润色与论文精读。

## 输入

| 输入 | 说明 | 必需 |
|---|---|---|
| `template.pptx` | 目标模板：母版、版式、主题字体/色、页脚占位符 | 是 |
| 内容源 | 论文/材料，或 `deck_plan.json`（页级主张） | 是 |
| `chart_specs.json` | 图表来源与缩放策略（`fit` / `crop` / `redraw`） | 否 |
| 约束 | 最大页数、字号下限、语言 | 否 |

## 输出

```
template_profile.json   # 母版/版式清单、主题字体、主题色、页脚与页码占位符、字号阶梯
deck.pptx               # 已套用模板的演示稿
inheritance_check.json  # 逐页：所用版式、主题字体、主题色、页脚/页码占位符是否来自模板
layout_diff.json        # 逐页偏差：占位符改动、图表缩放、文字溢出、被舍入的数值
render_log.txt          # 字体清单、导出情况、降级记录
```

## 流程

### 第 1 步：读模板（不改模板）

- 枚举母版与版式：`slide_layouts` 的名称、占位符类型与索引；
- 读取主题字体（`major/minor`）、主题色槽位（`accent1..6`、`dk1/lt1` 等）、页面尺寸；
- 识别页脚与页码占位符（`FOOTER`、`SLIDE_NUMBER`、`DATE`）。

结果写入 `template_profile.json`，**模板文件本身只读**，绝不保存回模板路径。

### 第 2 步：内容到槽位的映射

| 内容类型 | 优先槽位 | 兜底 |
|---|---|---|
| 页标题 | 版式中的 `TITLE` | 同版式 `CENTER_TITLE` |
| 要点 | `BODY` / `OBJECT` | 在版式允许区域内新建文本框 |
| 图表 | `PICTURE` / `OBJECT` | 新建图片框，保持占位符边距 |
| 页脚/页码 | `FOOTER` / `SLIDE_NUMBER` | 不改模板，记录 `footer_fallback` |

映射写入 `layout_diff.json` 的 `placeholder_map`，说明每页用了哪个版式、哪个占位符。

### 第 3 步：版式约束

- 所有元素必须落在版式的可编辑区域内（`slide_width/height` 减去母版安全边距）；
- 字号阶梯继承主题：标题用 `major`、正文用 `minor`，字号取自版式而非硬编码；
- 文本超框：先按词换行，仍超则拆页，**不得低于字号下限**（默认 12pt）；
- 多页一致性：同类页使用同一版式与同一字号阶梯。

### 第 4 步：图表适配

- 等比缩放，不拉伸：按占位符宽高比与图片宽高比计算，留白而不是变形；
- 图号与正文引用统一：图号来自源材料，正文引用格式 `Fig. N` / `图 N`；
- 位图与矢量混排时记录格式差异（`raster` / `vector`）。

### 第 5 步：继承校验（关键）

回读生成的 pptx，逐页检查：

1. 每页 `slide_layout` 与计划一致（不是空白版式）；
2. 每页文本 run 的字体若未显式设置，则**应**继承主题字体（记录 `font_source: theme`）；若显式设置，必须等于主题字体，否则记 `font_override`；
3. 标题/正文颜色若未显式设置则继承主题色，显式设置必须等于对应色槽，否则记 `color_override`；
4. 页脚与页码占位符来自模板，且位置未被移动；
5. 所有元素在安全区域内；
6. 与 `template_profile.json` 的页尺寸、版式数量一致（证明是同一份模板）。

任一项不通过 → `all_pass=false`，逐页列出偏差。

### 第 6 步：导出与记录

有 LibreOffice 时导出 PDF 并记录字体替换情况；没有则记 `render_degraded`。`render_log.txt` 记录字体清单、导出命令、失败原因。

## 使用方法

```bash
python scripts/apply_template.py --template template.pptx --paper paper.md --out ./out
python scripts/apply_template.py --template template.pptx --plan deck_plan.json --out ./out
python scripts/apply_template.py --template template.pptx --paper paper.md --out ./out --inspect
```

`--inspect` 只读模板并输出 `template_profile.json`，不生成演示稿。

## 异常与边界

| 情况 | 行为 |
|---|---|
| 模板缺 `BODY` 版式 | 用 `TITLE_AND_CONTENT` 兜底并记 `placeholder_fallback` |
| 模板只有一页空白版式 | 仍套用，但记 `layout_limited` 并在逐页偏差中提示 |
| 主题字体在当前环境缺失 | 不改主题，记 `font_unavailable`，导出时可能出现替换 |
| 图表源文件失效 | 占位但留空并记 `figure_missing`，**不生成假图** |
| 文本溢出且无法拆页 | 记 `text_overflow` 并保留原文，人不满意可再调 |

## 自查清单

- [ ] 模板只读，未被覆盖
- [ ] 每页版式来自模板
- [ ] 字体/颜色未突破主题（或偏差被记录）
- [ ] 页脚与页码来自模板
- [ ] 图表等比缩放且图号一致
- [ ] 逐页偏差记录可复核

## 参考资料

- `references/template-contract.md`：模板应具备的结构与兜底策略
- `references/inheritance-checks.md`：继承校验项与失败码
