---
name: mechanism-pathway-figure
description: 从科研材料（实体表 + 互作表 + 段落叙述）生成与修改生物机制图 / 通路图 / 信号通路示意图的 Skill。按细胞外→膜→胞质→核→表型分层排版，关系用"颜色+端点+线型+徽章"四重编码，产出可编辑分层 SVG、矢量 PDF、300dpi PNG，并附实体表、边表、编码表与六类自检结果。当任务要求"画 TGF-β/SMAD 通路图""把这段机制描述画成 Figure 5""画药物作用机制的示意图""改这张通路图的某个节点/某条边"时使用。
---

# 生物机制图与通路图（关系可上溯、图形可编辑）

## 1. 这个 Skill 解决什么

机制图的失败形态和数值图不一样：它很难"算错"，但会**读错**。本 Skill 逐条对症：

| 常见失败 | 本 Skill 的做法 |
|---|---|
| 基因写成正体、蛋白写成斜体 | 按 HGNC 惯例：人类基因全大写斜体、蛋白全大写正体，`naming_issues` 必须为空 |
| 同一个分子两个名字画成两个节点 | 按 HGNC ID > synonym 列 > 去修饰基名 三级合并，来源定位全部保留 |
| 激活/抑制端点画反，或只会用箭头 | 八类关系各有**颜色+端点+线型+徽章**：激活绿箭头、抑制红平头、磷酸化橙 +P、泛素化紫 +Ub、结合蓝灰无头、转运青虚线、转录靛 +T、间接灰虚点 |
| 受体画在胞质里、基因画到细胞外 | 区室硬约束：受体必须在膜带、基因必须在核带、配体不许进核（`compartment_issues`） |
| 表型当成核内分子 | 表型/细胞类型单独成**「表型」带**——它不是"位置"而是"结果" |
| 连线横穿节点方框 | 走线逐条验"不穿盒"，宁可绕右侧走廊也不穿（`edges_through_nodes`） |
| 两条线并成一条，读者以为是一根线走到底 | 横向/纵向通道去重（间距 <4.5pt 判并线），同盒多边按对方左右**摊开接点** |
| 文字压在框线上、图例字压住色阶条 | 布局阶段算死坐标，导出前跑"文字↔框线 ≥5pt"和"文字↔文字 ≥3.5pt"（`clearance_conflicts`） |
| 只有位图，改一个节点要重画 | SVG 分层、文字是真 `<text>`；改动落在 `pathway_model.json` 上，几何整体重算 |

**不做**：文献检索与证据分级（只读材料里给的 evidence）、通路富集/差异分析、蛋白结构渲染、艺术插图。

## 2. 什么时候用 / 不用

用：
- "按 materials 画一张 TGF-β/SMAD 通路图，标出药物作用位点"
- "把这段机制描述（文字）画成 Figure 5，标出抑制关系"
- "这张通路图把 SMAD3 去掉、补一条 SMURF2→SMAD2 的泛素化"
- "改标题 / 把证据强度改成强 / 换个区室"

不用：
- 数值图（柱/线/散点/热图）→ 走数据图表路径（要反算回源单元格）
- 装置/流程/实验设计示意图 → 走通用示意图路径（没有生物语义约束）
- 材料里只有图片、没有实体与关系文字 → 老实返回 `cannot_determine`

## 3. 输入契约

```
/input/case.json      # 契约：case_id + output_contract（可选，有就逐键回填）
/input/task.md        # 任务说明（也认 TASK.md / task.txt / instructions.md）
/input/materials/*    # 材料，任意层级、任意文件名
```

材料识别（`core.py` 抽块 → `pathway.py` 建模型）：

| 材料 | 认什么 | 位置锚点 |
|---|---|---|
| 实体表 `entities.csv` | `name / id / kind / compartment / species / synonym / log2FC` | `entities.csv#T1R4` |
| 互作表 `interactions.csv` | `from / to / relation / evidence / pmid` | `interactions.csv#T1R7` |
| 段落叙述 `notes.md`、`task.md` | "A 抑制 B""B 被 A 磷酸化""A 与 B 结合" | `notes.md#L3` |
| 其他 `.csv/.tsv/.xlsx/.docx/.pdf/.md` | 同上，按表头词表识别列角色 | 表号+行列 |

三个可选列决定三件事：`kind` 决定形状与斜体、`compartment` 决定落在哪条带、
`log2FC` 决定节点填色（发散色阶，0 为中点）。**没有就留白，不编。**

## 4. 输出契约

固定 13 件（缺一件即算未完成）：

