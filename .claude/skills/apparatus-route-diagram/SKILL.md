---
name: apparatus-route-diagram
description: 从实验方法、设备表、流程叙述和起始图制作或局部编辑可追溯的实验装置图、实验步骤图和技术路线图，交付可编辑 SVG、真实 PDF/PNG 和部件、接口、步骤、阶段的核验记录。
---

# 实验装置与技术路线图

适合记录材料已描述的常规科研装置与流程。先读取 `/input/case.json`、实际 `task.md` 和 `output_contract`，再打开任务指定的论文、表格、图注和原图。明确图号、语言、必须出现的对象、版面、物理尺寸、DPI、交付文件名及编辑范围。图的领域标签不提供科学事实。运行工具位于 `/skills/weekly-skill/scripts`，工作文件放 `/app/work`，需要交付的实际产物放 `/app/output`。64 次请求、900 秒内先完成可核验的主图，再检查并调整。

## 先建立有证据的结构

按任务选择**装置、步骤、技术路线阶段或组合**。装置边描述物料、信号、控制或能量连接，步骤边描述先后依赖，技术路线的节点包括阶段目标、方法、输入/输出和里程碑。只有指定的面板才画。存在起始可编辑图且任务要求局部修改时直接走编辑流程。

```bash
python /skills/weekly-skill/scripts/run.py inspect --source materials/methods.pdf --source materials/devices.csv
```

示例路径换成实际文件。`inspect` 生成 `/app/work/sources.json`，含输入文件哈希及 PDF 页/提取行、文本行、表格行/单元格或 SVG 对象的引用 ID。选读对应段落和图中的关键支路。图片、扫描页、图表或提交材料的视觉信息需要直接观察，证据写实际页、区域和观察内容。文本索引可帮助定位，关系语义仍须逐条核对原文与原图。

建立 `/app/work/model.json`，保留以下对象中实际受任务要求的部分。每个对象及关系的 `sources` 指向实际索引，能精确引用时写 `quote`。详细字段和最短可跑示例见 [模型接口](references/model.md)。

1. **设备与接口**。逐一记录原名、设备编号、数量、角色及物理端口。多个相同类型设备只有在材料明确是同一实例时才合并。材料只说明设备相连时，端点记录设备但省略其端口名，图面自动锚点仅表示画布位置。
2. **连接与流向**。逐条登记两端、介质、方向、条件、类型。流向可以是 `forward`、`reverse`、`bidirectional` 或 `unknown`。输入表的反向行要核对有效始末端。真实合流设明确的分流或合流节点，交叉处按材料区分；回流、废液出口、测量信号和驱动线分别确认。原文没有方向时以无箭头线表示。
3. **步骤与阶段**。保留正文编号、证据、操作和产物。只有已证实的依赖才连；共同前置、二选一分支与条件回环分别表达。阶段目标、方法、输入、产出和里程碑进入阶段表，板面保留阅读所需的短句。
4. **图上必须显示的参数**。核实原文值、单位、范围和限定条件；保留 `source_text`，对图上必要的量设置 `show=true`。存在冲突就保留两条证据并标明条件或不确定性。用 `required_elements` 锁定题目点名的设备、边、步骤、回环、阶段 ID。

## 生成实际产物

```bash
python /skills/weekly-skill/scripts/run.py build --model /app/work/model.json --index /app/work/sources.json --dpi 300
```

装置按主要流向排布并在长链处换行。图层保留设备、关系、标签、图例和物理端口。物料实线，信号和控制虚线，未知方向不加箭头。步骤和阶段依赖分层，汇合点置于前置步骤之后，已证实回流优先走外围。版面保留短标签、原编号、必要条件和关键参数，完整证据与方法进入表格和 JSON。必要时调整 `layout.width/node_width/font_size` 或显式 `box`，重跑验证。

主产物为 `figure.svg`、`figure.pdf`、`figure.png`，同时提供 `units.csv`、`pipes.csv`、`steps.csv`、`phases.csv`、`model.json`、`checks.json`、`evidence.json`、`source-audit.json`、几何与修改记录。任务要求其他文件名时用 `--map 要求/文件=figure.svg` 等显式对应。要求物理宽度时写入 `export_width_mm`，按案例指定 DPI 导出。自动检查包括 PDF 页数与物理尺寸、PNG 像素和内嵌 DPI、SVG ID 与可编辑文字。必须实际打开渲染图核对端口、箭头、图例、字体、交叉净空和标签；脚本只核验它能观察到的事项。

## 局部编辑已有图

先实看起始图并定位目标 ID、原文字、原端点和版本。`edits.json` 写原始文件 SHA-256，以及逐项 `id`、证据 `sources`、`expect_text` 或目标子树 `expect_sha256` 和改动。改管线时一起检查线段、箭头、介质标签、物理端点语义及与周围图元的关系。

```bash
python /skills/weekly-skill/scripts/run.py edit --starting-svg /input/artifacts/start.svg --plan /app/work/edits.json --source task.md --dpi 300
```

命令保留同一 SVG 中未触及的 ID 子树并生成前后审计。检查编辑前后的 PNG 或 PDF，确认外围元素和样式保持。复杂 SVG 可用已安装的矢量编辑器做同样的局部改动，再用 `vector.py` 真实导出并记录实际差异。输入只有位图时，只在任务允许的情况下忠实重建，并注明来源和重建范围。

## 交付与恢复

`run.py` 检查实际 `output_contract`、真实文件和 `case_id`。文件名合同可直接写出 `result.json`。如遇自定义嵌套合同，按 `/app/work/result-draft.json` 和 `/app/work/contract-errors.json` 将已核实的字段映射到所需结构，再用 `python /skills/weekly-skill/scripts/result.py finish --draft /app/work/result-draft.json --artifact figure.svg --artifact figure.pdf --artifact figure.png` 核验。检查合同所列的其他产物。最终状态、来源、原图编辑记录和不确定性均按真实执行填写。

给出材料不足或冲突阻碍的具体对象，使用 `--partial '具体缺项及原因'` 提交可用部分。没有足够材料绘制任何有效结果时用 `run.py blocked --partial '具体缺失材料'`。重复 ID、矛盾端口、证据引用失败或布局穿框应修正输入模型再跑。资源或导出器缺失时保留已有的真实源文件并记录失败。Python 3.10+ 运行。PDF 提取用 PyMuPDF 或 `pdftotext`，导出用 Inkscape、CairoSVG 或 PyMuPDF，PDF 核验用 PyMuPDF 或 `pdfinfo`。优先使用已装工具及适合正文语言的字体。
