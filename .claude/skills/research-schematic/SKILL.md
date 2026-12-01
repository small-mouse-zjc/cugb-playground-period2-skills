---
name: research-schematic
description: 据论文、草图和编辑指令生成或局部修改可编辑科研示意图，验证实体、关系方向、分组、图例及导出。
---

# 科研示意图生成与编辑

适用于「editable_relationship_schematic」。工作单、材料中的原始标注、草图或可编辑起始图。重点确定实体的别名、边的类型与方向、节点分组、数值和比例是否有据。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 制作实体/边/区域账本。每条边是「源节点、终点、类型、有向性、来源标识、位置、限定条件」；包含用边界，先后用带方向的流线，静态连接保持无箭头。凡是图中单位、比例和颜色映射也建立来源。先核实场景是否要求按比例绘制。
2. 新图按组和关系密度安排阅读路径。互相独立的过程分区，实际输入输出放在边缘，跨组边只走必要端口。图层与对象使用稳定 ID，图例由实际采用的样式生成。
3. 编辑时先读取现有 SVG/矢量对象和原始状态。复制源文件后根据对象 ID 和全文唯一性修改授权对象，保留 viewBox、未编辑节点、数据映射、注脚和图例。只给位图时，按已有证据重建真正可编辑要素，明示已重建的区域及无法保真的字段。
4. 逐边反查实体方向、单位和图例，比较编辑前后的对象 ID、文本、属性和位置。区分期刊要求和默认参数。按目标物理宽度复查字号和拥挤，并检查 PDF 字体、PNG 实际像素与 SVG 中仍可选中的标签。

## 产物生成与校验

- 生成图稿时，把核实过的几何、稳定对象 ID 和证据 ID 写成 /app/work/figure-spec.json，运行 `python /skills/weekly-skill/scripts/diagram.py /app/work/figure-spec.json /app/output/figure.svg`。编辑优先从原 SVG 开始。配置见 [example-diagram.json](references/example-diagram.json)。
- 从同一版 SVG 生成真实预览，运行 `python /skills/weekly-skill/scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300`。按题面替换 DPI。按环境使用 Inkscape、CairoSVG 或 PyMuPDF，指定色彩空间、字体嵌入或 TIFF/EPS 时用支持该格式的工具独立复核。
- 保存实际要求的分层 SVG、PNG、PDF、图元证据和版本/修改记录。逐一打开导出件，复核实际字号、像素、字体、边缘、图例及 SVG 文字是否可选。Python 3.10+，几何和 SVG 检查助手依赖标准库，真实导出依赖渲染器。

## 最小调用示例

- 输入示例：两组带标签的信号处理单元，新增一个抑制关系，并保持另一组节点的 ID 和坐标。
- 调用：在 Agent 中明确启用 `research-schematic`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：期望图中新增 T 端标记，未授权组及对象坐标保持一致，变更表只列指令目标。

每次运行报告实际产物与核对结果。目标产物为可编辑分层 SVG 和真实 PNG/PDF、元素证据账本、改动范围及导出检查。
