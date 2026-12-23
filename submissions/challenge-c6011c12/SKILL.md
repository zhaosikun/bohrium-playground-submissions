---
name: figure-style-unifier
description: 科研系列图的素材复用与风格统一。当一篇论文或汇报中需要生成/替换多张插图，并要求同类对象画法一致、图标一致、配色与字体统一，且新增图稿必须沿用已确认的素材与样式时使用。触发词：系列图、风格统一、素材复用、图稿替换、图标一致、配色统一、figure series、style guide。
---

# 系列图的素材与风格统一（figure-style-unifier）

## 这个 Skill 解决什么问题

一篇论文里的多张插图，常由不同时间、不同工具、不同人绘制：同类对象画法不同、配色不统一、字体不一致。更麻烦的是**新增或替换一张图时，视觉细节又要重新对一遍**，整套图很难保持统一。

本 Skill 把"风格"变成**可复用的机器可读配置**：对象、图标、配色、字体、尺寸、线宽全部外置到 `style.json` 与 `assets.json`，图稿由脚本按配置生成。新增图稿只需在同一配置下声明对象与关系，风格自动继承；替换图稿只换数据，不换样式。

## 适用与不适用

**用**：示意图/流程图/机制图/概念图这类可结构化描述的系列图；需要在多张图中复用同一对象素材与图标；需要把已确认风格固化为规范供后续图稿沿用。

**不用**：照片级写实渲染；需要生成模型自由发挥美术效果的海报；必须用位图绘制的图（本 Skill 输出矢量 SVG，便于精确控制一致性）。

## 输入

| 输入 | 说明 | 必需 |
|---|---|---|
| `case.json` / 任务说明 | 图稿清单、每张图的科学内容、指定对象与数量、需保留的原有内容 | 是 |
| `assets.json` | 素材→对象的映射（对象 id、名称、图标形状、颜色角色、标签） | 是（可由 Skill 从案例派生并落盘） |
| `style.json` | 配色、字体、字号阶梯、线宽、画布、间距、面板编号格式 | 否（用内置默认并落盘） |
| `existing.svg` / 参考图 | 既有图稿；用于继承其结构（节点数、朝向、关系） | 否 |

## 输出

```
figures/{fig_id}.svg        # 统一风格的矢量图
figures/{fig_id}.png        # 300 dpi 预览（cairosvg 可用时）
assets.json                 # 本次实际使用的素材映射（可继续复用）
style.json                  # 本次实际生效的样式配置（可继续复用）
style_audit.json            # 一致性自检：对象/图标/颜色/字体/画布 vs 配置
figure_manifest.json        # 每张图的对象清单、关系清单与内容保真记录
```

`result.json` 由调用方按案例 `output_contract` 映射，不臆造字段名。

## 流程

### 第 1 步：从案例提取对象与关系（不改科学内容）

逐图列出：对象（名称、类型、角色）、连接（方向、标签）、需要保留的原有内容（节点数、朝向、层级）。**任何案例未给出的对象不得新增**；案例指定"数量"的（如 4 个阶段、3 个结局）必须在 `figure_manifest.json` 里能数出来。

### 第 2 步：建立唯一素材表（assets.json）

每个对象 id 只出现一次定义，图片出处、图标形状、语义色角色都固定下来。后续图稿引用 id，不重复定义——这是"素材复用"的机械保证。

### 第 3 步：加载样式并锁定（style.json）

| 维度 | 默认值 |
|---|---|
| 配色 | Okabe–Ito（色盲安全），语义角色 `primary / secondary / accent / neutral / warning` |
| 字体 | `DejaVu Sans`，CJK 回退 `Noto Sans CJK SC` |
| 字号阶梯 | 标题 16 / 节点标签 12 / 注释 10 / 面板编号 11 |
| 线宽 | 边框 1.4 / 连接线 1.2 / 强调 2.0 |
| 画布 | 宽 1600，高 900，外边距 48，节点间距 32 |

配置一旦落盘，**后续图稿不得覆盖**，只能改配置本身并记录版本。

### 第 4 步：按配置生成图稿

- 同类对象使用同一形状函数与同一配色角色；
- 连接线方向与标签来自关系清单，不自由发挥；
- 面板编号格式统一（`(a) (b)` 或 `A B`，由配置决定）；
- 每个对象带 `data-object-id`，便于审计与后续替换。

### 第 5 步：一致性自检（style_audit.json）

1. 所有图里同一 `object_id` 的形状、颜色角色、字号完全一致；
2. 所有图使用同一配色集合与同一字体栈；
3. 每图的对象数、连接数与 `figure_manifest.json` 记录一致；
4. 案例指定的必保留内容全部出现（数量、朝向、层级）；
5. 画布、边距、字号均在配置允许范围内。

任一项失败 → `all_pass=false`，退出码 1，不交付。

### 第 6 步：新增或替换图稿

- **新增**：在 `figure_manifest.json` 追加入口，引用既有 `object_id`；样式零改动。
- **替换**：只替换该图的数据（对象与关系），`assets.json`/`style.json` 不动。
- 两种操作后都必须重跑第 5 步自检。

## 使用方法

```bash
# 生成某一张图
python scripts/render_figures.py --case case.json --figure mech_overview --out ./out

# 生成全部图并自检
python scripts/render_figures.py --case case.json --all --out ./out

# 替换一张图的数据后，复用同一份 assets/style
python scripts/render_figures.py --case case_v2.json --figure mech_overview \
    --assets ./out/assets.json --style ./out/style.json --out ./out
```

## 异常与边界

| 情况 | 行为 |
|---|---|
| 案例未指定某对象的外观 | 用 `assets.json` 中该对象的既有定义；无定义则按角色默认并记 `derived_default` |
| 对象数超过画布可容纳 | 不改画布，改为分层布局并在 manifest 记 `layout_overflow_risk` |
| 字体不可用 | 记 `font_fallback`，按栈回退，不静默换字形 |
| 同一对象在两图里角色冲突 | 报 `role_conflict` 并拒绝生成，交人工裁定 |
| 案例要求保留的原有内容缺失 | 自检失败，列出缺失项 |

## 最小调用示例（示意输出，非正式案例结果）

`examples/case.json`（一张三阶段机制图）→ 生成 `out/figures/mech_overview.svg`，并在 `style_audit.json` 输出 `{"all_pass": true, "checks": 9}`。

## 自查清单

- [ ] 每个对象在 `assets.json` 中唯一定义
- [ ] 所有图共用同一 `style.json`
- [ ] 同类对象形状/颜色/字号完全一致
- [ ] 案例指定的对象数量与关系数量可数
- [ ] 新增/替换后重跑自检
- [ ] 配置与素材文件随包交付

## 参考资料

- `references/style-guide.md`：样式规范与语义色角色
- `references/consistency-checks.md`：自检项与失败处置
