---
name: graphical-abstract-composer
description: 把研究描述、实验记录或论文要点压成单页 Graphical Abstract（问题→方法→结果→结论四要素），输出分层可编辑 SVG、PNG、PDF，并附面板清单、要点清单、指标映射、来源映射与导出检查表。适用于论文投稿、基金申请、成果汇报需要一页视觉摘要的场合。
version: 1.0
---

# Graphical Abstract 生成器

## 用途

把「研究问题 → 方法路线 → 核心结果 → 结论」压进单页同等尺寸画布。图面元素带 `data-source`，可逐项回溯到来源材料；源文件为分层 SVG，可继续编辑；指标条长度严格等于数值占满标比例。

不负责：论文正文写作、统计分析、实验方案设计。

## 触发条件

用户要求做图形摘要 / Graphical Abstract / 一页纸摘要图 / 论文图摘要，或提供研究要点并要求排成一页的四段式结构图时使用。

不触发：只要单张示意图（用 schematic 类 Skill）、只要数据图表（用 chart 类 Skill）、只要 PPT。

## 输入契约

`/input/case.json`，字段：

| 字段 | 必填 | 说明 |
|-|-|-|
| `case_id` | 是 | 案例标识，写入 result.json |
| `title` / `subtitle` | 是 / 否 | 标题与体系说明 |
| `panels` | 是 | 面板数组，按给定顺序取前 4 个，键名 `problem` / `method` / `result` / `conclusion` |
| `panels[].items[]` | 是 | `{text, source}`，要点；`source` 指向来源编号或原文标识 |
| `panels[].metrics[]` | 否 | `{label, value, unit, scale_max, source}`，结果面板的指标条 |
| `panels[].diagram` | 否 | 见下 |
| `legend.note` | 否 | 图例口径说明（满标、色阶、灰度可读性） |

`diagram.type` 取值：

- `flow`：`steps` 为 3–5 个阶段名，渲染为带箭头的流程链（方法路线用）。
- `gas_to_coke`：`left` 为 1–3 个输入标签，`center` 为对象名，`right` 为失效/结果标签，渲染为"输入→对象→结果"示意（研究问题用）。
- `cycle`：`left` / `right` 两个节点 + 双向箭头 + `label`，渲染为循环机制示意（结论用）。

## 输出契约

`/app/output/` 下：

| 文件 | 内容 |
|-|-|
| `graphical_abstract.svg` | 分层源文件：`layer-background` / `layer-title` / `layer-panels` / `layer-footer` |
| `graphical_abstract.png` | 160 dpi 白底位图，供快速查看 |
| `graphical_abstract.pdf` | 矢量导出 |
| `panel_list.csv` | 面板序号、坐标、尺寸、要点数、指标数、示意类型、来源 |
| `item_list.csv` | 每条要点、行数、来源 |
| `metric_map.csv` | 指标值、满标、条长比例、像素长度、编码方式、来源 |
| `source_map.csv` | 元素 id → 角色 → 来源 |
| `export_check.md` | 画布、字号、分层、色彩、单位、来源覆盖与自查结论 |
| `result.json` | `case_id`、`status`、`canvas`、`read_order`、`panels`、`metrics`、`sources`、`outputs` |

## 执行步骤

1. 读 `/input/case.json`，缺字段按默认值补齐；`panels` 少于 4 个时按已有面板排布，缺位不补假内容。
2. 校验每个要点与指标都有 `source`；为空的在 `result.json` 的 `sources.uncertainty` 里列明，不臆造编号。
3. 运行 `python scripts/graphabs.py --input /input/case.json --out /app/output`。
4. 打开 `export_check.md` 核对：画布 1600×960、字号、四面板顺序、指标条比例。
5. 若需改文案或配色，用 `scripts/edit.py` 以 JSONL 操作改 SVG 后重新导出，不手改位图。
6. 输出 `result.json` 前确认 `outputs` 中每个文件存在。

## 编辑操作

`python scripts/edit.py --svg <in.svg> --ops <ops.jsonl> --out <dir>`

| op | 字段 | 效果 |
|-|-|-|
| `rename` | `target`, `value`, `index` | 改目标组内第 index 个 text |
| `recolor` | `target`, `value`, `old` | 把组内旧色替换为新色 |
| `move` | `target`, `dx`, `dy` | 平移整个面板（子元素坐标重算） |
| `note` | `value` | 底部加图注，画布自动加高 28px |

## 异常处理

| 现象 | 处置 |
|-|-|
| 指标 `value` 非数值 | 跳过该指标，写入 `result.json` 的 `sources.uncertainty` |
| 要点过长 | 按 13px 字号与面板宽度估算换行，最多 4 行；仍溢出则截断并在 export_check 标注 |
| 字体缺字（下标、上标） | `mathify()` 把 Unicode 下标降级为 ASCII（₄→4、⁻¹→-1、℃→°C），再由 `_chem_sub()` 重新排成真下标：PNG 走 mathtext `$\mathregular{CO_2}$`，SVG 走 `<tspan baseline-shift="sub" font-size="72%">`。化学式判定正则只吃「元素+数字/括号+数字」片段，故 `GHSV 24000 h-1`、`50 h`、`2.1 wt%` 不会被误标 |
| 混合中英文行 | 下标只作用在化学式片段上，中文不进入 math 模式，避免中文字体被 mathtext 替换 |
| 面板数 ≠ 4 | 按 Z 字网格顺序排布已有面板，空位留白 |
| PDF/PNG 导出失败 | 保留 SVG 与 CSV，`status` 置 `partial`，说明失败环节 |

## 限制

- 画布尺寸固定 1600×960 px，不做自适应长图。
- 指标条只表达"占满标比例"，不替代统计图；显著性、误差棒不进本图。
- 示意图为版式化符号（流程链、输入-对象-结果、循环），不生成分子结构或真实实验照片。
- 图中文字不自动翻译；需中英双版时分别提供 case.json。
