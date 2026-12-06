---
name: apparatus-route
description: 把实验装置清单、管路连接与工艺步骤解析成「实体—连接—步骤—流向」四张中间表示表，再据此绘制可编辑的实验装置示意图与技术路线图（SVG + 嵌入字体的 PDF + PNG 预览 + 自检报告）。当任务给出 case.json / task.md（或等价的装置清单、方法段落、SOP 文本），要求画装置图、流程图、技术路线图，或要求“图能追溯到输入、能被别人改、能复跑”时使用。不用于纯数据图表（折线、柱状、误差棒）、统计建模或论文排版；也不判断实验方案本身的科学合理性。
---

# 实验装置与技术路线图（apparatus-route）

## 这个 Skill 解决什么

科研材料里的“装置怎么搭、步骤怎么走、物料从哪来到哪去”通常散落在清单、字段和段落里。直接让模型画图，常见结果是：部件名对不上原文、管路被凭空补齐、箭头反向、编号错位、图例与图形不一致，最后只交一张栅格图。

本 Skill 固定一条流水线：

```
case.json / task.md
   → ① 结构化中间表示（entities / connections / steps / flows / stages，每条带 JSON 指针与原文引文）
   → ② 布图（装置分层图 + 阶段泳道 + 图例 + 溯源编号）
   → ③ 双后端导出（同一 scene graph → SVG 文本 + PDF CID TrueType 子集）
   → ④ 自检（13 项几何与语义检查）→ 失败则扩画布重排一次
   → ⑤ result.json（artifacts / sources / uncertainty / changes / output_contract 回填）
```

关键约束：**不针对任何示例硬编码**。部件名、连接、步骤、阶段全部从输入现读；输入字段名不同（`apparatus` / `equipment` / `装置`，`connections` / `piping` / 管路，`steps` / `protocol` / `操作步骤`）走同一套语义识别；JSON 稀疏时回退到正文章节。

## 何时调用 / 何时不调用

调用：

- 输入是装置清单 + 管路/接口描述 + 操作步骤（任一为 JSON、任一为正文均可），任务要求装置示意图、流程图、技术路线图之一或组合；
- 要求交付可编辑源文件（SVG/Office/分层文件）与导出件，并要求元素可追溯、可复核、可复跑；
- 需要在图上同时表达“空间/接口关系”和“时间/阶段顺序”。

不调用：

- 纯数值图表（XRD 谱、柱状图、误差棒、拟合曲线）——用绘图库直接画数据，本 Skill 只做装置与流程的结构图；
- 只评价实验方案科学性、只做文献综述、只做论文排版；
- 输入里既没有装置/步骤信息、也没有可解析的正文（此时按下方“异常处理”返回 `status: blocked`，不要编造部件）。

## 输入约定

标准输入目录（平台运行时固定）：

```
/input/case.json     # 结构化材料，schema 不固定
/input/task.md       # 任务说明，可含步骤编号、箭头、装置清单
```

解析规则（`src/extract.py`）：

| 目标 | 识别的键（大小写不敏感，中英混用） | 备注 |
|---|---|---|
| 实体 | `apparatus` `equipment` `device(s)` `component(s)` `instrument(s)` `unit(s)` `vessel` `reactor` `装置` `设备` `部件` `仪器` `组件` | 列表项取 `name/label/id/title/名称`；`reagents/materials/试剂/材料` 归为物料实体 |
| 连接 | `connections` `piping` `tubing` `links` `edges` `接口` `管路` `连接` | 端点别名 `from/to`、`source/target`、`from_unit/to_unit`、`上游/下游`；字符串 `A → B`、`A 流入 B`、`A 由 B 转入 C` 也可 |
| 步骤 | `steps` `procedure` `protocol` `operations` `workflow` `步骤` `操作` `工序` | 取 `no/order/index/step` 作编号；正文中 `1.`、`（1）`、`第1步`、`Step 1:`、`①②` 均可 |
| 阶段 | `stages` `phases` `milestones` `route` `阶段` `环节` | 无显式阶段时按顺序每 3 步自动分段，并在 `inferred: true` 标注 |
| 流向 | `flows` `streams` `feed` `effluent` `流向` `物料` | 无介质标注时按连接方向补 `未标注介质`，方向仍来自原文 |

