---
name: research-data-chart
description: 从真实表格生成或局部编辑可复核科研图表，为每个标记保留原始数值、误差、系列、行列或单元格和可编辑 SVG 对象 ID。
---

# 科研数据图表生成与编辑

1. 读取 /input/case.json、task.md、实际源表和原图。先明确图型、样本、分组、横纵坐标、单位、误差、筛选、顺序、修改范围及目标文件。Excel 记录指定工作表及坐标；公式只读工作簿保存的缓存值，未缓存时按题意重算或标明缺口。图片参考可用于版式校准，数值从题面给定源表取。
2. 用原表头配置 [chart.md](references/chart.md) 的脚本接口。CSV、TSV、XLSX 支持柱状、折线、散点、热图和箱线图。未给数值保留缺失，折线断开；误差须有原始定义，可使用对称值或上下分开的幅度。原表上下界先计算与中心值的差，附转换公式和原坐标。不根据差异自行添加显著性。柱图包含零基线；若题面明确断轴、不同量纲双轴或多面板，可用预装绘图库、按相同数据表和清单核对并标出断口或对应轴。
3. 生成 SVG、PDF、PNG、point-map.json、chart-spec.json 和 export-check.json。源数据哈希固定，每条点记录可反查真实坐标、原值、绘图值和 SVG 对象。箱线保留参与计算的每个观察值与分位数规则。移动原图对象走 guarded edit；需要根据数据和样式一起改图时，锁定数据文件和非目标列/设置，再重跑并比较点清单。
4. 打开真实 PDF/PNG，按外观及数值复查图示、轴、标度、刻度顺序、单位、误差端点与图例。要求特殊字体时先检测是否安装及覆盖字形；要求特定格式或色彩空间时以渲染后检查为准。用点清单分别抽查每组首尾、极值、缺值和一条误差；若手工转换记录转换前后数值及公式。
5. 底稿在 /app/work，实际可编辑交付与相关证据在 /app/output。result.py inspect 打印原 output_contract。依据合同起草 result-draft.json，保留精确 case_id、真实产物/主结果、来源、变更与有关不确定性。用 result.py finish --draft /app/work/result-draft.json --artifact chart.svg 检查并输出 result.json。对实际交付的 PDF/PNG 和映射表分别加 --artifact。区分缺源数据、不能判定和工具失败，保留可验证部分及原因。

生成用 Python 3.10+、Matplotlib 3.8+，XLSX 需要 openpyxl 3.1+。优先使用运行环境已有库。局部 SVG 编辑需要 Inkscape、CairoSVG 或 PyMuPDF 之一。命令及合成示例见 [chart.md](references/chart.md)。
