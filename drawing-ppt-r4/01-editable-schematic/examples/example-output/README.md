# 示例输出（示例，不是正式案例结果）

这一组文件是本 Skill 在 `examples/example-input/` 上的**运行示例**，
用来说明接口与完整流程，**不是**平台固定案例的答案，也不代表任何评测成绩。

## 输入

`examples/example-input/`
- `case.json` — 契约键（11 个产物）
- `task.md` — 任务说明
- `materials/entities.csv` — 7 个实体，带分组
- `materials/relations.csv` — 7 条关系（含 from/to/type/label）
- `materials/notes.md` — 文献摘录（含一条实体表里没有的关系，用于演示"丢弃并登记"）

## 复现

```bash
python scripts/run.py --input examples/example-input --out /tmp/exout --work /tmp/exwork
python scripts/selfcheck.py --out /tmp/exout      # 期望退出码 0
```

## 产物

| 文件 | 说明 |
|---|---|
| `schematic.svg` | 分层源件：`layer-title/groups/edges/nodes/labels/legend`，文字为 `<text>` |
| `schematic.png` | 300dpi 预览。**提交给平台的包里不含这张位图**：平台预检把 png/pdf 判为 `unsupported Skill resource` 会直接拒收；`python scripts/run.py` 一跑就会生成，成品可看 `GITHUB_URL.txt` 指向的仓库 |
| `entities.csv` | 7 个实体，每行带 `文件#T1R2` 形式的定位 |
| `relations.csv` | 7 条关系，含类型与方向 |
| `legend.csv` | 2 项图例，由图中实际用到的类型反推 |
| `checks.json` | 重叠 0 / 溢出 0 / 标签压节点 0 / 标题图例压图形 0 / 可追溯率 1.0 |

## 这个示例特意覆盖的四个点

1. **下标**：`CO₂` 用"缩小数字 + 基线位移"排，不依赖字体有 U+2082 字形。
2. **双编码图例**：绿=促进（实心箭头），红=阻断（平头 ⊣），灰度打印也能分。
3. **分组框**：外部条件 / 水岩反应 / 储层响应三个语义分区，跨区连线加留白。
4. **诚实降级**：`notes.md` 里有一句"沉淀物占据孔隙喉道，抑制孔隙度上升"，
   其中"沉淀物"在实体表里不存在，所以这条关系**被丢弃不画**，
   并在 `result.json.uncertainties` 里登记 —— 图宁可不全，也不能出现材料里没有的实体。
