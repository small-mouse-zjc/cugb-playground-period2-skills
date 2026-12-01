---
name: apparatus-route-drawer
description: 从装置清单与工艺描述画出实验装置示意图或技术路线图，输出可编辑 SVG、PNG/PDF、部件清单、连接清单与步骤表，支持改名换色挪位后重渲染。适用于实验方案、组会汇报、基金申请与论文方法部分的装置图与路线图。
---

# 实验装置与技术路线图：生成与编辑

## 何时使用

材料里有"装置清单 + 管路连接"或"分阶段的研究步骤"时使用。两个版式按输入自动判定：

- `apparatus`：给了 `components` + `links`，画装置示意——单元按介质流向排开，管路正交连接，接口左右对齐。
- `route`：给了 `stages[].steps[]` 或 `steps[]`，画技术路线——阶段分列，步骤卡带编号，阶段间箭头示推进。

不适用：数据图表（用图表 Skill）、分子/通路机制（用机制图 Skill）、图形摘要版式（用 GA Skill）。本 Skill 不判断实验方案科学性，只把材料里的部件、连接与步骤画准。

## 输入

| 名称 | 位置 | 必需 | 说明 |
|-|-|-|-|
| case.json | `/input/case.json` | 是 | `components`/`links`（装置）或 `stages`/`steps`（路线）、`layout` 可显式指定、`constraints` 覆盖版式、`output_contract` 原样带出 |
| task.md | `/input/task.md` | 否 | 只读约束：画布、字号、必须出现的单元、禁用的推断 |

装置字段：`components[].name/kind/params/source`、`links[].from/to/medium/label/source`。
`kind` 不填时按名称猜（气瓶/反应器/泵/阀/流量计/冷凝器/传感器/检测器/工作站/采样点…）；`medium` 不填时按名称或标签猜（气体/液体/固体物料/信号/热流）。

路线的字段：`stages[].name`、`stages[].steps[].no/title/method/input/output/source`。

## 生成

```bash
python scripts/apparatus.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/apparatus.py --input case.json --out preview --layout route
```

| 产物 | 内容 |
|-|-|
| `apparatus.svg` | 可编辑矢量件。装置图三层：`layer-pipes`（管线）/`layer-components`（单元）/`layer-legend`；路线图四层：`layer-stages`/`layer-flow`/`layer-steps`/`layer-legend`。单元带 `data-kind`/`data-source`，管线带 `data-medium`/`data-source`，步骤卡带 `data-stage`/`data-source` |
| `apparatus.png` / `.pdf` | 预览与投稿件，字号与 SVG 一致 |
| `component_list.csv` | 部件表：id、名称、类型、参数、来源 |
| `link_list.csv` | 连接表：序号、起点、终点、介质、标签、来源 |
| `route_steps.csv` | 步骤表：编号、阶段、标题、方法、输入、输出、依赖、来源 |
| `export_check.md` | 版式、画布、导出后端、字体、图层与图面检查 |
| `result.json` | `case_id`、`status`、`layout`、`editable_source`、`exports`、`export_check`、`counts`、`checks`、`uncertainty`、`change_log`，并带出 `output_contract` 全部键 |

## 图元规范

单元类型色条（顶部 4px）：反应器 #1F6F43、反应容器/储罐 #4A78B5、分离柱 #3E8E8E、泵 #A96500、阀 #6B7280、气瓶 #0F766E、加热炉 #B3261E、流量计 #0F766E、冷凝器 #1D4E89、传感器 #5B4B9B、检测器 #B8860B、采集站 #6B7280、采样点 #8C6D31。

介质线型：液体 #1D4E89 实线、气体 #0F766E 长虚线、固体物料 #A96500 点线、信号/数据 #5B4B9B 短虚线、热流 #B3261E 虚线；均带箭头表示流向。

## 步骤

