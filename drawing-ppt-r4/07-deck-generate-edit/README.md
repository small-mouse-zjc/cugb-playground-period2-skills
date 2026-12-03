# 学术 PPT 生成和局部编辑

先用 `python scripts/precise_edit.py inspect 起始稿.pptx --out targets.json` 获取原稿 SHA-256、稳定页 ID、对象 ID、文本和实际布局。另用 `python scripts/source_evidence.py index paper=论文.pdf data=数据.csv --out evidence.json` 建新内容出处索引。编辑要对照原材料，不把数值小数位或单位视为排版装饰。

    python scripts/precise_edit.py patch 起始稿.pptx edits.json --assets /app/work --index evidence.json --out /app/output

`edits.json` 写 `case_id`、`source_sha256`（inspect 读出）、`slide_count`（固定时）和 `edits` 列表。页和对象使用本稿真实 ID。以下是示意操作：

```json
{"edits":[{"op":"replace","slide_id":257,"shape_id":2,"expect":"通过配对测试观察到流量提高","old":"提高","new":"上升"}]}
```

- `replace`：文本单次精确匹配，可用 `expect` 校验完整旧内容。替换跨不同样式时拆成两次操作，或明确允许 `"style":"first"`。
- `table_cell`：使用零基 `row`、`col` 和 `old/new`，保留该单元格对象。
- `chart_data`：单一分图、单一共享引用的原生分类图表，使用 `categories` 和 `series:[{name, values}]` 保留原系列数量和嵌入数据。
- `image`：在原图片框里换图，`path` 须在 `--assets`，会等比包含整张图。
- `notes`：只改指定页的讲者备注，附 `text`，可加 `expect`。
- `move`、`remove`、`insert`：移动 `to` 用从 1 起计的位置。insert 的 `after` 是从 1 起计的现有页号，0 表示首页之前，省略为追加。`page` 做原生模板页，含 `id,role,claim,body,notes,evidence`，可选 `visual`。
- 在引入新事实的对应操作中写 `evidence:[{source,loc,quote,values?}]`。引用源索引真实位置。擅改或证据缺失不能靠批准输出通过。

生成任务从真实模板起步，使用 `scripts/native_deck.py make 模板.pptx 计划.json --index evidence.json --out /app/output`。可用 [合成计划](examples/rebuild-plan.json) 和 [合成材料](examples/rebuild-source.txt) 试跑，`source_evidence.py index paper=examples/rebuild-source.txt --out evidence.json` 建索引，模板可用 Word/Office 之外的 PowerPoint 原生空白 PPTX，或用 python-pptx 创建。随后对第二页标题中存在的片段做一次 replace，核对 `edit-report.json` 只有目标页变化，并核对图表、备注与导出。每轮保存独立版本目录。可用未编辑的父稿回退。旧的 demo / legacy 工具保留供既有示例复跑。

评测时以题方的 `output_contract` 为准。先运行 `python scripts/case_result.py inspect --case /input/case.json`，读取原任务与字段约束。完成交付后据实际记录制作 `/app/work/result-draft.json`，保留原样的 `case_id`、协议要求的字段、运行状态、证据、变更和不确定项，然后运行：

    python scripts/case_result.py finish --case /input/case.json --draft /app/work/result-draft.json --out /app/output --artifact deck.pptx

逐个添加实际存在的产物相对路径到 `--artifact`。若本次确有缺项，按协议允许值写明 "部分完成" 或 "失败" 并列原因。检查 PPTX 原生对象、图表出处与实际 PNG，程序的结构检查不能代替这些判断。Linux 使用预装的 LibreOffice。如无本机渲染器，可用环境提供的 Office 工具导出并记录软件版本，或如实报告缺项。运行依赖 Python 3.10+、python-pptx、lxml、Pillow、PyMuPDF，优先使用平台已预装版本。
