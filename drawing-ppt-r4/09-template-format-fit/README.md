# deck-template-fit · 学术 PPT 模板与格式适配

把一份论文和一份 `.pptx` 模板，装配成一册**真正继承母版与版式**的可编辑汇报，
并交出能逐页复核的证据：页级映射、图号绑定、版式继承率、导出核对、自查清单。

判断交付是否成立只看三条：模板是否被真实套用（母版/版式/占位符继承可查）、
页内内容与源材料是否对得上、整册能否被他人按记录复跑。

## 目录

```
SKILL.md                       技能说明（平台加载入口）
README.md                      本文件：用法、契约、方法、限制
environment/resources.yaml     运行环境与依赖声明
scripts/
  fit.py                       主流程：探模板 → 读材料 → 装配 → 图 → 校验导出
  probe.py                     模板探针：母版/版式/占位符结构、角色分类、继承核对
  paper.py                     源材料解析：标题/章节/句子/图注/数值
  geom.py                      版式几何：版心、字号阶梯、容量估算、断行、等比适配
  theme.py                     主题继承：写入 +mn-lt/+mj-lt 与 schemeClr
  export.py                    pptx → PDF → PNG，并核对页数/覆盖率/字体/图片
  selfcheck.py                 交付自检（51 项）
  make_demo.py                 生成可复现示例：模板、源材料、四张结果图
examples/
  case.example.json            最小调用示例（示意输入）
  template_spec.example.json   模板准备规范与交付前核对清单
GITHUB_URL.txt                 公开作品链接
```

示例里的 `template.pptx`、`paper.txt`、`figures/` 都在运行时生成，不进包——
包里只有 UTF-8 文本，任何人一条命令即可复跑出与 README 一致的结果。

## 快速开始

```bash
# 1 生成示例资产（模板 / 材料 / 四张图）
python scripts/make_demo.py --outdir examples/demo

# 2 跑主流程
python scripts/fit.py --case examples/case.example.json --out /tmp/out

# 3 自查
python scripts/selfcheck.py --out /tmp/out
```

平台运行时无需示例：

```bash
python scripts/fit.py --case /input/case.json --out /app/output
```

## 输入契约

`case.json`：

| 字段 | 必需 | 说明 |
|-|-|-|
| `template` | 是 | 模板 pptx；相对路径按 case 文件目录解析 |
| `source` | 是 | `.txt` `.md` 或 `.pdf`；PDF 直接读文字层，不依赖预抽取答案 |
| `case_id` | 否 | 原样回写进结果 |
| `figures_dir` | 否 | 图目录，文件名 `Fig1.png` 与图号同名 |
| `audience` `occasion` `author` | 否 | 封面副标题三段 |
| `minutes` `max_slides` | 否 | 时长预算与页数上限（默认 14） |
| `footer` `page_number` | 否 | 页脚文字、是否排页码（封面一律不排） |

命令行可覆盖：`--template` `--source` `--max-slides` `--no-export`。

## 输出

| 文件 | 说明 |
|-|-|
| `deck.pptx` | 可编辑演示；每页 `add_slide(版式)` 生成 |
| `deck.pdf` `preview/slide_NN.png` | 导出件与逐页位图（170 dpi） |
| `result.json` | 主结果：页级结构、模板绑定、主题、一致性、渲染核对、限制 |
| `page_map.csv` | 页号/角色/版式/主张/字号/图号/定位 |
| `fig_ref.csv` | 图号/页码/图注/原始像素/落位尺寸/缩放比/是否留白 |
| `template_probe.json` | 母版、版式、占位符的原始结构与角色映射 |
| `figure_src/FigN.png` | 源为 PDF 时抽出的文献原图（仅供复核，非交付件） |
| `changes.jsonl` | 本次改动逐条 |

## 五个关键实现

**1 真继承，不是贴图。** 每页由 `prs.slides.add_slide(layout)` 生成，标题与正文写进版式占位符，
不新建文本框；`binding` 逐页给出"占位符落在版式上的比例"与"位置是否继承版式"，
示例中两项都是 1.0。模板缺某角色版式时按回退表退让并记录原因，不硬造一个同名版式。

**2 主题驱动字体与颜色，中西分工。** 主题里西文与数字用 Times New Roman
（`+mj-lt / +mn-lt`），中文标题用黑体（`+mj-ea`）、中文正文用微软雅黑（`+mn-ea`），
文本 run 一律引用主题（`+mn-lt / +mn-ea`），颜色写 `schemeClr`。换主题或换机器时整册
跟着变，导出不会因为字体名不存在而回退。项目符号显式给 `a:buFont`，避免继承版式的
Arial 圆点。示例导出后 PDF 字体表只有 `TimesNewRomanPSMT`、`SimHei`、`MicrosoftYaHei` 三族。

**3 字号阶梯，放不下先裁句。** 标题 32/28/24/20，正文 22/20/18/16/14/12，页脚图注 12/11/10。
标题全册统一一个字号（取所有页都能放下的最大值），正文同页统一一个字号，
避免一页之内字号跳阶。超出版心时先按句读裁尾段，再降一档，最低 12pt，并记录裁掉多少字。

