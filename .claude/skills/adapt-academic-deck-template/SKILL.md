---
name: adapt-academic-deck-template
description: 把学术 PPT 内容映射到指定母版和布局，保留科学内容、可编辑对象与实际模板继承，并做逐页渲染对照。
---

# 学术 PPT 模板与格式适配

适用于「真实母版和版式适配」。实际起始 PPTX 与目标模板、正文和证据源、演讲/页数约束与页脚、字体、版心要求。

## 输入与运行

在 Harbor 中直接加载本 Skill，先读取 /input/case.json、实际的 task.md 与 output_contract。按需读取 environment/resources.yaml 和原文、数据、模板或起始稿；文件名和领域标签用于查找，读取实际材料后确定事实和约束。非 Harbor 调用时明确启用本 Skill 并使用实际路径。

- 保留输入 case_id、版本或哈希。证据定位到页码、图表号、节与段、工作表单元格或可编辑对象 ID。将中间文件放在 /app/work，实际结果与源文件放在 /app/output。官方预算每案例 64 次模型请求、900 秒，每次响应最多 16384 token。先保存可复核的阶段结果，再改进。
- 运行 `python /skills/weekly-skill/scripts/result.py inspect` 显示真实输出字段。按原 output_contract 写 /app/work/result-draft.json，保留精确 case_id、主结果、相对产物路径、证据、状态、不确定性与改动记录。字段名、类型、枚举及嵌套以实际案例为准。
- 运行 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact 实际相对路径` 写 result.json。每份实际交付可加一个 --artifact。助手检查常见 schema 约束和产物文件，嵌套及语义仍须按实际合同核对。区分缺材料、证据无法判定和工具失败；保留可用部分，写明缺口。

## 方法与异常处理

1. 盘点真实目标模板的画布、master、layout、主题、占位符、页脚、安全边距与字号层级，逐页盘点旧稿的内容和图表，记录旧页 ID 与证据。先做内容角色到模板 layout/idx 的映射再迁移。
2. 以目标模板真实 PPTX 为起始包，创建与指定布局有关系的页。写入允许的文本、把图等比 fit，必要时保留原生表格/图表的数据关联。占位符不匹配时使用题面允许的次选版式或安全补位并记偏差，保留原注脚与图表引用。
3. 字体首先继承主题，缺字体记录真实替代和版面影响。长标题分行、删冗词或重新分配空间；避免字号压到难读。宽图和并排图先核对轴和图例最小可读面积。固定页数时在目标布局内部重排。
4. 对所有页验证实际 layout/master/theme 关系、参考模板指纹、页脚、页码、文字可编辑性、备注、图表完整和画布越界。逐页渲染，核对页数和真实图像可读性；记录模板偏差和科学内容保留情况。

## 产物生成与校验

- 执行 `python /skills/weekly-skill/scripts/deck.py inspect 实际模板或起始稿路径` 取得 layout、占位符、对象与备注。按证据与确认过的对象制作计划，见 [example-deck-plan.json](references/example-deck-plan.json)。
- 套用实际模板时运行 `python /skills/weekly-skill/scripts/deck.py make 模板.pptx /app/work/deck-plan.json /app/output/deck.pptx --assets /app/work`；用模板时选实际 layout。原位编辑指令可用 `python /skills/weekly-skill/scripts/deck.py patch 起始稿.pptx /app/work/patch-plan.json /app/output/deck.pptx` 只改指定文字 run 与备注；跨 run、复杂媒体及原生图表走实际可用的演示软件或精准 OOXML 编辑。
- 用 deck.py inspect 检查成稿，用 deck.py diff 对照页、形状、备注及母版/主题包变化。仍须检查科学内容、媒体、动态效果和字体。使用题方预装 office renderer、PowerPoint 或 LibreOffice 真正渲染。Linux 示例 `soffice -env:UserInstallation=file:///app/work/lo-profile --headless --convert-to pdf --outdir /app/output /app/output/deck.pptx`，用 pdfinfo 查页数，pdftoppm 转逐页 PNG。检查每页标题、字号、图、表、脚注、页码和裁切。记录渲染器、字体和无法验证的项目。
- 运行需 Python 3.10+、python-pptx==1.0.2 及其 Pillow 依赖；真实渲染需演示软件。

## 最小调用示例

- 输入示例：合成示例给定三页旧稿和真实模板，迁移封面、图文与结论页。
- 调用：在 Agent 中明确启用 `adapt-academic-deck-template`，提供材料、任务与输出规格，按上文调用助手。
- 预期输出示意：三页使用目标母版的合适布局，旧稿的文本结论与备注完整，图不被拉伸，报告每页落位。

每次运行报告实际产物与核对结果。目标产物为可编辑目标 PPTX、真实 PDF/PNG、逐页版式与偏差记录、证据和版本清单。
