# 科研数据图表：生成与编辑

源数据表进，能投稿的图出去；图上的每根柱、每个点都能回到源数据的某一行某一列。

## 目录

```
SKILL.md                    平台入口：触发、输入、步骤、异常
README.md                   使用与方法说明
GITHUB_URL.txt              本题作品公开链接
environment/resources.yaml  依赖与输出声明
scripts/chart.py            数据 → 图 → SVG/PNG/PDF + data_map + 检查表
scripts/edit.py             按样式指令重绘，留痕 patch.jsonl
scripts/selfcheck.py        包体与产物自检
examples/                   最小输入、样式指令、示例产出说明
preview/                    一次真实运行的产物（示例，非正式案例）
```

## 安装

```bash
pip install matplotlib            # 唯一非标准库依赖
# 中文字体任一：Microsoft YaHei / Noto Sans SC / SimHei / 文泉驿
```

## 快速开始

```bash
python scripts/chart.py --input examples/case.example.json --out preview
python scripts/edit.py  --case examples/case.example.json \
                        --ops examples/ops.example.json --out preview_edit
python scripts/selfcheck.py --root . --output preview
```

## 输入

```json
{
  "case_id": "CASE-02",
  "title": "不同氮处理下叶片酶活性",
  "data": {"columns": ["处理", "氮水平", "SOD活性", "标准差"],
           "rows": [["CK", "低氮", 42.1, 3.2], ["CK", "正常氮", 55.6, 4.1]]},
  "chart": {"type": "bar", "x": "氮水平", "y": "SOD活性",
            "series": "处理", "error": "标准差", "y_unit": "U·mg⁻¹"},
  "style": {"fig_width": 5.6, "fig_height": 3.8}
}
```

`data` 也可以是对象数组或 `data_path` 指向的 CSV（首行表头）。`chart.type` 支持 `bar / line / scatter / box / heatmap`。

## 输出

| 文件 | 说明 |
|-|-|
| `chart.svg` | 可编辑矢量件；文字是 `<text>`；图元 id 为 `bar:<系列>:r<行号>`、`point:<系列>:r<行号>`、`series:<系列>`、`cell:r<行号>` |
| `chart.png` / `chart.pdf` | 300 DPI 位图与矢量件，TrueType 42 号嵌入 |
| `data_map.csv` | `element_id, mark_type, series, row_in_source, x_value, y_value, x_field, y_field, source` |
| `style_profile.json` | 生效的样式与图型配置，重跑复现同一张图 |
| `check_report.md` | 源数据、图型与图元数、轴标签与单位、图元→数据、图例、空值/量级、导出 |
| `result.json` | 结构化结果，含 `case_id`、`status`、`uncertainty`、`change_log` |

`row_in_source` 按含表头的行序记：表头是第 1 行，第一条数据是第 2 行。这样任何人拿着 CSV 就能定位到具体单元格。

## 方法

1. **字段定位不靠列序**。按列名匹配（大小写不敏感），找不到就报错并列出实际列名，不猜。
2. **图元 id 写进矢量件**。matplotlib 的 `set_gid` 会落成 SVG 的 `id`，`grep 'id="bar:CK:r2"' chart.svg` 就能定位到第二行数据对应的柱子。
3. **单位转 mathtext**。`U·mg⁻¹`、`μm`、`°C` 转成数学排版，避开字体缺上标字形导致的方框；中文缺字体会在 `uncertainty` 明确写出。
4. **图例不压数据**。默认放坐标区上方横排，柱状图另按数据最大值留 12% 顶空。
5. **样式即配置**。字号、画布、配色、图宽、图例位置全在 `style_profile.json` 里，`edit.py` 只改这些键，数据不重算。
6. **检查报告可执行**。七项检查的结论都带证据（行数、列名、单位串、元素个数），不是"检查通过"四个字。

## 限制

- 不选统计方法、不算 p 值；传入显著性标记列则原样画。
- 不做多面板拼版，也不做示意图；跨类型组合请用示意图 Skill。
- 热图只支持单行向量色阶，不做聚类与行列注释。
- 图元 id 覆盖 bar/point/dot/cell/box/series；折线与散点的逐点定位以 `data_map.csv` 为准（matplotlib 的 PathCollection 不支持逐点 id）。

## 自查

`scripts/selfcheck.py` 检查：十个必需文件、SVG 图元 id 数量与形式、`<text>` 可编辑、PNG/PDF 体积、`data_map.csv` 行数、`style_profile.json`、`result.json` 九字段、资源上限。失败退出码 1。

## 维护

- 新增图型：在 `draw()` 里加分支，并在 `data_map` 写入对应元素。
- 改配色：`scripts/chart.py` 顶部 `PALETTE`，或在 `style.palette` 里传。
- 改版式：`STYLE` 字典的 `fig_width/fig_height/font_size/title_size`，或按题传 `style`。

## 许可

自研脚本与文档，可自由复用与修改，保留出处即可。
