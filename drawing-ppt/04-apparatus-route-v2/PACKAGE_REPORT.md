# PACKAGE_REPORT ｜04 实验装置与技术路线图（apparatus-route v2.0.0）

交付对象：玻尔 Playground 第二期第 04 题，挑战 `challenge-9034312d`。
本报告只陈述包内真实内容与真实运行记录；未提交任何接口、未申请任何凭据、未上传仓库。

---

## 1. 一句话结论

包内 `src/reproduce.py` 在宿主环境真实执行 19 次（含开发期迭代与交付前 3 次正式运行），最近一次 canonical 运行 **4.96 s、exit 0、13/13 自检通过**，产出 SVG（80 个 `<text>`、8 个图层组）、PDF（CID TrueType 子集，`emb=yes`）、PNG 预览、四张中间表示表与 `result.json`。

## 2. 文件清单

### 2.1 顶层（提交契约）

| 文件 | 来源 | 大小 | 说明 |
|---|---|---|---|
| `arm_manifest.json` | 静态编写（数值取自真实运行） | 9.5 KB | paper / entrypoint / environment / execution / expected_outputs / trace / handoff |
| `README.md` | 静态编写 | 7.2 KB | 目录、安装、运行、输入输出、方法、验证、限制 |
| `SKILL.md` | 静态编写 | 10.6 KB | Agent 调用说明；YAML frontmatter 仅 `name` + `description` |
| `Dockerfile` | 静态编写，**未 build** | 0.7 KB | `python:3.11-slim` + 中文字体 + poppler；本沙箱无 docker |
| `requirements.txt` | 静态编写 | 0.1 KB | matplotlib / fonttools / numpy |
| `GITHUB_URL.txt` | 静态编写 | 0.1 KB | 第一行为指定仓库路径 |

### 2.2 代码（全部真实执行）

| 文件 | 作用 |
|---|---|
| `src/reproduce.py` | 入口：读入 → IR → 布图 → 双导出 → 自检 → result.json；带 trace/run.log 记录、失败重排、blocked 占位 |
| `src/extract.py` | schema 容忍解析：语义键匹配 + 正文回退 + 连接端点解析 + 阶段推断 |
| `src/layout.py` | 分层装置图、端口分配、正交/跨层/回流/同级走线、阶段泳道、图例、画布自适应 |
| `src/scene.py` | 与后端无关图元 + 图层顺序 |
| `src/render_svg.py` | SVG 后端（`<text>`、`<g id="layer-…">` 图层） |
| `src/render_pdf.py` | PDF 后端（`pdf.fonttype=42`，CID TrueType 子集） |
| `src/selfcheck.py` | 13 项几何/语义自检 + `pdffonts`/SVG 文本审计 |
| `src/baseline_naive.py` | 对照基线（不做 IR 的朴素画法，明确标注非真实 base-agent 运行） |
| `src/compare.py` | 并排对照图 |
| `src/verify_package.py` | 包级自检（manifest 路径、wall_time、trace、SVG/PDF、缓存与软链），本次 31 项全过 |

### 2.3 示例输入（自建教学样例，非平台案例）

| 文件 | 特点 |
|---|---|
| `examples/case01_serial/` | 串行装置 + 显式 stages：12 实体 / 8 连接 / 9 步 / 3 阶段 |
| `examples/case02_branch/` | 字段名不同（`equipment`/`piping`/`protocol`/`phases`/`streams`）+ 膜分离回流 + 分支：12 / 10 / 8 / 3 |
| `examples/case03_textonly/` | 无装置字段，仅正文：正文回退得到 11 实体 / 5 连接 / 7 步 / 3 阶段 |

### 2.4 结果（真实运行产物）

| 文件 | 来源 | 说明 |
|---|---|---|
| `results/apparatus_route.svg` | 真实运行 | 33.7 KB，可编辑，8 个图层组，80 个 `<text>` |
| `results/apparatus_route.pdf` | 真实运行 | 68.8 KB，A3 横向，字体嵌入 |
| `results/apparatus_route.png` | 真实运行（由 PDF 渲染） | 169.9 KB，130 dpi |
| `results/ir_entities|connections|steps|flows.json/.csv` | 真实运行 | 四张中间表示表 |
| `results/ir_full.json` | 真实运行 | 五表合并 + 约束 + 告警 |
| `results/check_report.json/.md` | 真实运行 | 13 项逐条结果 |
| `results/result.json` | 真实运行 | case_id / status / artifacts / sources / uncertainty / changes |
| `results/baseline_naive.*` | 真实运行 | 对照基线（脚本化，非真实 Agent 轨迹） |
| `results/compare_skill_vs_baseline.png` | 真实运行 | 并排对照 |
| `results/run.log` | 真实运行 | 末行 `wall_time_s=4.96` |
| `results/robustness/case02_branch/*` | 真实运行 | 4.31 s，13/13 |
| `results/robustness/case03_textonly/*` | 真实运行 | 4.30 s，13/13 |
| `traces/trace.jsonl` | 真实运行 | 327 事件 / 19 次运行 |

## 3. 真实运行记录

### 3.1 交付前正式运行

| # | 输入 | 命令 | 耗时 | exit | 自检 |
|---|---|---|---|---|---|
| 1 | `examples/case02_branch` | `python src/reproduce.py --input … --output results/robustness/case02_branch` | 4.31 s | 0 | 13/13 pass |
| 2 | `examples/case03_textonly` | 同上 | 4.30 s | 0 | 13/13 pass |
| 3 | `examples/case01_serial` | `python src/reproduce.py --input … --output results` | **4.96 s** | 0 | 13/13 pass |

