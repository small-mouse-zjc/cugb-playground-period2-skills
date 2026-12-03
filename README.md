# 地大分站赛第二期 · Skill 作品

官方第二期公开页面列出 9 道题。[地大分站赛第二期](https://play.bohrium.com/station/cugb/p2)

2026-12-03 九题重做版的入口、题目分析和验证说明集中在 [九题重做记录](revision-nine-20261203/README.md)。

## 第四轮（p2 复做）作品

同一题池的第二遍实现，按"每个图元都能反算回源数据、每条几何都能自证"重写，
放在 [`drawing-ppt-r4/`](drawing-ppt-r4/)，与下面的第二期版本并存、不覆盖。

| 题号 | 题目 | 作品入口 |
| ---: | --- | --- |
| 01 | 科研示意图生成与编辑 | [`drawing-ppt-r4/01-editable-schematic/SKILL.md`](drawing-ppt-r4/01-editable-schematic/SKILL.md) |
| 02 | 科研数据图表生成与编辑 | [`drawing-ppt-r4/02-traceable-data-chart/SKILL.md`](drawing-ppt-r4/02-traceable-data-chart/SKILL.md) |
| 03 | 生物机制图与通路图 | [`drawing-ppt-r4/03-mechanism-pathway/SKILL.md`](drawing-ppt-r4/03-mechanism-pathway/SKILL.md) |
| 04 | 实验装置与技术路线图 | [`drawing-ppt-r4/04-apparatus-and-route/SKILL.md`](drawing-ppt-r4/04-apparatus-and-route/SKILL.md) |
| 05 | 图形摘要 | [`drawing-ppt-r4/05-graphical-abstract/SKILL.md`](drawing-ppt-r4/05-graphical-abstract/SKILL.md) |
| 06 | 论文转学术 PPT | [`drawing-ppt-r4/06-paper-to-deck/SKILL.md`](drawing-ppt-r4/06-paper-to-deck/SKILL.md) |
| 07 | 学术 PPT 生成与编辑 | [`drawing-ppt-r4/07-deck-generate-edit/SKILL.md`](drawing-ppt-r4/07-deck-generate-edit/SKILL.md) |
| 08 | 学术汇报内容组织 | [`drawing-ppt-r4/08-report-planning/SKILL.md`](drawing-ppt-r4/08-report-planning/SKILL.md) |
| 09 | 学术 PPT 模板与格式适配 | [`drawing-ppt-r4/09-template-format-fit/SKILL.md`](drawing-ppt-r4/09-template-format-fit/SKILL.md) |

> 以上 9 个入口是**当前最新版本**。每题目录内 `GITHUB_URL.txt` 指向的就是这一处。
> 仓库里另有两个历史位置，均不再更新：
> - [`drawing-ppt/`](drawing-ppt/) —— 第二期原始版本，已归档，仅保留可追溯性；
> - [`.claude/skills/`](.claude/skills/) —— 早期 Skill 运行态目录，供本地加载用。
>
> 提交、引用、复核一律以 `drawing-ppt-r4/` 为准。

## 逐题分析

[逐题输入、输出、评分细则、扣分点和离线验收](analysis.md)

## Skill 完整定义

| 题号 | 题目 | 作品入口 |
| ---: | --- | --- |
| 01 | 科研示意图生成与编辑 | [SKILL.md](.claude/skills/research-schematic/SKILL.md) |
| 02 | 科研数据图表生成与编辑 | [SKILL.md](.claude/skills/research-data-chart/SKILL.md) |
| 03 | 生物机制图与通路图 | [SKILL.md](.claude/skills/biological-pathway-diagram/SKILL.md) |
| 04 | 实验装置与技术路线图 | [SKILL.md](.claude/skills/apparatus-route-diagram/SKILL.md) |
| 05 | Graphical Abstract（图形摘要） | [SKILL.md](.claude/skills/graphical-abstract/SKILL.md) |
| 06 | 论文转学术 PPT | [SKILL.md](.claude/skills/paper-to-academic-deck/SKILL.md) |
| 07 | 学术 PPT 生成与编辑 | [SKILL.md](.claude/skills/edit-academic-deck/SKILL.md) |
| 08 | 学术汇报内容组织 | [SKILL.md](.claude/skills/academic-talk-structure/SKILL.md) |
| 09 | 学术 PPT 模板与格式适配 | [SKILL.md](.claude/skills/adapt-academic-deck-template/SKILL.md) |

## 校验与随后提交

[离线验证记录与复跑说明](verification.md) · [只读 API 与提交注意事项](playground-api.md)

每题目录可独立使用。单题归档根目录内直接保留 SKILL.md 与 GITHUB_URL.txt，同时保留脚本和引用资源。仓库级的报告与验证说明供复核。