同一实体在不同位置重复出现时按规范化名称合并，保留全部指针。连接端点无法匹配已有实体时：先在已有实体里做唯一包含匹配；仍不唯一则按“文中提到的单元”新建实体，`origin: connection_mention`、`confidence ≤ 0.9`，不丢弃、不擅自改接。

## 输出约定

输出目录（默认 `results/`，平台运行时为 `/app/output`）：

| 文件 | 作用 |
|---|---|
| `ir_entities.json` / `.csv` | 实体表：id、名称、类别、来源指针、原文引文、置信度 |
| `ir_connections.json` / `.csv` | 连接表：src、dst、介质/标签、来源指针、是否文本推断 |
| `ir_steps.json` / `.csv` | 步骤表：编号、标题、细节、阶段、关联实体、来源指针 |
| `ir_flows.json` / `.csv` | 流向表：from、to、物料、对应连接、来源指针 |
| `ir_full.json` | 五张表 + 约束 + output_contract + 告警的合并视图 |
| `apparatus_route.svg` | 可编辑矢量源文件，中文为 `<text>`，按图层分组 |
| `apparatus_route.pdf` | 打印导出件，CID TrueType 子集嵌入（`pdffonts` 应显示 `emb yes`） |
| `apparatus_route.png` | 130 dpi 预览（由 PDF 渲染，与 PDF 同源） |
| `check_report.json` / `.md` | 13 项自检的逐条结果与导出检查 |
| `baseline_naive.*` | 对照：同一输入、不做 IR 的朴素画法（仅用于比较，非正式结果） |
| `compare_skill_vs_baseline.png` | 加载 / 不加载 Skill 的并排对照图 |
| `result.json` | 平台契约：case_id、status、artifacts、sources、uncertainty、changes、output_contract 回填 |
| `run.log` | 本次运行日志，末行 `wall_time_s=` 与 manifest 对齐 |

`result.json` 的 `status` 取值：`ok`（自检全过）、`partial`（有自检失败项，产物仍可用）、`blocked`（输入缺失，无法建模，需在 `uncertainty` 说明缺什么）。

## 调用方式

```bash
# 平台运行时（/input -> /app/output）
python src/reproduce.py --input /input --output /app/output

# 本地/示例
python src/reproduce.py --input examples/case01_serial --output results
python src/reproduce.py --batch examples --output results/robustness   # 多案例
```

可选参数：`--trace`（JSONL 轨迹路径）、`--log`（run.log 路径）、`--no-baseline`（跳过对照图）、`--strict`（自检失败时退出码 1）。

Agent 执行顺序建议：先 `ls /input` 确认真实文件名（可能是 `case.json`/`task.md` 的变体），再跑脚本；脚本对缺失/损坏输入会写 `status: blocked` 而不是崩溃。跑完读 `check_report.json`，若 `status != pass`，先看失败项再决定是否手工调整输入解释（不要改图去迎合检查）。

## 布图规则（`src/layout.py`）

- 装置面板：按连接图做拓扑分层，层内按前驱重心排序减少交叉；左进右出，端口按连接数均分；跨层连接走上方通道（蓝色虚线），回流/反向边绕上并落回目标左端口（紫色虚线）。
- 未出现在任何连接中的单元集中放在“独立单元带”，保留编号，不硬接。
- 技术路线面板：每个阶段一栏，栏内步骤自上而下，阶段间横向箭头推进；阶段里程碑用 ◇ 标注。
- 全部图元写入同一个 `Scene`，SVG 与 PDF 两个后端回放同一份图元，几何不会漂移。
- 图例只列出图中实际出现的类别；每个框带 `E##`、每个步骤带 `S##`，与 IR 表一一对应。

