# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9；`python-pptx`（必需）。
- LibreOffice（`soffice`）可选：导出 PDF 并检测字体替换；缺失时记 `pdf_error: libreoffice_not_found`。
- 版本：SKILL v1.0.0，入口 `scripts/apply_template.py`。

## 2. 调用

```bash
# 先看模板里有什么（不生成演示稿）
python scripts/apply_template.py --template template.pptx --inspect --out ./out

# 论文 → 套模板
python scripts/apply_template.py --template template.pptx --paper paper.md --out ./out

# 已有页级计划 → 套模板
python scripts/apply_template.py --template template.pptx --plan deck_plan.json --out ./out

# 限制页数
python scripts/apply_template.py --template template.pptx --paper paper.md --out ./out --max-pages 10
```

| 参数 | 说明 |
|---|---|
| `--template` | 目标模板，**只读** |
| `--paper` | `.md` / `.txt` 材料 |
| `--plan` | 页级计划（`{pages:[{role,title,bullets,speaker_notes}]}`） |
| `--inspect` | 只输出 `template_profile.json` |
| `--max-pages` | 页数上限，默认 14 |

## 3. 输出

| 文件 | 内容 |
|---|---|
| `template_profile.json` | 页面尺寸、母版、11 个版式的占位符清单、主题字体 `major/minor`、主题色槽位 |
| `deck.pptx` | 已套模板、可继续编辑的演示稿 |
| `inheritance_check.json` | 8 项继承校验 + 每页所用版式 + 主题字体/色 |
| `layout_diff.json` | 逐页占位符映射、兜底记录、未通过项、PDF 导出情况 |
| `render_log.txt` | 模板名、主题字体、页数、导出结果 |

## 4. 自测（可复现，包内不留二进制文件）

提交包只允许文本资源，因此示例模板不随包分发，而是在运行时构造：

```bash
# 构造示例模板（默认写进 examples/_build，用后自动删除）
python examples/make_example_template.py

# 正常路径：应全部通过
python examples/run_example.py

# 负向对照：故意不继承模板，应被检出
python benchmarks/negative_control.py
```

需要手工保留一份模板做交互实验时：

```bash
python examples/make_example_template.py --out /tmp/academic_template.pptx
python scripts/apply_template.py --template /tmp/academic_template.pptx \
    --paper examples/paper_excerpt.md --out /tmp/out
```

`examples/academic_template.pptx` **不在包内**：若提交包出现 `.pptx`，平台预检会判为不支持的资源类型并拒收。

## 5. 接入 `result.json`

按案例 `output_contract` 把 `deck.pptx`、`template_profile.json`、`inheritance_check.json`、`layout_diff.json` 映射到契约字段并写 `case_id`；有 PDF 时一并提供。模板无法读取时写 `status: template_unreadable` 并说明原因。

## 6. 失败处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `template_unreadable` | 文件损坏/非 pptx | 换用可打开的模板；不要伪造 profile |
| `layout_not_from_template` | 用默认 Presentation 新建 | 必须 `Presentation(template_path)` |
| `font_override` / `color_override` | 手动设了字体或非主题色 | 删除设置，交给主题继承 |
| `font_below_floor` | 为塞内容缩字号 | 拆页 |
| `shape_out_of_bounds` | 文本框超页面 | 用插入边距（页面短边 5%）定位 |
| `pdf_error: libreoffice_not_found` | 无 LibreOffice | 仅交付 pptx，并在结果中注明无 PDF |

## 7. 边界

- 不修改模板文件本身；不新增母版或版式。
- 不自动从 PDF 抽取插图；源图缺失时记 `figure_missing`，不放占位图。
- 字体是否真正可用取决于导出环境，本 Skill 只能记录主题字体与缺失情况。
