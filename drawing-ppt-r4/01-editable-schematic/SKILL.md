---
name: editable-scientific-schematic
description: 从科研材料（实体/关系表、PDF、DOCX、Markdown 摘录、草图说明）生成可编辑的科研示意图、机制图与流程图的 Skill。产出分层 SVG（文字是真 text，非路径/位图）、矢量 PDF 与 300dpi PNG，并附实体清单、关系清单、图例、来源定位、几何自检与导出合规报告。当任务要求"把实验流程/结构关系/机制链条画成示意图""把这段机制描述画成图""按材料画 Figure X""改这张机理图并保留可编辑源件"时使用；也用于检查既有图稿的图例与数据是否一致、导出件是否满足期刊要求。
---

# 科研示意图生成与编辑（可编辑源件 + 合规导出）

## 1. 这个 Skill 解决什么

科研配图的失败形态高度集中，本 Skill 逐条对症：

| 常见失败 | 本 Skill 的做法 |
|---|---|
| 把"机制图"当"配图"生成 | 先把材料抽成**实体—关系清单**，图由清单渲染，不直接让模型"画一张" |
| 抑制画成激活、上下游颠倒 | 关系有方向、有类型（六类），类型判定有词表与优先级，判不出记 `associate` 并标记待确认 |
| 图里出现材料没有的基因名/浓度/时间点 | 每个实体和关系都必须带 `文件#定位`；对不上已知实体的文本关系**丢弃不画**并登记 |
| 图例与数据表对不上 | 图例由模型里**实际用到的类型反推**生成，结构上不可能多一项或少一项 |
| 只有位图，改一个字要整张重画 | SVG 分层（title/groups/edges/nodes/labels/legend），文字是 `<text>`，改标签不动别的 |
| 导出件不满足期刊要求 | 导出前跑几何与参数自检，出 `export_report.md`，不合格项进 `result.json.uncertainties` |

**不做**：统计图表的数值计算与统计方法选择、海报/封面版式设计、艺术插画与图像美化、论文正文写作。

## 2. 什么时候用 / 不用

用：
- "把这段机制描述画成示意图"、"按 materials 画 Figure 3"、"把实验流程画成技术路线图"
- "这张机理图要能进论文，文字要能改"、"导出 SVG/PDF/PNG 三件套"
- "检查图例和关系表是否一致"、"这图能不能直接投稿"

不用：
- 只要柱状图/散点图并需要统计检验 → 属于数据图表题，先算数再画
- 只要一张好看的插画/封面 → 视觉设计题
- 材料里根本没有实体与关系（纯数值表）→ 走图表路径，不要硬凑机制图

## 3. 输入契约

平台在 `/input` 下按题目给材料，本 Skill 不假设文件名，按类型发现：

```
/input/case.json         # 契约：case_id + output_contract（可选）
/input/task.md           # 任务说明（也可叫 TASK.md / task.txt / instructions.md）
/input/materials/*       # 材料，任意层级
```

材料支持并自动识别：`.csv`（实体表/关系表，**首选**）、`.json`（entities/relations/groups 数组）、
`.md/.txt`（正文摘录，走文本规则）、`.pdf`（有文字层直接抽；扫描件会如实报"无文字层需 OCR"）、
`.docx/.xlsx/.pptx`（直接读 OOXML）、图片（登记尺寸；有 tesseract 才 OCR，绝不凭空补数值）。

**识别实体表/关系表的列名**（大小写不敏感、支持中英）：
- 关系表：`from|source|src|上游|起点|主体` + `to|target|dst|下游|终点|客体`，可选 `type|relation|关系|类型`
- 实体表：`id|编号` 或 `label|name|名称|标签`，可选 `group|分组|类别|category`

## 4. 输出契约（写 `/app/output`）

