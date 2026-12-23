# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9。
- `python-pptx`：生成与回读 pptx（必需）。
- `pypdf`：解析 PDF 论文（仅 PDF 输入时需要）。
- `LibreOffice`（`soffice`）：可选，用于导出 PDF 预览；缺失时记 `render_degraded`。
- 版本：SKILL v1.0.0，入口 `scripts/build_deck.py`。

## 2. 调用

```bash
# Markdown/纯文本论文，中文 12 页
python scripts/build_deck.py --paper paper.md --out ./out --pages 12 --language zh

# PDF 论文 + 模板
python scripts/build_deck.py --paper paper.pdf --template template.pptx --out ./out

# 只出计划不生成 pptx（先看取舍是否合理）
python scripts/build_deck.py --paper paper.md --out ./out --dry-run
```

| 参数 | 说明 |
|---|---|
| `--paper` | `.md` / `.txt` / `.pdf` |
| `--out` | 输出目录 |
| `--pages` | 页数上限，默认 12；超出时按角色优先级裁剪并记录 |
| `--language` | `zh` / `en`，影响备注与标签 |
| `--template` | `.pptx` 模板；提供时继承母版与版式，不覆盖主题 |
| `--title` | 覆盖封面标题 |
| `--dry-run` | 只生成 `deck_plan.json` / `evidence_map.json` / `overflow_check.json` |

## 3. 输出

| 文件 | 内容 |
|---|---|
| `deck.pptx` | 可编辑演示稿；每页有标题、要点与讲稿备注；非封面页带页码 |
| `deck_plan.json` | 每页角色、主张、要点、备注、来源定位；含 `truncated` / `empty_slides_dropped` 记录 |
| `evidence_map.json` | 每页 → 主张/要点/数字/来源/图表引用 |
| `overflow_check.json` | 要点数、行数、文字量预检 |
| `checks.json` | 回读 pptx 的 6 项校验 + 字体 + 降级记录 |
| `deck.pdf` | LibreOffice 可用时的导出预览 |

## 4. 接入 `result.json`

按案例 `output_contract` 把 `deck.pptx`、`deck_plan.json`、`evidence_map.json`、`checks.json` 映射到契约字段并写 `case_id`；有渲染件时一并提供 `deck.pdf`/PNG。部分完成时在 `result.json` 写 `status: partial` 并列出限制。

## 5. 已知限制

- 页面角色按章节标题关键词推断；标题不规范时可能归为"背景"而非"结果"，需人工复核 `deck_plan.json`。
- 图片未自动从 PDF 抽取（未实现栅格图提取），因此不引用原图，只引用图号与题注结论。
- 备注按角色生成讲稿框架，不是逐句讲稿；需要逐句讲稿时由 Agent 在 `deck_plan.json` 上二次撰写。
- 文字溢出采用估算模型（字数/行数/字号），不是真实渲染度量；最终以 `deck.pdf` 目视复核为准。

## 6. 失败处置

| 现象 | 处置 |
|---|---|
| `needs_ocr` | PDF 无文字层，需先 OCR 或改用文本版 |
| `untraceable_number` | 补原文引句到 `evidence_map`，或删掉该数字 |
| `font_below_floor` | 拆页/减字，不缩字号 |
| `notes_duplicate_body` | 备注改为讲"为什么这页重要" |
| `render_degraded` | 无 PDF 预览，result.json 中如实说明 |
