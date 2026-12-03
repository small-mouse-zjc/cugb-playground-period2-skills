---
name: paper-to-academic-deck
description: 把一篇论文（txt 或 PDF）转成可讲、可核验、可编辑的学术汇报 PPT。用于需要"一页一个主张、每页挂原文定位、带演讲备注、按模板落位、导出可放映"的组会/答辩/会议报告场景；输入论文路径与听众、时长、页数上限，输出 pptx、PDF、逐页 PNG、页级证据映射表与讲稿。
---

# 论文转学术 PPT

## 用途

输入一篇论文（文本或 PDF）与汇报约束，输出一份能直接放映的学术 PPT，并把"每页讲什么、证据在哪"写成可复核的表。

不做的事：不生成论文结论，不改写科学表述，不为缺失的数据补值，不替代作者的学术判断。

## 适用条件

- 有原文（`.txt` / `.md` / `.pdf`），且能用文字检索到章节标题与图表编号。
- 需要页数上限、听众与时长这类硬约束。
- 需要交付可编辑源文件（pptx）与渲染件（PDF/PNG），而不只是一段文案。

不适合：扫描件（无文字层）、加密 PDF、以图片为主的幻灯片式论文。

## 输入契约

`case.json`：

```json
{
  "case_id": "deck-demo-001",
  "paper": {"path": "paper.example.txt", "kind": "txt"},
  "title": "论文标题（可省略，省略时取文件名）",
  "audience": "课题组周会（同方向研究生 + 导师）",
  "minutes": 12,
  "max_slides": 15,
  "authors": "报告人：xxx",
  "affiliation": "单位：xxx",
  "template": "template.example.json"
}
```

`figures`（可选，逐图声明数据与出处）：`[{id, type: bar|line|flow, caption, locator, slide_hint, ...数据}]`。`bar/line` 给 `labels`/`x` 与 `series`，`flow` 给 `steps`；每张图必须带 `locator`（原文表/图/节），图只挂到同一大章节的页，不跨章硬塞。

模板 `template.json` 提供：画布尺寸、页边距、字号阶梯（title/subtitle/claim/bullet/note/page_no）、配色令牌、字体、页脚规则。渲染只认这些令牌，不在代码里写死字号。

## 调用

```bash
python scripts/deck.py --case examples/case.example.json --out preview
python scripts/selfcheck.py --root . --output preview
```

单独解析论文（定位与事实池）：

```bash
python scripts/paper.py examples/paper.example.txt /tmp/work
```

## 方法

1. **章节识别**：按 `Abstract / Introduction / Methods / Results / Discussion / Conclusion / References` 的中英文标题行切段；每段再切句，每句带 `§章节 ¶段号 S句号` 定位。
2. **主线骨架**：`路线图 → 问题缺口 → 做法 → 关键证据（多页）→ 结论 → 边界与下一步`。页序由贡献决定，不按论文段落顺序搬运；证据页按结果段落分组，每组一页，页数取 `max_slides` 的七成左右。
3. **配图**：从 `figures` 声明绘制柱图/折线/流程图，或取 PDF 内嵌位图；图按原图比例 contain 进右栏，图注写 locator。单页要点不足三条时，从同章事实池补齐并带定位，避免半页留白。
4. **页级主张**：每页一个 claim（≤46 字），逐分句合并到出现数值为止，避免把关键数字切掉；claim 必须挂 locator。
5. **证据与数字**：页面上的数字只在 claim 与支撑句里出现，且必须能在原文事实池中找到；找不到进 `unsupported_numbers` 并降级为 partial。
6. **讲稿分离**：备注写【讲法】【追问】【过渡】，不复述页面文字；自检用字符集 Jaccard < 0.55 卡住"备注等于正文"。
7. **模板落位**：所有元素按模板令牌与页边距计算坐标；文本先按字体实测宽度换行，超框降一档字号，仍超则截断并写 warning。
8. **导出**：LibreOffice → PowerPoint COM → matplotlib 复核图三级降级；前两者为真渲染，第三者标注 `review_only`，不冒充 Office 输出。

## 输出

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑源文件；文字都在文本框里，化学式为真下标 |
| `deck.pdf` / `slide_NN.png` | 渲染件，页面比例 16:9 |
| `assets/fig_*.png` | 页内配图（按 `figures` 声明绘制，数据与 locator 一一对应） |
| `slide_map.csv` | 页号、布局、主张、locator、图表编号、本页数字、证据状态、告警 |
| `notes.md` | 逐页讲稿 |
| `export_check.md` | 渲染引擎、字体、页数、讲稿重合度、版面告警 |
| `result.json` | `case_id`、status、outputs、slides、sources、checks、uncertainty、changes |

## 异常处理

| 现象 | 处置 |
|-|-|
| 无 Methods 段 | 跳过方法页，页序里记一条 `changes`，不虚构方法 |
| 结果段无数值句 | 证据页只放定性主张，`numbers` 为空，底带改为"下一页"过渡条 |
| 图表编号只在正文出现、PDF 无内嵌图 | `figure` 记编号，不插图；证据状态仍为 mapped（文字可回溯） |
| 数字无法回溯 | 进 `unsupported_numbers`，status 降为 partial，不悄悄改数 |
| 未检出局限表述 | 局限页写明"未检出"，不代写 |
| 无 LibreOffice/PowerPoint | 输出 matplotlib 复核图并标 `review_only`，status 记 partial |
| 文本超出文本框 | 先降一档字号，最多降两档；仍超则截断并写 warning |
| 页数超上限 | 优先压缩证据页数量，保留问题/方法/结论/边界 |
| `figures` 缺数据 | 跳过该图并记 `figures.skipped`，页面退回纯文字，不补造数据 |
| 图与页章节不符 | 只在同一 `§N` 章节内挂图，否则留空不用 |

## 限制

- 叙事骨架按章节标题与句式线索推断；章节标题不规范（全篇一段、无小标题）时主线质量下降，需人工指定页序。
- 不从矢量图里读数据；PDF 内嵌位图可提取，矢量图只保留编号引用。
- 模板令牌覆盖版式但不接管母版主题；若单位模板有强约束（如必须用母版占位符），需把 starter deck 的坐标抄进模板令牌。

## 自查

`selfcheck.py` 覆盖 27 项：输出齐备、pptx 可打开、页数区间、每页 claim 与来源、首页末页结构、数字回溯、讲稿重合度、备注覆盖率、slide_map 与页数一致、PDF 页数一致、PNG 数量、字体回退声明、版面告警、claim 长度、来源条数。
