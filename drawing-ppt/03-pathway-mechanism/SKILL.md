---
name: pathway-mechanism-drawer
description: 把机制描述文本或实体-关系清单画成带隔室分区的生物机制图/通路图，输出可编辑 SVG、PNG/PDF、通路步骤表与图面检查报告，支持按指令改名换色挪位后重渲染。适用于信号通路、调控网络、疾病机制、药物作用机制与综述配图。
---

# 生物机制图与通路图：生成与编辑

## 何时使用

输入是机制描述（一段或几句材料）或已列好的实体-关系清单，要求画成"谁作用于谁、在哪个隔室发生"的通路图时使用。典型触发：信号通路图、调控网络、疾病机制示意图、药物作用机制图、综述里的机制配图、把零散文字整理成一张能逐句核对来源的通路图。

不适用：纯数据统计图（用数据图表 Skill）、实验装置与流程排布（用装置图 Skill）、图形摘要版式设计（用 graphical abstract Skill）。本 Skill 只画文本里写明的因果与作用关系，不推断未写出的通路。

## 输入

| 名称 | 位置 | 必需 | 说明 |
|-|-|-|-|
| case.json | `/input/case.json` | 是 | `text` 或 `materials`/`documents`（机制描述）、可选 `entities`/`relations`（已结构化）、`compartments`（隔室→实体）、`constraints`、`output_contract` 原样带出 |
| task.md | `/input/task.md` | 否 | 只读约束：画布、字号、配色、必须出现的实体、禁用的推断 |

`compartments` 写法：`{"细胞外": ["低氧", "VEGF"], "细胞膜": ["受体"], "细胞质": [...], "细胞核": [...]}`。给了就按给定归属分区；没给就按关键词自动判定（受体/通道→细胞膜，核内/启动子→细胞核，分泌/胞外→细胞外，其余→细胞质）。

## 生成

```bash
python scripts/mechanism.py --input /input/case.json --task /input/task.md --out /app/output
```

| 产物 | 内容 |
|-|-|
| `mechanism.svg` | 可编辑矢量件。三层：`layer-compartments`（隔室底）、`layer-edges`（关系）、`layer-nodes`（实体）。节点带 `id`/`data-type`/`data-source`，边带 `data-kind`/`data-source`，文字是 `<text><tspan>`，可在 Inkscape/Illustrator 里直接改 |
| `mechanism.png` | 预览位图 |
| `mechanism.pdf` | 投稿用矢量件 |
| `pathway.csv` | 通路步骤表：`step, from, from_compartment, relation, to, to_compartment, source, evidence`，按原文出现顺序编号 |
| `entity_relation.csv` | 实体表 + 关系表，每行带来源标记 |
| `legend_map.csv` | 图例项 → 线型/颜色/实体类型，供审稿核对 |
| `export_check.md` | 导出参数、图层、字号、图面检查（重叠、自环、缺来源） |
| `result.json` | `case_id`、`status`、`editable_source`、`exports`、`pathway`、`entity_relation`、`legend_map`、`export_check`、`compartments`、`counts`、`checks`、`uncertainty`、`change_log`，并带出 `output_contract` 全部键 |

## 关系类型与线型

| 关系 | 线 | 颜色 | 箭头 |
|-|-|-|-|
| 促进/激活 | 实线 | 深绿 #1F6F43 | 实心箭头 |
| 抑制 | 虚线 5 4 | 砖红 #B3261E | 方头截止符 ⊣ |
| 结合 | 点线 1.5 3 | 墨灰 #3A3F47 | 无箭头 |
| 磷酸化 | 短虚线 2 3 | 紫 #7A3E9D | 实心箭头 |
| 转录/翻译 | 虚线 4 3 | 深青 #0F766E | 实心箭头 |
| 转运 | 实线 | 赭 #A96500 | 实心箭头 |
| 降解/泛素化 | 实线 | 棕 #8B5E3C | 实心箭头 |
| 导致 | 实线 | 靛蓝 #1D4E89 | 实心箭头 |
| 转化 | 实线 | 紫灰 #5B4B9B | 实心箭头 |
| 包含 | 长虚线 7 4 | 灰 #8A94A6 | 无箭头 |
| 相关（不明） | 点线 | 灰 #8A94A6 | 无箭头 |

实体类型用节点左侧 3.4px 色条区分：蛋白 #4A78B5、基因 #4C8C5A、通路 #B8860B、化合物 #7A5AA8、细胞 #6B7280、细胞器 #3E8E8E、过程 #8C6D31。

## 步骤

