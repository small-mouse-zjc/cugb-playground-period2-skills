# 第二期：科研绘图与学术 PPT（地大分站赛 11.30–12.06）

> ⚠️ **本目录是第二期原始版本，已归档不再更新。**
> 最新一轮（第四轮 p2 复做）的作品在 [`../drawing-ppt-r4/`](../drawing-ppt-r4/)，
> 该版本重做了布局引擎：组框面板化、标签贴目标端、侧车道化走线，压框与标签重叠均为 0。
> 若你是从某个 SKILL.md 里的链接点进来的，请改看 r4 对应目录。

本目录是第二期九个赛题的参赛作品，每题一个子目录，各自独立可加载、可运行、可复核。

| # | 赛题 | 目录 |
|-|-|-|
| 1 | 科研示意图生成与编辑 | `01-editable-schematic/` |
| 2 | 科研数据图表生成与编辑 | `02-source-value-chart/` |
| 3 | 生物机制图与通路图 | `03-pathway-mechanism/` |
| 4 | 实验装置与技术路线图 | `04-apparatus-route/` |
| 5 | Graphical Abstract | `05-graphical-abstract/` |
| 6 | 论文转学术 PPT | `06-paper-to-deck/` |
| 7 | 学术 PPT 生成与编辑 | `07-deck-generate-edit/` |
| 8 | 学术汇报内容组织 | `08-report-planning/` |
| 9 | 学术 PPT 模板与格式适配 | `09-...` |

每个子目录的入口是 `SKILL.md`，说明与复现步骤见 `README.md`，最小示例在 `examples/`，一次真实运行的产物在 `preview/`。

## 提交包规范（本期实测）

平台预检只接受 UTF-8 文本资源（`.md .py .json .yaml .txt .csv`）。包内若带 `.png .pdf .pptx .svg .jsonl` 等文件，会在预检阶段被判 `unsupported Skill resource`，**不进入沙箱、不出分**（不扣提交次数）。

因此本仓库各题的 `dist/pkg`（提交包）只保留文本资源，预览图、PDF、PPTX、中间图一律在运行时生成到输出目录，不入包。复现时先跑 `scripts/` 下的入口脚本，再检查 `preview/` 产物。