# 把同一份学术演示切换到不同真实模板

    python scripts/template_switch.py inspect 源稿.pptx --out /app/work/source.json
    python scripts/template_switch.py inspect 目标模板.potx --out /app/work/target.json
    python scripts/template_switch.py switch 源稿.pptx 目标模板.potx /app/output/deck.pptx --plan /app/work/switch.json --render-dir /app/output
    python scripts/template_switch.py check /app/output/deck.pptx --template 目标模板.potx

样式映射计划如下。用 `inspect` 输出中实际页号、对象 ID、布局名/part 与 idx 替换示意值。每套模板单独记录映射，输入源稿 可以相同。图和表来源挂到各页 `sources`。

```json
{"slide_count":3,"slides":[
  {"slide":1,"role":"cover"},
  {"slide":2,"role":"comparison","object_slots":{"4":2},"sources":["paper.pdf p7 Table 2"]},
  {"slide":3,"role":"content"}
]}
```

可按页指定 `layout`（模板实际 part 或唯一名称）和必要时 `title_pt` /`body_pt`。用 `object_slots:{对象ID:占位符idx}` 绑定正文或让图表适配某内容槽。少数需要独立摆放的对象，可以在顶层设置 `object_boxes:{"2:4":[0.5,0.23,0.41,0.59]}`，对应第 2 页对象 4 的归一化目标框。执行 `drop_objects` 前核实对象是过时装饰且没有实质内容。默认遵从目标页脚设置，需要补页码时显式配置 `page_numbers:true`。生成 `deck.mapping.json` 记载真实布局、对象和调整警告。

如没有起始稿，使用 `native_deck.py make` 把原内容计划载入真实模板。最小可跑示例为 [文本](examples/rebuild-source.txt) 与 [计划](examples/rebuild-plan.json)，用 `source_evidence.py index paper=examples/rebuild-source.txt --out evidence.json` 建索引。可创建两套 PowerPoint 样板，改变其中一套画幅；同一原生源稿分别生成两份输出，验证页数、主题、备注和图表工作簿。

避免以模板示例页充当内容、把页截图贴成整页、按图片出现顺序认图号、或让输入和输出指向同一路径。带动画、幻灯片切换、嵌入对象、复杂主题的文件需逐页验证并说明相关限制。

评测时以题方的 `output_contract` 为准。先运行 `python scripts/case_result.py inspect --case /input/case.json`，读取原任务与字段约束。完成交付后据实际记录制作 `/app/work/result-draft.json`，保留原样的 `case_id`、协议要求的字段、运行状态、证据、变更和不确定项，然后运行：

    python scripts/case_result.py finish --case /input/case.json --draft /app/work/result-draft.json --out /app/output --artifact deck.pptx

逐个添加实际存在的产物相对路径到 `--artifact`。若本次确有缺项，按协议允许值写明 "部分完成" 或 "失败" 并列原因。检查 PPTX 原生对象、图表出处与实际 PNG，程序的结构检查不能代替这些判断。Linux 使用预装的 LibreOffice。如无本机渲染器，可用环境提供的 Office 工具导出并记录软件版本，或如实报告缺项。运行依赖 Python 3.10+、python-pptx、lxml、Pillow、PyMuPDF，优先使用平台已预装版本。
