# 生物机制图与通路图：生成与编辑

把机制描述变成一张能逐句核对来源的通路图：隔室分区、10 类关系线型、可编辑 SVG、PNG/PDF、通路步骤表。

## 目录

```
.
├── SKILL.md                  Skill 主文件（触发条件、步骤、契约、异常）
├── README.md                 本文件
├── GITHUB_URL.txt            公开仓库地址与入口文件
├── environment/resources.yaml 运行环境与资源限额
├── scripts/
│   ├── mechanism.py          主程序：抽实体关系 → 布局 → 出 SVG/PNG/PDF → 出表
│   ├── edit.py               按指令改 SVG（改名/换色/挪位/加注）后重出图
│   └── selfcheck.py          包体与产物自检
├── examples/
│   ├── case.example.json     示例输入（HIF-1α/VEGF 通路，6 句材料）
│   ├── task.example.md       示例约束
│   ├── ops.example.json      示例编辑指令
│   └── expected.example.json 示例产出说明
├── preview/                  示例产出
└── preview_edit/             编辑后产出
```

## 安装

只需要 Python 与 matplotlib：

```bash
python -m pip install "matplotlib>=3.5"
```

中文字体任一即可（Microsoft YaHei / Noto Sans SC / SimHei）。PNG/PDF 导出按 cairosvg → rsvg-convert → inkscape → matplotlib 顺序降级，四个都没有时 matplotlib 兜底，几何一致。

## 快速开始

```bash
python scripts/mechanism.py --input examples/case.example.json --out preview
python scripts/edit.py --svg preview/mechanism.svg --ops examples/ops.example.json --out preview_edit
python scripts/selfcheck.py --root . --output preview
```

评测环境里的路径是 `/input/case.json` 与 `/app/output`：

```bash
python scripts/mechanism.py --input /input/case.json --task /input/task.md --out /app/output
```

## 输入

`case.json` 支持三种给法，优先级从高到低：

1. 直接给结构：`entities`（`label`/`type`/`source`）+ `relations`（`from`/`to`/`kind`/`source`/`evidence`）。
2. 给材料：`text`，或 `materials`/`documents`（字符串或 `{"text": ...}`）。
3. 给隔室：`compartments`，形如 `{"细胞外": ["低氧", "VEGF"], "细胞核": ["HIF-1α"]}`。

`constraints` 可覆盖 `per_row`、`col_gap`、`band_gap`、`margin`、`font_size`；`max_entities` 默认 12。

## 输出

| 文件 | 作用 |
|-|-|
| `mechanism.svg` | 权威可编辑件，三层组（隔室/边/节点），元素带 `data-source` |
| `mechanism.png` / `.pdf` | 预览与投稿件 |
| `pathway.csv` | 通路步骤表，六列 + 原句证据，按原文顺序编号 |
| `entity_relation.csv` | 实体表 + 关系表 |
| `legend_map.csv` | 图例 → 线型/颜色/类型 |
| `export_check.md` | 导出参数与图面检查 |
| `result.json` | 契约字段 + `uncertainty` + `change_log` |

## 方法

1. **切句与关系识别**：断句后在句内找关系词，游标推进式解析，支持"分泌到细胞外并结合受体"这类复合动词——外层动词定关系类型，宾语取其后名词。
2. **实体清洗**：去后缀（的/的转录/蛋白积累/水平升高）、去前缀（到/至/进入），动词短语不当实体，`下游 X` 与 `X` 合并。
3. **隔室归属**：显式优先，否则按关键词（受体/通道→膜，核内/启动子→核，分泌/胞外→外，其余→质）；不足两区退回普通分层。
4. **布局**：隔室作列，列内按上游重心排序；整图宽度按节点文字实测宽度反推，超宽折行。
5. **路由**：同行横连、跨行走行间通道；跨多列的水平段自动落在无节点的行间隙并避开隔室框；回边绕上方或右侧。
6. **语义线型**：促进实线箭头、抑制虚线加方头截止、结合点线无箭头、磷酸化短虚线、转录/翻译虚线，另有着色区分实体类型。
7. **来源绑定**：每个节点、每条边都带 `source`（S1、S2…），汇总成 `pathway.csv` 的 `evidence` 列，可逐句回查。
8. **编辑**：`edit.py` 直接改 SVG 后按 SVG 几何重绘预览，节点移动后边跟着重算。

## 限制

- 只画材料里写出的关系，不推断未写出的通路；材料只有实体没有关系时只出实体图并标 `partial`。
- 实体超过 12 个按连接数裁剪，其余进 `uncertainty`。
- 不做定量（浓度、时间轴、速率），不做多面板拼版。
- 隔室只支持细胞外/细胞膜/细胞质/细胞核四级，自定义隔室按出现顺序编号。

## 自查

```bash
python scripts/selfcheck.py --root . --output preview
```

检查必需文件、SVG 三图层、节点与边的来源属性、PNG/PDF 真实大小、`entity_relation.csv` 来源完整性、`result.json` 必需字段、资源限额。失败返回码 1。

## 维护

- 改关系词表：`mechanism.py` 里 `REL_WORDS`（按 `kind` 分组，中英文并列）。
- 改配色/线型：`STYLE["kind_color"]`、`STYLE["kind_dash"]`、`STYLE["kind_arrow"]`。
- 改隔室关键词：`COMP_HINTS`。
- 改完跑一次 `mechanism.py` + `selfcheck.py`，再对照 `preview/mechanism.png` 目检。

## 许可

MIT。示例材料为公开文献常识性描述，不含受版权保护的原文段落。
