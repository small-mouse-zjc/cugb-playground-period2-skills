---
name: apparatus-route-diagram
description: 根据装置图、方法描述和工艺步骤生成或编辑可复核的设备连接图与技术路线图，校核端口、物料流向和时序。
---

# 实验装置与技术路线图

适用于「apparatus_and_technical_route」。设备记录、端口图、流程文本、既有图和局部修改指令；识别工况/阶段及不同流型。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 分别建立端口连接表（设备、端口、介质或信号、方向、条件、来源）及步骤表（输入、操作、产出、依赖、阶段、条件、来源）。两张表交叉引用实际存在的设备；步骤箭头保留先后或依赖语义，不导出为管路。
2. 绘图时区分物料、信号与控制线，入口、输出、旁路、回流或采样位置在证据支持时分别标记。节点为真实部件或步骤，局部草图缺失则留出边界并标明未给出连接。没有尺度时注明示意。
3. 按实际起始装置或流程做目标区域修改，保存对象 ID 和版本。采用端口与阶段定位，核对只有授权管线、组件、标签或步骤变化；看起来相邻不构成真实连接。
4. 从入口沿每个证实的分支走到终点，另按顺序回读步骤与分支条件。核对所有设备名称、开关/采样方向、数值及单位，缩小查看重叠或串线，再检验分层源和导出。

## 产物生成与校验

- 生成图稿时，把核实过的几何、稳定对象 ID 和证据 ID 写成 /app/work/figure-spec.json，运行 `python /skills/weekly-skill/scripts/diagram.py /app/work/figure-spec.json /app/output/figure.svg`。编辑优先从原 SVG 开始。配置见 [example-diagram.json](references/example-diagram.json)。
- 从同一版 SVG 生成真实预览，运行 `python /skills/weekly-skill/scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300`。按题面替换 DPI。按环境使用 Inkscape、CairoSVG 或 PyMuPDF，指定色彩空间、字体嵌入或 TIFF/EPS 时用支持该格式的工具独立复核。
- 保存实际要求的分层 SVG、PNG、PDF、图元证据和版本/修改记录。逐一打开导出件，复核实际字号、像素、字体、边缘、图例及 SVG 文字是否可选。Python 3.10+，几何和 SVG 检查助手依赖标准库，真实导出依赖渲染器。

## 最小调用示例

- 输入示例：水槽、测量室、记录仪的合成装置，水路经测量室，读数经信号线到记录仪。
- 调用：在 Agent 中明确启用 `apparatus-route-diagram`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：水路和信号线有不同图例，方向与输入一致，记录仪没有物料管线，未提供的管径无数值标记。

每次运行报告实际产物与核对结果。目标产物为设备图和/或技术路线的可编辑源与导出、端口与步骤证据表、版本和检查记录。
