---
name: editable-relationship-schematic
description: 从科研材料（文字描述、数据表、方法段落）生成可编辑的分层实体关系示意图，输出 SVG 源文件、PNG/PDF 导出件、实体关系清单与来源定位；并在不改动原始来源的前提下对已生成的图做改名、改色、挪位、补图注的编辑与重新导出。适用于机制图、通路图、流程示意、结构关系图的成图与改图任务。
---

# 科研示意图：生成与编辑

## 何时使用

输入里有科研材料（段落、图注、表格、方法描述），需要产出「能进论文的示意图」而不是插画时使用。典型触发：把机制描述画成图、把通路关系画成图、按期刊要求重排现有示意图、给已出的图改标签或配色并保持来源可追溯。

不适用：统计图表的数值计算（用图表 Skill）、海报版式与艺术插画、论文正文写作。

## 输入

| 名称 | 位置 | 必需 | 说明 |
|-|-|-|-|
| case.json | `/input/case.json` | 是 | 案例标识与材料。兼容 `text` / `materials[].content` / `documents[].path`；可选结构化 `entities[]`、`relations[]`、`constraints{}`、`output_contract{}`、`max_entities` |
| task.md | `/input/task.md` | 否 | 任务说明。只用于读约束（画布比例、字号、DPI、必须出现的元素），**不参与实体抽取**，避免把要求句画成节点 |
| 编辑指令 | 任意 json | 否 | 已有 SVG 需要改图时提供，见下文 ops 格式 |

## 生成

```bash
python scripts/schematic.py --input /input/case.json --task /input/task.md --out /app/output
```

产出：

| 文件 | 内容 |
|-|-|
| `schematic.svg` | 权威可编辑源文件。图层 `layer-edges` / `layer-nodes` / `layer-legend`；每个节点是 `rect + text(tspan)`，带 `data-type`、`data-source`；每条边是 `path`，带 `data-kind`、`data-source` |
| `schematic.png` | 真实渲染预览，默认 300 DPI |
| `schematic.pdf` | 矢量导出件 |
| `entity_relation.csv` | 实体与关系清单，含类型、关系类型、来源定位、原文证据 |
| `legend_map.csv` | 关系类型到图例文字、颜色、线型的映射与计数 |
| `export_check.md` | 画布、导出后端、DPI、线宽、色彩、图面检查结果 |
| `result.json` | 结构化结果，含 `case_id`、`status`、`editable_source`、`exports`、`uncertainty`、`change_log` |

## 步骤

1. 读 `/input/case.json`，按 `text`、`materials[].content`、`documents[].path` 的顺序拼材料；`task.md` 只解析约束，不进材料。
2. 若 `case.json` 自带 `entities`/`relations`，直接采用并保留 `source`；缺失的实体或关系再从材料里补。
3. 从材料按关系词表抽取三元组：促进/激活、抑制、导致、转化、结合、包含、转运。一句多跳时接续主语；右侧宾语截到逗号或下一个关系词为止。以动词开头的短语不作为实体。
4. 归一化实体名：去掉「下游/上游/该/此」前缀与「的转录/的表达/蛋白稳定性」之类后缀；同指写法合并为一个节点。
5. 分层：先 Kahn 拓扑排序求层，保证每条有向边的目标层严格大于来源层，箭头一律从左指向右（不用 DFS 判回边，DFS 会把正常边误判成回边导致箭头反向）；有环时把残余边强行摆正。层内顺序先按上游重心定，再用相邻交换逐对试换、交叉数不降就退回，把连线交叉压到局部最小；同层里同类实体不许相邻，在交叉数不增的前提下换开。
6. 排版：节点宽度按文字实测宽度决定（122–208 px），文本按宽度贪心换行最多 3 行；节点框整框按实体类型浅色填充、同色描边（同类同色，不只靠左侧色条）；画布按目标尺寸两端对齐，同层最小间隙 2.6 字高、列间 4.2 字高，塞不下先缩折行数再缩字号（下限 8.4 pt）。折行保持从左到右同向，不用蛇形。
7. 连线：正交折线，走层间空隙，横穿前先在两层之间找一条不压任何节点的水平通道；同源多条出边、同目标多条入边分头进出，各偏 22 px，避免两根线并排或箭头叠在一点；跨三层以上的旁路改画二次贝塞尔弧线绕开中间层。同一对实体既有促进又有抑制时，不画两条线，合并成一条 `mixed` 关系（紫色 4-3 虚线，图例写「促进+抑制」）。同一对实体重复登记的同类型关系只保留一条。
8. 标签：关系标签带白底、同色描边、直角小框，放在进入箭头那一侧，离节点框 ≥8 px，与其它标签强制隔开一个标签高 +12 px；同源同类、同目标同类只标一次，避免一条通道上叠多个相同标签。
9. 导出：优先 cairosvg；缺失时依次退到 rsvg-convert、inkscape，最后用 matplotlib 按同一几何重绘。任何情况下 PNG/PDF 必须真实生成，不能只占位。
10. 跑自检：`python scripts/selfcheck.py --root . --output /app/output`。

