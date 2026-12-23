# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9；`python-pptx`（渲染 pptx 时需要，缺失时记 `python_pptx_missing`，结构化版本仍照常工作）。
- 版本：SKILL v1.0.0，入口 `scripts/edit_deck.py`。

## 2. 调用

```bash
# 建立 v1（首次使用）
python scripts/edit_deck.py --deck deck.json --out ./out --init

# 压缩指定页到 3 条要点
python scripts/edit_deck.py --deck deck.json --out ./out --op compress --targets p2,p3 --to-bullets 3

# 换受众（只改备注）
python scripts/edit_deck.py --deck deck.json --out ./out --op retarget --targets p4 --audience reviewer

# 换语言（按词表）
python scripts/edit_deck.py --deck deck.json --out ./out --op translate \
    --language en --dictionary terms.json

# 替换图表（图号/图注/正文三处同步）
python scripts/edit_deck.py --deck deck.json --out ./out --op replace_figure \
    --targets p4 --figure fig_spec.json

# 回退（生成新版本，历史保留）
python scripts/edit_deck.py --deck deck.json --out ./out --revert v1
```

| 参数 | 说明 |
|---|---|
| `--deck` | 基线 deck.json（首次用；之后以 `HEAD` 版本为基线） |
| `--out` | 版本根目录 |
| `--targets` | 页 id（`p4`）或 1 起索引（`4`），逗号分隔 |
| `--to-bullets` / `--to-chars` | 压缩/扩写目标 |
| `--audience` | `advisor` / `reviewer` / `peer` / `public` |
| `--dictionary` | 翻译词表 JSON |
| `--figure` | 图规格 JSON 文件或字符串 |
| `--source` | 扩写时的源材料文本 |
| `--revert` | 回退目标版本 |
| `--reason` | 本轮变更理由（写入 diff 与日志） |

## 3. 输出

| 文件 | 内容 |
|---|---|
| `versions/vN/deck.json` | 该版结构化演示稿 |
| `versions/vN/deck.pptx` | 渲染件 |
| `versions/vN/diff.json` | 相对父版本的逐页差异与理由、`unchanged_pages` |
| `versions/vN/notes.md` | 人读变更说明（删了什么、加了什么、为什么） |
| `HEAD` | 当前交付版 |
| `edit_log.jsonl` | 每轮操作一行记录 |

## 4. 接入 `result.json`

按案例 `output_contract` 把 `HEAD` 指向的 `deck.pptx`、`deck.json`、`diff.json` 映射到契约字段并写 `case_id`；同时给出**基础 Agent 一轮结果**与**加载 Skill 多轮结果**的对照路径（如果契约要求对照）。

## 5. 行为保证

- 编辑不增减页、不改页序；
- 未命中页逐字段不变；
- 压缩若会丢失数字/样本量/单位/p 值 → **拒绝执行并指出丢失内容**；
- 图表替换同步图号、图注、正文引用；
- 回退不删除历史。

## 6. 失败处置

| 返回值 | 含义 | 处置 |
|---|---|---|
| `refused / protected_info_would_be_lost` | 压缩会删掉证据 | 增加目标条数或拆页 |
| `target_not_found` | 页 id 不存在 | 查 `deck.json` 的 `pages[].id` |
| `version_not_found` | 回退目标不存在 | 查 `out/versions/` |
| `page_structure_changed` | 编辑改变了页结构 | 重新生成 deck 后再编辑 |
| `figure_spec_missing` | 未给图规格 | 传 `--figure` |

## 7. 边界

- 不负责从零生成演示稿（用 `paper-to-deck`）。
- 不做机器翻译，只按提供的词表替换。
- 不保证 pptx 视觉排版与模板一致（模板适配用 `template-conformant-deck`）。