| 文件 | 内容 |
|---|---|
| `pathway.svg` | 可编辑源件，分层：`compartments / edges / nodes / title / legend`，文字为 `<text>` |
| `pathway.pdf` | 矢量导出，Type0/STSong-Light，中文可选中可搜索 |
| `pathway.png` | 300dpi 预览，系统 CJK 字体，与 SVG/PDF 同一份几何 |
| `pathway_model.json` | 实体、边、编码、图例（每条带 `source` 定位） |
| `entities.csv` | 实体清单：id/显示名/类别/区室/是否斜体/表达量/同义名/来源 |
| `edges.csv` | 边清单：关系类型/中文/起止/证据等级/PMID/来源 |
| `encoding.csv` | 颜色、线宽、端点各编码到哪个数据维度 |
| `checks.json` | 六类校验的结构化结果（§8） |
| `checks.csv` | 同上，长表形式，便于贴进评审表 |
| `export_report.md` | 导出参数与读图前提（人读） |
| `revision_log.md` | 做了哪些决定、哪些等人确认 |
| `material_index.csv` | 读过哪些文件、抽到多少块（材料清单） |
| `result.json` | `case_id` + 状态 + 契约键回填 + 产物清单 + `uncertainties` + `notes` |

`status` 语义：`success` 六类检查全过且无不确定项；`partial` 有说明性不确定项；
`cannot_determine` 材料里没有可识别的实体。

> `notes` 与 `uncertainties` 分开：走回边（反馈环）、丢弃句子片段、没用表达量填色这类
> **我做的决定**进 `notes`；只有"真没搞清/材料缺"才进 `uncertainties`。
> 否则每张合格的图都会被标成 partial。

## 5. 管线（六步，`scripts/run.py` 串起来）

1. **发现与抽取**（`core.py`）：找 case.json / task.md / materials，按类型抽文本与表格块，记 `locator`。
2. **建实体层**（`naming.py`）：判类别（十类）、按规范排版（斜体与否）、合并同义名，保留全部来源。
3. **建关系层**（`pathway.py`）：表格行 + 段落句子两路抽边；被动句翻转、定语式跳过、
   表格行不当句子；端点对不上实体的**丢弃并登记**，绝不造中间实体。
4. **分层与走线**（`layout.py`）：区室带自上而下；行内按上游重心（barycenter）排，减少交叉；
   DFS 断环后分层，回边不参与分层；正交走线逐条验"不穿盒 + 不与已有线并线"；
   同盒多条边的接点按对方左右摊开；徽章沿路径挑"离框线最远且不在拐角"的点。
5. **三渲染**（`render.py`）：SVG → PDF → PNG，共用同一份几何，谁都不许自己估坐标。
6. **六类校验 + 收口**（`checks.py`）：压框/压字、穿盒、区室、方向、图例一致、命名规范、可追溯率。

## 6. 三条硬规矩（破了就算不合格）

1. **文字绝不压框、也不压字**。任何文字与区室带边框、节点盒边框、图例色块/色条之间，
   净空 ≥5pt；文字之间 ≥3.5pt。判据是**距离**而不是"是否重叠"——区室带和节点盒是容器，
   文字本来就该在里面，用重叠判会把每处正常标注都报成压框。
   `clearance_conflicts` 必须为 0。
2. **线走明处**。连线不许穿节点盒（`edges_through_nodes = 0`）；两条线的同一段不许并在一起
   （间距 <4.5pt 判并线，换一档通道）；同一盒子上多条边必须各有接点，不是全从中心出去。
3. **语义不作假**。关系只在材料写明时画；方向由语法决定（"B 被 A 磷酸化" = A→B）；
   端点对不上就丢弃并登记，不塞假实体；没有表达量就不上色。

三条之外还有一条**排印规矩**：PDF 里的拉丁字母用 base-14 的 Times（正体/斜体），
汉字与希腊字母用 STSong。前者的字宽表是每个阅读器内置的，换机器不会变；
后者没有嵌入，交给查看器替换时字形宽度对不上字身格——`COL1A1` 会被读成 `COL 1A 1`。
PNG 里没有可用的中文斜体字重，基因符号用剪切矩阵合成斜体，保证三种格式一致。

## 7. 编辑（`scripts/edit.py`）

编辑只落在 `pathway_model.json` 上，改完由 `layout.layout()` **整体重算几何**并重跑全部检查——
手改 SVG 会牵动区室带高度、走线通道、图例行数、文字净空四处，改一处必然破坏另三处。

```bash
python scripts/edit.py --out <产出目录> --ops ops.json [--input /input]
```

| op | 参数 | 说明 |
|---|---|---|
| `set_title` | `text` | 图标题 |
| `set_subtitle` | `text` | 副标题（物种说明）；空串 = 去掉 |
| `rename` | `id`/`label`, `display` | 改显示名（斜体按类别重判，不被规范化改写） |
| `set_kind` | `id`/`label`, `kind` | 改实体类别（形状、斜体跟着变） |
| `set_compartment` | `id`/`label`, `compartment` | 改区室带 |
| `set_expr` | `id`/`label`, `value` | 改表达量 log2FC；`null` = 去掉填色 |
| `add_edge` | `from`,`to`,`relation`,`evidence` | 加边（端点必须已存在，不自动造实体） |
| `remove_edge` | `from`,`to`[,`relation`] | 删边 |
| `set_evidence` | `from`,`to`,`evidence` | 改证据等级（线宽随之变） |
| `note` | `text` | 只进 `revision_log`，不改图 |

