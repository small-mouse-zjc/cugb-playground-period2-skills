---
name: academic-talk-structure
description: 按受众、时长与目标组织证据驱动的学术汇报，生成可编辑幻灯片、讲者备注和证据约束的问答。
---

# 学术汇报内容组织

适用于「受众与时间约束的汇报」。论文、研究材料、实际模板、固定听众、演讲时间和页数，以及允许的备用页/问答约束。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 将汇报目标写成听众应理解或能复述的结论。依据受众先验确定必须解释的术语、可能质疑和铺垫深度。固定演讲总秒数、页数、语言、是否允许问答页；按案例明确主讲、转场、答疑预算。
2. 按问题、方法、证据、结论及限制分配叙事。为每页记录页角色、主张、最少证据、预计秒数及过渡句。压缩时优先合并重复背景和非关键过程，保留对照、主要结果和结论边界。页数短时用一页兼顾相邻角色，让主张仍明确。
3. 备注用于解释数据读法、动机、限制与过渡。准备至少覆盖当前作品可能遇到的证据、对照、局限和可外推性问题，按「问题、简答、证据、指向页、未知」记录；受限时单独作为配套文本或放在备注，不超指定总页数。
4. 实际从模板生成或编辑 PPTX，渲染后顺序试讲，核算每页预算和总数。对数值、图号、引用、结论用词及页序逐项复核。证据不足时保留边界并在问答中明示。

## 产物生成与校验

- 执行 `python /skills/weekly-skill/scripts/deck.py inspect 实际模板或起始稿路径` 取得 layout、占位符、对象与备注。按证据与确认过的对象制作计划，见 [example-deck-plan.json](references/example-deck-plan.json)。
- 套用实际模板时运行 `python /skills/weekly-skill/scripts/deck.py make 模板.pptx /app/work/deck-plan.json /app/output/deck.pptx --assets /app/work`；用模板时选实际 layout。原位编辑指令可用 `python /skills/weekly-skill/scripts/deck.py patch 起始稿.pptx /app/work/patch-plan.json /app/output/deck.pptx` 只改指定文字 run 与备注；跨 run、复杂媒体及原生图表走实际可用的演示软件或精准 OOXML 编辑。
- 用 deck.py inspect 检查成稿，用 deck.py diff 对照页、形状、备注及母版/主题包变化。仍须检查科学内容、媒体、动态效果和字体。使用题方预装 office renderer、PowerPoint 或 LibreOffice 真正渲染。Linux 示例 `soffice -env:UserInstallation=file:///app/work/lo-profile --headless --convert-to pdf --outdir /app/output /app/output/deck.pptx`，用 pdfinfo 查页数，pdftoppm 转逐页 PNG。检查每页标题、字号、图、表、脚注、页码和裁切。记录渲染器、字体和无法验证的项目。
- 运行需 Python 3.10+、python-pptx==1.0.2 及其 Pillow 依赖；真实渲染需演示软件。

## 最小调用示例

- 输入示例：合成条件为需向跨学科评审做 3 分钟、4 页分享，材料提供一项主发现及局限。
- 调用：在 Agent 中明确启用 `academic-talk-structure`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：逐页秒数总和不超 180 秒，结果与局限各有证据，问答能指向页和原始来源。

每次运行报告实际产物与核对结果。目标产物为可编辑 PPTX、页级主张和证据、分配秒数、衔接与问答、导出检查。