1. 读 `case.json`：优先用 `entities`/`relations`；没有就从 `text` 或 `materials`/`documents` 抽。`task.md` 只当约束读，不并进材料、不画成节点。
2. 切句：按 `。；;！？\n` 断句。每句找出关系词（促进/激活/抑制/结合/磷酸化/转录/翻译/分泌/转运/降解/转化/包含，及英文对应），关系词左侧是主语、右侧是宾语；一句多关系词时按出现位置逐个切，前一个宾语作为后一句的隐含主语。
3. 清洗实体名：去尾部"的/的转录/蛋白积累/水平升高/水平降低"等后缀，去首部"到/至/进入"等介词；动词短语（转入、结合、激活…）不当实体；"下游 X"与"X"合并；指代隔室（细胞外/细胞质/核内…）的关系不画成节点，改写进 `uncertainty`。
4. 定类型：受体/激酶/因子/蛋白→protein；基因名全大写斜体词→gene；"…通路/级联"→pathway；离子/小分子/药物→compound；"…细胞"→cell；细胞器→organelle；"增殖/凋亡/迁移"→process。
5. 定隔室：按 `compartments` 显式归属；否则按关键词判定。少于两个隔室时退回普通分层布局，不做分区。
6. 布局：隔室作列，列内按上游重心排序堆叠；跨多列的边水平段落在无节点的行间隙并避开隔室框；回边绕上方或右侧。
7. 渲染：先写 SVG（权威件），再导 PNG/PDF（cairosvg → rsvg-convert → inkscape → matplotlib 四级降级，几何一致）。
8. 出表：`pathway.csv` 按原文顺序编号，逐行带 `source`（S1、S2…）与 `evidence`（原句）；`export_check.md` 写清图面检查结果。

## 改图重绘

```bash
python scripts/edit.py --svg /app/output/mechanism.svg --ops ops.json --out /app/output/edit1
```

```json
[{"op": "rename", "target": "PI3K-AKT 通路", "value": "PI3K/AKT 通路", "reason": "统一命名"},
 {"op": "recolor", "target": "HIF-1α", "fill": "#FEF2F2", "stroke": "#B3261E", "reason": "突出核心节点"},
 {"op": "move", "target": "miR-210", "dx": 0, "dy": 42, "reason": "避开交叉"},
 {"op": "note", "value": "图注：箭头与线型含义见上方图例。", "reason": "补充读图说明"}]
```

`target` 填节点或关系的显示文字；`recolor` 不给 `target` 时可只传 `target_type`（如 `protein`）批量改同类节点；`move` 用 `dx/dy` 像素位移，边会跟着节点重算。

`edit.py` 直接改 SVG 节点与边，再按同一几何重出 PNG/PDF，写 `patch.jsonl`（改了什么、为什么、是否生效）与 `edit_result.json`。改名后 SVG 里的 `data-label` 与文字同步，边不受影响。

## 输出契约

- `result.json` 必须含 `case_id`，并带出 `output_contract` 全部键（无值填 null）。
- 每条关系都要能在 `pathway.csv` 里查到 `source` 与原句 `evidence`；无来源的关系不画，或标 `相关（不明）` 并写进 `uncertainty`。
- `mechanism.svg` 必须是真矢量：文字可选中编辑、节点是 `rect`+`text`、边是 `path`，不是位图贴图。
- PNG/PDF 必须真渲染出像素，不能是空文件或占位。
- 不补文本里没有的实体与关系；不把"可能""据报道"写成确定箭头。

## 异常处理

| 情况 | 处置 |
|-|-|
| 材料里没有任何关系词 | 只画实体与隔室，`status=partial`，`uncertainty` 写明"未识别到调控关系" |
| 实体超过 12 个 | 按度数（连接数）保留前 12 个，其余列进 `uncertainty`，不静默丢弃 |
| 隔室归属冲突（同一实体出现在两区） | 取第一次出现的归属，写 warning |
| 关系两端指向同一实体 | 合并为一条，不画自环 |
| 关系指向隔室而非实体 | 记进 `uncertainty`，用隔室底表达位置，不画节点 |
| 中文标签过长 | 自动换行（最多 3 行），仍溢出则缩字号并写 warning |
| 中文字体缺失 | 仍出 SVG（保留字体回退链），PNG/PDF 记不确定性，`status=partial` |
| 导出后端全失败 | 保留 SVG，`exports` 对应项填 null，`status=partial` |

## 自检

```bash
python scripts/selfcheck.py --root . --output /app/output
```

检查：必需文件是否齐、SVG 三图层与每节点/每边的来源属性、节点数与边数、PNG/PDF 真实大小、`entity_relation.csv` 每行是否带来源、`result.json` 九个必需字段、资源限额（≤50 个文本文件 / 单文件 ≤500KB / 合计 ≤2MB）。失败返回码 1。

## 边界

- 不判断生物学结论是否成立，只按材料画；材料没写的调控不补。
- 不做定量（浓度、速率、时间轴），需要时另加时间轴 Skill。
- 不美化：配色只承担关系语义与实体类型的区分，不做装饰性渐变与阴影。

## 版本

- v1.1：隔室分区渲染、10 类关系线型、跨列走空白通道、`pathway.csv` 六列带证据。
- 依赖：Python 3.9+、matplotlib 3.5+（唯一非标准库依赖）；中文字体任一（推荐 Microsoft YaHei / Noto Sans SC）。

