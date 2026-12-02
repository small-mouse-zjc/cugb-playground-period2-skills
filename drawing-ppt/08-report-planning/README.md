# 08 · 学术汇报内容组织（听众与时长驱动的页级规划）

题号 `challenge-20870c35`。方向只取一个：**按听众与时长组织讲述结构，并保留页级证据映射与问答准备**——不套模板、不做美化，解决"哪些内容上页、按什么顺序讲、每页留一句什么话、被追问时拿哪一页回答"。

## 目录

```
SKILL.md                      技能说明、七步法与校验口径
README.md                     本文件
GITHUB_URL.txt                公开地址
environment/resources.yaml    运行依赖
scripts/plan.py               主程序：切段、建池、配页、选句、写口径、算时间、出 deck
scripts/paper.py              论文/PDF 解析（章节、句子、图、数值事实池）
scripts/render.py             pptx → PDF → PNG，三级降级
scripts/selfcheck.py          质量门（51 项）
examples/paper.example.txt    示例论文（全文，标注为示例）
examples/case.example.json    汇报设定：答辩评审 / 12 分钟 / 12 页上限
examples/plan.example.json    页级金标准：12 页的主张、定位与图形声明
preview/                      一次真实运行的产物
```

## 复现

```bash
cd scripts
# 自动规划（默认）：跑一遍就能得到可讲的一份稿
python plan.py --paper ../examples/paper.example.txt --case ../examples/case.example.json --out ../preview
# 按页级金标准重放：每页主张、定位、图形都已核对，用于复核与对照
python plan.py --paper ../examples/paper.example.txt --case ../examples/case.example.json --out ../preview \
  --plan ../examples/plan.example.json
python selfcheck.py
```

## 一次运行的结果

12 页、720 秒（与 12 分钟设定偏差 0）、4 条问答、0 个问题；每页都有图形表达（反
应示意、制备流程、表征矩阵、三组对比柱图、衰减横条、边界表、表面化学表），自检 51 项
全部通过。

| 页 | 类型 | 一句话 | 图 | 秒 |
|-|-|-|-|-|
| 1 | 封面 | 题目、场合、时长 | — | 35 |
| 2 | 一页看清 | 问题、做法、证据、结论各一句 | — | 65 |
| 3 | 问题 | 高碳势下 Ni 积碳失活 | 主反应＋两条副反应 | 70 |
| 4 | 方法 · 1 | 两次浸渍的顺序决定界面 | 四步制备流程 | 65 |
| 5 | 方法 · 2 | 五类表征各回答一个问题 | 表征矩阵 | 60 |
| 6 | 结果 · 1 | 转化率 71.2% 与 78.5% | 双柱对比 | 70 |
| 7 | 结果 · 2 | 50 h 衰减小于 3% 对 18.4% | 横向对比条 | 80 |
| 8 | 结果 · 3 | 积碳 2.1 对 6.4 wt% | 双柱对比 | 70 |
| 9 | 结果 · 4 | 粒径 4.8 对 11.2 nm | 双柱对比 | 65 |
| 10 | 结果 · 5 | Ce3+ 32%，氧空位循环 | 表面化学表 | 65 |
| 11 | 边界 | 常压、单一负载量 | 边界表 | 50 |
| 12 | 结论 | 回到四格收口 | — | 60 |

## 与 06/07 的分工

06 从论文生成整份版式化 deck；07 改已有稿的页面。本题不重建版式，先把"讲什么、讲多久、凭什么"定下来，再落成可编辑稿，并把每页的论断钉到 `§章节 ¶段 S句`。
