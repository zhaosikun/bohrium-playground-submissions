# 一致性自检（references/consistency-checks.md）

`scripts/render_figures.py` 生成图稿后会回读 SVG 做机器可核对的检查，结果写入 `style_audit.json`。任何一项失败即退出码 1，不得交付。

## 检查项

| 检查 | 方法 | 失败含义 |
|---|---|---|
| `object_appearance_consistent` | 抽取每个 `data-object-id` 的 `fill` 与 `stroke-width`，跨图比对 | 同一对象在不同图里颜色或边框不一致 |
| `palette_consistent` | 收集所有 `fill="#RRGGBB"`，校验是否都在 `style.palette` 与黑白灰白名单内 | 有硬编码颜色绕过了配置 |
| `font_stack_identical` | 每图 `font-family` 必须完全一致 | 某图改了字体栈 |
| `font_not_fallback` | 字体栈中包含 CJK 字体 | 中文将缺字 |
| `object_count[fig]` | `data-object-id` 数量 vs manifest | 对象被增删而未记录 |
| `edge_count[fig]` | `data-edge` 数量 vs manifest | 关系被增删而未记录 |
| `required_objects[fig]` | 案例要求的对象数量 | 未按案例落实指定对象数 |
| `preserved[fig]:内容` | 案例指定必保留内容是否出现在 SVG 文本中 | 篡改或丢失了原有科学内容 |
| `canvas[fig]` | 宽×高 vs 配置 | 画布被私自改动 |
| `node_font_size[fig]` | 节点标签字号集合必须恰为配置值 | 字号失控 |

## 为什么用"回读 SVG"而不是"检查变量"

只检查内存里的配置，无法发现渲染函数里写死的颜色或临时改的字号。回读产物让自检针对**交付物本身**，与评审看到的文件一致。

## 失败处置

| 失败项 | 常见原因 | 修复 |
|---|---|---|
| `object_appearance_consistent` | 同一 id 在不同图给了不同 `role` | 在 `assets.json` 统一角色，重跑 |
| `palette_consistent` | 渲染函数里写了 `#RRGGBB` 常量 | 改为读 `style.palette[role]` |
| `font_not_fallback` | 移除了 CJK 字体 | 恢复字体栈 |
| `required_objects` | 案例要求 4 个对象，实际 3 个 | 补对象到 `case.json`，勿改配置迁就 |
| `preserved` | 重写文案时删掉了原文术语 | 恢复原术语，保留科学含义 |

## 新增/替换图稿的回归要求

1. 新增图只追加 `case.json` 的 `figures` 条目，`assets.json`/`style.json` 不变；
2. 替换图只改该条目的 `objects`/`edges`；
3. 两种情况都必须对**全部图**重跑自检（`--all`），而不是只跑改动的那张——一致性是全局属性。
