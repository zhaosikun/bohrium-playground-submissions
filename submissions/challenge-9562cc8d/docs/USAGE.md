# 使用说明（docs/USAGE.md）

## 1. 环境

- Python ≥ 3.9，**仅标准库**即可生成 SVG（`csv json math os sys html statistics datetime hashlib argparse`）。
- 可选：`cairosvg`（导出 PNG/PDF）、`reportlab`（PDF 备选）。缺失时记录 `export_degraded`，SVG 仍完整。
- 版本：SKILL v1.0.0，脚本 `scripts/plot.py`。

## 2. 调用

```bash
# 分组比较图（点 + 95% CI），指定单位
python scripts/plot.py --input groups.csv --outcome concentration \
    --group-column group --units-json units.json --out ./out

# 只用一列做分布图
python scripts/plot.py --input data.csv --outcome concentration --out ./out

# 两连续变量散点
python scripts/plot.py --input data.csv --x dose --y response --out ./out

# 指定误差线含义、栏宽与图型
python scripts/plot.py --input data.csv --outcome y --group-column grp \
    --error-bar sd --column-width-mm 85 --chart group_dot_ci --out ./out
```

| 参数 | 说明 |
|---|---|
| `--outcome` | 数值列 |
| `--group` / `--group-column` | 分组列。`--group-column` 优先，避免把组名与列名混淆 |
| `--x` / `--y` | 散点分支的两列 |
| `--chart` | `group_dot_ci` / `scatter` / `histogram` / `small_multiples`；省略则由数据自动决定 |
| `--error-bar` | `ci95`（默认）/ `sd` / `se` / `none`；**含义必须与图注一致** |
| `--palette` | 默认 `okabe-ito` |
| `--column-width-mm` | 默认 170（双栏）；85 为单栏 |
| `--dpi` | 默认 300 |
| `--units-json` | 列名到单位的映射，用于坐标轴标目 |

## 3. 输出

| 文件 | 内容 |
|---|---|
| `figure.svg` | 矢量主图（文本可选中） |
| `figure.png` / `figure.pdf` | 可用时导出；否则记入 `export_degraded` |
| `figure_spec.json` | 图型决策与理由、禁用图型、编码映射、每系列 n/均值/SD/SE/CI、画布参数 |
| `caption.md` | 可独立阅读的图注：图型理由、各组统计、误差线定义、配色与灰度亮度、单位、缺失说明 |
| `figure_audit.json` | 逐项对账：n、均值、误差线半宽、图注数字、坐标轴范围、灰度可辨、图型一致性 |
| `run_log.txt` | 输入 sha256、图型、自检结论、降级记录 |

## 4. 接入 `result.json`

按 `/input/case.json` 的 `output_contract` 把 `figure.svg`（或 png/pdf 路径）、`figure_spec.json`、`caption.md`、`figure_audit.json` 映射到对应字段，并写 `case_id`；字段名以契约为准，映射关系写入 `notes`。

## 5. 边界

- 不负责统计建模方法创新；组间检验请用 `stats-inference-auditor`。
- 不做图像后期美化与去水印。
- 无法从数据中推断单位与分组语义，只能标注并要求人工确认。

## 6. 自检失败怎么办

`figure_audit.json` 中任一项 `pass: false` 即退出码 1，不得交付：

| 失败项 | 常见原因 | 处置 |
|---|---|---|
| `mean[...]` / `error_half[...]` | 参数给错列（如把组名当列名） | 用 `--group-column` 指定真实列名 |
| `caption_mean[...]` | 图注模板被改坏 | 不要手改 `caption.md` 的数字，改脚本 |
| `greyscale_distinguishable` | 系列数超过调色板或改了颜色 | 用默认 Okabe–Ito，或改为分面 |
| `series_nonempty` | 分组列全空或列名错误 | 检查 `--group-column` |
