# 论文转学术 PPT（paper-to-academic-deck）

把论文变成能讲、能查、能改的汇报稿。

- SKILL.md：输入输出契约、方法与异常处理
- scripts/paper.py：章节/句子/图表引用/PDF 位图解析
- scripts/deck.py：主线骨架、页级主张、证据映射、pptx 生成
- scripts/render.py：LibreOffice → PowerPoint → matplotlib 三级导出
- scripts/selfcheck.py：27 项结构自检
- examples/：示例论文（自造，非真实文献）与示例输入
- preview/：示例产物（9 页），仅用于说明接口

## 快速开始

python scripts/deck.py --case examples/case.example.json --out preview
python scripts/selfcheck.py --root . --output preview

## 依赖

python-pptx、Pillow、PyMuPDF；真渲染需要 LibreOffice 或 Windows PowerPoint（pywin32）。

## 输出

deck.pptx（可编辑）、deck.pdf、slide_NN.png、slide_map.csv（页级证据）、notes.md（讲稿）、export_check.md（渲染与版面检查）、result.json（结构化结果）。
