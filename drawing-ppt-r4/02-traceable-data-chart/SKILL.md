---
name: traceable-data-chart
description: 从科研材料（CSV/TSV/XLSX/JSON 数值表、含表格的 DOCX/PDF、Markdown 表格）生成与修改可编辑的科研数据图表的 Skill。产出分层 SVG（文字是真 text）、矢量 PDF、300dpi PNG，并附图表模型、图元↔源单元格映射、反算对账结果、导出合规报告。每个图元都必须能反算回源数据单元格，是本 Skill 的准入门槛。当任务要求"按 materials 画一张柱状图/折线图/散点图/箱线图/热图""把这张数据表画成 Figure X""改这张图的轴范围/配色/标题并保留可编辑源件""核对这张图的数值和表里对不对得上"时使用。
---

# 科研数据图表生成与编辑（可反算回源数据 + 可编辑源件）

## 1. 这个 Skill 解决什么

数据图的失败形态比示意图更隐蔽：图看着没错，数错了。本 Skill 逐条对症：

| 常见失败 | 本 Skill 的做法 |
|---|---|
| 图上某个点/柱/格，回不到表里哪一格 | 每个图元强制带 `src`（`文件#T1R3/C2`），没有来源的数**不许上图** |
| 轴范围写错、截断轴放大差异、对数当线性 | 画完从像素**反算**回数值，和源单元格比；容差取轴量程的 0.4% |
| 把误差列当第二个系列画成柱 | 误差列按表头词表识别（SD/SE/±/标准差…），只用于误差线，不画柱高 |
| 空值/`-`/`NA` 被当成 0 | 空值进 `checks.missing`，参与图形时直接跳过，不当 0、不当缺失行的均值 |
| 横轴/纵轴挑错列（谁排前面就画谁） | 轴角色**先读任务说明**（"纵轴为孔隙度"），再退回按列序猜，猜了就在 result 里说明 |
| 两条曲线量级差两个数量级，硬塞进一根轴 | 量级差 ≥8 倍自动改**左右双纵轴**，并在报告里写明哪条对哪个轴 |
| 热图跨三个数量级，线性色阶全糊成一色 | 色阶跨 ≥50 倍自动转**对数分色**，图例中点标几何均值 |
| 文字压框、标签互相压 | 布局阶段算死全部坐标，导出前跑 `text vs 框线` + `text vs text` 两类净空检查（5pt） |
| 只有位图，改一个刻度要重画 | SVG 分层、文字是 `<text>`；改动落在 `chart_model.json` 上，几何整体重算 |

**不做**：统计检验与显著性标注（t 检验、ANOVA、p 值）、统计方法选择、艺术插图/封面、论文正文写作。

## 2. 什么时候用 / 不用

用：
- "按 materials/xxx.csv 画柱状图，纵轴孔隙度，带误差线"、"画 Figure 4 的折线图"
- "这张图要能进论文，文字能改、能改轴范围"
- "核一下这张图的数，和表里对不对得上"、"这批图配色/字号不统一"

不用：
- 要画机制/流程/装置示意图 → 走示意图路径（实体—关系，不是数值）
- 要统计检验、显著性星号、回归方程 → 先算统计量，本 Skill 只画数
- 材料里没有可解析的数值列 → 老实返回 `cannot_determine`

## 3. 输入契约

```
/input/case.json      # 契约：case_id + output_contract（可选，有就逐键回填）
/input/task.md        # 任务说明（也认 TASK.md / task.txt / instructions.md）
/input/materials/*    # 材料，任意层级、任意文件名
```

材料自动识别：`.csv/.tsv`（首选）、`.xlsx/.xls`（走 zipfile+XML 解共享字符串）、
`.json`（records/data/rows 数组）、`.docx`（表格块）、`.pdf`（文本层抽表）、`.md`（管道表）。
每个单元格都记成 `文件#T1R{行}/C{列}`（表 1 第 3 行第 2 列），这是全链路的锚点。

任务说明里能读到的信息会被优先采用（`scripts/chart.py: resolve_roles`）：
- 纵轴点名的数值列（"纵轴为孔隙度"）→ 只画这几列，其余列明说"未画"
- 横轴点名的列（"横轴为温度"）→ 数值列则走连续轴，类别列则走类别轴
- 色阶点名的列（"色阶为渗透率"）→ 热图的取值列
- "带标准差误差线" + 表里有 `SD` 列 → 自动配对画误差线

## 4. 输出契约

固定 11 件（缺一件即算未完成）：

