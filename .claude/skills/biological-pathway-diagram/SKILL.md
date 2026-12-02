---
name: biological-pathway-diagram
description: 从真实生物机制材料生成或局部编辑可追溯的通路矢量图，适配线性、分支、反馈、多区室和不同命名体系，交付 SVG、真实 PDF/PNG 及逐实体逐边证据。
---

# 生物机制图与通路图

## 先读取实际任务

输入可能是论文 PDF、图注、表格、已有 SVG 或自然语言修改指令，不能把文件名、领域标签或这里的合成示例当成事实。Harbor 中先读 /input/case.json、实际 task.md、output_contract 和 environment/resources.yaml；材料路径以 case 指向为准。脚本在 /skills/weekly-skill/scripts；其他环境用本 Skill 所在目录。

保存 case_id、源版本/哈希、指定图号、语言、尺寸、DPI、图例及改动范围。中间文件用 /app/work，实际结果用 /app/output。预算每案例 64 次模型请求、900 秒；前半程先产出可编辑主图，后半程回读来源、真实渲染和完成输出合同。

## 适配与科学判断

1. 阅读机制段落和图注上下文，PDF 同时查文字与原页面。建立实体表：稳定 ID、原标签、gene/protein/complex/receptor/metabolite/cell/phenotype/family、物种、别名、状态、区室和页/段/图定位。基因与同名蛋白用不同 ID；不同物种、修饰状态和亚细胞位置不能自动合并。不要把家族补成具体成员。斜体遵循所给物种命名惯例；默认 gene 斜体，仅为可调整的绘图约定。
2. 逐条建立边表，记录源 ID、目标 ID、关系、直接性、不确定性和证据。activate 是有向箭头；inhibit 是 T 端；binding 是无箭头结合；association 是无向虚线；phosphorylate/ubiquitinate 是标 P/Ub 的有向修饰；recruit 与 transport 用带文字的箭头。推测或间接关系加虚线并保留条件。未给方向的关联不能升级成激活。
3. 从所给区室创建布局带，按实际胞外→膜→胞内→核内顺序排列；受体放在 kind: membrane 带。胞器并非都处于一条链上，按材料分带或明确设置 box。转运用同一实体的两个位置状态加 transport 边，不能画成两个无关蛋白相互激活。未知定位放 unlocalized，不猜位置。脚本将强连通分量压缩后排层，分支并行，反馈保留为反向绕行边；节点数量和长标签改变画布，不靠缩小字号硬塞。
4. 有数据时先对齐实体 ID、条件和数据行，记录字段、单位、范围和来源。仅有明确数值时才用 encoding，图内色标与节点填色共享计算。没有数据保持统一填色。显著性、边宽和节点面积只有来源明确才编码，不能自行装饰。对条件依赖或相互矛盾的证据分面表达，不能拼成一条伪确定机制。
5. 编辑原 SVG 时按原对象 ID 做局部改动，不重建整张图。查看原 XML、关系和图层；生成 edits，用 edit 模式修改特定文字或属性。涉及端点时同步调整该边、箭头端和标签；复杂变动可精确编辑原 SVG，但保留非目标节点和样式并记录差异。只有位图时可忠实重建并披露范围，不能声称保留原生对象。

## 可运行流程

Agent 将核实过的实体与关系写成 JSON，接口和合成示例见 [模型说明](references/model.md)。脚本不代替论文语义判断。

    python /skills/weekly-skill/scripts/pathway.py check /app/work/mechanism.json /app/work/model-check.json
    python /skills/weekly-skill/scripts/pathway.py build /app/work/mechanism.json /app/output
    python /skills/weekly-skill/scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300

按任务替换输出名称和 DPI。生成 figure.svg、model.json、geometry.json、evidence.json；SVG 保留稳定 ID、文字和来源属性。导出调用真实 Inkscape/CairoSVG/MuPDF，不得用假文件或改后缀代替。中文字体先查 fc-match 或系统字体，在模型写实际可用 font_family，渲染后检查字形；字体丢失时换已安装字体再导出，不能只看文件头。

    python /skills/weekly-skill/scripts/pathway.py edit /input/starting.svg /app/work/edits.json /app/output/figure.svg

Python 3.10+；核心建模和 SVG 编辑仅标准库。导出用预装 Inkscape，或 CairoSVG 2.7+，或 PyMuPDF 1.24+。缺软件时保留 SVG 并准确报告导出缺口。

## 验收与结果

- 对照实际材料逐项查实体数量/类型/别名/状态/定位；每条边的端点、方向、关系、条件、P/Ub；所有支路、反馈与图例；数据颜色与数值范围。来源定位到实际页/图/段，不能只写论文标题。
- 打开真实 PNG/PDF，检查中文/上下标、T 端、箭头、长标签、交叉边、受体穿膜位置、图例和色标。密集图按任务分面。路由或标签检查失败时调整分组/box/端口方位，不删除真实边。自动布局避免穿节点，但线与线是否歧义仍需视觉复查。
- 做一次局部标签修改并重新导出，检查非目标图元保留。保存版本、修改列表、逐对象来源和不确定性，不伪造人工确认或平台分数。
- 运行 /skills/weekly-skill/scripts/result.py inspect 查看原输出合同，按精确字段、嵌套及枚举写 /app/work/result-draft.json，再用 result.py finish --draft /app/work/result-draft.json --artifact figure.svg --artifact figure.pdf --artifact figure.png --artifact evidence.json 写 result.json。缺材料、科学上无法判断、工具失败分开记录；实际合同优先于示例。

示例是合成接口测试，不是正式题答案。本目录脚本/schema 同版本一起使用，公开来源见 GITHUB_URL.txt。
