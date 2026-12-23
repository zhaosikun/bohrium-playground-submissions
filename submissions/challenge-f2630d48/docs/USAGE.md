# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9，**仅标准库**（`xml.etree json re sys os argparse unicodedata copy`）。
- 输入必须是**可编辑矢量图**（SVG 内含 `<text>` 节点）。文字已转路径的图稿会返回 `no_editable_text`，不伪造结果。
- 版本：SKILL v1.0.0，入口 `scripts/fix_labels.py`。

## 2. 调用

```bash
# 英文版
python scripts/fix_labels.py --input figure.svg --labels labels.json \
    --language en --out ./out

# 中英双语版，同行分隔
python scripts/fix_labels.py --input figure.svg --labels labels.json \
    --language bilingual --separator " / " --out ./out

# 带排版约束
python scripts/fix_labels.py --input figure.svg --labels labels.json \
    --language zh --layout layout.json --out ./out
```

| 参数 | 说明 |
|---|---|
| `--input` | 待修正 SVG |
| `--labels` | 标签核对表：`{"原文": {"en": "...", "zh": "...", "note": "..."}}`；键也接受规范化后的文本 |
| `--language` | `zh` / `en` / `bilingual`，**以案例要求为准** |
| `--separator` | 双语分隔符，默认换行 `\n` |
| `--layout` | `{"min_font_size":8,"max_lines":2,"max_width_ratio":1.0}` |

`layout.json` 示例：

```json
{"min_font_size": 9, "max_lines": 3, "max_width_ratio": 1.2}
```

## 3. 输出

| 文件 | 内容 |
|---|---|
| `output.svg` | 修正后的图稿；被换行的标签带 `data-lines`，被缩字号的带 `data-font-size-shrunk` |
| `label_check.json` | 逐条：原文、规范化结果、最终渲染、是否命中映射、语言；并含 6 项自检结论 |
| `layout_check.json` | 重叠、溢出、遮挡清单 |

## 4. 自检项（任一不过即退出码 1）

1. `language_conformance` — 输出语言严格符合 `--language`
2. `protected_terms_preserved` — 保护词表未被删除
3. `no_overlap` — 标签间无重叠
4. `no_text_overflow` — 无"已到最小字号仍放不下"
5. `non_text_content_unchanged` — 图元（矩形/圆/线/路径/标记）属性级完全一致
6. `all_labels_recorded` — 每个 `<text>` 都有记录

## 5. 接入 `result.json`

按案例 `output_contract` 把 `output.svg`（及可选的 PNG 预览）、`label_check.json`、`layout_check.json`、`report.md` 映射到契约字段并写 `case_id`；只输出案例要求的语言版本，不额外生成未要求版本。

## 6. 失败处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `no_editable_text` | SVG 没有 `<text>` | 取得源文件或可编辑版本；不要对位图做 OCR 后冒充原图 |
| `language_conformance` 失败 | 映射中该标签缺目标语言 | 补 `labels.json` 的 `zh`/`en` 字段 |
| `protected_terms_preserved` 失败 | 映射译文删掉了限定语 | 恢复限定语（如"校正至湿重"） |
| `no_overlap` 失败 | 长标签挤在一起 | 调整 `layout.json` 的 `max_width_ratio`/`max_lines`，或允许自动换行 |
| `unmapped` 数量 > 0 | 标签表未覆盖 | 补表；未命中项保留原文，不做机器翻译 |

## 7. 边界

- 只处理 SVG 文本；位图烧录文字、PDF 内嵌文字不在范围。
- 不自行翻译：译文必须来自输入提供的对照表。
- 不改变图元与关系；宽度估算基于经验字宽，最终建议实际渲染复核。
