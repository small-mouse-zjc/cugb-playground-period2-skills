---
name: paper-to-academic-deck
description: 用论文和真实 PPT 模板生成可编辑且可讲的学术幻灯片，按页绑定论文证据、讲者备注和可渲染导出。
---

# 论文转学术 PPT

适用于「论文到演示稿」。原始论文或研究材料、真实 PPTX 模板、受众、时间、页数、语种和引用约束。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 读取真实 PDF 页和图表，双栏或扫描件用真实页渲染、OCR 与视觉交叉检查，记录实际 PDF 页码和印刷页码。建立问题、方法、结果、局限及证据清单，区分示意、实测和推导。
2. 由受众、时长、页数倒排叙事。每页写唯一主张和一句过渡，结果页优先用关键原图或可核验数据重绘，标明图号、单位、基线与必要限定。把容易被误读的证据强度放进图注或备注。备注按看到什么、意味着什么、接下来讲什么组织。
3. 检查实际模板每个 master/layout 与占位符索引，优先以指定文件创建演示稿。真实图片按比例放入，保留图例及数据来源。能做原生表格和文字时保持可编辑，确需位图的复杂公式标明限制。
4. 逐页核对主张与来源、模板实际引用、备注、语汇、页数及可编辑文字。实际渲染 PDF 和/或 PNG 后打开图文密集页，检查裁切、字体与分页，再顺序走读是否能按时讲完。

## 产物生成与校验

- 执行 `python /skills/weekly-skill/scripts/deck.py inspect 实际模板或起始稿路径` 取得 layout、占位符、对象与备注。按证据与确认过的对象制作计划，见 [example-deck-plan.json](references/example-deck-plan.json)。
- 套用实际模板时运行 `python /skills/weekly-skill/scripts/deck.py make 模板.pptx /app/work/deck-plan.json /app/output/deck.pptx --assets /app/work`；用模板时选实际 layout。原位编辑指令可用 `python /skills/weekly-skill/scripts/deck.py patch 起始稿.pptx /app/work/patch-plan.json /app/output/deck.pptx` 只改指定文字 run 与备注；跨 run、复杂媒体及原生图表走实际可用的演示软件或精准 OOXML 编辑。
- 用 deck.py inspect 检查成稿，用 deck.py diff 对照页、形状、备注及母版/主题包变化。仍须检查科学内容、媒体、动态效果和字体。使用题方预装 office renderer、PowerPoint 或 LibreOffice 真正渲染。Linux 示例 `soffice -env:UserInstallation=file:///app/work/lo-profile --headless --convert-to pdf --outdir /app/output /app/output/deck.pptx`，用 pdfinfo 查页数，pdftoppm 转逐页 PNG。检查每页标题、字号、图、表、脚注、页码和裁切。记录渲染器、字体和无法验证的项目。
- 运行需 Python 3.10+、python-pptx==1.0.2 及其 Pillow 依赖；真实渲染需演示软件。

## 最小调用示例

- 输入示例：合成论文有方法流程和一张对照图，模板有题名与图文版式，固定四页。
- 调用：在 Agent 中明确启用 `paper-to-academic-deck`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：四页题名和正文可编辑，结果页图号与注释准确，备注能讲图，PDF 四页。

每次运行报告实际产物与核对结果。目标产物为可编辑 PPTX 与真实 PDF/PNG，页级主张、证据定位、讲者备注、模板和渲染记录。
