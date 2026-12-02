---
name: adapt-academic-deck-template
description: 将真实学术 PPT 迁移到任意目标 PPTX/POTX 模板，按母版和占位符动态选择版式，支持更换模板后重新适配，保留原生图表、表格、图片、备注和证据并逐页渲染验收。
---

# 学术 PPT 模板与格式适配

## 任务与输入

先读 /input/case.json、实际 task.md、output_contract 和 environment/resources.yaml。读取实际论文、图表、起始 PPTX、目标模板、页数/受众/时长及页脚规范。文件名与领域标签不是科学证据。脚本在 /skills/weekly-skill/scripts，中间文件 /app/work，交付 /app/output。预算每案例 64 次请求、900 秒，先完成全册可编辑初稿，再逐页检查和导出。

核心是内容与模板分离。模板 A、B 的画布、主题、母版、版式数和占位符 idx 可以完全不同，不能写死“第 2 个布局、idx=1、16:9、某校配色”。换模板须重新 inspect 和映射。以真实目标模板包为基础，保留其母版、版式、主题和背景资源。

## 适配流程

1. 盘点旧稿逐页主张、标题、正文、图号/引用、原生表格/图表、公式、备注和来源。核对论文主线与限制，不得为适应模板改数字、条件、比较方向、结论强弱或删图例。输入只有论文时，先依据实际论文建立内容稿：原生文本/表格/图表加真实论文图片与证据备注，再进入模板迁移；不能用模板示例文本充当科研内容。可用已有 deck.py make 创建内容稿，但 layout/placeholder 必须来自实际 inspect。
2. 盘点源和目标：

    python /skills/weekly-skill/scripts/template_switch.py inspect /input/starting.pptx --out /app/work/source-inventory.json
    python /skills/weekly-skill/scripts/template_switch.py inspect /input/template.pptx --out /app/work/template-inventory.json

3. 为每页选 cover/section/content/comparison/figure 角色。默认按真实 layout type 和标题/正文/图片占位符打分；复杂模板用 plan 的实际布局名或 part 精确指定，支持多个 master。检查目标占位符几何、标题区、版心和背景标识。缺匹配布局时用同一目标母版安全区域，记录偏差并调整 object_boxes，不能造一个不继承模板的新 master。
4. 执行迁移：

    python /skills/weekly-skill/scripts/template_switch.py switch /input/starting.pptx /input/template.pptx /app/output/deck.pptx --plan /app/work/adaptation-plan.json
    python /skills/weekly-skill/scripts/template_switch.py check /app/output/deck.pptx --template /input/template.pptx

接口见 [适配计划与示例](references/adaptation.md)。脚本动态选布局；标题重新绑定占位符；正文在目标版心等比迁移保留相对结构；图片不拉伸；原生表格、图表及工作簿、媒体关系、备注一起复制；清理旧字体/颜色覆盖以继承主题，保留强调、上下标与科学内容。deck.mapping.json 逐页列布局、母版、对象位置及警告。目标 master/layout/theme XML 必须保持字节一致。

5. 换模板从原始内容稿与新模板再运行，不把缩过的适配稿继续缩小。用同源分别输出 A/B，逐页对照标题、图号、数值、表格单元格、图表数据及备注。宽高比改变时初排可能留白或文字偏小：按新模板重分配容器，在 object_boxes 中设置对象相对坐标；允许时页内重排或拆分，固定页数则保持页数，不用整页截图。

## 字体、版式与兼容性

- 标题继承目标占位符字号；正文等比初排只作为起点，mapping 出现小字警告必须处理。按模板字号阶梯、段距和留白重排，长标题合理换行，正文先去冗余，不删事实。模板指定字号时用 title_pt/body_pt；混合字号以原生工具逐对象处理。
- 中文、拉丁与数学符号检查实际字体以及 theme 的 major/minor/eastAsia。目标中文字体不可用时用已安装字体替代并记录，换字体后全册重渲染。不能强行重染科研图中的数据颜色。
- 脚本保留原生图表、表格、group、公式 XML 与媒体。动画、插件、外部数据连接和非常规母版对象需实际演示软件复核；不声称验证了动态效果。复杂封面/多重占位符使用实际布局加原生局部编辑，不能交未检查的初排。
- Python 3.10+、lxml 4.9+；OOXML 迁移不依赖私人文件或网络。可选 deck.py 内容稿助手依赖 python-pptx 1.0.2。真实导出用预装 office renderer / LibreOffice / PowerPoint；缺软件时记录缺口并保留可用部分。

## 全册验收

先跑 check，确认页数、布局关系、画布越界、所有内部引用、图表/工作簿和模板指纹，再用真实办公软件：

    soffice -env:UserInstallation=file:///app/work/lo-profile --headless --convert-to pdf --outdir /app/output /app/output/deck.pptx
    pdftoppm -png -scale-to 1600 /app/output/deck.pdf /app/output/slide

按 resources.yaml 调整实际工具。不能用自行重画 PDF 冒充 PPT 渲染。查看每页包括最后一页：标题/正文/表格/图表字号、脚注、图例、页脚、页码、背景标识、文字溢出、裁切与字体回退；PDF 页数必须等于 PPTX。结构检查不证明视觉质量或科学正确性。

保存源稿和模板哈希、逐页主张/论文页图号定位、映射、偏差、字体替代、渲染器/版本及实际问题。按真实输出合同写 result.json，用 result.py inspect 及 result.py finish --draft /app/work/result-draft.json --artifact deck.pptx --artifact deck.pdf --artifact deck.mapping.json 检查常见结构。未知事实、材料缺失、运行失败分开记录，不虚构平台得分或人工确认。

示例只作合成测试，正式材料和评分来自平台。本目录完整源码链接在 GITHUB_URL.txt。
