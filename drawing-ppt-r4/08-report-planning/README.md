# 让现有研究材料成为可讲的汇报

    python scripts/source_evidence.py index paper=/input/paper.pdf --out /app/work/source-index.json
    python scripts/native_deck.py inspect /input/template.pptx --out /app/work/template.json
    python scripts/native_deck.py make /input/template.pptx /app/work/plan.json --index /app/work/source-index.json --assets /app/work --out /app/output --mode talk

每页使用稳定 `id`、`role`、`claim`、`body` 数组、`notes`、`transition`、`evidence`。可加 `qualification`、`seconds`。题目硬性页数写 `slide_count`，页数上限写 `max_slides`。未指定 `layout` 时从母版匹配真实占位符布局；可指定实际布局 part 或 `[masterIndex, layoutIndex]`。 `body_idx` / `visual_idx` 须取所选布局的真实索引。`title_pt`、`body_pt` 是按真实模板需要作的单页覆盖。

一条证据形如 `{"source":"paper","loc":"p1:b2","quote":"……","values":["2 mL/min"]}`。页码从 1 起，块号取真实输出。文本是行号 l1，表格是 r1:c1 或多表 t1:r1:c1。跨块可传 `loc` 数组，`quote` 是所指段落原文。屏幕或原页视觉核对可声明 `verification:"visual"` 和人工确认的 `observed`，并给出实际文件区域或图表定位。文本查到数值和单位之后，Agent 仍须确认引用对应相同条件、样本和句子含义。

`visual` 接受 `image`、`bar`、`line`、`table`。图片上传路径应在 `--assets` 下，图注写清来源。柱图或折线给 `categories`、`series:[{name,values}]`、`unit` 与 `caption`。原生表格使用矩形 `rows` 数组和真实表题。PDF 原图裁剪支持 `source_evidence.py crop 正文.pdf 实际页码 x0 y0 x1 y1 --out /app/work/fig-2.png`，使用页面左上为原点的 PDF 点坐标。

计划顶层再给 `audience`、`goal`、`duration_seconds`、`reserve_seconds`、`qa`。每页给 `seconds`，备答页实际不讲则用 0。每条 `qa` 使用 `question`、`answer`、稳定 `slide_id` 和 `evidence`，用原文数据限定答案，描述材料不足时可回答到的范围。真实预讲后按每页实际秒数更新。程序检查总和、页 ID 和来源定位，演讲难度与观众理解需要听稿或走读确认。

最小可跑示例为 [文本](examples/rebuild-source.txt) 和 [计划](examples/rebuild-plan.json)。用任一可用 PPTX 作为模板，或以 `python -c "from pptx import Presentation; Presentation().save('example-template.pptx')"` 生成本地样板。以 `paper=examples/rebuild-source.txt` 建索引，再将上方 make 命令替换为实际模板、计划和本地输出路径。示例产物三页，讲述 60 秒，另留 10 秒，包含真实图表、可编辑文字、备注与问答。`rehearsal.json` 记录时间与问答，并按页 ID 连接到 `page-map.json`。

评测时以题方的 `output_contract` 为准。先运行 `python scripts/case_result.py inspect --case /input/case.json`，读取原任务与字段约束。完成交付后据实际记录制作 `/app/work/result-draft.json`，保留原样的 `case_id`、协议要求的字段、运行状态、证据、变更和不确定项，然后运行：

    python scripts/case_result.py finish --case /input/case.json --draft /app/work/result-draft.json --out /app/output --artifact deck.pptx

逐个添加实际存在的产物相对路径到 `--artifact`。若本次确有缺项，按协议允许值写明 "部分完成" 或 "失败" 并列原因。检查 PPTX 原生对象、图表出处与实际 PNG，程序的结构检查不能代替这些判断。Linux 使用预装的 LibreOffice。如无本机渲染器，可用环境提供的 Office 工具导出并记录软件版本，或如实报告缺项。运行依赖 Python 3.10+、python-pptx、lxml、Pillow、PyMuPDF，优先使用平台已预装版本。