## 自检项（`src/selfcheck.py`）

| 检查 | 含义 |
|---|---|
| TRACE_ENTITY | 每个实体都有 JSON 指针或原文引文，且引文能在输入里找到 |
| ENTITY_COUNT | 绘制框数 = IR 实体数 |
| CONN_ENDPOINTS | 所有连接端点在实体表内 |
| ARROW_GEOMETRY | 箭头起点/终点贴合源出口与目标入口（±1.2 pt） |
| ARROW_DIRECTION | 箭头方向与 IR 的 src→dst 一致（正向右、回流向左） |
| NO_DANGLING_ARROW | 没有悬空箭头 |
| STEP_NUMBERING | 编号连续、与正文顺序一致 |
| STAGE_ORDER | 阶段栏自左向右、栏内自上而下递增 |
| LEGEND_COVERAGE | 出现的类别都在图例里 |
| TEXT_FIT | 文字不越框、不超出画布 |
| NO_OVERLAP | 单元框互不重叠 |
| IR_TABLES | 四表齐全 |
| FLOW_CONSISTENCY | 流向端点与实体表一致 |

失败处理：先自动以 +6% 画布重排一次并重跑自检；仍失败则保留产物、`status: partial`，并在 `result.json.uncertainty` 写明失败项。

## 异常处理

| 情况 | 行为 |
|---|---|
| `case.json` 缺失 | 只用 `task.md` 走正文回退；`status` 至少 `partial`，`uncertainty` 注明 |
| JSON 解析失败 | 不中止，按纯文本处理 JSON 原文；记录 `JSON_INVALID` |
| 没有任何实体 | 输出占位图（说明“输入无可识别装置”），`status: blocked`，**不编造部件** |
| 连接端点不在清单 | 唯一包含匹配优先；否则新建 `connection_mention` 实体并降置信度，`uncertainty` 列出 |
| 实体过多/层数过深 | 压缩层数到 6 列、缩小间距，`layout notes` + `uncertainty` 提示 |
| 文字溢出 | 自检 TEXT_FIT 失败 → 扩画布重排一次 |
| 缺中文字体 | `fonts.py` 依次尝试 Arphic / Droid / Noto / 文泉驿 / 系统字体；都没有则 PDF 会缺字，`font_check` 报 `pdf_embedded: false` |
| PDF→PNG 失败 | 依次尝试 `pdftoppm`、`pdftocairo`，仍失败则跳过 PNG，SVG/PDF 仍交付 |
| 输入含多项并行支路 | 当前按主序列 + 分支连接绘制；并行步骤不会自动合并成并行泳道（见限制） |

## 限制（如实说明）

- 只画“装置/步骤/流向”结构图，不做数据图表、不做数值拟合、不判断方案科学性；
- 文本宽度用字体度量估算，极端窄框可能出现 1–2 pt 级误差，自检按 0.8 pt 容差覆盖；
- 并行支路、循环终止条件目前按主序列 + 回流边表达，尚未生成独立并行泳道；
- 阶段若无显式字段，按步数自动分段，`inferred: true`，不代表原文真的这样分阶段；
- PDF 字体随环境变化（容器内为 AR PL SungtiL GB），版式按同一字体度量，跨机器打开版式基本一致但不逐像素相同。

## 最小调用示例（示例，不是平台案例结果）

```bash
python src/reproduce.py --input examples/case01_serial --output /tmp/demo
head -20 /tmp/demo/ir_entities.csv
python -c "import json;d=json.load(open('/tmp/demo/result.json'));print(d['status'], d['summary'])"
```

示例输入 `examples/case01_serial/` 为自建教学样例（9 台装置 + 8 条连接 + 9 步 + 3 阶段），输出见仓库 `results/` 目录；示例结果已标注为示例，不冒充任何正式测试案例。