## 编辑已有图

```bash
python scripts/edit.py --svg /app/output/schematic.svg --ops ops.json --out /app/output/edit1
```

ops 按顺序执行，逐条写入 `patch.jsonl`（序号、操作、目标、详情、来源、理由、时间、是否生效），编辑完成后按 SVG 实际几何重绘 PNG/PDF，不重新排版、不改变未涉及的节点。

```json
[
  {"op": "rename",  "target": "VEGFR2 受体", "value": "VEGFR2", "reason": "缩写已在图注定义"},
  {"op": "recolor", "target": "VEGF", "fill": "#FFF1E0", "stroke": "#B5651D", "reason": "高亮关键因子"},
  {"op": "recolor", "target_type": "protein", "fill": "#EAF2FF", "reason": "统一蛋白配色"},
  {"op": "move",    "target": "VEGF", "dx": 0, "dy": 24, "reason": "拉开与标签距离"},
  {"op": "note",    "value": "图注：箭头含义见图例。", "reason": "补图注"}
]
```

## 输出契约

- `result.json` 必须含 `case_id`，并把 `output_contract` 里的字段全部带出（缺项填 null，不删键）。
- 图面每个节点、每条边都要有 `data-source` 指向来源句或表格行；`entity_relation.csv` 的 `source`、`evidence` 两列与之一致。
- 图例项必须由实际出现的关系类型与实体类型生成，颜色与线型从 `legend_map.csv` 读取，不手写。
- 状态只允许 `ok`（材料齐全、图与导出件都成）或 `partial`（缺材料、缺字体、导出降级）。降级原因写进 `uncertainty`，不隐藏。

## 异常处理

| 情况 | 处置 |
|-|-|
| 材料为空或读不到 | 输出空图与 `status=partial`，`uncertainty` 写明「未读到材料正文」 |
| 材料里关系词缺失 | 只画实体、`status=partial`，说明「未识别出关系」 |
| 实体超过 12 个 | 按度数保留前 12 个，其余记入 `uncertainty` 的裁剪说明 |
| 同一实体多种写法 | 合并为首次出现的写法，合并记录进 `change_log` |
| 同一对实体既促进又抑制 | 合并为一条 `mixed` 关系，图例注明「促进+抑制」，不叠两条线 |
| 同一对实体重复登记同类型关系 | 只保留一条，重复条数写进 `uncertainty` |
| 实体疑似句子碎片（过短、虚词结尾、以「表明/结果显示」开头、含标点） | 丢弃并记入 `uncertainty`，不带进图 |
| 容器无中文字体 | 仍出 SVG（字体回退链），PNG/PDF 记「中文可能显示为方框」，`status=partial` |
| 导出后端全部失败 | 保留 SVG，`exports` 中未生成项填 null，`status=partial` |
| 编辑目标不存在 | 该条 `applied=false` 写入 `patch.jsonl`，进程返回码 2，不静默跳过 |

## 自检

`scripts/selfcheck.py` 检查：必需文件齐备、SVG 三个图层存在、节点数与边数非零、每个节点带 `data-source` 与可选文字、每条边带 `data-kind`、PNG/PDF 真实存在且大于阈值、`result.json` 字段齐全、关系行都有来源、资源文件数 ≤50 / 单文件 ≤500KB / 总量 ≤2MB。任一失败返回码 1。

## 边界

- 不生成来源材料里没有的基因名、浓度、时间点、单位。
- 不做统计计算；遇到数值图表改用图表 Skill，只把数值原样标注。
- 不美化、不加插画元素；配色只服务于分类区分与期刊要求。
- 图中元素顺序不代表材料叙述顺序，只代表关系方向，回边单独绕行不折叠层级。

## 版本

- v1.1：实体清洗与同指合并、正交路由、多行折行、图面溢出校验、编辑留痕与按几何重绘。
- v1.2：标签加真底框与避让、抑制端点统一为短竖线、实体护栏、空输入降级、canvas 约束真执行、文字超框几何自检、`status` 收紧。
- v1.3：Kahn 严格分层（箭头一律左→右）、同对实体促进+抑制合并为 mixed 单线、整框按类型配色、交叉数最小化（重心 + 相邻交换）、同源/同目标多边分头进出、跨三层以上改弧线绕行、同源/同目标同类标签只标一次、画布两端对齐与间距下限。
- 依赖：Python 3.9+ 标准库；matplotlib 3.5+ 仅用于位图/PDF 导出，未安装时仍输出 SVG。
