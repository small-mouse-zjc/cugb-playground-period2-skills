# PACKAGE_REPORT · 03 生物机制图与通路图

挑战 ID：`challenge-83d4f050`　包名：`pathway-mechanism-figure` v1.1.0
状态：**已完成，未提交**（本轮只做包；未调用提交接口、未申请凭据、未推送仓库）

## 1. 做成了什么

输入一段生物机制材料 → 输出一张可被逐条质疑的机制图 + 这套质疑所需的全部证据表。

```
材料(md/pdf) ──► model.json ──► 布局 ──► SVG / PDF / PNG
                   │                      │
                   └── entities.csv / edges.csv / compartments.json / data_map.csv
                                          └── validation.json（12 项自检）
```

`model.json` 只有实体、边、区室、证据定位，**没有坐标**。坐标由语义推导：纵向 = 区室，横向 = 正向边最长路径深度，反馈边走独立车道。于是"图画错了"首先表现为"模型说错了"，可定位、可修。

## 2. 五个评分维度的落点

| 维度 | 具体做法 |
|---|---|
| 实际效果 40 | 12 实体 / 15 边 / 4 区室的完整闭环；8 种关系各有独立箭头端+尾端；跨膜受体几何判据；4 个数值全部 `data_map.csv` 可回溯（27/27 主张定位成功） |
| 使用增益 25 | 一次调用产出 12 个文件；改一条边只需改 `model.json` 一行；确定性布局使复跑字节一致（sha256 相同），不必人工比对 |
| 创新增益 15 | ①实体—边—区室—证据四元组结构化；②箭头语义字典驱动图例自动生成（图例不可能与图形不符）；③区室/跨膜/越膜连线的几何校验；④"改一个标签再导出"的自动探针；⑤关系句覆盖检查（材料里每句关系要么画成边，要么写豁免理由） |
| 可靠体验 10 | 退出码 0/2/3 语义明确；缺模型时给草稿+覆盖报告而非崩溃；字体缺失退化并标记；PNG 失败不伪造；`validation.md` 逐项给处置建议 |
| 生态贡献 10 | `SKILL.md` 含模型规范、字典表、12 项自检、异常处置；`docs/encoding.md` 说明编码与图例生成；`examples/demo_case` 可直接跑通；`tools/selfcheck_package.py` 可复用于其他包 |

## 3. 真实执行的证据

- `results/` 由 `python src/reproduce.py --case examples/demo_case --out results --verify-determinism` 真实产出，退出码 0，`wall_time_s=5.92`（与 `results/run.log` 末行、`result.json` 同源单次测量）。
- `traces/trace.jsonl`：321 条记录、14 次真实运行、13 条失败记录，全部由 `src/pathfig/trace.py` 在运行时追加，非手写。轨迹里真实出现过：
  - `ValueError: invalid literal for int(): 'none'`（PDF 写入器把 `fill="none"` 当颜色）→ 修 `pdf.col()`；
  - `KeyError('width')`（标签布局早于画布尺寸计算）→ 调整 `layout.build()` 顺序；
  - V06 "边标签压住节点"、"连线穿过节点 ENT_CBL" → 重写标签避让 + 回溯边改走侧向出入口；
  - V09 "PDF 字体未内嵌：/Helvetica" → 用 `initialFontName` 消除默认 base-14 资源，并按内容流 Tf/Tj 配对判定"真正用于绘字的字体"；
  - V11 密度阈值误判（把 `GRB2` 当数值）→ 收紧数值正则、密度改为每百万像素；
  - `KeyError('ok')`：证据检查在缺行时未回填 `ok` 字段，已改为显式初始化为 `False`；
  - `wall_time_s` 三次分别取时导致 run.log 与 result.json 差 0.01s → 改为单次测量。
- 异常路径实测：缺 `model.json` → 退出码 3 + `draft_model.json`（20 实体/17 边/2 条未解析）；篡改证据行 → 退出码 2，报"第 999 行不存在""引文与原文不符"。

## 4. 自检结果

`results/validation.md`：**12 项全通过（0 warn / 0 fail）**

| 项 | 内容 | 结果 |
|---|---|---|
| V01 | 结构完整性（id/枚举/端点/自环） | pass |
| V02 | 实体可回溯（文档+行+引文+名称出现） | pass 12/12 |
| V03 | 边可回溯 + 引文含触发词 | pass 15/15 |
| V04 | 上下游方向（正向递增、反馈回指） | pass |
| V05 | 区室与跨膜几何（受体跨满膜带、越膜需转运边） | pass |
| V06 | 布局（重叠/越界/孤立/断头/连线穿节点） | pass |
| V07 | 图例—图面自洽（对称差） | pass |
| V08 | 数值溯源（图上数值 ↔ data_map ↔ 材料行） | pass 4/4 |
| V09 | 导出（SVG 文字为文本、PDF 字体内嵌可抽取、PNG 300dpi） | pass |
| V10 | 可编辑（命名图层、id 可定位、改标签重导出） | pass（svg=True, pdf=True） |
| V11 | 可读性（最小字号、文本密度） | pass |
| V12 | 文本不重叠 | pass（111 个文本对象，0 重叠） |

包结构自查：`python tools/selfcheck_package.py` → 通过（fail 0 / warn 0）；zip 内复检同。

## 5. 交付物

```
03-pathway-mechanism.zip
├── arm_manifest.json       # paper/entrypoint/environment/execution/expected_outputs/trace/handoff
├── SKILL.md                # 平台加载入口（YAML frontmatter: name/description）
├── README.md  Dockerfile  requirements.txt  GITHUB_URL.txt  PACKAGE_REPORT.md
├── docs/encoding.md
├── src/reproduce.py  src/pathfig/*.py  tools/selfcheck_package.py
├── examples/demo_case/{case.json,task.md,material.md,model.json}
├── results/                # figure.svg/pdf/png + 5 张表 + validation + result.json + run.log
└── traces/trace.jsonl
```

zip 顶层直接是 `arm_manifest.json`（包内容不带外层目录），manifest 中每个 `path` 均可在 zip 内找到。

## 6. 已知限制（如实列出）

1. 示例案例的数值是**演示用虚构值**，图内脚注已声明；它不是组织方正式案例，也不代表真实测量。
2. 布局是确定性"区室带 × 深度列"，不做全局交叉最小化；>25 实体建议拆图（V11 会提示）。
3. 证据强度取自材料表述，不做数据库交叉验证；材料没写强度时默认 `moderate`。
4. 关系抽取器是**低召回草稿**（规则+词表），定位与覆盖报告才是它的价值；最终 `model.json` 必须由 Agent/人审定。
5. 无 CJK TrueType 字体时退化为拉丁转写并标 `degraded_text=true`；PDF 只用 TrueType 子集（Noto CJK 的 CFF 轮廓 reportlab 无法嵌入）。
6. 未在 Docker 中实机构建（本环境无 docker），Dockerfile 的构建期冒烟命令与本地执行命令一致，风险集中在该镜像的字体包名。

## 7. 交接说明

- 解压后：`python -m pip install -r requirements.txt && python src/reproduce.py --case examples/demo_case --out results`
- 平台运行：`python src/reproduce.py --case /input/case.json --model /app/work/model.json --out /app/output`
- 复检：`python tools/selfcheck_package.py --zip 03-pathway-mechanism.zip`
- 提交由我方完成，本包不含任何提交动作或凭据。
