# 模板契约（references/template-contract.md）

`scripts/apply_template.py` 对输入模板的要求与兜底策略。模板**只读**：脚本从不写回模板路径。

## 模板应具备的结构

| 部分 | 期望 | 缺失时 |
|---|---|---|
| 母版 | 至少 1 个，含页脚/页码占位符 | 记 `footer_fallback`，不加页脚 |
| 版式 | 含 `Title Slide`（标题）+ `Title and Content`（标题+正文） | 按占位符类型兜底，见下表 |
| 主题字体 | `majorFont` / `minorFont` 均已定义 | 记 `theme_partially_missing` |
| 主题色 | `dk1 lt1 dk2 lt2 accent1..6` | 记 `theme_colors_partial` |
| 页面尺寸 | 任意（16:9 或 4:3） | 以模板为准，不强制改 |

## 版式选择（按占位符类型，不按索引）

| 页角色 | 首选占位符类型 | 次选 | 末选 |
|---|---|---|---|
| 封面 | `CENTER_TITLE` + `SUBTITLE` | `TITLE` | 第一个版式 |
| 正文 | `TITLE_AND_CONTENT`（`TITLE` + `BODY`） | `TITLE_AND_BODY` | `TITLE` 只保留标题 |

选版式的依据是占位符类型而不是 `slide_layouts[i]`：不同模板的版式顺序差异很大，用索引会在换模板时静默错位。

## 占位符兜底

| 槽位 | 兜底 | 记录 |
|---|---|---|
| 标题 | 版式无标题占位符时，新建文本框（位于插入边距内） | `placeholder_fallback: title_textbox` |
| 正文 | 版式无正文占位符时，新建文本框，字号 20pt（不低于 12pt 下限） | `placeholder_fallback: body_textbox` |
| 页脚/页码 | 不加造页脚，保持模板原样 | `footer_fallback` |

## 字体与颜色的继承策略

- **默认不设**：所有 run 的 `font.name`、`font.size`、`font.color` 保持未设置，由主题与版式继承。
- 只有版式没有对应槽位、必须新建文本框时，才设置字号（20pt），且仍不设字体名与颜色。
- 任何显式设置的字体/颜色都会在校验中被比对：**不等于主题值即判失败**，不允许"看起来差不多"的近似色。

## 正文排版规则

- 每页要点 ≤ 5 条；单条 ≤ 2 行；
- 超过则拆页；拆页优先级：结果页 > 方法页 > 背景页；
- 字号不允许降到 12pt 以下（`font_floor` 检查）。

## 图表

- 等比缩放（`fit`）：按占位符与图片宽高比分别计算缩放系数，取较小者，其余留白；
- 不裁剪（`crop`）除非案例明确要求，且需在图注中注明被裁区域；
- 图号来自源材料，正文引用与图号必须一致；
- 源图缺失记 `figure_missing`，**不生成占位图**。
