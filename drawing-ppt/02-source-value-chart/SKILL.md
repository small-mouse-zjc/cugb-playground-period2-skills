---
name: source-value-chart
description: 从源数据表生成科研数据图表（柱状、折线、散点、箱线、热图），并把每个图元绑定到源数据行号与字段；输出可编辑 SVG、PNG/PDF、图元-数据映射表与标注校验报告，支持按样式指令重绘。适用于论文插图、多面板结果图、投稿前样式与标注整改。
---

# 科研数据图表：生成与编辑

## 何时使用

输入里有数据表（CSV、JSON 行、实验记录）且要求"图上的每根柱/每个点都能说清来自哪一行"时使用。典型触发：把统计结果画成柱状/折线/散点/箱线/热图、按期刊要求改配色字号、给已有图补齐单位与图例、把图表改造成可编辑矢量。

不适用：统计方法选择与显著性检验（只按传入的标记与列画，不自行算 p 值）、实验方案设计、示意图与机制图（用示意图 Skill）。

## 输入

| 名称 | 位置 | 必需 | 说明 |
|-|-|-|-|
| case.json | `/input/case.json` | 是 | `data.columns` + `data.rows`（二维数组或对象数组）、或 `data_path` 指向 CSV；`chart` 描述图型与字段映射；`style` 覆盖默认样式；`output_contract` 原样带出 |
| task.md | `/input/task.md` | 否 | 只读版式与合规约束（画布比例、字号、DPI、单位、颜色要求） |

`chart` 字段：`type`（bar/line/scatter/box/heatmap）、`x`、`y`、`series`（分组列）、`error`（误差列）、`x_unit`、`y_unit`、`title`、`xlabel`、`ylabel`、`x_rotate`、`ylim`、`xlim`、`logy`、`n`（图注样本量）。

## 生成

```bash
python scripts/chart.py --input /input/case.json --task /input/task.md --out /app/output
```

| 产物 | 内容 |
|-|-|
| `chart.svg` | 可编辑矢量件。文字是 `<text>`，图元带 id：`bar:<系列>:r<源数据行号>`、`point:…`、`series:…`、`cell:r…`。可在 Inkscape/Illustrator 里直接改字改色，也可用 id 反查数据 |
| `chart.png` | 预览位图，默认 300 DPI |
| `chart.pdf` | 投稿用矢量件，TrueType 以 42 号嵌入 |
| `data_map.csv` | 图元 → 源数据行号/字段/值的映射，逐元素一行 |
| `style_profile.json` | 实际生效的样式与图型配置，重跑可复现同一张图 |
| `check_report.md` | 六类检查：源数据、图型与图元数、轴标签与单位、图元→数据、图例与系列、空值/量级、导出参数 |
| `result.json` | `case_id`、`status`、`editable_source`、`exports`、`data_map`、`style_profile`、`export_check`、`counts`、`checks`、`uncertainty`、`change_log` |

## 步骤

1. 读 `case.json`，取 `data.columns/rows`；无内联数据时读 `data_path` 指向的 CSV。数值列转 float，空串记 None。
2. 按 `chart.x/y/series/error` 定位列名（大小写不敏感）；缺列直接报错，不用列序猜。
3. 按 `type` 出图：柱状分组并画误差线，折线按系列分色并留白点，散点按系列分色，箱线按分组统计（不替调用方改统计口径），热图按行铺色阶。
4. 给每个图元设 id（`bar:<系列>:r<行号>` 等），同时写入 `data_map.csv`。行号按"含表头的行序"记，表头是第 1 行。
5. 标注：x/y 轴写字段名并拼单位；`U·mg⁻¹`、`μm` 这类符号转 mathtext，避免字体缺字形出现方框；图例默认放在坐标区上方横排，不压数据。
6. 校验并写 `check_report.md`：空值、量级跨度、单位缺失、样本量与行数不符、标签过长、柱子过多、热图过密。需要人工确认的写进 warnings，阻断的写进 issues。
7. 存 SVG/PNG/PDF，`status` 取 `ok` 或 `partial`（有 issues 或导出失败即 partial），`uncertainty` 列出所有需要人看一眼的点。

## 改样式重绘

```bash
python scripts/edit.py --case case.json --ops ops.json --out /app/output/edit1
```

`ops` 只允许改样式键，不改数据：

```json
[{"op": "style", "key": "palette", "value": ["#1D4E89", "#B3261E"], "reason": "换期刊配色"},
 {"op": "style", "key": "font_size", "value": 10, "reason": "适配双栏宽度"},
 {"op": "style", "key": "legend_pos", "value": "lower left", "reason": "避让高柱"}]
```

重绘后 `patch.jsonl` 逐条记录改了什么、为什么、是否生效；数据到图元的 id 与 `data_map.csv` 由同一份数据重算，不会与图脱节。

## 输出契约

- `result.json` 必须含 `case_id` 并带出 `output_contract` 全部键（无值填 null）。
- 每个图元都要能在 `data_map.csv` 里查到行号与字段；`chart.svg` 里对应 id 必须存在。
- 单位缺失、空值、量级异常不得静默处理，必须进 `uncertainty`。
- 只画源数据里有的数，不补值、不插值、不按"看起来合理"修饰。

## 异常处理

| 情况 | 处置 |
|-|-|
| 无数据行/无数据列 | 输出空图说明，`status=partial`，不伪造数据 |
| x/y 列名不存在 | 报错退出，列出实际列名，不按列序硬套 |
| 误差列长度不足或有空 | 该点误差按 0，写 warning |
| 数值跨度 >1000 倍 | 保持线性并建议 `logy`，写 warning |
| 中文标签过长 | 图内自动换行受限时建议 `x_rotate` 或缩写，写 warning |
| 中文字体缺失 | 仍出 SVG（保字体回退链），PNG/PDF 记不确定性，`status=partial` |
| 导出失败 | 保留 SVG，缺的导出项在 `exports` 填 null |

## 自检

`scripts/selfcheck.py`：必需文件、SVG 图元 id 数量、`<text>` 可编辑、PNG/PDF 真实大小、`data_map.csv` 行数、`style_profile.json`、`result.json` 九个字段、资源上限（≤50 个文本文件 / 单文件 ≤500KB / 合计 ≤2MB）。失败返回码 1。

## 边界

- 不判断统计方法是否成立，不计算显著性；传入 `*`/`a,b` 标记则原样标注。
- 不做多面板拼版（用示意图 Skill 组合），不改数据口径。
- 不美化：配色只服务于系列区分与目标模板要求。

## 版本

- v1.0：五类图型、图元 id 与 data_map、mathtext 单位、样式 ops 重绘、六类检查。
- 依赖：Python 3.9+、matplotlib 3.5+（唯一非标准库依赖）；中文字体任一。
