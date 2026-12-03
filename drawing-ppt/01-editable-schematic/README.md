# 科研示意图：生成与编辑

把科研材料里的实体与关系画成可编辑的分层示意图，并交付能直接进论文的导出件。

产出三样东西：能改的源文件（SVG，文字可选、图层可拆）、能用的导出件（PDF/PNG）、能核的来源（每个元素指向哪句材料）。改图时只动被指定的元素，其余保持原样，每次改动留痕。

## 目录

```
.
├── SKILL.md                     平台入口：触发条件、输入、步骤、异常处理
├── README.md                    本文件：使用与方法说明
├── GITHUB_URL.txt               本题作品的公开链接
├── environment/resources.yaml   运行依赖与输出要求声明
├── scripts
│   ├── schematic.py             材料 → 实体关系 → 分层布局 → SVG/PNG/PDF
│   ├── edit.py                  SVG 上改名/改色/挪位/补图注 → 留痕 → 重绘导出
│   └── selfcheck.py             包体与产物的结构与合规自检
└── examples
    ├── case.example.json        最小输入（示例，非正式案例）
    ├── task.example.md          任务说明示例
    ├── ops.example.json         编辑指令示例
    └── expected.example.json    示例产出说明（示例，非正式案例结果）
```

## 安装

Python 3.9+ 即可运行，`schematic.py` 只依赖标准库。要出 PNG/PDF 需其一：

| 后端 | 安装 | 用途 |
|-|-|-|
| cairosvg | `pip install cairosvg` | 直接把 SVG 栅格化，像素与源文件完全一致（首选） |
| rsvg-convert | `apt install librsvg2-bin` | 同上，命令行 |
| inkscape | `apt install inkscape` | 同上，命令行 |
| matplotlib | `pip install matplotlib` | 都没装时按同一几何重绘，效果等价，字体走系统回退 |

中文显示需要系统里有中文字体（Noto Sans CJK / 微软雅黑 / 文泉驿任一）。缺字体会在 `export_check.md` 与 `result.json.uncertainty` 里写明，不会静默出方框图。

## 快速开始

```bash
# 1. 生成
python scripts/schematic.py \
  --input examples/case.example.json \
  --task examples/task.example.md \
  --out preview

# 2. 看图
#    preview/schematic.svg  可编辑源文件
#    preview/schematic.png  预览
#    preview/entity_relation.csv  实体关系清单与来源

# 3. 改图
python scripts/edit.py --svg preview/schematic.svg \
  --ops examples/ops.example.json --out preview_edit

# 4. 自检
python scripts/selfcheck.py --root . --output preview
```

示例产出见 `examples/expected.example.json` 的说明与 `preview/`（示例，非正式案例结果）。

## 输入

`case.json` 只要包含材料正文就能跑，字段按需：

```json
{
  "case_id": "CASE-001",
  "title": "低氧诱导的血管生成通路",
  "text": "在低氧条件下，HIF-1α 蛋白稳定性增强并转入细胞核。HIF-1α 促进 VEGF 的转录。VEGF 结合 VEGFR2 受体，激活下游 PI3K-AKT 通路。PI3K-AKT 通路促进内皮细胞增殖。miR-210 抑制 HIF-1α 的翻译。",
  "constraints": {"dpi": 300, "font_size": 12.5, "col_gap": 88, "per_row": 4},
  "output_contract": {"editable_source": "string", "exports": "object", "entity_relation": "string", "legend_map": "string", "export_check": "string", "uncertainty": "array"}
}
```

也接受 `materials: [{content: "..."}]`、`documents: [{path: "/input/paper.txt"}]`，以及结构化的 `entities: [{label, type, source}]`、`relations: [{from, to, kind, evidence, source}]`（给了就不重复抽取）。

`task.md` 只读约束：画布比例、字号、DPI、必须出现的元素、页数限制等。其中的要求句一律不进图，避免「同一张图内区分激活与抑制」这种句子被画成节点。

## 输出

