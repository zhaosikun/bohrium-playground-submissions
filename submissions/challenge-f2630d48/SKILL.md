---
name: figure-label-fixer
description: 科研插图文字修正与中英双语排版。当需要修正图稿中的拼写错误、单位写法、科学符号（上下标、希腊字母、负号、乘号），把短标签改成长标签，或生成中文/英文/中英双语版本的图稿，并保证文字不重叠、不遮挡图形、字号平衡时使用。触发词：标签修正、错字、单位规范、中英双语、双语排版、上下标、图注文字、label fix、bilingual figure。
---

# 科研插图的文字修正与中英双语排版（figure-label-fixer）

## 这个 Skill 解决什么问题

科研图里的文字标签常有三类问题：

1. **文字本身错**：拼写错误、单位写法不规范（`mg/l` → `mg/L`）、科学符号缺失（`μmol CO2 m-2 s-1` 应为 `μmol CO₂ m⁻² s⁻¹`）、负号用了连字符。
2. **语言版本错**：任务要求英文却输出中文，或要求双语却只给了一种。
3. **排版错**：标签变长后拥挤、重叠、遮挡图形，或字号被迫压到不可读。

本 Skill 把修正做成**可核对的映射**：原文 → 规范文本（含符号与单位）→ 按语言版本目标排版，并提供标签核对表与重叠检测。

## 适用与不适用

**用**：SVG 图稿（可编辑矢量）中的文本标签修正与双语排版；由 `figure-style-unifier` 生成的系列图；含上下标、希腊字母、单位与数值的坐标轴标目与图例。

**不用**：位图（PNG/JPG）中烧录文字的修改（需要图像处理与字体匹配，本题不处理）；需要自行翻译专业术语的场景（术语必须由输入给定，Skill 不自行决定译法）。

## 输入

| 输入 | 说明 | 必需 |
|---|---|---|
| `input.svg` | 待修正的矢量图稿 | 是 |
| `labels.json` | 标签核对表：`{"原始文本": {"en": "...", "zh": "...", "note": "..."}}` | 是 |
| `target_language` | `zh` / `en` / `bilingual` | 是 |
| `layout.json` | 字号下限、最大宽度、换行策略、双语分隔方式 | 否 |

## 输出

```
output.svg              # 修正后的图稿（未匹配的标签原样保留并标注）
label_check.json        # 逐条核对：原文 → 新文 → 是否命中映射 → 语言版本
layout_check.json       # 重叠/越界/字号检测结果
report.md               # 人读说明：改了什么、为什么、哪些没改
```

## 流程

### 第 1 步：抽取全部标签

解析 SVG 的每个 `<text>` 元素，记录文本、坐标、字号、锚点、所属元素（坐标轴/图例/注释）。**不遗漏任何文本节点**，包括轴刻度的数字。

### 第 2 步：规范科学符号（与语言无关）

按固定规则修正，规则外置可查：

| 规则 | 例 |
|---|---|
| 单位大小写 | `mg/l` → `mg/L`，`ml` → `mL`，`sec` → `s` |
| 离子上标/电荷 | `NH4+` → `NH₄⁺`，`SO4 2-` → `SO₄²⁻` |
| 上下标 | `CO2` → `CO₂`，`m-2` → `m⁻²`，`10^6` → `10⁶` |
| 希腊字母 | `mu` → `μ`，`alpha` → `α`（仅在符号位，不误伤单词） |
| 负号 | 数值前连字符 `-` → 真负号 `−` |
| 乘号 | 数值间 `x` → `×`；单位间 `·` 与空格取配置 |
| 千分位与小数 | 遵循 `layout.json` 的 `decimal_separator` |

### 第 3 步：按语言版本替换

- `target_language = "en"`：**只输出英文**。任务提示是中文不代表图稿要中文——按案例要求执行。
- `target_language = "zh"`：输出中文。
- `target_language = "bilingual"`：`en` + 分隔符 + `zh`（默认 `\n` 换行，可配置 ` / `），并按双语宽度重新排版。
- 未在 `labels.json` 命中的标签：**原样保留**并在 `label_check.json` 标 `unmapped: true`；不猜、不机翻。

### 第 4 步：排版与可读性

- 每个标签按 `字号 × 字符数 × 字宽系数` 估算宽度；若超过容器最大宽度，按词边界换行，最多 `-max_lines` 行；
- 换行后仍超宽 → 逐级降字号，但**不得低于 `min_font_size`**；若触底，标 `text_overflow` 并保留原标签，交人工；
- 不得为缩短文字而删除科学限定语（如 "adjusted"、"95% CI"、"wet weight"），这些词进入保护词表。

### 第 5 步：重叠与遮挡检测

对每对标签做轴对齐包围盒相交检测；对标签与图元（矩形、圆形、路径）也做相交检测。命中即记 `overlap`，并在允许时微调位置（上/下/左/右四个候选位，取最小位移且无新重叠者）；无法消除则如实报告。

### 第 6 步：自检与交付

`label_check.json` 必须满足：

1. 每个原始标签都有记录（命中或 `unmapped`）；
2. 输出语言集合严格等于 `target_language` 要求；
3. 保护词表中的词全部保留；
4. 所有最终文本的字符都属于目标语言允许的字符集（如纯英文版本中不含 CJK 字符）；
5. `layout_check.json` 中 `overlap` 与 `text_overflow` 均为 0，或已在 `report.md` 明确说明。

## 使用方法

```bash
python scripts/fix_labels.py --input figure.svg --labels labels.json \
    --language en --out ./out

python scripts/fix_labels.py --input figure.svg --labels labels.json \
    --language bilingual --layout layout.json --out ./out
```

仅依赖 Python 标准库（`xml.etree`、`json`、`re`、`unicodedata`）。

## 异常与边界

| 情况 | 行为 |
|---|---|
| 图稿无 `<text>`（文字已转路径） | `status: no_editable_text`，提示需可编辑矢量或源文件 |
| 标签映射缺失 | 原样保留 + `unmapped`，不机翻 |
| 双语后宽度翻倍放不下 | 换行 → 降字号（不低于下限）→ 标记 `text_overflow` |
| 与任务提示语言不一致 | 以 `--language`（来自案例要求）为准，并在报告首行声明 |
| 字体缺失导致宽度估算偏差 | 记 `width_estimate_uncertain`，建议用实际渲染复核 |

## 最小调用示例（示意输出，非正式案例结果）

`examples/figure_before.svg` + `examples/labels.json`，`--language bilingual`：

```json
{"changed": 6, "unmapped": 0, "overlaps": 0, "overflow": 0,
 "language": "bilingual", "language_check": "pass"}
```

## 自查清单

- [ ] 所有 `<text>` 都被处理或显式标记 `unmapped`
- [ ] 单位与符号已规范化，负号是真负号
- [ ] 输出语言严格符合案例要求
- [ ] 保护词表未丢失
- [ ] 无重叠、无越界，或已如实说明
- [ ] 非目标图形与关系完全未改

## 参考资料

- `references/label-rules.md`：符号、单位与排版规则
- `references/bilingual-layout.md`：双语排版策略与保护词表
