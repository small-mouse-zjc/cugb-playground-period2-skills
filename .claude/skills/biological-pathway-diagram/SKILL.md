---
name: biological-pathway-diagram
description: 将正常细胞信号、代谢和表型材料转为可核对、可编辑的机制图。适用于基因与蛋白消歧、区室和反馈、来源数据编码，以及已有 SVG 的定点修改。
---

# 生物机制图与通路图

先读实际 `/input/case.json`、任务说明和材料。摘出指定图号、语言、任务模式、输出尺寸和 `output_contract` 的全部原字段。PDF 同时读图注和原页面，查看跨页段落及箭头端点。把临时文件放在 `/app/work`，成品放在 `/app/output`。先完成核心图和它的证据表，再处理局部布局和导出，给真实渲染与最终合同留出时间。

## 确定图的科学含义

1. 给每个实体分配稳定 ID。表里保存原文名、显示名、物种、亚细胞位置、分子状态和原文定位。按材料区分基因、蛋白、家族、复合物和表型。同名基因和蛋白、不同物种以及修饰前后状态分别赋予 ID。类型或位置缺失时保留未知项。基因样式按目标物种和出版约定设置。
2. 把每条关系写成端点、动作、方向、条件、证据和直接性。顺着原句主语和受体确认方向，回看图注中的实验条件。抑制使用平头，结合无箭头，相关使用无箭头虚线，转运用同一实体的两个位置状态。修饰、募集和转录各自记录。明确的间接作用或推测用虚线并保留限定词。同一机制在不同条件下出现相反作用时，先检查是否要分面。
3. 根据实际证据选择图的骨架。有多个区室时按实际位置设置区室带，跨膜受体置于膜带，表型放到独立输出区。单区室使用读取顺序清楚的因果链。用稳定端口和独立绕线承载反馈。分支保留实际端点，交叉处以间断显示非连接。过密时按条件或问答拆成带共用图例的多幅，保留跨面板引用。
4. 科学量按实体状态、条件、字段、单位和行列对齐。默认白底。只有明确数据才启用色标，用同一插值规则画点和图例。其他编码要逐项说明映射，并保留原值。逐实体和逐边读取原文进行语义复核，自动引文核对只检查来源定位与文字是否匹配。

## 从材料到图稿

从 Skill 根目录调用。先索引本题真正用到的材料，`--file` 可以重复。索引可用于材料页和表格单元定位。构建已核实的模型 `/app/work/mechanism.json`，格式及最小合成示例见 [模型接口](references/model.md)。

```sh
python scripts/source_index.py --root /input --file materials/source.pdf --out /app/work/sources.json
python scripts/pathway.py check /app/work/mechanism.json /app/work/model-check.json --sources /app/work/sources.json
python scripts/pathway.py build /app/work/mechanism.json /app/output --sources /app/work/sources.json --export --dpi 300
```

建模与 SVG 编辑需要 Python 3.10+。PDF 文本提取使用 PyMuPDF，也可用平台提供的 PDF 工具核对原页并保存摘录及原页定位。真实导出优先用 Inkscape，其次 CairoSVG 或 PyMuPDF。换用平台已有 CJK 字体，打开缩放后的 PNG 检查字形、长标签、箭头、脚注和图例。导出失败时保留 SVG，记录失败的格式，修复后单独执行 `python scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300`。

## 编辑与提交结果

对已有源文件先识别对象 ID、图层和需保持的元素。SVG 指定对象和编辑前值，运行 `python scripts/pathway.py edit 原图.svg edits.json /app/output/figure.svg`。涉及端点时核对整条边，包括末端符号和标签。输出原图与结果的差异记录，并重新导出。位图输入可按任务重建可编辑图，记录实际可保留的范围。

复核实体、区室、边的方向、条件、图例和数值刻度与原文一致。检查模型计数、布局检查、SVG 可编辑文字、实渲染 PDF/PNG、物理尺寸与 DPI。将实际产物、版本、证据、未解决项和状态放进合同要求的字段。运行 `python scripts/result.py inspect` 读取原合同，按其字段和枚举写好草稿，再用 `python scripts/result.py finish --draft /app/work/result-draft.json --artifact figure.svg --artifact figure.pdf --artifact figure.png` 完成结构校验。实际合同和文件名优先。材料缺失、语义无法确定与工具错误各自记录。
