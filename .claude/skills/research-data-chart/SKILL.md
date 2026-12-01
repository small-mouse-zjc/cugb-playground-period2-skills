---
name: research-data-chart
description: 按真实数据生成或编辑科研图表，保持数值、误差、分组及图元来源，并导出可编辑矢量文件。
---

# 科研数据图表生成与编辑

适用于「source_value_chart」。原始 CSV/TSV/XLSX、统计汇总、旧图或样式约束。先辨识列、单位、组别、原始观测与汇总值。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 核验真实表头、单位、标识、子集、类别顺序与数据类型。Excel 保留工作表和单元格范围；若转 CSV，保留原行号转换映射。记录 SD/SEM/CI、样本量和显著性来源，没有明示含义就按不确定处理。
2. 明确图元到列的映射，保留原值、展示值、单位变换和转换理由。分组配色用固定字典，图例从同一映射生成。缺失值、重复项、离群值、非有限数和对数轴非正值按题面处理并留下记录。不得以手工读屏的近似值替代现有表格。
3. 选择案例指定图型。柱/线/散点可用随附脚本；箱线、热图、非对称误差或多面板时用实际科学绘图库并保存可运行的作图脚本，统一图例和有可比性的轴。柱图默认零基线，数据若须变换则标清轴和明示依据。
4. 核对全部图元计数，抽核极值、首尾点、每组边界与单位；检查误差线、显著性标注及样本量是否有来源。编辑题锁定原始数据与无关图形；同数据重绘后比较映射，检查可读性、中文字体和实际输出分辨率。

## 产物生成与校验

- 对 CSV/TSV，依据实际表头配置 [example-chart.json](references/example-chart.json)，示例数据见 [example-data.csv](references/example-data.csv)。运行 `python /skills/weekly-skill/scripts/chart.py /app/work/chart-data.csv /app/work/chart-spec.json /app/output` 生成 chart.svg、chart.pdf、chart.png 与 point-map.json。运行需 Python 3.10+、Matplotlib；优先预装科学工具，外部可安装 matplotlib>=3.8,<4。
- 复杂图型使用适合的科学绘图库，将实际作图脚本、配置和来源定位一同输出。以案例要求设 DPI、物理尺寸及字体，再运行 `python /skills/weekly-skill/scripts/vector.py /app/output/chart.svg` 检查 SVG。分别打开 PNG/PDF，检查误差线注释、真实分辨率、可编辑性，并逐项核对数据映射。

## 最小调用示例

- 输入示例：CSV 有两批材料的测量值和一列明确注明 SD 的误差，按来源画成分组柱图。
- 调用：在 Agent 中明确启用 `research-data-chart`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：每根柱与 CSV 行对应；刻度含零，误差注释为 SD，SVG 文字可选择；重复组内同类聚合值应报错。

每次运行报告实际产物与核对结果。目标产物为可重绘的数据列映射及作图脚本、SVG/PDF/PNG、逐图元来源、变更与校验记录。
