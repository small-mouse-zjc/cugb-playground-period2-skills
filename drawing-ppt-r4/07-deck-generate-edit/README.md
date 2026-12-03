# 07 · 学术 PPT 生成与编辑（页级局部编辑 + 版本差异 + 回退）

题号 `ppt-6ad93034`。方向只取一个：**已有汇报稿的页级局部编辑**——按指令改指定页，其余页 byte 级不动，每轮出新版本并给出页级差异，任何版本可回退。

包内不预置任何 pptx / png：示例起始稿与四张示例图都由脚本读内容源现场生成，平台预检只看到文本。

## 目录

```
SKILL.md                        技能说明与八步法
README.md                       本文件
GITHUB_URL.txt                  公开地址
environment/resources.yaml      运行依赖
scripts/deckedit.py             主程序：读模型、执行 op、写版本、出差异、校验、导出
scripts/render.py               pptx → PDF → PNG，三级降级
scripts/gen_example_figure.py   生成四张示例图（流程 / 转化率 / 稳定性 / 积碳）
scripts/make_example_deck.py    读 deck_spec.json 生成 14 页 16:9 起始稿
scripts/selfcheck.py            质量门（72 项）
examples/deck_spec.json         14 页内容源：版式、文案、字号阶梯、页脚标题
examples/ops.example.json       第一轮 ops（normalize / retarget / set_text ×4）
examples/ops.round2.json        第二轮 ops（delete / move / insert / set_figure）
examples/template.example.json  版式参数
preview/                        第一、二轮产物：deck.pdf（全 14 页）/ 6 张抽样页图 / deck_model.json / diff.md / result.json / versions
（回退验证由 selfcheck.py 在临时目录跑通后清理，不占包体）
```

## 复现

```bash
cd scripts
python gen_example_figure.py --out ../figures
python make_example_deck.py --spec ../examples/deck_spec.json --figures ../figures --out ../starting_deck.pptx
python deckedit.py --deck ../starting_deck.pptx --ops ../examples/ops.example.json  --out ../preview --template ../examples/template.example.json
python deckedit.py --deck ../starting_deck.pptx --ops ../examples/ops.round2.json --out ../preview --template ../examples/template.example.json
python selfcheck.py
```

## 两轮做了什么

| 轮次 | 操作 | 结果 |
|-|-|-|
| v1 | `normalize` 清截断与化学式下标、`retarget` 第 3 页改评审口径、`set_text` 四处（第 6/8 页主张、第 3 页第 3 条、第 4 页来源行） | 6 条全落地，0 问题 |
| v2 | 删第 14 页备份页、第 9 页挪到第 7、第 11 页后插"下一步"页（克隆第 5 页母版）、第 4 页换流程图 | 4 条全落地，页数仍 14，页码重排 6 处 |
| v3 | `--revert 1` | 回到 v1 内容，母版号记 1，同样出 PDF/PNG |

## 与 06 题的区别

06 是"从论文生成整份 deck"；本题不重排版、不重建母版，只做点状修改，并把"改了什么、能不能退"变成结构化的 `diff.md` 与 `versions/index.json`。