| 文件 | 内容 | 完成标准 |
|---|---|---|
| `schematic.svg` | 分层矢量源件 | 文字是 `<text>`；含 `layer-title/groups/edges/nodes/labels/legend` |
| `schematic.pdf` | 矢量导出 | `%PDF` 头；Type0/STSong-Light，中文可选中可搜索 |
| `schematic.png` | 300dpi 预览 | 与矢量件同源同坐标，用于印刷尺寸检查 |
| `figure_model.json` | 图稿模型 | 节点/边/分组/图例，每条带 `source` 定位 |
| `entities.csv` | 实体清单 | `id,label,type,group,source,file` |
| `relations.csv` | 关系清单 | `from,to,type,label,source,file` |
| `legend.csv` | 图例 | `key,label,color,dash,head`，与图中实际类型一一对应 |
| `checks.json` | 几何与自洽自检 | 重叠=0、溢出=0、可追溯率≥0.95、图例一致 |
| `export_report.md` | 导出合规报告 | 尺寸/字体/线宽/色彩/可编辑性逐项写清 |
| `revision_log.md` | 修改记录 | 每个关键元素的来源与"待人工确认"项 |
| `result.json` | 结构化结果 | `case_id` + 契约键 + `status` + `artifacts` + `uncertainties` |

`status` 取 `success / partial / cannot_determine / rejected`。
**只要还有未解决的不确定性，就必须是 `partial`**（例如丢了一条对不上的关系），不允许粉饰成 `success`。

## 5. 调用方式

```bash
# 平台标准调用（每题一次）
python scripts/run.py --input /input --out /app/output --work /app/work

# 本地复现
python scripts/run.py --input examples/example-input --out /tmp/out --work /tmp/work
python scripts/selfcheck.py --out /tmp/out        # 退出码 0=全过，2=有缺项
```

依赖：Python ≥3.8，**只用标准库**。可选增强：`pymupdf`（PDF 文字层与栅格化）、
`Pillow`（PNG 栅格化，需系统 CJK 字体）、`pdftotext`/`tesseract`（有则用）。
全部缺失也能跑：会降级并在 `uncertainties` 里写清楚降级到哪一步。

`run.py` 是**幂等**的：同一输入重复运行产出同构结果（坐标确定，无随机数），
所以"改了数据重画一遍"是可复核的，不是重新抽卡。

## 6. 方法：七步管线

```
材料发现 → 结构化抽取 → 关系补充 → 建模审计 → 分层布局 → 三形态渲染 → 自检与报告
（编辑场景：读模型 → 应用 ops → 重算图例 → 重渲染 → 重自检 → 写 patch.jsonl）
```

### 6.1 材料发现与抽取（`scripts/core.py`）
按扩展名分派抽取器，每个抽取器都返回 `{text, blocks, status, warnings}`；
`build_blocks()` 把材料切成可定位的最小证据单元，locator 形如
`relations.csv#T1R3`（表第 3 行）、`paper.pdf#p4/L17`（第 4 页第 17 行）、`notes.md#L12`。
**所有下游要素只能引用已有的 locator，不能自造来源。**

### 6.2 实体与关系（`scripts/model.py`）
- 关系六类，各有颜色 + 箭头形态**双编码**。配色按通行读法：**绿=促进（放行），红=阻断（禁止）**。
  红绿是最容易在色盲/灰度下失效的一对，所以每条边同时改头型：
  促进=实心箭头、抑制=平头阻断 ⊣ —— 全灰打印时靠头型就能分开：

| 类型 | 含义 | 颜色 | 线型 | 头型 |
|---|---|---|---|---|
| `activate` | 促进 / 激活 / 上调 | 绿 `#2e7d32` | 实线 | 实心箭头 |
| `inhibit` | 抑制 / 阻断 / 下调 | 红 `#c0392b` | 实线 | 平头阻断 ⊣ |
| `contain` | 包含 / 组成 / 分为 | 灰 `#7f8c8d` | 虚线 | 空心菱形 |
| `flow` | 流转 / 进入 / 输送 | 蓝 `#2c7fb8` | 实线 | 开口箭头 |
| `temporal` | 时序先行 / 随后 | 紫 `#8e44ad` | 长虚线 | 实心箭头 |
| `associate` | 判不出的关联 | 浅灰 `#95a5a6` | 点线 | 无箭头 |

