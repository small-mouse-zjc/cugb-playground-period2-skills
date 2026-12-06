# 03 生物机制图与通路图 · pathway-mechanism-figure

把一个生物机制/通路材料编译成**可逐条核查**的机制图：可编辑 SVG、嵌入字体的 PDF、300 dpi PNG，外加实体表、边表、区室表、数值映射表和 12 项自检报告。

图的每一个元素都有出处，图例由绘图字典自动生成，改一个标签能重新导出——这三件事是本包的全部设计目标。

## 一分钟跑通

```bash
python -m pip install -r requirements.txt
python src/reproduce.py --case examples/demo_case --out results
```

输出（`results/`）：`figure.svg` `figure.pdf` `figure.png` `entities.csv` `edges.csv` `compartments.json` `data_map.csv` `legend.csv` `validation.json` `validation.md` `result.json` `run.log`。

示例案例的 `model.json` 已经写好；换成自己的材料时，只需要按 `SKILL.md` 第 4 节写一份 `model.json`，其余全自动。

## 它解决的具体问题

| 常见错误 | 本包的处理 |
|---|---|
| 名词平铺成圈、随意连线 | 先写实体—边表，边必须有触发词与材料行支撑，孤立节点判 fail |
| 不分激活/抑制 | 8 种关系映射到固定的箭头端+尾端组合，图例从同一张表生成 |
| 上下游颠倒 | 深度由正向边最长路径计算，`forward` 边不递增即 fail |
| 跨膜受体画在膜内 | 受体必须覆盖整条膜带的几何判据；非转运连线穿越膜带即 fail |
| 图例与配色不符 | 图例扫描“图上实际用了什么”再回字典取文案，`V07` 反查对称差 |
| 只出位图 | SVG 文字为 `<text>`、PDF 内嵌 TrueType 子集、PNG 由 PDF 光栅化 |
| 标注数值找不到来源 | 每个 `log2FC` 必须有 `data_map.csv` 行，且该数值要出现在所指材料行里 |

## 目录

```
SKILL.md                 Skill 本体（平台加载入口，含模型规范与异常处理）
README.md                本文件
arm_manifest.json        复现清单（entrypoint/environment/execution/expected_outputs/trace/handoff）
Dockerfile               干净环境（Debian + poppler + 可嵌入的 CJK TrueType 字体）
requirements.txt         reportlab / pypdf / Pillow
GITHUB_URL.txt           作品链接
docs/encoding.md         编码与图例生成规范
examples/demo_case/      示例案例（材料、任务、模型）——示例，不是正式评测结果
src/reproduce.py         入口
src/pathfig/             语义字典、模型校验、证据索引、布局、场景、SVG/PDF 后端、自检
tools/selfcheck_package.py  交付前包结构自查
results/                 示例案例的真实运行产物
traces/trace.jsonl       真实执行轨迹（由程序写入，非手写）
```

## 设计要点

**模型先于图形。** `model.json` 只有实体、边、区室、证据，没有坐标。坐标全部由布局算法从语义推导：纵向按区室，横向按上下游深度，反馈边分配独立车道。这样“图画错了”首先表现为“模型说错了”，可以定位。

**同一场景图，两个后端。** `scene.py` 产出一份与后端无关的图元列表，`svg.py` 与 `pdf.py` 各自渲染。因此 PDF 与 SVG 的几何完全一致，箭头不是 SVG `<marker>`，在 PDF 里也是真实路径。

**证据是四元组。** `{doc, line, quote}`，PDF 再加 `page`。校验不止查“文件存在”，还要查引文是该行子串、该行提到相关实体、该行含关系触发词——三条都过才算可回溯。

**自检是几何的。** `V05` 在画出来的坐标上判“受体是否跨满膜带”“实体是否越带”“连线是否非法穿越膜带”，`V12` 判文字是否互相压盖。模型再漂亮，画错一样 fail。

## 已知限制

- 布局不做全局交叉最小化；10–25 个实体最合适，稠密时图会变宽（`V11` 会提示）。
- 证据强度取自材料表述，不替代数据库交叉验证。
- 不判断机制本身是否成立；它保证的是“图说的就是材料说的”。
- 无 CJK 字体时退化为拉丁转写，`result.json` 里 `degraded_text=true`。

## 环境

Python ≥ 3.9；运行期依赖 `reportlab`、`pypdf`、`Pillow`，外部命令 `pdftoppm`（poppler-utils，用于 300 dpi PNG）与 `pdftotext`（PDF 材料取文本）。CJK 字体优先使用 TrueType 轮廓字体（`Droid Sans Fallback` / `WenQuanYi`），因为 reportlab 不能嵌入 CFF/OTF 形式的 Noto CJK。

## 示例声明

`examples/demo_case/` 是为说明接口而构造的示例：通路骨架改写自 KEGG hsa04010，材料中的 log2FC 与 p 值为**演示用虚构值**，图中脚注已注明。它不是组织方的正式评测案例，也不代表任何真实测量结果。
