# apparatus-route ｜实验装置与技术路线图 Skill

从 `case.json` + `task.md` 解析出「实体—连接—步骤—流向」四张结构化表，再据此布图，导出可编辑 SVG、嵌入字体的 PDF、PNG 预览与自检报告。适用于装置清单 / 管路接口 / 操作步骤 / 阶段划分这类科研材料；不处理纯数据图表。

- 版本：2.0.0
- 挑战：`challenge-9034312d`（玻尔 Playground 第二期第 04 题）
- 入口：`python src/reproduce.py --input /input --output /app/output`
- 许可：随作品提交，供评审与复用

## 1. 它解决什么问题

| 常见失败 | 本 Skill 的做法 |
|---|---|
| 部件名与输入对不上 | 每条实体带 JSON 指针与原文引文，自检逐条回查 |
| 管路被凭空补齐 | 只画输入中记录（或正文明确写出）的连接；端点不明时标 `connection_mention` 并降置信度 |
| 箭头方向反了 | 方向来自 `from→to`；回流边单独走向，几何自检核对箭头终点与端口 |
| 步骤编号与正文错位 | 编号取 `no/order/index` 或正文序号，自检校验连续性与阶段栏顺序 |
| 图例与图形不一致 | 图例只列图中实际出现的类别，自检核对覆盖 |
| 只有截图、中文变方框 | SVG 用 `<text>`，PDF 用 CID TrueType 子集嵌入（`pdffonts` 显示 `emb yes`） |

## 2. 目录

```
arm_manifest.json      提交清单（路径、执行记录、验收项）
README.md              本文件
Dockerfile             可复现镜像（python:3.11-slim + 中文字体 + poppler）
requirements.txt       matplotlib / fonttools / numpy
SKILL.md               Agent 调用说明（触发条件、输入输出、异常处理、限制）
GITHUB_URL.txt         作品链接
PACKAGE_REPORT.md      交付报告（哪些是真实跑出来的、耗时、失败重跑）
src/reproduce.py       入口：读输入 → IR → 布图 → 双导出 → 自检 → result.json
src/extract.py         schema 容忍的解析器（JSON 指针 + 正文回退）
src/layout.py          IR → 场景图（分层装置图 + 阶段泳道 + 图例）
src/scene.py           与后端无关的图元
src/render_svg.py      SVG 后端（<text>，无转曲）
src/render_pdf.py      PDF 后端（matplotlib pdf.fonttype=42）
src/selfcheck.py       13 项几何 / 语义自检
src/baseline_naive.py  对照基线：不做 IR 的朴素画法
src/compare.py         并排对照图
examples/              三个自建示例（串行 / 分支+回流 / 纯正文）
results/               真实运行产物 + run.log
traces/trace.jsonl     真实执行轨迹（JSONL，逐事件）
```

## 3. 安装与运行

```bash
python -m pip install -r requirements.txt          # matplotlib, fonttools, numpy
python src/reproduce.py --input /input --output /app/output
```

本地示例：

```bash
python src/reproduce.py --input examples/case01_serial --output results
python src/reproduce.py --batch examples --output results/robustness
```

Docker：

```bash
docker build -t apparatus-route .
docker run --rm -v "$PWD/input:/input" -v "$PWD/out:/app/output" apparatus-route
```

不传 `--input` 时：存在 `/input/case.json` 就用 `/input`，否则用 `examples/case01_serial`；不传 `--output` 时输出到包内 `results/`。注意：在包内重跑会覆盖 `results/` 并重写 `run.log`，`arm_manifest.json` 中的 `wall_time_s` 对应交付前最后一次运行（4.96 s），复跑耗时以新的 `run.log` 为准。

## 4. 输入

```
/input/case.json    # 结构不固定；缺省时走正文回退
/input/task.md      # 任务说明；可含编号步骤、箭头、装置清单
```

字段识别（大小写不敏感、中英混用）：