- 词表匹配**长词在前**（"抑制"不被"抑"截断）；一句里多个关系词时按类型优先级取第一个。
- 主语侧会切掉强谓语（`堵塞/占据/导致/抑制…`），"高岭石沉淀堵塞孔隙喉道，抑制孔隙度上升"
  得到 `高岭石沉淀 → 孔隙度上升`，而不是把整句当实体名。
- 合并模式看材料里**有没有实体表**：
  - 有表 → 严格对齐，文本关系对不上已知实体就丢弃并登记（多一个假实体比少一条边严重）；
  - 无表 → 允许从文本建点，但标签必须过清理，且带上来源定位。
- 模糊对齐阈值 0.88（不是 0.6）：0.6 会把"孔隙度上升"和"渗透率上升"判成同一个实体。
- 图例由实际用到的类型反推，顺序固定按语义（促进→抑制→包含→流转→时序→待确认）。

### 6.3 布局（`scripts/layout.py`）
**先算占位，再摆节点**——这是本 Skill 的硬约束，不是事后修补：

1. 分层：最长路径定层号；环用 DFS 断成回边，回边绕行不参与层序。
2. 图面分三带：标题带 → 图例带 → 图形区。标题与图例的坐标在布局阶段算死，
   渲染层只照着画（否则会出现"SVG 图例在底、PDF 图例在顶"这种两个文件两张图）。
   **图形区起点 = 图例带底 + 18pt，节点起点再往下让 32pt 给分组标题带**——
   否则分组框会往上顶进图例带，虚线正好从图例文字底下穿过去（就是"字压框"）。
3. 画布尺寸由内容反推（层宽、图例宽、标题宽三者取大），不写死 900×700。
4. 跨分组处加 20pt 留白，让分组边界的关系标签有地方站。
5. 回边竖直段贴在"所有纵向有交叠的节点"右侧，不穿盒子；若因此超宽就整体重摆一次保持居中。
6. 关系标签避让：压到节点框或分组框**边框线**就换位置（只避边框，不避框内——
   标签本来就该落在分组框里），且不让两个标签互相重叠。
7. **文字绝不压框**（硬规则，不是审美建议）：每个文字元素（标题/图号/图例文字/分组名/
   节点名/关系标签）与任何框线之间必须留 ≥5pt 净空，由 `text_frame()` 逐条检查，
   `checks.json` 的 `text_frame_conflicts` 必须为 0。文字压在虚线框上，
   读者第一眼就会觉得这张图是拼出来的。

### 6.4 渲染（`scripts/render.py`）
- **SVG**：按语义分层，`<g id="layer-*">`；文字为 `<text>`；下标（CO₂）用缩小数字 + 基线位移
  的 `tspan`，不依赖字体里有 U+2082。
- **PDF**：手写矢量，`/Type0 /STSong-Light /Encoding /UniGB-UCS2-H`，不嵌字体也不串版。
  关键在两点：`/W [1 95 500]` 必须给（否则西文按 1000 宽推进，字距散架、后段文字被压到前一段上）；
  每个文本段按**自己的**字宽比做 `Tz` 横向缩放，段按字号/基线/字符集/字宽档位切分。
- **PNG**：用系统 CJK 字体按**同一份几何**直接栅格化，而不是把 PDF 转图——
  转图会受阅读器字形替换影响，预览件的观感不该由替换字体决定。无字体时才回退到 PDF 栅格化。

### 6.5 编辑（`scripts/edit.py`）——保源修改，不是重画

题目要的不只是"生成一张图"，还有"改一张图"。本 Skill 的编辑**改模型、再重渲染**，
而不是拿 SVG 改字符串：改字符串会让图和 `figure_model.json`/`entities.csv` 脱钩，
下次重跑又被覆盖——那只是"整张重画"的另一种形态。

```bash
python scripts/edit.py --model figure_model.json --ops ops.json --out /app/output/edit1
```

