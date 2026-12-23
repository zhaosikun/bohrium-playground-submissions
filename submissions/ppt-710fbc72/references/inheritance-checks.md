# 继承校验项与失败码（references/inheritance-checks.md）

`inheritance_check.json` 的每一项都通过**回读生成的 pptx** 得出，而不是复述构造时的变量。任何一项失败 → 退出码 1。

| 检查 | 判定方法 | 失败码 |
|---|---|---|
| `same_page_size` | 生成稿页面尺寸 == 模板页面尺寸（EMU） | `page_size_changed` |
| `layouts_from_template` | 每页 `slide_layout.name` 都属于模板的版式名集合 | `layout_not_from_template` |
| `theme_font_inherited_or_matched` | 每个 run 的字体要么未设置（继承），要么等于主题 `major`/`minor` 字体 | `font_override` |
| `theme_color_inherited_or_matched` | 每个 run 的文字颜色要么未设置，要么等于模板主题色中的一个 | `color_override` |
| `inside_safe_area` | 所有形状的包围盒落在页面内（容差 1000 EMU） | `shape_out_of_bounds` |
| `font_floor` | 正文字号 ≥ 12pt（页码等页脚数字除外） | `font_below_floor` |
| `template_unchanged` | 模板文件大小/哈希未变化（脚本只读模板） | `template_modified` |
| `slide_count` | 生成页数 == 计划页数 | `slide_count_mismatch` |

## 为什么用"负向对照"验证校验本身

只跑成功路径无法证明校验有效——一个永远返回 true 的检查看起来同样"通过"。自测时构造一个**故意不继承模板**的 deck（默认空白版式 + 硬编码字体 `Comic Sans MS` + 硬编码颜色 `#123456` + 9pt 字号），确认校验同时报出：

- `same_page_size`（4:3 与模板 16:9 不同）
- `theme_font_inherited_or_matched`
- `theme_color_inherited_or_matched`
- `font_floor`

四类偏差都能被捕获，说明这项校验不是空转。

## 失败处置

| 失败码 | 常见原因 | 处置 |
|---|---|---|
| `layout_not_from_template` | 用 `Presentation()` 新建而不是 `Presentation(template)` | 必须从模板打开 |
| `font_override` | 为"好看"手动设了字体 | 删除显式字体设置，交给主题 |
| `color_override` | 手动设置了非主题色 | 改用主题色槽位，或删除设置 |
| `font_below_floor` | 为塞下内容缩字号 | 拆页 |
| `shape_out_of_bounds` | 新建文本框超出页面 | 用插入边距定位 |
| `page_size_changed` | 改动了 `slide_width/height` | 不修改模板页面尺寸 |
