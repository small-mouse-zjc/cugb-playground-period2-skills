---
name: graphical-abstract
description: 把论文的研究对象、方法、主结果和有边界的结论组织成可编辑单页图形摘要，为核心图元及数据保留来源。
---

# Graphical Abstract（图形摘要）

适用于「graphical_abstract」。原始论文及图表、实际数据、稿件要求和可能的原 SVG 或模板。找出要支撑的主结论与对照。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 从原文提取一条中心主张，写出「研究对象及问题、必要方法、最小充分结果、成立范围」。制作主张清单，引用页码、图表与数据行；核实基线、比较口径、单位和条件。
2. 按目标期刊或题面选单页阅读路径。把结果放在视觉中心，把实验约束留在结果或图注旁。只有流程关系用流程箭头；涉及因果时逐条核对证据。只用材料明示的数值，不用没有依据的百分号、计数、面积或显著性。
3. 建立图形规范，组色与形状全图一致，字级、比例尺、图例、边界和页内箭头明确。可引用来源图时保留编号和原意；数据可重绘时保留数字和字段映射。缺少关键结果时交付有证据的部分，标明范围。
4. 先看缩略图能否读出主张，再在目标宽度辨识单位和条件。检查单页裁切和透明/背景规范，允许编辑标签与分层对象。编辑既有摘要时记录修改前后信息结构、受影响 ID 与来源。

## 产物生成与校验

- 生成图稿时，把核实过的几何、稳定对象 ID 和证据 ID 写成 /app/work/figure-spec.json，运行 `python /skills/weekly-skill/scripts/diagram.py /app/work/figure-spec.json /app/output/figure.svg`。编辑优先从原 SVG 开始。配置见 [example-diagram.json](references/example-diagram.json)。
- 从同一版 SVG 生成真实预览，运行 `python /skills/weekly-skill/scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300`。按题面替换 DPI。按环境使用 Inkscape、CairoSVG 或 PyMuPDF，指定色彩空间、字体嵌入或 TIFF/EPS 时用支持该格式的工具独立复核。
- 保存实际要求的分层 SVG、PNG、PDF、图元证据和版本/修改记录。逐一打开导出件，复核实际字号、像素、字体、边缘、图例及 SVG 文字是否可选。Python 3.10+，几何和 SVG 检查助手依赖标准库，真实导出依赖渲染器。

## 最小调用示例

- 输入示例：合成材料给出两类样本的某指标结果及适用条件，制作一张宽幅单页摘要。
- 调用：在 Agent 中明确启用 `graphical-abstract`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：一眼可辨对象、方法和两组结果，保留原单位及限定，无跨研究外推。

每次运行报告实际产物与核对结果。目标产物为单页可编辑图形摘要及 PNG/PDF、主张与图元来源、修改及导出记录。
