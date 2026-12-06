---
name: pathway-mechanism-figure
description: 把生物机制文字/材料转成可逐条核查的机制图与通路图（可编辑 SVG + 嵌入字体 PDF + 300dpi PNG，附实体表、边表、区室表、数值映射表与 12 项自检）。用于题目要求“画机制图/通路图/信号转导示意图”“把论文段落变成机制图”“标注激活抑制与区室位置”等场景；不适用于纯装饰插图、统计图表（柱/线/散点）或需要 3D 结构渲染的场合。
---

# 生物机制图与通路图

把材料变成一张图，同时产出这张图的证据链：每个实体、每条边、每个数值都能回到材料的某一行，图例由绘图字典自动生成因而不会与图形打架，任何人改一个标签都能重新导出三种格式。

**核心立场**：图不是插图，是一组可被逐条质疑的论断。因此本 Skill 不允许“先画图、后补来源”，而是先写出 `model.json`（实体—边—区室—证据），再由表布图。图画错通常不是画不好，而是模型里就没有说清楚。

## 1. 何时用、何时不用

用：
- 输入是机制描述文字、论文段落、通路条目、PDF 正文，要求输出机制图/通路图/信号示意图；
- 要求区分激活与抑制、标出跨膜与核内位置、标出反馈环、给出图例；
- 要求交付可编辑源文件并能重新导出。

不用：
- 只要统计图（用绘图库直接画，别用本流程）；
- 只要装饰性示意图（本流程会强制来源标注，反而累赘）；
- 需要蛋白三维结构/分子对接图（本流程只做二维通路拓扑）。

## 2. 快速路径

```bash
# 1) 看材料有哪些行可引用（拿到 doc:line 定位）
python src/reproduce.py --case /input/case.json --out /app/work/probe   # 无 model 时自动产出 draft_model.json + extraction_report.md

# 2) 按第 4 节的规范写 /app/work/model.json（这是唯一需要“思考”的一步）

# 3) 出图 + 自检 + 三份导出 + 证据表
python src/reproduce.py --case /input/case.json --model /app/work/model.json \
    --out /app/output --trace /app/work/trace.jsonl

# 4) 读 /app/output/validation.md；有 fail 就按第 8 节改，重跑
```

退出码：`0` 全部自检通过；`2` 图已出但有自检失败（`result.json` 里 `status=partial`，必须看 `validation.md`）；`3` 缺模型（只写了草稿，没有出正式图）。

## 3. 工作流（六步，不要跳）

1. **读材料**：`case.json` 的 `materials` 是事实依据。PDF 用 `pdftotext -layout` 取文本，按页+行定位。不要用题目标签或领域常识补造材料里没有的实体。
2. **建索引**：`provenance.MaterialIndex` 已按“文档 → 页 → 行”建好，`evidence={doc,page,line,quote}` 四元组即定位。行号从 1 开始。
3. **抽实体**：凡是材料里被当作作用主体的分子/复合物/细胞类型/区室，各给一个 `ENT_*`。基因与蛋白分开时用 `molecule` 区分（`gene` 画斜体切角框，`protein` 画圆角框）。
4. **抽边**：一句材料里可能有多个关系，逐条拆成边；每条边必须有触发词支撑（“磷酸化”“募集”“抑制”…），并由第 5 节的字典映射到箭头。方向不明的关系**不要猜**，写进 `waivers` 并在 `uncertainty` 里说明。
5. **定区室与拓扑**：每个实体一个 `compartment`，跨膜受体必须 `topology=single_pass` 且放在 `kind=membrane` 的区室，`dock=membrane_span`；周边膜蛋白用 `peripheral_inner` + `dock=membrane_inner`。
6. **出图与自检**：跑 `reproduce.py`，把 12 项自检当验收标准，`fail` 必须清零或逐条解释。

## 4. `model.json` 规范

最小骨架（字段全部必填的已标注 *）：

