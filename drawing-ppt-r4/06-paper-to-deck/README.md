# 从论文到可编辑学术 PPT

输入为可读论文、补充材料、实际模板和汇报硬约束。`source_evidence.py` 只做可重复定位和图裁剪，主线与讲者备注由 Agent 依据实际材料写入计划。实际入口：

    python scripts/source_evidence.py index paper=/input/paper.pdf --out /app/work/source-index.json
    python scripts/native_deck.py inspect /input/template.pptx --out /app/work/template.json
    python scripts/native_deck.py make /input/template.pptx /app/work/plan.json --index /app/work/source-index.json --assets /app/work --out /app/output

每页使用稳定 `id`、`role`、`claim`、`body` 数组、`notes`、`transition`、`evidence`。可加 `qualification`、`seconds`。题目硬性页数写 `slide_count`，页数上限写 `max_slides`。未指定 `layout` 时从母版匹配真实占位符布局；可指定实际布局 part 或 `[masterIndex, layoutIndex]`。 `body_idx` / `visual_idx` 须取所选布局的真实索引。`title_pt`、`body_pt` 是按真实模板需要作的单页覆盖。

一条证据形如 `{"source":"paper","loc":"p1:b2","quote":"……","values":["2 mL/min"]}`。页码从 1 起，块号取真实输出。文本是行号 l1，表格是 r1:c1 或多表 t1:r1:c1。跨块可传 `loc` 数组，`quote` 是所指段落原文。屏幕或原页视觉核对可声明 `verification:"visual"` 和人工确认的 `observed`，并给出实际文件区域或图表定位。文本查到数值和单位之后，Agent 仍须确认引用对应相同条件、样本和句子含义。

`visual` 接受 `image`、`bar`、`line`、`table`。图片上传路径应在 `--assets` 下，图注写清来源。柱图或折线给 `categories`、`series:[{name,values}]`、`unit` 与 `caption`。原生表格使用矩形 `rows` 数组和真实表题。PDF 原图裁剪支持 `source_evidence.py crop 正文.pdf 实际页码 x0 y0 x1 y1 --out /app/work/fig-2.png`，使用页面左上为原点的 PDF 点坐标。

最小可跑示例为 [文本](examples/rebuild-source.txt) 和 [计划](examples/rebuild-plan.json)。用任一可用 PPTX 作为模板，或用 `python -c "from pptx import Presentation; Presentation().save('example-template.pptx')"` 生成本地样板。以 `paper=examples/rebuild-source.txt` 建索引，再用上方 make 命令替换模板、计划和本地输出路径。示例产物三页，结果页保留原生图表与讲者备注，另有 `page-map.json`、`speaker-notes.md`、`build.json`、PDF 和逐页 PNG。

评测时以题方的 `output_contract` 为准。先运行 `python scripts/case_result.py inspect --case /input/case.json`，读取原任务与字段约束。完成交付后据实际记录制作 `/app/work/result-draft.json`，保留原样的 `case_id`、协议要求的字段、运行状态、证据、变更和不确定项，然后运行：

    python scripts/case_result.py finish --case /input/case.json --draft /app/work/result-draft.json --out /app/output --artifact deck.pptx

逐个添加实际存在的产物相对路径到 `--artifact`。若本次确有缺项，按协议允许值写明 "部分完成" 或 "失败" 并列原因。检查 PPTX 原生对象、图表出处与实际 PNG，程序的结构检查不能代替这些判断。Linux 使用预装的 LibreOffice。如无本机渲染器，可用环境提供的 Office 工具导出并记录软件版本，或如实报告缺项。运行依赖 Python 3.10+、python-pptx、lxml、Pillow、PyMuPDF，优先使用平台已预装版本。
