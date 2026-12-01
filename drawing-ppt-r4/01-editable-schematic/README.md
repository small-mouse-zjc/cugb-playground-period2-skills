# 科研示意图生成与编辑 · 可编辑源件 + 合规导出

把材料变成**能进论文的示意图**：先抽实体与关系，再按关系类型决定图形语法，
最后交付分层 SVG、矢量 PDF、300dpi PNG，以及能被逐条复核的来源清单与自检报告。

不追求"画得好看"，追求三个可检验的点：

1. 图上每个实体、每条关系能否追溯到材料里的具体位置；
2. 图例、颜色、头型是否与模型里实际用到的类型逐项一致；
3. 交付物是否同时包含**可继续编辑的源文件**与**符合期刊要求的导出件**。

## 快速开始

```bash
# 生成（平台标准调用）
python scripts/run.py --input /input --out /app/output --work /app/work
python scripts/selfcheck.py --out /app/output        # 退出码 0=全过，2=有缺项

# 本地复现示例
python scripts/run.py --input examples/example-input --out /tmp/ex --work /tmp/exw

# 保源编辑：改标签/改类型/挪位置/加图注，然后整张重渲染
python scripts/edit.py --model /tmp/ex/figure_model.json \
                       --ops examples/example-ops/ops.json --out /tmp/ex_edit
```

只依赖 Python 标准库。`pymupdf` / `Pillow` / `pdftotext` / `tesseract` 有则增强，无则降级并写进
`result.json.uncertainties`。

## 产物一览

| 文件 | 是什么 |
|---|---|
| `schematic.svg` | 分层源件，`layer-title/groups/edges/nodes/labels/legend`，文字是 `<text>` |
| `schematic.pdf` | 矢量导出，中文可选中可搜索（Type0 / STSong-Light） |
| `schematic.png` | 300dpi 预览，用系统 CJK 字体按同一份几何栅格化 |
| `figure_model.json` | 图稿模型：节点、边、分组、图例，每条带来源定位 |
| `entities.csv` / `relations.csv` / `legend.csv` | 实体清单、关系清单、图例，可直接进补充材料 |
| `checks.json` | 几何与自洽自检结果 |
| `export_report.md` | 导出合规报告（尺寸/字体/线宽/色彩/可编辑性） |
| `revision_log.md` | 改了什么、依据什么、哪些还需人工确认 |
| `result.json` | 契约键 + 状态 + 产物清单 + 不确定性 |

编辑模式额外产出 `patch.jsonl`（逐条 before/after）与 `edit_result.json`。

## 三个设计决定（以及为什么）

**1. 先建模，再渲染。**
不让模型直接"画一张图"，而是先产出 `figure_model.json`，图由它渲染。好处是：
图能重画、能被 diff、图例能从模型反推（所以"图例与数据不一致"在结构上不可能发生）。

**2. 关系类型同时编码颜色、线型、头型。**
**绿=促进**（实线实心箭头），**红=阻断**（实线平头 ⊣），包含=灰虚线菱形，流转=蓝实线开口箭头。
红绿是最容易在色盲与灰度打印下失效的一对，所以每类都同时改头型——全灰时也能靠
"箭头 vs 平头"分开。抑制更不能用虚线（虚线在制图惯例里表示"间接/不确定"）。

**文字绝不压框**：每个文字元素与任何框线之间至少留 5pt 净空，这条是 `checks.json` 里
必须为 0 的硬指标（`text_frame_conflicts`），不是审美建议。

**3. 对不上的东西宁可丢掉，也不许画上去。**
文本里抽到的关系如果对不上实体表里的已知实体，就丢弃并登记在 `uncertainties`。
图上多一个材料里没有的实体，比少一条边严重得多——前者是科学错误，后者是信息不全。

## 已知边界

- 不做统计图表的数值计算与统计方法选择（那是数据图表题的职责）；
- 不做海报/封面的版式设计、艺术插画；
- 文本规则抽取关系是**保守**的：宁缺勿滥，抽不到的会缺，不会猜；
- PDF 不嵌字体（换体积小、跨机可看）；若期刊硬性要求嵌字，用 SVG 在
  Illustrator/Inkscape 另存为嵌入版——源件可编辑正是为了留这条路；
- 圆角矩形在 PDF 中退化为直角（PDF 需 arc 指令），视觉差异 <1px，已在报告里写明。

## 目录

```
SKILL.md                     Skill 本体（用途/调用/输入输出/异常处理）
README.md                    本文件
scripts/run.py               七步管线
scripts/model.py             实体关系抽取、对齐、图例反推、审计
scripts/layout.py            分层布局、标题图例占位、几何硬伤检测
scripts/render.py            SVG / 手写 PDF / 300dpi PNG
scripts/edit.py              保源编辑
scripts/selfcheck.py         验收
scripts/core.py              材料发现、多格式抽取、分块定位、result.json 契约
references/                  关系图形语法、导出检查表
examples/                    最小输入、示意输出、编辑示例
environment/resources.yaml   运行环境与预置资源
```

## 示例

`examples/example-input` 是一组 CO₂-水-岩相互作用的材料（7 实体 / 7 关系 + 文献摘录），
`examples/example-output` 是对应输出。两者都标注为**示例**，不是平台固定案例的答案。
