---
name: deck-edit
description: 对已有学术汇报 PPT 做页级局部编辑：改主张、压要点、换受众口径、中译英、插页删页挪页、换图、清理化学式下标；每轮输出新版本与页级差异，任何版本可一键回退。
---
# deck-edit：按指令做页级局部编辑的学术 PPT 技能

给一份已经存在的学术汇报稿，按 ops 指令做页级修改：改主张、压要点、换受众口径、中译英、插页、删页、挪页、换图、清化学式下标；每轮产出新版本 + 页级差异，任何版本都能一键回退。

## 什么时候用

- 汇报稿已经存在，导师/评审提了具体修改意见，需要"只动被点名的页"，其余页保持原样。
- 同一份稿子要投三个场合（组会、答辩、同行报告），需要按受众改口径而不是重做。
- 改到第 N 版后要回答"跟上一版差在哪、能不能退回去"。

不适用：从论文从零生成整份稿（那是论文转 deck 的技能）；纯模板美化（不改内容只调主题）。

## 输入

| 文件 | 必需 | 说明 |
|-|-|-|
| `deck.pptx` | 是 | 起始稿。所有编辑在它上面就地改，母版、主题、未被点名的页保持不动 |
| `ops.json` | 是 | 本轮操作清单，见下表；`evidence` 字段登记本轮新引入的数值 |
| `template.json` | 否 | 版式参数（画布尺寸、页边距、字号阶梯、配色）。缺省时只用 deck 自身格式 |

本包不预置任何 pptx / png：示例起始稿与四张示例图都由脚本读 `examples/deck_spec.json` 现场生成（见"示例自举"）。

`ops.json` 骨架：

```json
{"case_id": "deck-edit-002",
 "limits": {"min_pages": 5, "max_pages": 20, "claim_chars": 46, "notes_max_overlap": 0.55},
 "ops": [{"op": "compress", "page": 6, "keep": 2, "max_chars": 26}]}
```

## 运行契约

- 技能装到 `/skills/weekly-skill`，入口 `scripts/deckedit.py`。
- 输入读 `/input/case.json` 与 `/input/task.md`；工作区 `/app/work`，产出写 `/app/output`。
- `result.json` 必须带 `case_id` 与 `output_contract` 要求的全部字段。
- 可编辑产物（pptx）必须同时给真渲染的 PDF 与逐页 PNG；渲染失败要在 `render.status` 里写明降级原因，不许用示意图冒充。

```bash
python scripts/deckedit.py --deck deck.pptx --ops ops.json --out out --template template.json
python scripts/deckedit.py --deck deck.pptx --revert 1 --out out     # 回退到 v1
```

## 示例自举

没有现成稿子时，三步造出可跑的示例：

```bash
python scripts/gen_example_figure.py --out figures          # 四张示例图：流程、转化率、稳定性、积碳
python scripts/make_example_deck.py --spec examples/deck_spec.json --figures figures --out starting_deck.pptx
python scripts/deckedit.py --deck starting_deck.pptx --ops examples/ops.example.json --out out --template examples/template.example.json
python scripts/deckedit.py --deck starting_deck.pptx --ops examples/ops.round2.json --out out --template examples/template.example.json
```

`deck_spec.json` 是 14 页的内容源：每页写 `layout`（cover / content / figure）、`kicker`、`claim`、`bullets`、`source`，图页再加 `figure` 与 `caption`；字号阶梯与页脚标题也在里面。改文案只改这个文件，版式由 `make_example_deck.py` 保证一致。

## 八步法

1. **读模型**：把每页解析成 kicker / claim / bullets / footer / notes，记下每个文本框的序号、坐标、字号。后续所有操作都按这个模型定位，不靠硬编码坐标。
2. **定基线**：`versions/index.json` 为空时，起始稿即 v0；非空时以最后一版为新基线，形成链式版本。
3. **抽证据池**：把整份起始稿出现过的数字收进池子（`24000 h-1` 与 `24000` 视为同一个数）。页面上的数值只能来自这个池子，新引入的数值必须在 op 的 `evidence` 里登记。
4. **逐条执行**：一条 op 一个目标，成功的记进 `diff`，失败的写进 `skipped` 并给原因，绝不静默丢弃。单条失败不中断其余。
5. **重排页码**：插页/删页/挪页之后，把每页右下角的 `N / 总数` 全部重写，页码跟着页序走。
6. **写版本**：新建 `versions/vNN/`，落 `deck.pptx`、`model.json`、`diff.md`；`diff` 按 claim 对齐，输出新增、删除、移动、改写四类，整段顺移合并成一行。
7. **导出**：png/pdf 走 PowerPoint COM → LibreOffice → matplotlib 复核图三级降级，每一级的成败写进 `engine_log`。
8. **校验**：页数区间、空主张、主张超长、缺来源行、未登记数值、备注复述页面，逐项记 `error`/`warn`；有 error 时 `status` 只能是 `partial`。

