# 实验装置与技术路线图：生成与编辑

把装置清单与工艺描述变成一张别人能照着搭、照着走的图：单元符号、介质管路、阶段步骤，都可追溯到材料原句。

## 目录

```
.
├── SKILL.md                    Skill 主文件（触发、输入、步骤、契约、异常）
├── README.md                   本文件
├── GITHUB_URL.txt              公开仓库地址与入口文件
├── environment/resources.yaml  运行环境与限制
├── scripts/
│   ├── apparatus.py             主程序：解析 → 布局 → 出 SVG/PNG/PDF → 出表
│   ├── edit.py                  按指令改 SVG（改名/换色/挪位/加注）后重出图
│   └── selfcheck.py             包体与产物自检
├── examples/
│   ├── case.apparatus.json      装置示例（14 单元 / 13 条连接）
│   ├── case.route.json          路线示例（4 阶段 / 11 步）
│   ├── task.example.md          示例图面约束
│   ├── ops.example.json         示例编辑指令
│   └── expected.example.json    示例产出说明
├── preview/                     装置图产物
├── preview_route/               路线图产物
└── preview_edit/                编辑后产物
```

## 安装

```bash
python -m pip install "matplotlib>=3.5"
```

中文字体任一（Microsoft YaHei / Noto Sans SC / SimHei）。SVG 是权威件，PNG/PDF 由 matplotlib 按同一几何重绘，字号与 SVG 一一对应。

## 快速开始

```bash
python scripts/apparatus.py --input examples/case.apparatus.json --out preview
python scripts/apparatus.py --input examples/case.route.json --out preview_route
python scripts/edit.py --svg preview/apparatus.svg --ops examples/ops.example.json --out preview_edit
python scripts/selfcheck.py --root . --output preview
```

评测环境里的路径是 `/input/case.json` 与 `/app/output`。

## 输入

装置版式：

```json
{
  "components": [{"name": "固定床反应器", "kind": "reactor", "params": {"内径": "10 mm"}, "source": "S4"}],
  "links": [{"from": "预热器", "to": "固定床反应器", "medium": "gas", "label": "预热至 300 °C", "source": "L7"}]
}
```

路线版式：

```json
{
  "stages": [{"name": "阶段一 材料制备", "steps": [
    {"no": "1.1", "title": "载体预处理", "method": "500 °C 焙烧 4 h", "input": "γ-Al2O3", "output": "预处理载体", "source": "S1"}
  ]}]
}
```

`kind` 支持 vessel / reactor / tank / column / pump / valve / cylinder / furnace / flowmeter / condenser / sensor / detector / pc / sample / generic；不填按名称猜。`medium` 支持 liquid / gas / solid / signal / heat；不填按名称与标签猜。

## 输出

| 文件 | 作用 |
|-|-|
| `apparatus.svg` | 可编辑源文件，三层（装置）或四层（路线），元素带 `data-source` |
| `apparatus.png` / `.pdf` | 预览与投稿件 |
| `component_list.csv` | 部件表，含类型与参数 |
| `link_list.csv` | 连接表，含介质与标签 |
| `route_steps.csv` | 步骤表，含方法、输入、输出、来源 |
| `export_check.md` | 画布、后端、字体、图层、图面问题 |
| `result.json` | 契约字段 + `uncertainty` + `change_log` |

## 方法

1. **结构化中间表示**：先把材料解析成"单元—连接—步骤"三张表，再据表布图；表也直接交付，评审可逐条对照原文。
2. **层级由流向决定**：入度为 0 的单元在左，按连接推进分层，避免"按清单顺序排"造成的逆向管线。
3. **接口对齐**：统一从单元右侧出、目标左侧进；跨列走列间通道，同列上下直连。
4. **绕框避让**：水平或竖直线段若穿过其他单元，改走底部通道并逐条错开，保证没有"穿框线"。
5. **介质编码**：颜色 + 线型双重编码（液体实线、气体长虚线、物料点线、信号短虚线、热流虚线），黑白打印也能区分。
6. **阶段推进**：路线图按阶段分列，卡片编号取正文编号，阶段间用箭头示依赖，不做"并列罗列"。
7. **字号一致**：PNG/PDF 以 1 pt = 1 px 换算，与 SVG 字号相同，导出后不需要二次缩放。

## 限制

- 只画材料给出的单元、连接与步骤；未给管路时按独立单元排布并标注。
- 二维流程式示意，不做三维装配图、剖视图与局部放大。
- 不判断装置可行性与步骤科学性。
- 卡片文字最多 3 行，超出缩字号并记 warning。

## 自查

```bash
python scripts/selfcheck.py --root . --output preview
```

检查必需文件、SVG 版式判定与图层、单元/管线/步骤卡的来源属性、PNG/PDF 大小、清单表、`result.json` 字段、资源限额。失败返回码 1。

## 维护

- 加单元类型：`apparatus.py` 的 `STYLE["kind_color"]`、`STYLE["kind_zh"]`、`KIND_WORDS`，需要专属符号时在 `symbol_svg` 里加分支。
- 加介质：`STYLE["medium"]` 与 `MEDIUM_WORDS`。
- 改版式参数：`constraints` 里的 `col_gap`、`row_gap`、`card_w`、`margin`、`font_size`。
- 改完跑两遍示例（装置 + 路线），再 `selfcheck`，最后目检 `preview/apparatus.png`。

## 许可

MIT。示例装置与路线为公开文献中常见的固定床评价流程与催化剂研究步骤，不含受版权保护的原文段落。
