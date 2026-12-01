---
name: biological-pathway-diagram
description: 将非双用途的公开生物学材料转为证据可追溯的可编辑机制图，核对实体类型、区室及关系方向和证据范围。
---

# 生物机制图与通路图

适用于「biological_mechanism_pathway」。题方提供的生物学原始材料、通路约束、区室或已有图稿。核对实体、物种、条件和证据定位。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 读题方提供的实际论文及图注、补充材料和数据，优先采用原始研究证据。记录实体 ID、原称、类型、所在区室、物种或材料背景、实验条件、定位与异名。仍有歧义时保留多个候选或明示无法确认。
2. 边逐条记录源、目标、方向、关系类型、直接性和证据范围。激活用箭头，抑制用 T 端，结合、共现和关联保持其已知的有向性或无方向；推测/间接关系使用有说明的虚线。跨区室边经过边界，不虚构中间对象。
3. 按区室和通路布置，查顺向、支路、反馈与定位。图例须解释所有已使用符号。只有直接来源支持时才用颜色、大小或线宽表达数量，附字段、单位和区间。编辑已有图时保留非目标层。
4. 输出前逐边回读证据，核对实验观察和可能机制之间的界限。此 Skill 仅用于非双用途生物机制的图形表达。遇到涉及病原增强、规避、传播或类似双用途操作的案例，只保留可安全表达的高层信息并记录范围。

## 产物生成与校验

- 生成图稿时，把核实过的几何、稳定对象 ID 和证据 ID 写成 /app/work/figure-spec.json，运行 `python /skills/weekly-skill/scripts/diagram.py /app/work/figure-spec.json /app/output/figure.svg`。编辑优先从原 SVG 开始。配置见 [example-diagram.json](references/example-diagram.json)。
- 从同一版 SVG 生成真实预览，运行 `python /skills/weekly-skill/scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300`。按题面替换 DPI。按环境使用 Inkscape、CairoSVG 或 PyMuPDF，指定色彩空间、字体嵌入或 TIFF/EPS 时用支持该格式的工具独立复核。
- 保存实际要求的分层 SVG、PNG、PDF、图元证据和版本/修改记录。逐一打开导出件，复核实际字号、像素、字体、边缘、图例及 SVG 文字是否可选。Python 3.10+，几何和 SVG 检查助手依赖标准库，真实导出依赖渲染器。

## 最小调用示例

- 输入示例：合成例用光感信号的抽象节点 A 和 B，记录跨区室传递；另有 B 与 C 的关联观察。
- 调用：在 Agent 中明确启用 `biological-pathway-diagram`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：传递有方向；关联无方向且在图例标记为观察，区室边界清楚，两条边分别有来源。

每次运行报告实际产物与核对结果。目标产物为稳定 ID 的机制/通路矢量图、真实导出、逐节点与逐边证据表、变更和不确定性。
