# 导出规格（references/export-specs.md）

## 画布与分辨率

| 目标 | 宽度 | 说明 |
|---|---|---|
| 单栏 | 85 mm | 常见期刊单栏 |
| 1.5 栏 | 120 mm | — |
| 双栏 | 170 mm（默认） | 通栏图 |

- 300 dpi 下双栏图约 2008 px 宽，脚本按 `--column-width-mm × --dpi / 25.4` 计算像素并写入 `figure_spec.json.canvas`。
- 高度默认取宽度的 0.68，可通过在图型函数内调整 margins 改变。

## 字体与字号

| 元素 | 最小字号 |
|---|---|
| 图标题 | 14 pt |
| 坐标轴标目 | 11 pt |
| 刻度标签 | 9 pt |
| 图注（正文） | 跟随正文 |

- SVG 使用 `font-family="DejaVu Sans, Arial, sans-serif"`，提交前需确认目标环境有该字体。
- 字体缺失时脚本记 `font_substitution` / 图注 `Export note`，**不静默忽略**。
- 中文标注需确认 CJK 字体可用，否则退到英文并在 `run_log.txt` 记 `cjk_fallback`。

## 线宽与描边

- 坐标轴 1.2 pt，误差线 1.6 pt，数据点描边 0.5–1.0 pt，网格 0.8 pt 浅灰 `#e5e5e5`。
- 网格线不得压过数据；数据点须有描边以便灰度打印时与背景区分。

## 格式

| 格式 | 用途 | 依赖 |
|---|---|---|
| SVG | 矢量交付、可编辑 | 无（标准库生成） |
| PDF | 投稿矢量 | `cairosvg`（可选） |
| PNG | 300 dpi 位图、审阅 | `cairosvg`（可选） |

库缺失时输出 `export_degraded`，SVG 仍为完整交付物；**不生成占位空文件**。

## 交付检查

- [ ] SVG 文本可选中（未被转成路径）
- [ ] 尺寸符合目标栏宽
- [ ] 图注单独可读，含 n、误差线定义、单位
- [ ] `figure_audit.json` 全部 pass
