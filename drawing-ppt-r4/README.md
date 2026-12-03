# 第四轮（p2 复做）· 科研绘图类 Skill

同一题池（[地大分站赛第二期](https://play.bohrium.com/station/cugb/p2)）的第二遍实现。
与 `drawing-ppt/` 下的第二期版本并存，互不覆盖：那一版按"先把图画出来"的思路做，
这一版按"**每个图元都能反算回源数据、每条几何都能自证**"重写。

| # | 赛题 | 目录 | 这一版的关键改动 |
| -: | --- | --- | --- |
| 01 | 科研示意图生成与编辑 | [`01-editable-schematic/`](01-editable-schematic/) | 六类关系双编码（**绿=促进 / 红=阻断**，形状也跟着变）；图例由模型反推，结构上不可能多一项；布局先占位再摆节点；新增"文字压框"硬判据 |
| 02 | 科研数据图表生成与编辑 | [`02-traceable-data-chart/`](02-traceable-data-chart/) | 图元带 `文件#T1R3/C2` 单元格定位；**反算**（像素→数值，容差 0.4% 量程）与**对账**（回表重读）双检；双纵轴与对数色阶自动判定并写明 |
| 03 | 生物机制图与通路图 | [`03-mechanism-pathway/`](03-mechanism-pathway/) | 通路按「上游→下游」分层；抑制边平头、激活边箭头，与 01 同一套关系语法 |
| 04 | 实验装置与技术路线图 | [`04-apparatus-and-route/`](04-apparatus-and-route/) | 装置面板 + 步骤流程 + 技术路线三合一；信号线按来源分侧不交叉；介质标签统一写法 |
| 05 | 图形摘要 | [`05-graphical-abstract/`](05-graphical-abstract/) | 一页四要素面板；结果用前/后对照竖柱（各自标尺、柱顶带单位）；行首禁则 |
| 06 | 论文转学术 PPT | [`06-paper-to-deck/`](06-paper-to-deck/) | 论文结构 → 叙事骨架 → 逐页映射，主张与证据分栏 |
| 07 | 学术 PPT 生成与编辑 | [`07-deck-generate-edit/`](07-deck-generate-edit/) | 以 deck 模型为源件：改文字/换版式/换版本都落在模型上，产物可回滚、可 diff |
| 08 | 学术汇报内容组织 | [`08-report-planning/`](08-report-planning/) | 按听众与时长裁剪：先定时长预算，再分配论点与证据，超时自动降级 |
| 09 | 学术 PPT 模板与格式适配 | [`09-template-format-fit/`](09-template-format-fit/) | 读母版（主题字体/占位符/页码域）反向适配，不覆盖原模板样式 |

## 怎么用

每个目录的入口都是 `SKILL.md`（YAML frontmatter 里写明 `name` 与适用条件），
`README.md` 是给人看的：三个关键设计、踩过的坑、已知边界。

```
cd 01-editable-schematic
python scripts/run.py --input examples/example-input --out /tmp/out --work /tmp/work
python scripts/selfcheck.py        # 打包自检：配额、凭证、绝对路径、示例三条硬指标
```

## 两条纪律

1. **不作假**：抽不到的关系、认不出的列、退化的图形，一律写进 `uncertainties`，不猜、不补。
2. **三渲染同源**：SVG / PDF / PNG 共用一份算死的几何，任何一个文件里"字压框"都算不合格
   （`overlap_text_conflicts` 必须为 0）。