```json
{
  "schema_version": "1.1",
  "case_id": "取自 case.json",
  "title": "图题：一句话说清机制*",
  "subtitle": "通道说明：颜色/线宽/大小/位置各编码什么",
  "sources": [{"doc": "material.md"}],
  "footnote": "示例数据/限制声明（有则写）",
  "compartments": [
    {"id": "CMP_EC", "label": "细胞外", "kind": "extracellular"},
    {"id": "CMP_PM", "label": "质膜",   "kind": "membrane"},
    {"id": "CMP_CY", "label": "细胞质", "kind": "cytosol"},
    {"id": "CMP_NU", "label": "细胞核", "kind": "nucleus"}
  ],
  "entities": [
    {"id": "ENT_EGFR*", "label": "EGFR*", "canonical": "EGFR", "sublabel": "受体酪氨酸激酶",
     "molecule": "protein", "role": "receptor*", "compartment": "CMP_PM*",
     "topology": "single_pass", "dock": "membrane_span", "aliases": ["ERBB1"],
     "evidence": {"doc": "material.md", "line": 4, "quote": "EGFR 是单次跨膜受体酪氨酸激酶"}*,
     "data": {"log2fc": 2.4, "p": 0.003, "n": 4,
              "source": {"doc": "material.md", "line": 20, "quote": "log2FC = 2.4（p = 0.003，n = 4）"}}}
  ],
  "edges": [
    {"id": "EDG_001*", "source": "ENT_EGF*", "target": "ENT_EGFR*", "relation": "binds*",
     "direction": "forward", "strength": "established", "evidence_type": "direct",
     "label": "结合", "note": "",
     "evidence": {"doc": "material.md", "line": 4, "quote": "细胞外 EGF 与质膜上的 EGFR 结合"}*}
  ],
  "waivers": [{"doc": "material.md", "line": 5, "reason": "为什么这句不画成边*"}],
  "notes": ["布局或判断上的取舍，给复核者看"]
}
```

字段约束：

| 字段 | 取值 | 说明 |
|---|---|---|
| `id` | `ENT_*` / `EDG_*` / `CMP_*` | 前缀错、重复 id 直接 fail |
| `role` | `ligand receptor kinase phosphatase gtpase gef adaptor tf e3_ligase channel complex other` | 决定填充色 |
| `molecule` | `protein gene mrna complex cell metabolite` | 决定形状；`gene/mrna` 画切角框并用斜体 |
| `compartment` | 必须是已声明的 `CMP_*` | 决定纵向位置 |
| `topology` | `soluble secreted single_pass multi_pass peripheral_outer peripheral_inner cytosolic nuclear` | 跨膜类必须落在 `kind=membrane` 区室，否则 fail |
| `dock` | `band_center membrane_span membrane_inner membrane_outer` | 不给就按 topology 推 |
| `depth` | 自动计算，不要手写 | 横向位置 = 正向边最长路径 |
| `relation` | 见第 5 节，闭集 | 不在字典里的关系无法画，直接 fail |
| `direction` | `forward feedback retrograde` | `forward` 必须深度递增；`feedback` 必须回指；`retrograde` 只允许修饰/抑制类 |
| `strength` | `established moderate weak` | 映射线宽 2.6 / 1.9 / 1.3 |
| `evidence_type` | `direct indirect` | 间接画虚线 |
| `evidence` | `{doc,line,quote}`，PDF 加 `page` | `quote` 必须是该行原文子串，且该行要提到相关实体；否则 fail |
| `data.log2fc` | 数值 | 图上标注 `log2FC x`，并强制在 `data_map.csv` 有一行 |

规则要点：
- 一条边一个关系。一句话里“磷酸化并激活”拆成 `phosphorylates`（必要时再加 `activates`），不要合成一个箭头。
- 同一实体的不同定位状态**不要复制成两个节点**（除非确为不同 pool 且标注清楚）；跨区室移动用 `transports` 边指向 `CMP_*`。
- 自环禁止：酶的自我修饰写成“对上游实体的修饰边”（`direction=retrograde`）。
- `waivers` 必须写理由：这是“材料里有关系句但图里不画”的唯一合法出口，自检会检查理由非空。

## 5. 关系—箭头字典（唯一事实来源：`src/pathfig/semantics.py`）

| relation | 中文 | 箭头端 | 尾端 | 语义 |
|---|---|---|---|---|
| `activates` | 激活/促进 | 空心 V 箭头 | 无 | 正调控 |
| `inhibits` | 抑制 | T 形横杠 | 无 | 负调控 |
| `binds` | 结合 | 实心方块 | 实心方块 | 物理结合/成复合物，不隐含方向 |
| `phosphorylates` | 磷酸化 | 实心箭头 | 圆圈 "P" | 激酶→底物 |
| `dephosphorylates` | 去磷酸化 | 实心箭头 | 圆圈 "P" 带斜杠 | 磷酸酶→底物 |
| `ubiquitinates` | 泛素化 | 实心箭头 | 圆圈 "Ub" | 连接酶→底物（常接降解） |
| `recruits` | 募集 | 空心 V 箭头 | 实心菱形 | 定位/装配，不改催化活性 |
| `transports` | 转运 | 实心箭头 | 空心方块 | 跨区室，目标必须是 `CMP_*` |