| 文件 | 内容 |
|---|---|
| `chart.svg` | 可编辑源件，分层：title / legend / axis / ticks / axislabel / marks / lines / error，文字为 `<text>` |
| `chart.pdf` | 矢量导出，Type0/STSong-Light，中文可选中可搜索 |
| `chart.png` | 300dpi 预览，用系统 CJK 字体按同一份几何栅格化 |
| `chart_model.json` | 图表模型：图型、轴、系列、每个图元的数值与 `src` |
| `data_map.csv` | 图元 ↔ 源单元格 ↔ 反算值 ↔ 是否对得上 |
| `source_index.csv` | 用到的每个源单元格重读结果（防串行错列） |
| `series.csv` | 系列清单：列名、单位、颜色、走哪一侧轴 |
| `checks.json` | 三类校验的结构化结果（下面 §8） |
| `checks.csv` | 同上，长表形式，便于贴进评审表 |
| `export_report.md` | 导出与校验报告（人读） |
| `revision_log.md` | 做了哪些取舍、哪些等人确认 |
| `result.json` | `case_id` + 状态 + 契约键回填 + 产物清单 + `uncertainties` + `notes` |

`status` 语义：`success` 三条硬检查全过且无不确定项；`partial` 有说明性不确定项；
`cannot_determine` 材料里没有可解析的数值列。

> `notes` 与 `uncertainties` 分开：走双轴、转对数色阶、任务没点名某列这类**我做的决定**进 `notes`
> （同时写进 `revision_log.md`）；只有"真没搞清/材料缺"才进 `uncertainties`。否则每张合格的图都会被标成 partial。

## 5. 管线（七步，`scripts/run.py` 串起来）

1. **发现与抽取**（`core.py`）：找 case.json / task.md / materials，按类型抽文本与表格块。
2. **读表与列画像**（`data.py`）：表头拆"名字+单位"，每列判 `num/cat/time`（数值率 ≥80% 才算数值列），
   空值集合固定为 `{"", "-", "—", NA, NAN, null, 缺, 缺失…}`，误差列按词表识别。
3. **定图型与轴角色**（`chart.py`）：先读任务说明点名的列，再按关键词定图型
   （箱线 > 热图 > 折线 > 散点 > 柱状，序即优先级，"柱"字不会抢走箱线）。
4. **建图元模型**：每个 mark = `{值, src, 系列}`；散点带 `xval/src_x`，柱带 `err/src_err`。
   量级差 ≥8 倍 → 改双轴；热图跨 ≥50 倍 → 转对数色阶。两条都会写进 `notes`。
5. **算死几何**（`render.layout_plot`）：画布、边距、刻度、图例、每个图元的像素位置一次算定，
   三个渲染器只照着画。刻度范围对齐到整刻度，柱状图基线强制为 0（作者显式指定范围时除外）。
6. **三渲染**：SVG（`<text>` + tspan 上下标）→ PDF（手写矢量，`/W [1 95 500]` 定 ASCII 半角宽，
   逐段自算定位、不做 Tz 压缩）→ PNG（PIL 按同一几何，系统 CJK 字体，CO₂ 的 2 不会粘到 C 上）。
   旋转文字（竖排轴标题、斜置刻度）三处用同一套锚点数学：锚点沿**基线方向**回退，
   竖排另加 0.14em 字距（`textkit.TRACK`），汉字才不会贴成一片。
7. **三类校验 + 收口**（`checks.py`）：反算 / 对账 / 标注与遮挡，写 `checks.*`、报告、`result.json`。

## 6. 三条硬规矩（破了就算不合格）

1. **文字绝不压框、也不压字**：任何文字与绘图区边框、色阶条、图例色块之间净空 ≥5pt；
   文字之间不许相互重叠。旋转文字按旋转后的包围盒算（竖排轴标题本来就是竖的，
   拿未旋转的框去比会永远误判）。检查项：`overlap_text_conflicts` 必须为 0。
2. **每个图元都能回到源单元格**：`traceability` 必须 1.0；`reconcile`（回表重读）必须全过。
3. **不作假**：空值不当 0（进 `missing`）；柱状图基线为 0 或写明例外；对数轴/对数色阶/双轴
   一律在图例或报告里写明，不许让读者自己猜。

## 7. 编辑（`scripts/edit.py`）

编辑只落在 `chart_model.json` 上，改完由 `layout_plot()` **整体重算几何**并重跑三类校验——
手改 SVG 会牵动轴范围、图例宽度、文字净空三处，改一处必然破坏另两处。