**4 图表等比、图号闭合、引用文献原图。** 图片按容器 `contain` 缩放，宽高同比例，
绝不各自拉伸；记录原始像素、落位尺寸、缩放比与是否留白。图注写
`图 N　原图注（源：Fig.N）`，`图 N` 与源材料 `Fig.N` 的段落绑定，正文引用与绑定表
双向闭合，悬空编号直接判失败。源材料是 PDF 且未提供图片目录时，直接从 PDF 抽嵌入位图
（`paper.extract_figures`），按出现顺序命名 `Fig1.png…`，即引用文献里的原图。

**5 页脚页码走占位符并且可查。** 页码用 `a:fld type="slidenum"` 域，不是写死数字；
克隆母版占位符时清掉占位符自带的示例域，封面因此不会冒出页码；导出后核对右下角
区域渲染出的数字与页序一致，结果写进 `render.page_numbers`；
版式没有页脚/页码占位符时，从母版克隆同一占位符的 XML 到本页，位置继续由母版决定，
`binding` 里记录来源。封面不排页码。

## 示例结果（示意）

`make_demo.py` 生成 10 页：封面、提纲、摘要、引言、方法、四张结果图、结论。

| 页 | 角色 | 版式 | 主张 |
|-|-|-|-|
| 1 | 封面 | Title Slide | 甲烷二氧化碳干重整镍基催化剂的抗积碳改性 |
| 2 | 提纲 | Title and Content | 汇报提纲 |
| 3 | 正文 | Title and Content | 反应后积碳量由 6.4 wt% 降至 2.1 wt% |
| 4 | 正文 | Title and Content | 干重整反应为强吸热过程 |
| 5 | 正文 | Title and Content | 前驱体经 110 ℃ 干燥 12 小时 |
| 6 | 图 1 | Title and Content | 改性催化剂在 750 ℃ 下甲烷转化率为 71.2% |
| 7 | 图 2 | Title and Content | 50 小时连续运行中，改性催化剂活性衰减低于 3.0% |
| 8 | 图 3 | Title and Content | 改性催化剂反应后镍晶粒尺寸为 4.8 nm |
| 9 | 图 4 | Title and Content | 氮气吸附测试显示改性催化剂比表面积为 168 m2/g |
| 10 | 结论 | Title and Content | 结论与边界 |

一次实跑的数据（本机 PowerPoint 导出，200 dpi 页图）：

| 指标 | 值 |
|-|-|
| 页数 | 10 |
| 版式数 | 3（封面 / 正文 / 结论） |
| 占位符落在版式上 | 10/10 页为 1.0 |
| 标题位置离散 | 0.0 pt |
| 字号集合 | 32 / 22 / 16 / 12 / 10 |
| 图号绑定 | 1–4 连续，正文引用闭合，无悬空 |
| 图片长宽比误差 | < 1% |
| PDF 与 pptx 页数 | 10 / 10 |
| 导出一致性 | 文字覆盖率 1.0，字体表含 MicrosoftYaHei，无替换 |
| 字体表 | TimesNewRomanPSMT / SimHei / MicrosoftYaHei（无 Arial） |
| 页码 | 2–10 页为 slidenum 域，封面无页码，导出页序一致 |
| 自检 | 51/51 通过 |

以上数字来自示例跑批，**是示例输出，不是平台正式案例的评分**。示意输入见
`examples/case.example.json`，示意材料由 `make_demo.py` 现场写出。

## 模板准备规范

`examples/template_spec.example.json` 是交付前的核对清单，要点：

- 幅面 16:9；改幅面必须同步缩放母版与各版式的占位符，否则版心只占左半边。
- 母版至少给 title、body；页脚与页码可选，缺失时由 Skill 从母版克隆。
- 主题西文用 Times New Roman，中文标题 `majorFont/ea` 给黑体、正文 `minorFont/ea` 给微软雅黑。
- 版式至少覆盖封面、正文；图表、目录、结论缺失可以回退，但要接受回退记录。
- 主题的 fontScheme 必须给中文 `ea` 与西文 `latin` 都赋值；clrScheme 至少 accent1、accent2、tx1、tx2。
- 纯图片背景的 pptx 不算模板，本 Skill 会直接报失败，不产出假模板件。

## 复现

```bash
python scripts/make_demo.py --outdir examples/demo
python scripts/fit.py --case examples/case.example.json --out /tmp/out
python scripts/selfcheck.py --out /tmp/out --json /tmp/out/selfcheck.json
```

三次重复跑，页数、图号绑定、字号集合、一致性结论应完全一致；PDF 字体表与文字覆盖率可能有
±0.01 的浮动，出现在 `render.verify` 里。

## 限制

- 只保证版式与证据层面正确，不判断科学结论，也不替作者改写学术判断。
- 导出依赖 LibreOffice 或本机 PowerPoint；都没有时 `status=partial`，只交 pptx，并在 `limits` 说明。
- 扫描版 PDF 无文字层时直接报缺材料，不做 OCR 猜测。
- 不自动翻译、不替换术语、不补造数据。
- 模板幅面与版式非常规（如竖版、超宽）时，版心与字号要人工复核一次。

## 维护

- 改字号阶梯：`scripts/geom.py` 的 `LADDER_TITLE / LADDER_BODY / LADDER_FOOT`。
- 改版式回退顺序：`scripts/probe.py` 的 `FALLBACK`。
- 改导出引擎顺序：`scripts/export.py` 的 `export_all`。
- 改自查项：`scripts/selfcheck.py` 的 `check`，加项时同步 README 的检查项数量。