| 文件 | 说明 |
|-|-|
| `schematic.svg` | 权威源文件。三层：`layer-edges`、`layer-nodes`、`layer-legend`；节点带 `data-type`、`data-source`；边带 `data-kind`、`data-source`；文本是 `tspan`，可直接改字 |
| `schematic.png` | 预览位图，默认 300 DPI，线宽 1.3–1.6 px |
| `schematic.pdf` | 矢量导出件 |
| `entity_relation.csv` | `record,id,from,to,kind,type,source,evidence`：实体行与关系行混排，`source` 是来源定位，`evidence` 是原文片段 |
| `legend_map.csv` | 关系类型 → 图例文字、颜色、线型、计数 |
| `export_check.md` | 画布尺寸、导出后端、DPI、字体、线宽、色彩空间、图面检查结论 |
| `result.json` | `case_id`、`status`、`editable_source`、`exports`、`entity_relation`、`legend_map`、`export_check`、`counts`、`checks`、`uncertainty`、`change_log`，并把 `output_contract` 的键全部带出 |

编辑产物另含 `patch.jsonl`（逐条改动）与 `edit_result.json`（生效条数、失败条、导出后端）。

## 方法

1. **实体与关系抽取**。关系词表覆盖促进/激活、抑制、导致、转化、结合、包含、转运七类，中英双语。一句多跳时后句沿用主语；宾语截到逗号或下一个关系词，避免「VEGF 结合 VEGFR2 受体，激活下游 PI3K-AKT 通路」被并成一条长句。
2. **实体清洗**。去掉状语前缀、语法后缀、「下游/上游」限定词；以动词开头的短语不当作实体（否则「转入细胞核」会变成一个节点）；同指写法合并，合并动作写进 `change_log`。
3. **分层**。按有向边求最长路径分层，DFS 找出的回边不参与分层，单独绕行；层级因此不会因环路被压平。层内按上游重心迭代排序，减少连线交叉。
4. **布局**。节点宽度由文字实测宽度反推（150–238 px），中文按 1.0 em、拉丁按 0.55 em 估宽，最多三行。列数超过 4 时折成多行，第二行起在行间留竖直通道。
5. **路由**。边是正交折线：同行走列间空隙，跨行走行间通道，回边绕上方或右侧。所有折线只经过节点之间的空白，不压节点；边标签带白描边，压在线上也可读。
6. **导出**。四种后端同几何，降级不改版式；PNG/PDF 尺寸按画布等比换算，DPI 取自 `constraints.dpi`。
7. **编辑**。`edit.py` 在 SVG 结构上改属性与文本，不重新排版，改完按实际几何重绘，未涉及的元素坐标与文字不变。

## 限制

- 关系抽取基于词表与句法切分，写得很绕的长句（多重从句、被动套被动）可能抽错方向。抽错时会写进 `entity_relation.csv` 的 `evidence`，可以逐条核对再改。
- 实体上限默认 12 个，超过按度数裁剪并在 `uncertainty` 说明；复杂网络建议拆子图。
- 只做示意图，不做数值图表：需要坐标轴、误差棒、显著性标记时改走图表 Skill。
- 不做期刊模板套用：论文特定的字号、双栏宽、字体嵌入由 `constraints` 传入，或导出后在 Illustrator/Inkscape 里微调。
- 图中不补来源外信息。材料没写的基因、浓度、时间点一律不出现。

## 自查

```bash
python scripts/selfcheck.py --root . --output preview
```

失败会列到 `failures`，退出码 1。检查项：十个必需文件、SVG 三层结构、节点与边数量、`data-source`/`data-kind`、PNG/PDF 是否真实渲染、`result.json` 九个字段、关系行来源、资源文件数与体积上限。

## 维护

- 关系词表在 `scripts/schematic.py` 顶部 `REL_LEXICON`，新增领域词直接加进对应元组的列表。
- 配色与线型在 `STYLE`：`kind_color` 改关系色，`type_fill`/`type_stroke` 改实体色，`type_zh` 改图例文字。
- 布局参数走 `constraints`：`margin`、`per_row`、`font_size`、`dpi`；间距下限由字号推导（同层 2.6 字高、列间 4.2 字高），跨三层以上的旁路自动改弧线。
- 版本记录见 `SKILL.md` 末尾；`result.json.skill_version` 与之一致。

## 版本演进

- v1.2：标签真底框与避让、抑制端点统一、实体护栏、空输入降级、canvas 约束执行、几何自检。
- v1.3：Kahn 严格分层（箭头一律左→右）、促进+抑制合并为 `mixed` 单线、节点整框按类型配色、交叉数最小化、同源/同目标多边分头进出、跨层弧线、同类标签只标一次。

## 许可

本作品为本赛题自研脚本与文档，可自由复用、修改、再分发，保留出处即可。