- 实体：`apparatus` `equipment` `devices` `components` `instruments` `装置` `设备` `部件` `仪器`；`reagents/materials/试剂` 归为物料实体
- 连接：`connections` `piping` `tubing` `links` `管路` `接口`；端点 `from/to`、`source/target`、`from_unit/to_unit`、`上游/下游`
- 步骤：`steps` `procedure` `protocol` `operations` `步骤` `操作`；编号 `no/order/index`，正文 `1.`、`（1）`、`第1步`、`①`
- 阶段：`stages` `phases` `milestones` `阶段`
- 流向：`flows` `streams` `feed` `effluent` `流向`

任何字段名都不写死在示例值上：解析器在全 JSON 树里按语义键匹配，示例中的部件名、连接、步骤均未进入代码。

## 5. 输出

`results/`（或 `/app/output`）：

| 文件 | 说明 |
|---|---|
| `ir_entities.json/.csv` | 实体表：id / name / kind / origin / provenance / confidence |
| `ir_connections.json/.csv` | 连接表：src / dst / label / medium / kind / provenance / inferred |
| `ir_steps.json/.csv` | 步骤表：no / title / detail / stage / apparatus_refs |
| `ir_flows.json/.csv` | 流向表：from / to / material / 对应连接 |
| `ir_full.json` | 五表合并 + 约束 + output_contract + 告警 |
| `apparatus_route.svg` | 可编辑源文件：`<text>` 文本、分层 group、E##/S## 编号 |
| `apparatus_route.pdf` | A3 横向，CID TrueType 子集嵌入 |
| `apparatus_route.png` | 130 dpi 预览（由 PDF 渲染） |
| `check_report.json/.md` | 13 项自检 + 导出字体检查 |
| `baseline_naive.*` | 对照：离线朴素质证，仅用于比较 |
| `compare_skill_vs_baseline.png` | 加载 / 不加载对照 |
| `result.json` | case_id / status / artifacts / sources / uncertainty / changes |
| `run.log` | 运行日志，末行 `wall_time_s=` |

## 6. 方法

1. **结构化中间表示**：解析器遍历 JSON 树，按语义键收集实体、连接、步骤、阶段；无匹配时用正文编号段、箭头串、方向动词（流入/通入/转入/送入…）回退。每条记录保留 `pointers` 与 `quote`。
2. **布图**：装置面板按连接图做拓扑分层（DFS 去环，最长路径定层，层内按前驱重心排序），端口按连接数分配，正向边走正交折线，跨层与回流边走上/下通道并标虚线。路线面板按阶段分栏、步骤自上而下、阶段间横箭头。
3. **双导出**：`layout` 只产出 `Scene` 图元；`render_svg` 与 `render_pdf` 回放同一份图元，几何一致。PDF 通过 `pdf.fonttype=42` 嵌入字体子集。
4. **自检**：从 `scene.meta` 重新测量框、端口、箭头端点、文字包围盒，逐项与 IR 对照；失败则 +6% 画布重排一次，仍失败保留产物并写 `partial`。

## 7. 验证（本包内真实运行）

| 案例 | 实体 | 连接 | 步骤 | 阶段 | 自检 |
|---|---|---|---|---|---|
| `examples/case01_serial` | 12 | 8 | 9 | 3 | 13/13 pass |
| `examples/case02_branch` | 12 | 10 | 8 | 3 | 13/13 pass |
| `examples/case03_textonly` | 11 | 5 | 7 | 3 | 13/13 pass |

导出检查：`pdffonts` → `BZWJZZ+BousungEG-Light-GB  CID TrueType  Identity-H  emb yes`；`pdftotext` 可提取中文。SVG 中文为 `<text>`（`grep -c '<text' results/apparatus_route.svg`）。

## 8. 限制

- 不做数据图表、不做数值拟合、不判断方案科学性；
- 并行支路目前按主序列 + 分支连接表达，未生成独立并行泳道；
- 无显式阶段字段时按每 3 步自动分段，标 `inferred: true`；
- 文本宽度按字体度量估算，自检容差 0.8 pt；
- PDF 版式随环境字体变化（容器内为 AR PL SungtiL GB），跨机器打开内容一致、像素级不保证。

## 9. 示例说明

`examples/` 下三个案例为自建教学样例，用于说明接口与复跑流程，**不是**平台固定案例，也不冒充其答案。`results/` 中的图由这些示例真实运行得到。
