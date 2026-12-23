# 版本链与回退（references/versioning.md）

## 目录结构

```
out/
  versions/v1/{deck.json, deck.pptx, diff.json, notes.md}
  versions/v2/...
  HEAD            # 当前交付版，例如 "v4"
  edit_log.jsonl  # 每轮一行：时间、操作、基线、新版本、影响页、理由
```

## 版本规则

1. **只增不改**：任何编辑都写新版本目录，旧版本文件保持原样；
2. **parent 指针**：每个 `diff.json` 记录 `parent`，形成线性链；
3. **被拒绝不留痕**：编辑失败时**不创建版本目录**，否则版本号会出现"空洞"；
4. **回退也是新版本**：`--revert vN` 生成一个内容等同 vN 的新版本，`parent` 指向当前 HEAD，并记录 `reverted_from`。删除历史会让"哪一版是交付版"永久不可考。

## diff.json 格式

```json
{
  "parent": "v1",
  "pages": [
    {"page": "p4", "changed": true, "fields": ["bullets", "notes"],
     "detail": {"bullets": {"removed": ["…"], "added": ["…"], "kept": 2},
                "numeric_delta": {"removed": [], "added": ["71"]}},
     "reason": "compress: 5 -> 3 bullets"}
  ],
  "unchanged_pages": ["p1", "p2", "p3", "p5", "p6"],
  "generated_at": "…"
}
```

`unchanged_pages` 是可核对的承诺：这些页在两版之间逐字段相同。

## 不变量（每次编辑后检查）

| 不变量 | 检查方式 |
|---|---|
| 页数与页序不变 | 比较 `[p["id"] for p in pages]` |
| 未命中页零改动 | 逐页对象相等 |
| 保护信息不丢失 | 压缩前预检 + 压缩后复核 |
| HEAD 指向最新版 | 读取 `HEAD` 与版本目录最大值 |
| 版本链完整 | 每版 `parent` 指向已存在的版本 |

## 常见问题

| 现象 | 原因 | 处置 |
|---|---|---|
| 版本号跳号 | 早期实现先建目录后校验 | 已修正：校验通过后才建目录 |
| `version_not_found` | 回退目标拼写错误 | 用 `ls out/versions` 确认 |
| `page_structure_changed` | 编辑过程中增删页 | 本 Skill 编辑不增减页；需要增删请新生成 |
| 压缩被拒 | 目标条数装不下全部保护信息 | 增加页数或拆页，而不是放宽保护 |