```bash
python scripts/edit.py --out <产出目录> --ops ops.json [--input /input]
```

支持的 8 种操作（写进 `patch.jsonl`，含改前/改后/依据）：

| op | 参数 | 说明 |
|---|---|---|
| `set_title` | `text` | 图标题 |
| `set_axis_label` | `axis: y\|x\|right`, `text` | 轴标题（right 改的是右轴系列名） |
| `set_range` | `axis: left\|right`, `min`, `max` | 显式范围，**不再对齐整刻度**，一个数都不动 |
| `set_log` | `axis: y`, `value` | 柱/箱/热图会拒绝（柱高不能按对数轴量） |
| `set_color` | `series`, `color: #RRGGBB` | 单系列改色 |
| `set_font` | `size` | 基准字号，刻度/轴标题随之联动 |
| `set_plot_size` | `w`, `h` | 绘图区尺寸 |
| `note` | `text` | 只进 `revision_log`，不改图 |

改不动的操作**报原因并跳过**（例：`set_log` 用在柱状图上、`set_range` 的 max ≤ min、
找不到系列名、颜色格式不对），不静默吞掉。

## 8. 校验字段（`checks.json`）

| 字段 | 含义 | 合格线 |
|---|---|---|
| `backcalc_total/ok/fail` | 像素 → 数值 → 与源值比（柱高/点/中位线/误差线半长/热图颜色反解） | fail = 0 |
| `reconcile_total/ok/fail` | 按 `src` 回表重读那一格，与模型值比 | fail = 0 |
| `traceability` | 有源单元格的图元占比 | 1.0 |
| `axes_issues` | 范围是否覆盖数据（含误差线）、柱状基线、单位、刻度数、双轴两侧 | 空 |
| `legend_issues` | 图例项数 = 有数据的系列数；热图必须有色阶 | 空 |
| `annotation_issues` | 标题/轴标签/样本量 n/误差线来源 | 空 |
| `overlap_text_conflicts` | 文字压框 + 文字互压 | 0 |
| `missing` | 各列空值统计（不当 0） | 如实列出 |
| `editable` | SVG `<text>` 数、图层名、PDF 字节数 | 参考值 |

反算容差：线性轴取轴量程的 0.4%；热图按**颜色量化**折算（8 位色只有 255 档，
对数色阶下每档被放大成几个百分点）——所以热图反算精度写清楚受色阶步长限制，不假装能到 0.4%。

## 9. 异常与退化

| 情形 | 行为 |
|---|---|
| 材料里没有表 / 没有数值列 | `cannot_determine`，`checks.json` 写 `{"fatal": "no_numeric_data"}` |
| 任务点名了图型但材料不满足（如热图只有 1 个类别列） | 退化为柱状图，并在 `uncertainties` 写明退化了什么 |
| 没有类别列 | 横轴用行号 `R1…Rn`，并写明"若这是分组数据请补一列分组名" |
| 有误差列但对不上行 | 不画误差线，写明"检测到疑似误差列，但没有能对上行的值" |
| 某列数值率 <80% | 判为类别列，不当数值用 |
| 系统没有 CJK 字体 | PNG 回退 pymupdf 栅格化；两者都无则不产 PNG，SVG/PDF 仍交付并写明 |

## 10. 自查清单（交付前逐条过）

- [ ] `checks.json`：`backcalc_fail = reconcile_fail = overlap_text_conflicts = 0`，`traceability = 1.0`
- [ ] `axes_issues / legend_issues / annotation_issues` 为空
- [ ] 图上有单位、有 n、误差线说明在图注或报告里
- [ ] 打开 `chart.svg` 能看到 `<text>`，图层名齐全（不是一整张 path）
- [ ] `chart.pdf` 里中文能选中、能搜索；打开不报字体缺失
- [ ] `chart.png` 300dpi，缩到单栏 85mm 仍可读
- [ ] `data_map.csv` 每一行都有 `source_cell`，且 `match = OK`
- [ ] `result.json` 契约键全部为实体路径（不是 null）
- [ ] `python scripts/selfcheck.py` 返回 PASS

## 11. 文件清单

