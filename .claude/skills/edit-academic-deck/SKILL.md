---
name: edit-academic-deck
description: 基于真实起始稿按授权范围编辑或生成学术 PPTX，保留版式和非目标对象，输出逐页差异、真实预览与来源。
---

# 学术 PPT 生成与编辑

适用于「既有演示稿生成与编辑」。真实 PPTX 起始稿和/或实际模板、原文/数据、编辑指令、目标页/对象及稿件约束。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 保存起始稿副本和哈希，列出 slide ID、页码、对象 ID、占位符、现有文本/图表及 layout。把修改请求写成目标、前置文本条件、授权的结构变化、事实来源与验收规则，先处理页号和对象冲突。
2. 改现有文件并保留未授权页、母版、动画和图表关系。简单唯一文字用随附脚本定向改现有 run，保留格式。跨格式 run、表格、组合对象、动画或嵌入图表用适合的演示软件操作或精确 OpenXML 编辑，在副本上先验证再应用。替换图表时核对坐标、图注、单位及页级证据。
3. 若实例是生成任务，实际模板为起始包，选择既有 layouts，写入原生文本和备注。若实例是已有稿编辑，保持起始稿的模板和未指定内容，除非案例明示允许改模板。
4. 做逐页差异并检查实际图片、主题、媒体和 notes 等有变化的部分，确认位置和影响范围；将快速 XML 审计与真实导出的前后对照合用。若不能安全修改特定对象，报告位置与原因，保留其他完成的变化。

## 产物生成与校验

- 执行 `python /skills/weekly-skill/scripts/deck.py inspect 实际模板或起始稿路径` 取得 layout、占位符、对象与备注。按证据与确认过的对象制作计划，见 [example-deck-plan.json](references/example-deck-plan.json)。
- 套用实际模板时运行 `python /skills/weekly-skill/scripts/deck.py make 模板.pptx /app/work/deck-plan.json /app/output/deck.pptx --assets /app/work`；用模板时选实际 layout。原位编辑指令可用 `python /skills/weekly-skill/scripts/deck.py patch 起始稿.pptx /app/work/patch-plan.json /app/output/deck.pptx` 只改指定文字 run 与备注；跨 run、复杂媒体及原生图表走实际可用的演示软件或精准 OOXML 编辑。
- 用 deck.py inspect 检查成稿，用 deck.py diff 对照页、形状、备注及母版/主题包变化。仍须检查科学内容、媒体、动态效果和字体。使用题方预装 office renderer、PowerPoint 或 LibreOffice 真正渲染。Linux 示例 `soffice -env:UserInstallation=file:///app/work/lo-profile --headless --convert-to pdf --outdir /app/output /app/output/deck.pptx`，用 pdfinfo 查页数，pdftoppm 转逐页 PNG。检查每页标题、字号、图、表、脚注、页码和裁切。记录渲染器、字体和无法验证的项目。
- 运行需 Python 3.10+、python-pptx==1.0.2 及其 Pillow 依赖；真实渲染需演示软件。

## 最小调用示例

- 输入示例：合成起始稿三页，指定只改第 2 页一个现有形状中的短语和该页备注。
- 调用：在 Agent 中明确启用 `edit-academic-deck`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：只报告目标 shape ID 和备注变动，其余页、母版和形状的审计一致，旧稿仍可打开。

每次运行报告实际产物与核对结果。目标产物为可编辑 PPTX、逐页差异、证据映射、讲者备注及实际预览。