### 3.2 开发期迭代（同一脚本、不同代码版本，均写入 trace）

- 共 16 次开发运行（11:05–11:16 UTC），全部为真实执行，无手工补写。
- **失败 2 次，均触发自动重排并二次运行**：
  1. `NO_OVERLAP`（首版层内间距不足，单元框相撞）→ 改为按内容自适应列宽/间距后通过；
  2. `ARROW_GEOMETRY`（回流边终点落在目标框上沿而非接口）→ 改为落到左端口，并新增“同级边”类型后通过。
- 另有若干次因解析缺陷重跑：`medium` 字段被误当成物料实体、`stages[].steps` 被当成新步骤、正文“升至 180 °C”被“至”字误切为两个实体、要求段落被误判为步骤序列。修复后两会话案例的 warnings 从 5 降为 0。

### 3.3 异常路径实测

| 输入 | 结果 |
|---|---|
| `case.json` 只有 `case_id`、无装置 | `status: blocked`，输出占位页，不编造部件 |
| `case.json` 非法 JSON、正文含装置与箭头 | 记录 `JSON_INVALID`，正文回退成功，13/13 pass |

## 4. 验收自检（`python src/verify_package.py`）

31 项全部 PASS，覆盖：

- manifest 七个必备字段；`paper.challenge_id = challenge-9034312d`；
- manifest 声明的 28 个路径全部存在；`wall_time_s` 与 `results/run.log` 完全一致（4.96 = 4.96）；
- trace 327 行全部可解析，事件数/运行数与 manifest 一致，覆盖 读入→解析→布图→导出→自检→结果 六个阶段；
- SVG：80 个 `<text>`、8 个图层组、viewBox；
- PDF：`CID TrueType / Identity-H / emb yes`，`pdftotext` 可提取中文（未转曲）；
- 无 `__pycache__`、`.DS_Store`、`.pyc`、符号链接；
- `result.json` 六个契约字段齐全且 `status=ok`。

导出实测：

```
$ pdffonts results/apparatus_route.pdf
name                        type          encoding     emb sub uni
BZWJZZ+BousungEG-Light-GB   CID TrueType  Identity-H   yes yes yes
$ pdftotext results/apparatus_route.pdf - | head -1
光催化 CO2 还原制甲酸：装置连接与技术路线
```

## 5. 加载 / 不加载 Skill 的差异

同一 `case01` 输入：

| | 不加载（`baseline_naive.py`） | 加载（本 Skill） |
|---|---|---|
| 依据 | 按正文逐行取框，30 字截断 | IR 四表 + 连接图分层 |
| 单元 | 8 个正文行框 | 12 个实体，含 3 个仅存在于 JSON 的物料 |
| 连接 | 相邻框串联，方向与原文无关 | 8 条记录连接，方向取 `from→to`，回流/跨层单独样式 |
| 编号 | 无 | S01–S09，与 `steps` 顺序逐条对应 |
| 图例 | 无 | 7 类单元 + 3 类线型，仅列实际出现者 |
| 溯源 | 无 | E##/S## + JSON 指针 + 原文引文 |
| 自检 | 无 | 13 项，可复跑 |

并排图：`results/compare_skill_vs_baseline.png`。基线是脚本化对照，**不是**真实 base-agent 会话录像，报告中未据此声称任何“效率提升百分比”。

## 5.1 体积与文件数

- Skill 本体（`SKILL.md`、`README.md`、`arm_manifest.json`、`requirements.txt`、`GITHUB_URL.txt`、`Dockerfile`、`PACKAGE_REPORT.md`、`src/`、`examples/`）：**24 个文本文件 / 161 KB**，符合平台“单文件 ≤500 KB、文本合计 ≤2 MB、≤50 个文本文件”的 Skill 资源约束。
- `results/`（46 个文件，含 PNG/PDF 二进制）与 `traces/` 为运行产物，按平台约定“runtime artifacts may be binary and are retained independently”单独计量；整包 zip 1.41 MB。

## 6. 未完成 / 已知限制

1. **Dockerfile 未实际 build**：本沙箱无 docker 可执行文件；仅做了语法与依赖层面的静态检查。
2. **未在平台固定 3 个案例上运行**：本环境拿不到 `/input/case.json` 真实内容，交付前用 3 个自建样例覆盖“串行 / 分支+回流 / 纯正文”三种结构。
3. **并行支路**：按主序列 + 分支连接绘制，没有独立并行泳道。
4. **阶段推断**：无显式阶段字段时按每 3 步自动分段，`inferred: true`，不代表原文真实分期。
5. **PDF 版式**随环境字体变化（容器内 AR PL SungtiL GB），内容一致、像素级不保证。
6. `results/` 是示例运行产物，不是平台案例答案；`examples/` 与 `results/` 均已在 README/SKILL 中标注。

## 7. 复跑方式

```bash
unzip 04-apparatus-route.zip -d 04-apparatus-route
cd 04-apparatus-route
python -m pip install -r requirements.txt
python src/reproduce.py --input examples/case01_serial --output /tmp/rerun
python src/verify_package.py
```

平台运行时：`python src/reproduce.py --input /input --output /app/output`。
