# 第四轮（p2 复做）· 科研绘图类 Skill

同一题池（[地大分站赛第二期](https://play.bohrium.com/station/cugb/p2)）的第二遍实现。
与 `drawing-ppt/` 下的第二期版本并存，互不覆盖：那一版按"先把图画出来"的思路做，
这一版按"**每个图元都能反算回源数据、每条几何都能自证**"重写。

| # | 赛题 | 目录 | 这一版的关键改动 |
| -: | --- | --- | --- |
| 01 | 科研示意图生成与编辑 | [`01-editable-schematic/`](01-editable-schematic/) | 六类关系双编码（**绿=促进 / 红=阻断**，形状也跟着变）；图例由模型反推，结构上不可能多一项；布局先占位再摆节点；新增"文字压框"硬判据 |
| 02 | 科研数据图表生成与编辑 | [`02-traceable-data-chart/`](02-traceable-data-chart/) | 图元带 `文件#T1R3/C2` 单元格定位；**反算**（像素→数值，容差 0.4% 量程）与**对账**（回表重读）双检；双纵轴与对数色阶自动判定并写明 |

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
