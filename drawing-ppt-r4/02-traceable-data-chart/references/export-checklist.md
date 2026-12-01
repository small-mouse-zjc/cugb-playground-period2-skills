# 投稿前导出检查表

按顺序过一遍，每条都能在产物里找到对应证据。

## 一、图本身

- [ ] 图型与任务要求一致（柱/线/散/箱/热），退化了就在报告里写明
- [ ] 轴角色与任务说明一致；没画的列在 `notes` 里有交代
- [ ] 纵轴有名字**且**有单位（`孔隙度 (%)`，不是 `孔隙度`）
- [ ] 柱状图基线为 0；不是 0 就得有正当理由并写进报告
- [ ] 双轴图：两侧都有轴标题，报告"读图前提"里写明各曲线对应哪侧
- [ ] 热图：有色阶图例，端点值 + （对数时）中点几何均值都在
- [ ] 误差线：线长 = ±SD/±SE，含义写在图注或报告里；来源列可查
- [ ] 样本量 n 记录在 `chart_model.json.n` 与报告里
- [ ] 图例项数 = 有数据的系列数（不多不少）

## 二、文字与版面

- [ ] 文字不压框、不压字：`checks.json.overlap_text_conflicts = 0`
- [ ] 文字压框的判据是净空 ≥5pt（含旋转文字按旋转后包围盒）
- [ ] 标题、图号、轴标题、刻度、图例、格内数值都在 `chart.svg` 的文字图层里
- [ ] 字号：基准 12pt 起，缩到单栏 85mm（约 240pt 宽）时刻度仍 ≥6pt
- [ ] 化学式写规范（CO₂ 带下标），不出现 `CO2`

## 三、可编辑性

- [ ] `chart.svg` 里是 `<text>` 而不是转曲 path
- [ ] 图层名齐全：`layer-title / layer-legend / layer-axis / layer-ticks / layer-axislabel / layer-marks / layer-lines / layer-error`
- [ ] `chart_model.json` 能独立驱动重画（改完跑 `layout_plot()` 即得新图）
- [ ] 改过的图有 `patch.jsonl`，每条含改前/改后/依据

## 四、文件与格式

- [ ] `chart.pdf`：矢量、中文可选中可搜索、无字体缺失告警、无方框
- [ ] `chart.png`：300dpi，纯 RGB，无 CMYK 依赖；灰度打印下仍能靠明度区分类别
- [ ] 线宽 0.8–1.6pt，最细不小于 0.5pt（缩版后仍可见）
- [ ] 空值不当 0：`checks.missing` 与报告一致
- [ ] `data_map.csv` 每行都有 `source_cell` 且 `match = OK`
- [ ] `result.json` 契约键全部指向实体文件

## 五、机器可读回执

- [ ] `checks.json`：`backcalc_fail = 0`、`reconcile_fail = 0`、`overlap_text_conflicts = 0`、`traceability = 1.0`
- [ ] `checks.csv`：长表可贴进评审表，`result` 列无 FAIL
- [ ] `export_report.md`：五节齐全（图与数据 / 反算对账 / 标注与图例 / 读图前提 / 已知限制）
- [ ] `revision_log.md`：改了什么都写了，等人确认的项也写了
- [ ] `python scripts/selfcheck.py` → PASS