| 操作 | 效果 | 连带处理 |
|---|---|---|
| `rename_node` | 改实体标签 | 关系里的 from/to 同步改名，边不断 |
| `rename_edge` | 改关系标签（如"抑制"→"抑制（强）"） | 不动类型，只改文字 |
| `set_type` | 改关系类型（如 activate→inhibit） | **重算图例**，颜色/线型/头型一起变 |
| `move` | 节点位移 dx/dy | 只挪被点名的节点，分组框按新位置重算 |
| `caption` | 加图注 | 画布底部自动留出 26pt |

每条操作写进 `patch.jsonl`（`seq/op/target/before/after/reason/source/ts`），
未执行的操作也留痕并说明原因；编辑后立刻重跑几何自检，改坏了当场报，不等到出图。

### 6.6 自检（`scripts/selfcheck.py`）
七类检查，任一不通过退出码 2：契约完整性、必备产物、SVG 可编辑性（`<text>` 数量 + 三个图层）、
PDF 头与 Type0、几何硬伤（节点重叠/文字溢出/**边标签压节点**/**标题图例压图形**/
**文字压贴框线**/图例样式唯一）、CSV 列完整、占位符与本机路径。

## 7. 异常处理

| 情形 | 处置 | 结果里的表现 |
|---|---|---|
| 材料无实体表也无关系表 | 走文本规则建图 | `uncertainties` 说明"实体来自文本抽取，需人工复核" |
| 文本关系对不上已知实体 | 丢弃该关系，不画假实体 | `uncertainties` 列出被丢弃的 `A→B` |
| PDF 无文字层（扫描件） | 有 OCR 则用，无则登记并停在这一步 | `status=partial`，`material_index.csv` 标 `no_text_layer` |
| 节点重叠/文字溢出 | 加大盒宽、加大层距；仍不行为 `partial` | `checks.json` 记录对数与节点 id |
| 文字贴到框线（净空 <5pt） | 加大标题带/图例带/分组标题带的留白，或把标签换位置 | `text_frame_items` 列出是哪条文字贴了哪个框 |
| 无 CJK 字体且无 pymupdf | PNG 不生成，SVG/PDF 仍交付 | `uncertainties` 写明，"导出件缺 PNG 预览" |
| 材料为空 | 只出空表与说明，不编内容 | `status=cannot_determine` |
| 同一对实体多条关系 | 只保留第一条，避免重合线 | `revision_log.md` 记录 |

## 8. 自查清单（交付前逐条过）

- [ ] `entities.csv` 每一行都有 `source`，且能在材料里翻到对应位置
- [ ] `relations.csv` 的方向与材料主语→宾语一致（被动句已复核）
- [ ] `legend.csv` 的项数 === 图中实际出现的类型数
- [ ] `checks.json`：`node_overlaps=0`、`text_overflow_nodes=0`、`label_overlaps=0`、
      `chrome_overlaps=0`、**`text_frame_conflicts=0`（文字绝不压框）**、`traceability ≥ 0.95`
- [ ] SVG 里 `<text>` 数量 > 0，且三个 `layer-*` 都在
- [ ] PDF 能选中中文并搜索到标题文字
- [ ] `result.json` 的 `status` 与 `uncertainties` 自洽（有未决问题就不是 `success`）

## 9. 文件清单

```
SKILL.md                       本文件
scripts/core.py                材料发现、多格式抽取、分块定位、result.json 契约
scripts/model.py               实体/关系抽取、对齐、图例反推、审计
scripts/layout.py              分层布局、标题图例占位、几何硬伤检测
scripts/render.py              SVG / 手写 PDF / 300dpi PNG
scripts/run.py                 七步管线主入口
scripts/edit.py                保源编辑（改模型→重渲染→留痕）
scripts/selfcheck.py           验收（退出码 0/2）
references/relation-grammar.md 六类关系的图形语法与易错点
references/export-checklist.md 期刊导出参数与常见退稿原因
examples/example-input/        一组最小输入（CO₂-水-岩相互作用）
examples/example-output/       对应示意输出（示例，非正式案例结果）
examples/example-ops/          编辑操作示例（rename/set_type/move/caption）
environment/resources.yaml     运行环境与预置资源
```

版本：v1.0（2026-12）。坐标系约定：布局与 SVG 用左上原点、y 向下；PDF 内部换算为左下原点。