判读规则（把文字落到字典）：
- “A 磷酸化 B” → `phosphorylates`；“A 去磷酸化 B” → `dephosphorylates`；“A 泛素化 B” → `ubiquitinates`。
- “A 结合 B / A 与 B 形成复合物” → `binds`（无方向）；若材料另有“A 激活 B”，另立一条 `activates`。
- “A 募集 B 到膜上/到复合物” → `recruits`；“B 转位入核/出核/内吞” → `transports`（目标是区室）。二者都用“到”，区别是**目标是不是区室**。
- “A 抑制 B”“A 阻断 B” → `inhibits`；若材料说的是“A 降解 B”，用 `ubiquitinates` + `note` 写降解后果，不要自造箭头。
- 形容词式触发词不算关系：“磷酸化的 EGFR 募集 GRB2”里只有“募集”是边，“磷酸化的”是状态（写进 `sublabel` 或 `note`）。
- 方向不明（“A 与 B 相关”“A 调控 B”）→ 不画边，写 `waivers`；宁可少一条边，不要错一条边。

## 6. 区室与拓扑规则

| topology | 允许的区室 | 画法 | 自检 |
|---|---|---|---|
| `single_pass` / `multi_pass` | `kind=membrane` | 竖向跨过整条膜带，上下各露出 18px | 必须覆盖整条膜带，否则 fail |
| `peripheral_inner` | `cytosol` 或 `membrane` | 贴膜内侧（带顶 4px 起） | 距膜带底 ≤26px，否则 warn |
| `peripheral_outer` | `extracellular` | 贴膜外侧 | — |
| `nuclear` | `kind=nucleus` | 核带内 | 越带即 fail |
| `soluble` / `cytosolic` / `secreted` | 对应区室 | 带内居中 | 越带即 fail |

跨膜判据是几何的：节点框必须同时越过膜带上下边界。连线穿越膜带只有在 `transports` 或端点本身在膜上时才合法，否则判 fail——这一条专门拦“受体画在膜内、把下游画到膜外”的典型错误。

## 7. 数据编码与图例

| 通道 | 编码 | 由谁生成 |
|---|---|---|
| 纵向位置 | 区室 | `compartment.kind` 排序 |
| 横向位置 | 上下游深度 | 正向边最长路径（自动） |
| 填充+描边色 | 分子角色 | `role` → 色板（Okabe–Ito，色盲安全） |
| 节点大小 | `|log2FC|` | `w=104+12·|log2FC|`，`h=48+5·|log2FC|`，截断 2.5；无数据用基线尺寸+虚线边框+`n.d.` |
| 边线宽 | 证据强度 | 2.6 / 1.9 / 1.3 |
| 边线型 | 直接/间接 | 实线 / 虚线 |
| 箭头形状 | 关系语义 | 第 5 节字典 |

图例不是手写的：`scene.py` 扫描“图上实际出现的角色/关系/线宽/线型”再回字典取文案，因此图例与图形不可能不一致；`V07` 还会反查一遍（图上有而图例无、图例有而图上无，都判 fail）。

数值标注规则：图上出现的每个 `log2FC` 都必须在 `data_map.csv` 有一行，且该行 `source_line` 指向的材料行里确实出现这个数字（`V08` 检查）。没有来源的数值不允许上图——这条比“标错来源”更难绕过。

## 8. 自检 12 项与处置

`validation.md` 逐项列出；`fail` 必须处理，`warn` 要能解释。

| 项 | 查什么 | 常见失败与处置 |
|---|---|---|
| V01 | 结构：id、枚举、端点、自环 | 改 `model.json` |
| V02 | 实体可回溯（文档+行+引文+名称出现） | 引文贴错行/该行没提这个实体 → 换行或改 quote |
| V03 | 边可回溯且引文含触发词 | 关系判定缺依据 → 换证据句或降级为 waiver |
| V04 | 方向：正向严格递增、反馈确实回指 | 上下游写反 → 改 `direction` 或交换 source/target |
| V05 | 区室与跨膜几何 | 受体没跨满膜带 / 实体越带 / 越膜连线非转运 |
| V06 | 布局：重叠、越界、孤立节点、断头、连线穿节点 | 调 `--max-iter` 或手工改 `dock`/顺序 |
| V07 | 图例—图面自洽 | 字典缺项（改 `semantics.py` 才算改，不要手改图例） |
| V08 | 数值溯源 | 补 `data[].source`，或删掉图上数值 |
| V09 | 导出：SVG 文字为文本、PDF 字体内嵌可抽取、PNG≥300dpi | 见第 9 节字体处置 |
| V10 | 可编辑：命名图层、实体 id 可定位、改标签重导出 | 见 `tmp/edit/` 下的重导出结果 |
| V11 | 可读性：最小字号、文本密度 | 拆图或减少边标签 |
| V12 | 文本不重叠 | 缩短边标签（≤4 字）、加列间距 |