1. 读 `case.json`：有 `components` 走装置版式，有 `stages`/`steps` 走路线版式；两者都有时按 `layout` 或 `--layout` 决定。
2. 归一化名称：去首尾标点与空白；`links` 的 `from`/`to` 必须与 `components[].name` 完全一致，对不上的连接列进 `uncertainty`，不猜。
3. 类型与介质推断：按关键词表判定 `kind` 与 `medium`；推断不出的记 `generic`/`unknown` 并写进 `checks.issues`。
4. 装置布局：按介质流向求层级（入度为 0 的单元在最左），同层纵向堆叠，列距与行距按文字实测宽度反推。
5. 管路路由：从单元右侧出、目标左侧进；跨列走列间竖直通道；若水平或竖直段会穿过别的单元，改走底部通道并逐条错开。
6. 路线布局：阶段为列、步骤为卡；卡内编号在左栏、标题与方法在右侧自动换行；阶段框按内容定高，阶段间画推进箭头。
7. 渲染：先写 SVG（权威件），再导 PNG/PDF（matplotlib 重绘同几何，字号与 SVG 一一对应）。
8. 出表与自检：写三张清单表；`export_check.md` 记画布、后端、字体、图层与图面问题；`result.json` 写状态与不确定性。

## 改图重绘

```bash
python scripts/edit.py --svg preview/apparatus.svg --ops ops.json --out preview_edit
```

```json
[{"op": "rename", "target": "质量流量计 A", "value": "MFC-A", "reason": "与正文缩写一致"},
 {"op": "recolor", "target": "固定床反应器", "fill": "#F3FBF6", "stroke": "#1F6F43", "reason": "突出核心单元"},
 {"op": "move", "target": "尾气吸收瓶", "dx": 0, "dy": 34, "reason": "拉开与色谱的距离"},
 {"op": "note", "value": "图注：实线=物料流向，虚线=信号与控温回路。", "reason": "补读图说明"}]
```

`target` 用图上显示的文字（组件名或步骤号）。改名后 `data-source` 不变，来源可继续追溯；`patch.jsonl` 逐条记录改了什么、为什么、是否生效。

## 输出契约

- `result.json` 必须含 `case_id`，并带出 `output_contract` 全部键（无值填 null）。
- 每个单元、每条管线、每张步骤卡都要能在清单表里查到来源；无来源的不画。
- `apparatus.svg` 必须是真矢量：文字为 `<text>`、单元为 `rect`+符号、管线为 `path`。
- PNG/PDF 必须真渲染出像素；导出失败时 `exports` 对应项填 null，`status=partial`。
- 不补材料里没有的部件与管路；连接方向不明确时按 `links` 原样，不自作主张反向。

## 异常处理

| 情况 | 处置 |
|-|-|
| 只有部件没有连接 | 按出现顺序单列绘制，`uncertainty` 写明"材料未给管路" |
| 连接端点与部件名对不上 | 跳过该连接并列进 `uncertainty`，不新建隐式部件 |
| 部件类型推断不出 | 按 `generic` 矩形绘制，记 warning |
| 单层部件过多（>6） | 同层继续堆叠，画布自动加高，不改层级 |
| 步骤缺编号 | 按阶段内顺序补 `阶段号.序号`，写 warning |
| 卡片文字过长 | 自动换行，最多 3 行，仍溢出则缩小字号并记 warning |
| 中文字体缺失 | 仍出 SVG，PNG/PDF 记不确定性，`status=partial` |
| 导出后端全失败 | 保留 SVG，`exports` 填 null |

## 自检

```bash
python scripts/selfcheck.py --root . --output /app/output
```

检查：必需文件、SVG 版式与图层、单元/管线/步骤卡的来源属性、PNG/PDF 真实大小、清单表、`result.json` 必需字段、资源限额（≤50 个文本文件 / 单文件 ≤500KB / 合计 ≤2MB）。失败返回码 1。

## 边界

- 不判断装置能否搭起来、步骤是否合理；只按材料画。
- 不做三维装配图与局部放大剖视，只做二维流程式装置示意。
- 不美化：配色只承担介质与单元类型区分。

## 版本

- v1.2：装置/路线双版式、14 类单元符号、5 类介质线型、绕框底部通道、字号与 SVG 一致。
- 依赖：Python 3.9+、matplotlib 3.5+；中文字体任一。
