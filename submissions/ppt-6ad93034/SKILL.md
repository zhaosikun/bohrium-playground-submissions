---
name: deck-editor
description: 学术演示稿的内容编辑与多轮迭代。当需要按指令压缩、扩写、换受众、换语言地改写幻灯片内容，插入/替换图表，并在多轮修改中保持版本可比对、可回退、说明每轮改了什么为什么改时使用。触发词：PPT 编辑、改稿、压缩一页、换受众、逐页 diff、版本回退、演示稿迭代、slide revision。
---

# 学术演示稿的内容编辑与多轮迭代（deck-editor）

## 这个 Skill 解决什么问题

演示稿很少一次成型。真实过程是多轮："这页太长了压到三条""换成给导师讲的口吻""换个语言""把图 3 换成新版的表 2 数据"。现有工具的问题不是改不动，而是**改完说不清哪一版是交付版**：不知道上一版长什么样、哪页被改过、改了为什么、改坏了怎么退回去。

本 Skill 把每轮修改变成**带差值与理由的版本**：每次编辑生成新版本目录，保存逐页 diff、变更理由与回退指针，任何一版都能重放。

## 适用与不适用

**用**：已有演示稿（本 Skill 生成或符合其 `deck.json` 结构）的多轮编辑；按受众/语言/篇幅改写；图表替换与图注同步。

**不用**：从零生成（用 `paper-to-deck`）；模板继承与版式适配（用 `template-conformant-deck`）；论文润色。

## 输入

| 输入 | 说明 |
|---|---|
| `deck.json` | 结构化演示稿：每页 `{id, role, title, bullets, notes, figures}` |
| 编辑指令 | `{"op": "compress|expand|retarget|translate|replace_figure", "targets": [...], "params": {...}}` |
| 既有版本目录 | 继续迭代时的 `versions/vN` |

## 输出

```
versions/
  v1/deck.json  deck.pptx  diff.json  notes.md
  v2/...
  HEAD -> vN               # 当前交付版指针
edit_log.jsonl             # 每轮：指令、影响页、变更摘要、理由
```

## 流程

### 第 1 步：读取当前版本并锁定基线

编辑前先确认"从哪一版改"，写入 `edit_log.jsonl` 的 `base_version`。**不允许在 HEAD 上原地修改**：每轮都产生新版本目录，旧版本保持可读。

### 第 2 步：解析指令到页级变更

| 操作 | 语义 | 约束 |
|---|---|---|
| `compress` | 压缩到 N 条要点 / N 字 | 不得删除保护信息（样本量、单位、限定语、p 值与效应量） |
| `expand` | 扩写到 N 条 | 新增内容必须来自源材料，不得编造 |
| `retarget` | 换受众（导师/评审/同行/大众） | 术语保留原则：对同行保留专业术语，对大众加一句解释而非换词 |
| `translate` | 换语言 | 数字、单位、专有名词不译或标注原文 |
| `replace_figure` | 换图表数据源 | 图号、图注、正文引用三处同步更新 |

### 第 3 步：只改被指令命中的页

未命中的页必须**逐字节保持**（`deck.json` 中对应对象不变），这由 `diff.json` 的 `unchanged_pages` 证明。

### 第 4 步：逐页 diff

`diff.json` 按页记录：

```json
{"page": 4, "changed": true, "fields": ["bullets", "notes"],
 "bullets": {"removed": ["..."], "added": ["..."], "kept": 2},
 "reason": "compress: 5 -> 3 bullets, dropped duplicate framing sentence"}
```

同时计算 `numeric_delta`：本页数字集合的变化。**数字减少**必须给出理由，否则视为丢证据。

### 第 5 步：可回退

- `HEAD` 指针文件记录当前版本；
- `--revert vN` 生成一个**新版本**（内容等于 vN），而不是删除历史——历史一旦被删，可比对性就没了；
- 每次编辑记录 `parent`，形成线性可读的版本链。

### 第 6 步：校验

1. 未命中页无变化；
2. 压缩后仍保留保护信息（样本量、单位、统计量）；
3. 图表替换后，图号/图注/正文引用三者一致；
4. 每页 `notes` 与正文不同；
5. 版本链完整（每版有 `parent`，HEAD 指向最新）。

## 使用方法

```bash
# 压缩第 3、4 页
python scripts/edit_deck.py --deck deck.json --out ./out \
    --op compress --targets 3,4 --to-bullets 3

# 换受众为评审
python scripts/edit_deck.py --deck deck.json --out ./out --op retarget --audience reviewer

# 回退到 v1（生成 v4，内容同 v1）
python scripts/edit_deck.py --deck deck.json --out ./out --revert v1
```

依赖 `python-pptx` 渲染 pptx；结构化编辑本身只用标准库。

## 异常与边界

| 情况 | 行为 |
|---|---|
| 指令命中不存在的页 | 记 `target_not_found`，不猜意图 |
| 压缩会删掉保护信息 | 拒绝执行该页并给出原因 |
| 图表源不可用 | 保留原图并记 `figure_missing`，不做假替换 |
| 同一页多次冲突指令 | 按顺序应用并逐条记录，最后统一 diff |
| 回退目标不存在 | `version_not_found`，HEAD 不变 |

## 自查清单

- [ ] 每轮产生新版本，旧版本仍可读
- [ ] `diff.json` 列出每页增删
- [ ] 未命中页零改动
- [ ] 保护信息未丢
- [ ] 图表替换三处同步
- [ ] HEAD 指向最新版，版本链完整

## 参考资料

- `references/edit-operations.md`：各操作的改写规则与保护信息清单
- `references/versioning.md`：版本链、回退与 diff 格式
