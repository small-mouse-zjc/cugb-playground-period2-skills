# 图形摘要（Graphical Abstract）Skill 包

单页四段式视觉摘要：**研究问题 → 方法路线 → 核心结果 → 结论**。输出分层可编辑 SVG、PNG、PDF，并附全套可核验表格。

## 目录

```
05-图形摘要/
├── SKILL.md                     # 调用契约与 SOP
├── README.md                    # 本文件
├── GITHUB_URL.txt               # 公开链接
├── environment/resources.yaml   # 运行时与依赖
├── scripts/
│   ├── graphabs.py              # 版式生成器（SVG + PNG + PDF + 表格）
│   ├── edit.py                  # JSONL 结构化编辑并重新导出
│   └── selfcheck.py             # 43 项自检
├── examples/
│   ├── case.example.json        # 最小输入示例（示意数据）
│   ├── task.example.md          # 案例任务说明示例
│   ├── ops.example.json         # 编辑操作示例
│   └── expected.example.json    # 期望的结构（非答案）
├── preview/                     # 生成结果
└── preview_edit/                # 编辑结果
```

## 快速运行

```bash
pip install matplotlib
python scripts/graphabs.py --input examples/case.example.json --out preview
python scripts/edit.py --svg preview/graphical_abstract.svg --ops examples/ops.example.json --out preview_edit
python scripts/selfcheck.py --root . --output preview
```

## 版式

- 画布 1600 × 960 px（5:3），Z 字阅读：左上问题 → 右上方法 → 左下结果 → 右下结论。
- 每面板左上角有序号徽标与顶部 3px 色条；问题=蓝、方法=青、结果=橙、结论=深灰。
- 结果面板指标条：长度 = value / scale_max，色阶按同比例分 5 档，数值直标条端。
- 三类内嵌示意：`flow` 流程链、`gas_to_coke` 输入-对象-结果、`cycle` 循环机制。
- 页脚固定三行：阅读顺序、图例口径、条长/色阶说明。

## 可核验性

| 想核对什么 | 看哪里 |
|-|-|
| 某条要点来自哪 | `source_map.csv` 或 SVG 元素的 `data-source` |
| 指标条长度对不对 | `metric_map.csv` 的 `bar_ratio` 与 `bar_px` |
| 面板摆在哪 | `panel_list.csv` 的 `x/y/w/h` |
| 字号与导出是否达标 | `export_check.md` |

## 换案例怎么改

只替换 `case.json`：

1. `title` / `subtitle` 换成新体系的题目与条件说明。
2. 四个 `panels` 的 `items` 换成本文要点，每条带 `source`。
3. `result.panels.metrics` 填真实数值、单位与满标。
4. 需要示意图时加 `diagram`；不需要就删掉该字段，版面自动只排文字。

示例数据为示意值，正式使用时必须替换为来源材料中的实测值。

## 已知限制

- 不生成分子结构、真实照片、显微图像。
- 指标条只表达占满标比例，不做误差棒与显著性标注。
- 中英文不自动互译；双语版本分别提供输入。
