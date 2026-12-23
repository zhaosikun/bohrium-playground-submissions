# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9，**仅标准库**即可生成 SVG（`json os re html sys argparse hashlib datetime`）。
- 可选 `cairosvg`：存在时额外导出 300 dpi PNG 预览；缺失时在 manifest 记 `export_degraded`，SVG 仍为完整交付。
- 版本：SKILL v1.0.0，入口 `scripts/render_figures.py`。

## 2. 三个文件的分工

| 文件 | 作用 | 谁改 |
|---|---|---|
| `case.json` | 每张图的对象、关系、面板编号、须保留内容 | 每个新案例提供 |
| `assets.json` | 对象 id → 名称/角色/形状/图标 的**唯一定义** | 首次从案例派生后即冻结 |
| `style.json` | 配色、字体、字号、线宽、画布 | 只有样式负责人改，且须升版本 |

`assets.json` 与 `style.json` 由脚本自动落盘到输出目录，可直接作为下一次运行的输入。

## 3. 调用

```bash
# 生成全部图并自检
python scripts/render_figures.py --case case.json --all --out ./out

# 只生成某一张
python scripts/render_figures.py --case case.json --figure mech_overview --out ./out

# 复用已确认的素材与样式（新增/替换图稿的正确姿势）
python scripts/render_figures.py --case case_v2.json --all \
    --assets ./out/assets.json --style ./out/style.json --out ./out
```

| 参数 | 说明 |
|---|---|
| `--case` | 图稿定义 JSON：`figures[].{id,panel_label,title,required_objects,must_preserve,objects[],edges[]}` |
| `--out` | 输出目录（自动建 `figures/`） |
| `--figure` / `--all` | 单张 / 全部；默认全部中的第一张语义由 `--figure` 决定，未给 `--figure` 且未加 `--all` 时也渲染全部 |
| `--assets` | 已有素材表；省略则从案例派生 |
| `--style` | 已有样式；省略则用内置默认 |
| `--dpi` | PNG 预览分辨率，默认 300 |

## 4. 输出

| 文件 | 内容 |
|---|---|
| `figures/{id}.svg` | 统一风格矢量图；每个对象带 `data-object-id`，每条连线带 `data-edge` |
| `figures/{id}.png` | 300 dpi 预览（依赖 cairosvg） |
| `assets.json` | 本次实际使用的素材映射 |
| `style.json` | 本次实际生效的样式配置（含 version） |
| `figure_manifest.json` | 每图对象/连线清单、须保留内容、SVG sha256、降级记录 |
| `style_audit.json` | 逐项一致性检查结果 |

## 5. 接入 `result.json`

按案例 `output_contract` 把 `figures/*.svg`、`assets.json`、`style.json`、`style_audit.json`、`figure_manifest.json` 映射到契约字段并写 `case_id`；字段名以契约为准，映射关系写入 `notes`。

## 6. 复用与扩展

- **新增图**：在 `case.json` 追加 `figures` 条目，对象只引用已存在的 `id`；若必须新增对象，先在 `assets.json` 中定义角色与形状，再引用。
- **替换图**：只改该条目的 `objects`/`edges`，不改 `assets.json`/`style.json`。
- **换风格**：改 `style.json` 并升 `version`，然后 `--all` 重跑全部图，确保整套同步。

## 7. 失败处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `role_conflict:...` | 同一对象在不同图被赋予不同角色 | 统一 `assets.json` 中的角色 |
| `edge_references_unknown_object` | 连线指向未定义对象 | 补对象或修正 id |
| `audit_failed: preserved[...]` | 案例要求保留的术语丢失 | 恢复原文术语 |
| `audit_failed: required_objects[...]` | 对象数量不符 | 按案例补齐对象 |
| `png_unavailable` | 无 cairosvg | 仅交付 SVG，并在说明中注明 |

## 8. 边界

- 只做可结构化描述的示意图；不做写实渲染与自由美术创作。
- 不自行发明科学内容：对象与关系必须来自案例输入。
- 中文字体依赖环境，缺字时如实标注而非替换字形。
