---
name: apparatus-route-diagram
description: 从设备与方法材料生成或局部编辑端口准确的装置图、步骤图和技术路线，适配物料/信号/能量流、分支回流及多阶段依赖，交付可编辑 SVG 和真实导出。
---

# 实验装置与技术路线图

## 输入与范围

先读取 /input/case.json、实际 task.md、output_contract 和 environment/resources.yaml。从真实方法原文、设备清单、原图与数据取事实；不根据领域标签补造装置/工艺。记录 case_id、源哈希/版本、图号、语言、版面、DPI、起始稿及允许改动。脚本在 /skills/weekly-skill/scripts；中间文件 /app/work，交付 /app/output。每案例 64 次请求、900 秒，先保存主图，再校验与渲染。

表达已经给出的实验连接和步骤，不设计新实验，不代替实验可行性判断。根据题目选择装置图、步骤图、技术路线或组合图，不能每次强加三个面板。

## 从材料建立两种结构

1. **设备与端口网络**：逐设备记录稳定 ID、原名称、数量、部件类型、来源。实际接口记录 port ID、输入/输出/双向/未说明、介质、图面方位。重复泵和采样口用不同 ID。连接记录设备+端口、物料/信号/控制/能量、介质、流向、条件和来源。只按原文/图创建管线，空间相邻不代表连接。未给接口编号时可用局部绘图 ID，但注明它是绘图标识，不能冒充硬件编号。
2. **步骤与依赖网络**：每步记录原编号、输入、操作、输出、条件、设备与来源；depends_on 表示实际先后或依赖，不能把左右位置当依赖。并行支路保持并行，汇合保留多个上游条件。原文明示循环时写入带继续/终止条件的 loops。技术路线按阶段目标和输入输出组织，不能把装置连线直接复制成路线。
3. 对照两表：步骤引用的设备必须存在；温度、流率、时间、尺寸、比例、单位逐一回查。未给参数省略并记录缺口。设备内流路、总管与分支、回流/旁路、废料出口只有证据支持才画。无尺寸依据时图注写“示意，非比例”。

## 绘图与适配

见 [模型说明与合成示例](references/model.md)。Agent 将核实后的材料写为 JSON，脚本校验端口方向/介质、设备引用、步骤依赖及循环条件，自动布局不同数量的设备和阶段。容器、泵、一般设备和决策节点有不同图形，线型/颜色由同一语义表生成图例；细部构造应按原图补绘，不能把通用图元冒充实物结构。

    python /skills/weekly-skill/scripts/apparatus.py check /app/work/apparatus.json /app/work/model-check.json
    python /skills/weekly-skill/scripts/apparatus.py build /app/work/apparatus.json /app/output
    python /skills/weekly-skill/scripts/vector.py /app/output/figure.svg --render-to /app/output/figure --dpi 300

按实际合同替换名称和 DPI。产出稳定 ID 的分层 figure.svg、model.json、端点路由 geometry.json、逐对象/连接 evidence.json。路由从指定端口出发，正交避开设备。太密时调整分组、节点 box、端口 side/fraction，或按任务分面；不要删真实管线或用不可读小字解决。

已有 SVG 要保留：读取对象 ID，创建 edits，运行 apparatus.py edit 原图.svg edits.json 新图.svg。编辑器用文字/哈希前置条件防错，输出变化清单。连线修改同步箭头和标签。复杂局部构造可精准编辑原文件，保持非目标对象和科学内容并验证差异。只有位图的原稿可重建但须披露，不能声称直接编辑了原生对象。

## 验收与结果

- 从每个入口沿全部证实的分支走到终点，核对端口、方向、介质、分流/合流/回流和信号终点。端口不合法先回查材料，不改方向迎合脚本。
- 按原编号和依赖回读步骤，确认并行、循环条件和阶段交付。材料连接与流程依赖用清晰面板/图例区分。
- 打开真实 PNG/PDF，看端口、箭头、交叉线、中文/上下标、长参数、图例。交叉但不连接的管线用跳线或明显断口，实际连接用连接点。脚本避开设备，但线与线歧义必须视觉复查。
- 核对 PNG 像素/DPI、PDF 尺寸/字体、SVG 可编辑文字和图层。真实导出用 Inkscape/CairoSVG/MuPDF。Python 3.10+ 核心只需标准库；先查预装工具，中文用实际字体。导出失败保留可用源件并明确缺项。
- 按原 output_contract 写 result.json、case_id、来源、改动、状态和不确定性。使用 result.py inspect 与 result.py finish --draft /app/work/result-draft.json --artifact figure.svg --artifact figure.pdf --artifact figure.png --artifact evidence.json 校验常见合同约束。脚本路径为本 Skill scripts 目录，自动检查不替代科学回查。

合成例说明调用，不是正式答案；平台案例、对照和分数由平台产生。复用时完整复制本目录，版本来源见 GITHUB_URL.txt。