```
SKILL.md                      本文件
README.md                     给人读的用法与设计取舍
GITHUB_URL.txt                开源地址 + 入口
scripts/run.py                主入口：材料 → 图 → 校验 → 产物
scripts/edit.py               改图：8 种操作 + 复检
scripts/core.py               材料发现、抽取、定位、result.json 契约
scripts/data.py               读表、列画像、单元格定位
scripts/chart.py              图型选择、轴角色、图元模型、双轴/对数判定
scripts/axes.py               刻度与数据↔像素双向映射（反算就靠它）
scripts/textkit.py            中英混排宽度、上下标、化学式规范写法
scripts/render.py             布局（算死几何）+ SVG/PDF/PNG 三渲染（含断轴分段）
scripts/style_ref.py          从参考原图取配色/版心/字号比例（不取数据）
scripts/checks.py             反算、对账、轴/图例/标注、压框压字
scripts/selfcheck.py          打包自检（配额、路径、示例指标、退化路径）
references/chart-selection.md 图型与轴角色判定规则
references/traceability.md    反算与对账的判据和容差
references/export-checklist.md 投稿前导出检查表
environment/resources.yaml    运行时与可选组件、降级策略
examples/example-input/       示例输入（孔隙度 + SD 的 CSV）
examples/example-output/      示例产物（干净生成）
examples/example-output-edited/ 示例产物（应用 ops.json 之后，含 patch/edit_report）
examples/example-ops/ops.json 示例编辑操作
```

## 12. 断轴（`mdl["break"]`，只对折线图）

**什么时候用**：一组曲线量级差距很大、中间又真的空着。判据三条同时满足才动，否则不碰：

1. 排序后相邻两值之间，空档 ≥ 全跨度的 28%；
2. 空档两端比值 ≥ 1.8（是跳档，不是连续过渡）；
3. 空档下方 ≥2 个点、上方 ≥1 个点。

柱状图永不启用：基线必须在 0，断开会骗人。双轴已经生效时也不启用（两套机制别叠）。

**怎么画**：绘图区切成上下两块，中间留 26px；两块各自算刻度；断口在左右轴各画一道斜杠；
跨断口的折线**不连**（`rec["band"]` 不同就断开），否则会有一条线横穿整个缺口。

**为什么用"断档"而不是"双轴"**：双轴会把量级相近的两条曲线劈到左右两个坐标上
（15 meV 在左轴、22 meV 在右轴），读者没法横向比较，比压扁更糟。有清晰断档时双轴才成立。

自检项：`checks.json` 的 `break_axis` 记录挖掉哪一段、几块绘图区；`break_issues` 非空即不合格
（典型错法：某个图元正好落在断口里，被贴到边上）。

## 13. 参考图样式对齐（`scripts/style_ref.py`）

材料里放了论文原图（png/jpg/webp/tif）时，自动学它的**样式**，不学数据：

| 学什么 | 怎么量 | 可靠性 |
|---|---|---|
| 系列配色 | 去近白/近黑后按频次聚类，灰阶占比 ≥12% 才收（论文常"灰+蓝+橙"） | 可靠 |
| 版心宽度 | `宽px / dpi × 25.4`，折成排版点后定绘图区宽 | 有 dpi 时可靠；无 dpi 按 300 假设并在报告注明 |
| 字号 | 量"字高 / 图高"，映射到绘图区高度；不做 OCR | 估读，报告写明是折算值 |

**防误判**：先判 `chart_like`——背景 ≥55% 近白、且主色集中度 ≥40%，两条都过才学。
照片、示意图、整页扫描件都过不了，不会把它们的配色学进图表。

**边界**：只从图里学样式；数值、刻度、图元映射一律照源表算。参考图本身不进交付物，
`chart_model.json` 里只记文件名，不写绝对路径（打包自检会拦）。

## 14. 复现原图的四条细节（都是踩过坑才补的）

1. **配色按图例顺序，不按面积**：论文图例常分两列，必须"列优先、列内自上而下"读；
   按面积排序会把第 2、3 个系列对调，重绘图整体错位。图例识别不全时不要猜——
   在 `case.json` 写 `series_colors: {"<系列名>": "#rrggbb", ...}` 显式指定，优先级最高。
2. **数值轴里混文本档位**：`2/1.9/1.8/1.7/1.6/Exp.` 这种，横轴按类别等距排；
   `Exp.` 这种非数值档位只标点、**不连进曲线**（`rec["isolated"]=True`，三后端都断线）。
3. **误差列只在个别行有值也要认**：论文常只在实验点给误差，一列 6 格只有 1 格有数，
   按"≥80% 才算数值列"会被判成类别列、误差线整条丢掉。误差列只要有数字就按数值列处理。
4. **标题不许冲出画布**：长中文标题按可用宽度逐级收字号，仍放不下才省略——
   固定字号会让标题直接跑出右边界，而压框检查只看绘图区内，抓不到。


