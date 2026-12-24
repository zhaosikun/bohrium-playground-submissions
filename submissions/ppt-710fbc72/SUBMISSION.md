# SUBMISSION.md — 学术 PPT 模板与格式适配（ppt-710fbc72）

作品：`template-conformant-deck`（`SKILL.md` + `scripts/apply_template.py` + `references/`）

## 好任务

**面向的任务**：把论文/研究材料真正套进一份指定 pptx 模板——母版、版式、主题字体与主题色被继承而不是被覆盖，页面不溢出，图表等比缩放，多页一致，并且每页偏差可复核。

**典型输入**：`template.pptx`（含母版与版式）+ 论文材料或页级计划 + 可选图表来源与约束。
**期望产出**：`template_profile.json`（模板结构快照）、套用后的 `deck.pptx`、`inheritance_check.json`（继承是否真实发生）、`layout_diff.json`（逐页偏差）、导出记录。

**明确不处理**：无模板的从零设计、PPT 软件本身开发、论文精读与润色。

**为什么值得做**：模板套用最容易"看起来对"。整段内容粘进默认版式、手动设一个"差不多"的颜色、为了塞下文字把字号压到 9pt——这些做法在预览里都过得去，却意味着母版与版式从未真正生效，后续任何人都无法按模板线修改。本作品把"继承"变成逐项可验证的事实。

## 好作品

**入口与分工**：`SKILL.md` 定义六步；`scripts/apply_template.py` 读模板（只读）、按占位符类型选版式、把字体/颜色留给主题继承，再回读校验；`references/template-contract.md` 规定模板结构与兜底；`references/inheritance-checks.md` 定义 8 项校验与失败码；`benchmarks/negative_control.py` 是校验本身的负向对照。

**关键设计**：

1. **模板只读**：所有输出写到 `--out`，从不写回模板路径，`template_unchanged` 检查落在此约定上。
2. **按占位符类型选版式，不按索引**：换模板时索引会静默错位，占位符类型不会。
3. **默认不设字体与颜色**：run 的 `font.name/size/color` 保持未设置，由主题与版式继承；一旦显式设置且不等于主题值，即判失败。
4. **8 项继承校验**：页面尺寸、版式来源、主题字体、主题色、安全区、字号下限、模板未改、页数一致。
5. **负向对照可复现**：故意用默认空白版式 + `Comic Sans MS` + `#123456` + 9pt 构造一个"不继承"的 deck，验证 4 类偏差都能被捕获——证明校验不是空转。
6. **诚实降级**：无 LibreOffice 时不出 PDF 而记 `pdf_error`；源图缺失记 `figure_missing`，不生成占位图。

## 好效果

**做过的验证**（模板由 `examples/make_example_template.py` 在运行时构造：16:9、11 个版式、主题字体 Calibri、10 个主题色；内容来自 `examples/paper_excerpt.md`）：

| 验证项 | 结果 |
|---|---|
| 模板解析 | 11 个版式、主题字体 `major=Calibri / minor=Calibri`、10 个主题色 |
| 套模板生成 | 6 页：封面用 `Title Slide`，正文页用 `Title and Content` |
| 继承校验 | 8 项全部 pass（页面尺寸一致、版式来自模板、无字体覆盖、无颜色覆盖、无越界、字号达标、模板未改、页数一致） |
| 负向对照 | 故意不继承的 deck 被 4 项检出：`same_page_size`、`theme_font_inherited_or_matched`、`theme_color_inherited_or_matched`、`font_floor` |
| 模板保全 | 模板文件未被修改；自测生成的模板用完即删，包内不含任何 `.pptx` |
| 导出 | 环境无 LibreOffice，`pdf=false` 且记录 `libreoffice_not_found`，未伪造 PDF |

示意输出（**自备样例，不是任何正式案例结果**）：

```json
{"status":"ok","slides":6,"checks":8,"all_pass":true,"failed":[],"pdf":false}
{"all_pass":false,"detected":["same_page_size","theme_font_inherited_or_matched","theme_color_inherited_or_matched","font_floor"]}
```

**仍会失败或受限的情况**：

- 无 LibreOffice 时不产出 PDF，只交付 pptx，无法在本机验证导出后的字体替换；
- 图表源文件缺失时只记录 `figure_missing`，不嵌入图片；
- 模板若只有一个空白版式，仍能生成但即使全部通过也记 `layout_limited`，版面丰富度受模板限制；
- 主题字体在当前机器不存在时本 Skill 无法安装字体，只能在导出日志中体现。
