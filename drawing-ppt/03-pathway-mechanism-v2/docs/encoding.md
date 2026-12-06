# 数据编码规范（与 `src/pathfig/semantics.py` 一一对应）

本文件说明图面上每个视觉通道承载什么数据、依据什么公式、图例如何自动生成、自检如何反查。**改这里之前先改 `semantics.py`，改完跑一遍 `python src/reproduce.py`**：`V07` 会在图例与图形不一致时直接失败。

## 1. 通道表

| 通道 | 编码对象 | 空间/样式实现 | 图例来源 |
|---|---|---|---|
| 纵向位置 | 区室 | 按 `compartment.kind` 排序的横向色带（细胞外→质膜→细胞质→细胞核） | 带底色样片 |
| 横向位置 | 上下游深度 | 正向边最长路径深度 → 列；同列多节点分行 | 不单独列图例，由副标题说明 |
| 填充色 + 描边色 | 分子角色 | `ROLES[role].color`，填充取 86% 白化，描边用原色 | 角色样片 |
| 节点宽高 | `\|log2FC\|` | `w=104+12·\|log2FC\|`，`h=48+5·\|log2FC\|`，`\|log2FC\|` 截断于 2.5 | 三个尺寸样片 + 公式 |
| 边框线型 | 有无定量数据 | 无数据：`stroke-dasharray=4,3` + `n.d.` | 虚线样片 |
| 边线宽 | 证据强度 | established 2.6 / moderate 1.9 / weak 1.3 | 三段线样 |
| 边线型 | 直接/间接证据 | `direct` 实线 / `indirect` 虚线 `6,4` | 虚线段样 |
| 箭头端 + 尾端 | 关系语义 | 见 §2 | 每个用到的关系一条样线 |

## 2. 箭头字典

| relation | head | tail | 线色 |
|---|---|---|---|
| activates | `arrow_open`（空心 V） | 无 | `#2F4858` |
| inhibits | `tbar`（T 形杠） | 无 | `#B2182B` |
| binds | `square_filled` | `square_filled` | `#6B7683` |
| phosphorylates | `arrow_filled` | `circle_P` | `#4A3F8F` |
| dephosphorylates | `arrow_filled` | `circle_P_slash` | `#4A3F8F` |
| ubiquitinates | `arrow_filled` | `circle_Ub` | `#4A3F8F` |
| recruits | `arrow_open` | `diamond`（实心菱形） | `#2F4858` |
| transports | `arrow_filled` | `square_hollow`（空心方块） | `#1F6F5C` |

规范依据：激活（空心 V 箭头）与抑制（T 形杠）沿用 SBGN Activity Flow 的调制箭头约定；修饰、募集、转运的尾端符号是本 Skill 的扩展，为的是让“酶促 vs 定位 vs 跨区室”在同一张图上可区分。尾端画在**施动方**一侧，箭头指向**被作用方**。

## 3. 为什么图例不可能画错

1. `scene.build()` 先遍历实际画出的边，收集 `used_relations`（以及 `used_roles` / `used_strength` / `used_evidence`）；
2. 图例只用这些集合回字典取文案与样线，样线由**同一个 `_draw_head` / `_draw_tail`** 绘制；
3. `validate.v07_legend()` 再从模型与 SVG 反推一遍集合，与图例集合做对称差；差集非空即 fail。
4. `v07` 还检查每个角色的色值是否真的出现在 SVG 文本里（防止改了色板忘了改图例）。

## 4. 尺寸公式的可复算性

`data_map.csv` 的 `formula` 列给出每个数值节点的实算过程，例如：

```
w=104+12*|1.8|=126; h=48+5*|1.8|=57
```

复核者拿尺子量图上节点宽 126px、高 57px，就能验证“大小确实编码 |log2FC|”，而不只是看说明。

## 5. 无数据与缺失值的处置

- `data.log2fc` 缺失 → 基线尺寸（104×48）+ 虚线边框 + `n.d.`，图例单独一条说明；不与 `log2FC=0` 混淆。
- 只有 p 值没有效应量 → 不编码大小，把 p 写进 `entities.csv` 的 `data_p` 列，图上不标注（避免“标注数值找不到来源”）。
- 不同量纲（如蛋白 p-ERK 倍数 vs mRNA log2FC）**不共用同一通道**：要么明确换通道，要么不编码并在 `waivers` 说明。