改不动的操作**报原因并跳过**（端点不存在、自环、未知关系、边已存在、颜色/等级不合法），
写进 `patch.jsonl` 的 `skipped` 行，不静默吞掉。

## 8. 校验字段（`checks.json`）

| 字段 | 含义 | 合格线 |
|---|---|---|
| `clearance_conflicts` | 文字↔框线 <5pt、文字↔文字 <3.5pt | 0 |
| `edges_through_nodes` | 连线穿节点盒 | 0 |
| `compartment_issues` | 受体不在膜、基因不在核、配体入核 | 空 |
| `direction.down / back` | 正向边 / 回边（反馈环，允许但要报） | 报数 |
| `legend_issues` | 图上有但图例没有、图例有但图上没有、有色阶无图例 | 空 |
| `naming_issues` | 基因未斜体、蛋白/复合物被斜体、显示名重复、名为空 | 空 |
| `traceability` | 有来源定位的元素占比 | 1.0 |
| `encoding.expr / width_by` | 填色与线宽各编码了什么 | 如实 |
| `dropped_text_relations` | 文本里没对上实体而丢弃的关系 | 逐条列出 |
| `canvas / bands` | 画布尺寸、区室带顺序 | 参考值 |

## 9. 异常与退化

| 情形 | 行为 |
|---|---|
| 材料里没有实体 | `cannot_determine`，`checks.json` 写 `{"fatal": "no_entities"}` |
| 只有叙述、没有边表 | 走句子抽取；抽不出关系就画孤儿节点，并在 `notes` 写明"材料未给出关系" |
| 句子片段（"...的启动子结合并...转录"） | 不当关系，登记为 `dropped_text_relations`（`partial=false`），不污染图面 |
| 一端是真实体、一端不是 | 丢弃并计入 `uncertainties`（可能漏了一条真关系） |
| 出现环（负反馈） | DFS 断环，回边不参与分层、走带间通道，`direction.back` 报数 |
| 同一实体多个名字 | 合并，其余进 `aliases`，来源全部保留 |
| 没有 log2FC 列 | 节点白底，`encoding.expr=false`，**不用颜色编码任何数值** |
| 没有 evidence 列 | 线宽固定，图例不出"证据"行 |
| 系统没有 CJK 字体 | PNG 不产，SVG/PDF 仍交付，`uncertainties` 写明 |

## 10. 自查清单（交付前逐条过）

- [ ] `checks.json`：`clearance_conflicts = edges_through_nodes = 0`，`traceability = 1.0`
- [ ] `compartment_issues / legend_issues / naming_issues` 均为空
- [ ] 图例只列图上真用到的关系类型，且形状/颜色/端点与图面一致
- [ ] 基因斜体、蛋白正体；同一实体没有两个节点
- [ ] 打开 `pathway.svg` 能看到 `<text>`，五个图层名齐全（不是一整张 path）
- [ ] `pathway.pdf` 中文能选中、能搜索，打开不报字体缺失
- [ ] `pathway.png` 300dpi，缩到单栏 85mm 图注仍能读
- [ ] `entities.csv` / `edges.csv` 每行都有 `source` 定位
- [ ] `result.json` 契约键全部为实体路径（不是 null）
- [ ] `python scripts/selfcheck.py` 返回 PASS

## 11. 文件清单

```
SKILL.md                        本文件
README.md                       给人读的用法与设计取舍
GITHUB_URL.txt                  开源地址
scripts/run.py                  主入口：材料 → 模型 → 图 → 校验 → 产物
scripts/edit.py                 改图：10 种操作 + 复检
scripts/core.py                 材料发现、抽取、定位、result.json 契约
scripts/naming.py               实体类别、命名规范、同义名合并
scripts/pathway.py              关系语法、证据分级、图例、模型审计
scripts/layout.py               区室分层、barycenter 排序、正交走线、净空自证
scripts/render.py               SVG / 矢量 PDF / 300dpi PNG 三渲染
scripts/checks.py               压框压字、穿盒、区室、方向、图例、命名、可追溯
scripts/emit.py                 模型 → 产物（run 与 edit 共用的唯一出口）
scripts/textkit.py              中英混排宽度（实测字宽表）、上下标、化学式
scripts/selfcheck.py            打包自检（配额、凭证、示例指标、五种结构、编辑链路）
references/naming-rules.md      实体命名与合并规则
references/relation-grammar.md  八类关系的图面语法与文本识别
references/compartment-and-export.md 区室约束与投稿前导出检查表
environment/resources.yaml      运行时与可选组件、降级策略
examples/example-input/         示例输入（TGF-β/SMAD：实体表 + 互作表 + 叙述）
examples/example-output/        示例产物（干净生成）
examples/example-output-edited/ 示例产物（应用 ops.json 之后，含 patch/edit_report）
examples/example-ops/ops.json   示例编辑操作
```
