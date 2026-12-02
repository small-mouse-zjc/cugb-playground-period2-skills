---
name: deck-template-fit
description: 把论文或研究材料套进指定的学术 PPT 模板：识别母版/版式/占位符并真实继承，按版心与字号阶梯装配页面，图表等比适配并绑定图号引用，整册统一页脚页码与字号层级，导出 PDF/PNG 并与 pptx 逐页核对，输出可编辑演示文件、页级证据映射与一致性报告。适用于已有 pptx 模板、需要交付可直接上台且可复核的学术汇报的场合。
---

# deck-template-fit：论文套进指定模板

输入一份模板、一份源材料（含可选图表），产出一册真正继承模板母版与版式的可编辑演示，
以及能逐页复核的证据映射。核心不是"生成幻灯片"，而是"套用模板并证明套用了"。

## 什么时候用

- 手上有一份 `.pptx` 模板（带母版、版式、占位符），要把论文做成合规汇报。
- 已有一份稿子，但母版没继承、页码时有时无、图表被拉变形、图号与正文对不上、页页字号不一样。
- 需要交付"能讲、能改、能查"的三件套：pptx、导出件、逐页来源。

不适用：只要一张图（用绘图类 Skill）；没有模板、只按主题从零排版（用内容组织类 Skill）。
纯图片背景的"模板"不算模板——没有母版与版式，无法继承，本 Skill 会直接报失败而不是假装套用。

## 输入

`case.json`（平台给或自己写），字段如下，缺失字段有默认值，不猜内容：

| 字段 | 必需 | 说明 |
|-|-|-|
| `case_id` | 否 | 结果里原样返回 |
| `template` | 是 | pptx 路径，相对路径按 case 文件目录解析 |
| `source` | 是 | 论文/材料，`.txt` `.md` 或 `.pdf` |
| `figures_dir` | 否 | 图表目录，文件名须为 `Fig1.png` 这类与图号同名的形式 |
| `audience` `occasion` `author` | 否 | 写进封面副标题 |
| `minutes` | 否 | 讲稿时长预算 |
| `max_slides` | 否 | 页数上限，默认 14 |
| `footer` | 否 | 页脚文字 |
| `page_number` | 否 | 是否排页码，默认 true；封面一律不排 |

图表来源按优先级取：

1. `figures_dir/Fig1.png`：自有图或已导出好的图。
2. 源材料是 PDF 时，直接从 PDF 抽取嵌入位图，按出现顺序命名 `Fig1.png…` 放到
   `output/figure_src/`，即"引用文献里的原图"；抽取结果写进 `figure_source`。
3. 两者都没有：该页降级为文字页，`fig_ref` 置空，写进 `log`，不画假图。

图号绑定：源材料里出现 `Fig.1` / `图 1` 的段落与该图注绑定；页面图注写
`图 N　原图注（源：Fig.N）`；正文引用与绑定表双向核对，对不上判失败。

## 输出

`/app/output` 下：

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑演示，每页来自模板版式 |
| `deck.pdf` | 导出件；导出器不可用时为空并在 `limits` 说明 |
| `preview/slide_NN.png` | 逐页位图，用于核对 |
| `result.json` | 主结果，字段见下 |
| `page_map.csv` | 页号 / 角色 / 版式 / 主张 / 字号 / 图号 / 定位 |
| `fig_ref.csv` | 图号 / 页码 / 图注 / 原始像素 / 落位尺寸 / 缩放比 |
| `template_probe.json` | 母版、版式、占位符原始结构，套用证据 |
| `changes.jsonl` | 本次做了什么改动，一行一条 |

`result.json` 关键字段：

```
status           ok / partial / failed
pages[]          page, role, layout, layout_fallback, claim, title_pt, body_pt,
                 bullets, fig_ref, fig_fit{src_px,placed_emu,scale,letterbox},
                 locator, binding{placeholder_ratio,on_layout_ratio,inherit_position_ratio}
template         幅面、母版数、版式数与角色映射
theme            主题字体方案与配色方案（原值）
theme_audit      主题引用占比、硬编码字体、实际字号分布
consistency      pass、issues、标题位置离散、字号是否在阶梯内、越界形状、悬空图号
render           引擎、页数核对、文字覆盖率、PDF 字体表、图片数
limits           明确的失败原因，不含"大概""可能"
```

## 怎么跑

```bash
python scripts/fit.py --case /input/case.json --out /app/output
```

无 case 时可跑自带示例（示例资产由脚本现场生成，不随包提交二进制）：

```bash
python scripts/make_demo.py --outdir examples/demo
python scripts/fit.py --case examples/case.example.json --out /tmp/out
python scripts/selfcheck.py --out /tmp/out
```

## 五步流程

1. **探模板**（`scripts/probe.py`）：列母版与全部版式，读每个占位符的序号、类型、尺寸，
   按名称与占位符结构给版式打角色（封面/目录/章节/正文/图表/双栏/结论）。