## 9. 异常处理

- **缺模型**：`reproduce.py` 退出码 3，只写 `draft_model.json` + `extraction_report.md`。草稿是**起点不是答案**，`unresolved` 列表里的每句关系都要人工/模型判定。
- **关系句没画**：`extraction_report.md` 与 `coverage` 步骤会列出“有触发词但没有任何边引用”的句子。要么补边，要么写 `waivers` 说明理由；不许静默丢。
- **同名异义/异名同义**：用 `aliases` 记同义名，`canonical` 记规范名；基因符号斜体、蛋白正体（`molecule` 控制）。同一符号既是基因又是蛋白时，建两个实体并在 `label` 写明（如 `EGFR (mRNA)`）。
- **材料与图示矛盾**：以材料为准，在 `notes` 写明冲突，不要用领域常识覆盖材料。
- **缺方向信息**：不画箭头方向不许猜；`waivers` + `uncertainty`。
- **没有 CJK 字体**：渲染器自动退化为拉丁转写并在 `result.json` 标 `degraded_text`；PDF 只用 TrueType 轮廓字体（Noto CJK 是 CFF，reportlab 不能嵌入，会自动改用 Droid Sans Fallback）。
- **PNG 生成失败**：PDF/SVG 仍然有效，`paths.png` 置空并记 warn，不要伪造。
- **图面过密（>25 实体）**：拆成分图或只保留主通路 + 折叠分支；`V11` 会提示。

## 10. 输出契约

固定产物（`--out` 目录）：`figure.svg` `figure.pdf` `figure.png` `entities.csv` `edges.csv` `compartments.json` `data_map.csv` `legend.csv` `validation.json` `validation.md` `result.json` `run.log`。

`result.json` 关键字段：

```json
{"skill":"pathway-mechanism-drawing","version":"1.1.0","case_id":"…","status":"ok|partial|failed",
 "artifacts":{...},"counts":{"entities":12,"edges":15,"claims_traceable":27,"claims_total":27},
 "validation":{"summary":{"pass":12,"warn":0,"fail":0}},
 "evidence":{"entities":12,"edges":15,"unresolved_relation_sentences":0},
 "encoding":{...},"figure":{"width_px":1560,"height_px":1142},
 "output_contract":{"<case.json 里的字段名>":{"path":"...","present":true}},
 "output_contract_unmapped":[],"uncertainty":[],"limits":[],"changes":[],"wall_time_s":7.0}
```

`case.json` 若带 `output_contract`，其字段名会被逐个映射到真实产物并标 `present`；映射不到的列进 `output_contract_unmapped`，不假装填上。

## 11. 适用范围与限制

- 适配：线性、分支、反馈环、多区室通路；10–25 个实体最合适。
- 布局是“区室带 × 深度列”的确定性布局，不做全局交叉最小化；稠密图会变宽，超过 25 个实体建议拆图。
- 证据强度来自材料表述（“一致报道”/“单一体系”/“推断”），不替代数据库交叉验证。
- 不判断机制本身是否成立，只保证“图说的就是材料说的”。

## 12. 文件与维护

| 路径 | 作用 |
|---|---|
| `src/reproduce.py` | 入口：读输入 → 校验模型 → 布局 → 导出 → 自检 → `result.json` |
| `src/pathfig/semantics.py` | 关系字典、配色、编码公式（改这里才算改规范） |
| `src/pathfig/schema.py` | 模型结构与深度计算 |
| `src/pathfig/provenance.py` | 材料索引与证据校验 |
| `src/pathfig/layout.py` | 区室带/列/车道布局 |
| `src/pathfig/scene.py` `svg.py` `pdf.py` | 同一场景图的三个后端 |
| `src/pathfig/validate.py` | V01–V12 |
| `src/pathfig/extract.py` | 规则抽取草稿 + 覆盖报告 |
| `examples/demo_case/` | 最小示例（标注为示例，不是正式评测结果） |

版本 1.1.0。改字典或编码公式必须同步 `docs/encoding.md` 与图例说明，否则 `V07` 会失败——这是有意设计的防漂移。
