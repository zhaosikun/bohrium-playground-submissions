# 校验项与失败码（references/deck-checks.md）

生成 pptx 后，`scripts/build_deck.py` 会**重新打开 pptx** 做结构化校验，而不是相信构造过程中的变量。结果写入 `checks.json`。

## 结构化校验

| 检查 | 方法 | 失败码 |
|---|---|---|
| `slide_count` | 实际幻灯片数 == 计划页数 | `slide_count_mismatch` |
| `notes_on_every_slide` | 每页 `notes_slide` 非空 | `missing_notes` |
| `notes_not_equal_body` | 备注文本不得等于页面正文（防止复述） | `notes_duplicate_body` |
| `numbers_traceable` | 页面上每个多位数/小数都出现在该页 `evidence_map.numbers` 或原文要点中（页码除外） | `untraceable_number` |
| `titles_present` | 每页标题前 20 字出现在页面文本中 | `title_missing` |
| `min_font_size` | 正文字号的最小值 ≥ 12 pt（页码等页脚除外） | `font_below_floor` |

## 内容预检

| 检查 | 规则 | 失败码 |
|---|---|---|
| 要点数量 | ≤ 5 条/页 | `too_many_bullets` |
| 估算行数 | ≤ 14 行/页 | `too_many_lines` |
| 文字总量 | ≤ 900 字符/页 | `text_volume` |
| 空页 | 无要点的页被移除并记录到 `empty_slides_dropped` | — |
| 裁剪记录 | 超页数时被裁掉的页写入 `truncated` | — |

## 渲染与导出

| 项 | 说明 |
|---|---|
| 字体 | 收集所有 run 的字体名；模板主题字体不改，缺失时记 `font_substitution` |
| PDF 预览 | 有 LibreOffice 时导出 `deck.pdf`；否则 `render_degraded: pdf_preview_unavailable` |
| 图片裁切 | 只做等比缩放；无法取得原图时记 `figure_missing`，不生成占位图 |

## 失败处置

| 失败码 | 处置 |
|---|---|
| `untraceable_number` | 把该数字对应的原文引句补进 `evidence_map`，或从幻灯片删掉 |
| `font_below_floor` | 拆页或减字，不允许缩到 12 pt 以下 |
| `too_many_bullets` | 按"一条主张"拆页 |
| `notes_duplicate_body` | 改写备注为"为什么这页重要" |
| `render_degraded` | 在结果中如实说明无 PDF 预览，ptx 本身仍可编辑 |
