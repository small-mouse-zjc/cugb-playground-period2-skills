---
name: apparatus-route-diagram
description: 依据真实方法、设备表和起始图，提取可追溯的设备端口与步骤依赖，生成布局紧凑、流向准确、标签简洁的可编辑装置图或技术路线图，并检查真实 PDF/PNG。
---

# 实验装置与技术路线图

## 先确定要画什么

读取 /input/case.json、实际 task.md、output_contract 和 environment/resources.yaml。材料路径以任务为准；论文标题、领域标签、这里的例子都不能代替实际内容。记录 case_id、源文件版本/哈希、要求的图号、语言、宽高、DPI、是否已有起始 SVG、页数和编辑范围。脚本位于 /skills/weekly-skill/scripts；中间文件 /app/work，正式产物 /app/output。每案例 64 次请求、900 秒，先形成准确的主图再检查和导出。

根据任务选择装置图、步骤路线或组合图；不强加无关面板。装置连接表示物料/信号/能量/控制，路线箭头表示先后依赖。不能把设备摆放位置当流向，不能把路线先后画成管路。表达已有实验，不设计或优化新的实验条件。

## 材料提取：先定位，再做科学判断

1. 只对任务明确给出的材料建立索引，不扫描无关目录：

    python /skills/weekly-skill/scripts/source_index.py --root /input --file materials/methods.pdf --file materials/equipment.csv --out /app/work/sources.json

支持 PDF、UTF-8 TXT/MD/JSON、CSV/TSV、SVG；PDF 需 PyMuPDF 1.24+。返回文件哈希、原文逐页/行或表格单元格位置及 ref ID。PDF 的行号是提取文本行号，页码才对应原文件。扫描页、原图或其他图像需查看实际图面，在 sources 中写 visual.region 与 visual.observation，不能把空文本当“没有装置”。若有 OCR，核对数字、上下标、单位和箭头，不把 OCR 猜测当原文。

2. 阅读相关方法段、图注和原图的上下文，建立四张核对表：
   - 设备：名称、别名、编号、数量、功能、所在阶段、来源。多个同型设备用不同实例 ID；不合并重复泵/阀/采样点。
   - 连接：源设备+端口、目标设备+端口、介质、流向、连接类型、条件、来源。端口不明确就标未说明，不能补造管路；无方向证据时 directed=false。
   - 步骤：原编号、输入、操作、输出、条件、依赖、涉及设备和来源。并行、合流、分支和条件循环分别识别；只有明确循环才用 loops，并写继续/退出条件。
   - 参数与约束：数值、单位、对应设备/步骤、原文片段、图中是否必须显示。负号、量纲、范围、条件不能遗漏。缺参数明确记录，不凭常识填数。

3. 将已核实内容写成 model.json。每个对象和关系的 sources 指向索引 ref，可附精确 quote；source_label 保留原文名称，label 是图中简短名称。parameters 保存 name/value/unit/source_text；数字和单位必须原样可回查。required_elements 中列题目要求的设备/步骤/连接 ID，防止简化图面时漏项。详细接口见 [模型与取证示例](references/model.md)。

索引和引用校验只检查“材料确实有这句话/数值”，不能证明该句支持连接、因果或时序；执行 Agent 必须亲自阅读原文并判断。冲突材料保留冲突、分别标条件，不拼成一个确定结论。

## 布局与制图

先分析主流向和依赖，再选择布局。设备按主流向分行，超过画布宽度自动换行；步骤按依赖从上至下，同层并行、汇总置后；已证实的回流/循环放外围。组/阶段名称用实际含义，不画空面板。默认画布宽 1040、正文字号 17 SVG 单位，支持 layout.width/node_width/font_size；字号不低于 14，拥挤时调整布局或按任务分面。

图中保留设备/步骤短名称、原编号、必要条件和关键参数。完整输入/操作/输出/来源留在 model.json、evidence.json；要显示的补充行写 display_lines（最多三行），参数用 show=true。不得因缩短标签删科学限定；若限定不适合进节点，放图注/证据表并保持关联。物料实线、信号/控制虚线，图例由同一规则生成；未知方向不加箭头，回路写条件。

port.side 省略或 auto 时自动安排绘图接口，真实端口编号和方向不会改变；原图规定接口方位时显式设置。路由避开设备、分区标题、端口走线区域和边标签，减少重叠；非连接交叉处有白色断口，不能当连接点。必须看最终导出验证图意，不能仅靠脚本检查。

    python /skills/weekly-skill/scripts/apparatus.py check /app/work/model.json /app/work/model-check.json --sources /app/work/sources.json
    python /skills/weekly-skill/scripts/apparatus.py build /app/work/model.json /app/output --sources /app/work/sources.json --export --dpi 300

按实际合同替换名称、DPI和 export_width_mm。显式物理宽度保证 PDF 尺寸与 PNG 的 DPI 一致。build 先保留可编辑源和证据，再真实导出。输出 figure.svg、figure.pdf、figure.png、model.json、evidence.json、source-audit.json、geometry.json、layout-check.json 和 run.json。check 不等于完成制图；省略 --export 不能声称完成 PNG/PDF。

Python 3.10+；建模、取证文本、布局和 SVG 编辑使用标准库。PDF 读取/后备导出需 PyMuPDF；也支持实际 Inkscape/CairoSVG 导出。先使用预装工具，中文先查已安装字体并在 font_family 指定。字体变方框或导出失败时保留源件，记录真实缺项，不生成假 PDF。

## 编辑与验收

已有 SVG 优先保持原图，只修改指定对象。读取原 ID、文字和边端点，使用 apparatus.py edit 原图.svg edits.json 新图.svg；支持 expect_text/expect_sha256 前置条件，返回实际变化列表。涉及连接变化时同步改线、箭头和标签，之后重新运行 vector.py 导出。复杂原图可直接精准修改 SVG，非目标对象应保持。只有位图则忠实重建并披露，不能称原生编辑。

交付前完成：
- 沿每个入口走遍证实的支路/出口/回流，逐条核对设备数量、端口、介质和箭头方向；信号终点不能错画成流体端。
- 按原文回读步骤与参数，检查并行层、汇总前置条件、条件循环、编号和单位。核对 required_elements 与图中实际 ID。
- 打开真实 PNG/PDF，检查图中文字/单位、箭头、端口、交叉、留白、长标题、图例和中文字体。默认布局是起点；出现拥挤或图意不明必须调整后重导出。
- 检查物理尺寸、DPI、像素、SVG 分层和可编辑文字；修改一处标签后确认非目标对象未变。source-audit 的 visual 项仍须原页面核验。
- 按实际 output_contract 写精确 case_id、主结果、产物路径、来源、版本、改动、状态和不确定性。用 result.py inspect 查看合同，result.py finish --draft /app/work/result-draft.json --artifact figure.svg --artifact figure.pdf --artifact figure.png --artifact evidence.json 检查常见字段与文件；嵌套和语义以原合同为准。

失败时区分缺材料、证据冲突、模型错误、布局冲突和导出失败。重复 ID 不可自动覆盖；端口矛盾回查原文；长节点改为短显示标签加完整账本；路由失败调整组/box/port，不能删掉真实边。未解决的部分如实标记，不伪造分数或人工确认。合成示例仅解释接口，源码版本见 GITHUB_URL.txt。