## 操作表

| op | 关键字段 | 做什么 | 拒绝条件 |
|-|-|-|-|
| `normalize` | — | 全 deck 清截断与悬垂标点、化学式数字降下标 | — |
| `set_text` | `page`, `target`(claim/kicker/bullet:n/source:n/footer:n), `text` | 换指定文本框的文字，保留原有格式 | 目标框不存在 |
| `compress` | `page`, `keep`, `max_chars` | 只留前 k 条要点，每条截到分句边界 | 页不存在 |
| `retarget` | `page`, `audience`(导师/评审/同行) | 按受众换主语与措辞，控制主张长度 | 受众档未登记 |
| `translate` | `page` | 术语表 + 短语表转英文，未覆盖词原样保留并计数 | — |
| `insert_page` | `after`, `claim`, `bullets`, `kicker`, `locator`, `clone_from` | 克隆一页结构做母版（色条、分隔线、页码、页脚一起带），只换文字 | 母版页没有标题框 |
| `delete_page` | `page`, `min_total` | 删页，低于下限拒绝 | 已到下限 |
| `move_page` | `page`, `to` | 挪页 | 页码越界 |
| `set_figure` | `page`, `image` | 换图保位置：沿用原图框的左上角与宽度 | 图片不存在 |

## 输出

`output/` 下固定这些件：

- `deck.pptx`：当前版本的可编辑稿
- `deck.pdf`：全 14 页真渲染件；`slide_NN.png`：6 张抽样页图（封面 / 路线图 / 方法 / 结果 / 新增页 / 结论），控制包体用
- `deck_model.json`：当前版本的页级模型，可供下游核对
- `diff.md`：与父版本的页级差异 + 本轮操作回执
- `versions/vNN/`：每个版本的快照与差异，`index.json` 记版本链
- `result.json`：`case_id`、`status`、`version`、`parent_version`、`pages`、`ops`、`diff`、`issues`、`outputs`、`versions`、`render`、`uncertainty`

## 校验口径

- **数值**：页面出现的每个读数都要能在证据池里找到；找不到就是 `error`，`status` 降为 `partial`。
- **主张长度**：默认 46 字，超了记 `warn`；压缩只在分句边界切，不留半句和省略号。
- **来源行**：每页必须有 `来源：§章节 ¶N`，缺了记 `warn`。
- **备注**：讲稿与页面文字的字符重合度超过 0.55 记 `warn`，避免念稿。
- **页数**：默认 5–20 页，超出记 `error`。

## 异常处置

| 现象 | 原因 | 处置 |
|-|-|-|
| `insert_page` 报"没有可识别的标题框" | 母版页全是图形没有文本 | 换 `clone_from` 指一页标准文本页 |
| 化学式仍是 `6H2O` | 该框没有被任何 op 写过 | 跑一次 `normalize`，它按 run 级修，不整段重写 |
| 页面出现未登记数值 | 新写的句子带了新读数 | 在该 op 的 `evidence` 里登记，或改回原读数 |
| `render.status = review_only` | 本机既无 Office 也无 LibreOffice | 交付时注明这是复核图，不能当渲染件 |
| 回退后 `pages` 变少 | 回退目标版本本身就是少页版 | 正常，diff 会显示页数变化 |

## 质量门

`python scripts/selfcheck.py` 在临时目录里从零生成四张图与 14 页起始稿，重跑两轮编辑 + 一次回退，逐项核对包结构、交付件、差异、版本链、化学式下标、页码连续、包体上限与"包内无二进制资源"（共 72 项），全部通过才允许提交。