2. **读材料**（`scripts/paper.py`）：抽标题、章节、句子、图注、数值。只抽结构，不改写事实。
3. **装配**（`scripts/fit.py`）：每页 `add_slide(版式)` 后写占位符，不新建文本框；
   文本按版心容量选阶梯内字号，标题全册统一一个字号，正文整页统一一个字号。
4. **图表**：按容器等比 contain 落图，记录缩放比与留白；图注写 `图 N　原图注`，
   图号与该段图注绑定，正文引用与绑定表必须闭合。
5. **校验与导出**（`scripts/export.py`）：PDF 页数、逐页文字覆盖率、字体表、图片数；
   不一致写进 `render.issues`，不吞掉。

## 硬规则

字号阶梯（不在这三组里的字号视为违规）：

- 标题 32 / 28 / 24 / 20
- 正文 22 / 20 / 18 / 16 / 14 / 12
- 页脚与图注 12 / 11 / 10

版式规则：

- 新页一律 `add_slide(layout)`；能落占位符就不新建文本框。
- 页脚与页码优先用版式自带占位符；版式没有时从母版克隆同一占位符的 XML，
  位置与字号继续由母版决定，并在 `binding` 里记录来源。
- 页码写 `a:fld type="slidenum"` 域，不写死数字；克隆母版占位符时先清掉占位符里
  自带的示例域，否则封面也会冒出页码。
- 导出后核对右下角区域渲染出的数字与页序一致，`render.page_numbers` 留证。
- 封面不排页码与页脚；正文页页码连续。
- 模板缺某角色版式时按回退表退让，`layout_fallback=true` 并写原因：
  封面→标题页→正文；目录→正文→双栏；图表→正文→双栏；结论→正文→章节。

字体与颜色（学术中文汇报的常规配置）：

- 西文与数字用 **Times New Roman**（主题 `+mn-lt` / `+mj-lt` 指向它）：小数点、
  百分号、温度、单位、年份都由它渲染，与中文分开。
- 中文标题用 **黑体**（`+mj-ea`），中文正文用 **微软雅黑**（`+mn-ea`）；
  需要衬线正文时可把 `+mn-ea` 换成宋体，字号阶梯不变。
- 一律通过主题引用写入（`+mj-lt / +mn-lt / +mj-ea / +mn-ea`），不硬编码字体名；
  颜色用 `schemeClr` 引用主题色，换主题整册跟着变。
- 项目符号显式给 `a:buFont`，不需要符号时写 `a:buNone`，否则会继承版式的
  Arial 圆点，导出字体表里混进 Arial。
- 交付前核对 PDF 字体表只出现 Times / SimHei / Microsoft YaHei 三族。

版面规则：

- 文本放不下时先按句读裁掉尾段，再降一档字号，最低 12pt；禁止把字号压到不可读。
- 同一页所有要点共用一个字号，避免同页字号跳阶。
- 图表只等比缩放，禁止宽高各自拉伸；长宽比与容器差太多时留白并记录。
- 任何形状不得越出页面边界，逐页核对。

## 异常处理

| 情况 | 处理 |
|-|-|
| 模板文件不存在或打不开 | `status=failed`，写明缺模板，不产出替代件 |
| 模板无母版或无版式 | 同上；纯图片背景不当作模板 |
| 缺某角色版式 | 回退表逐级退让，记录 `layout_fallback` 与原因 |
| 占位符缺失 | 按版心坐标补文本框，记 `fallback`，不静默 |
| 文本溢出 | 裁句 → 降档 → 仍不行则标 `overflow` 并记录裁掉多少字 |
| 图表文件缺失 | 该页降级为文字页，`fig_ref` 置空，写进 `log` |
| 图号引用对不上 | 写进 `consistency.issues`，不自动改源材料 |
| 无 soffice 也无 PowerPoint | `status=partial`，只交付 pptx，`limits` 说明需补导出 |
| 导出页数或文字覆盖率异常 | 写进 `render.issues`，视为交付缺陷 |

## 自检

```bash
python scripts/selfcheck.py --out /app/output
```

检查项包括：必需文件齐全、`result.json` 字段完整、每页有标题、字号都在阶梯内、
图片长宽比与原始一致、图号引用闭合、页脚页码覆盖、越界形状、PDF 与 pptx 页数一致、
文字覆盖率、`SKILL.md` 前言完整。任一项不通过即列出，不做"大致通过"。

## 限制

- 只保证版式与证据层面正确，不判断科学结论是否正确，也不替作者改写学术判断。
- PDF 导出依赖 LibreOffice 或本机 PowerPoint；两者都没有时只交 pptx。
- 源材料若是扫描版 PDF（无文字层），抽不到句子会直接报缺材料，不做 OCR 猜测。
- 语种以源材料为准，不自动翻译，不替换术语。
