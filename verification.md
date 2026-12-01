# 本地验证和复跑

本地验证使用合成材料，覆盖九个题目目录。线上固定案例、DeepSeek Harness 和正式评分由主办方运行。

| 范围 | 验证项目 |
| --- | --- |
| 09/09 Skill | 用 skill-creator 校验 YAML，检查名称、UTF-8 文本文件、路径、数量及体积，检查结果合同的正常及失败路径 |
| 4 个示意图 Skill | 用合成案例生成真实可编辑 SVG，检查文字、对象 ID、证据 ID、T 端与箭头，验证目标节点缺失会失败；实际渲染 PNG 与单页 PDF，并检查箭头和 T 端是否出现在导出的像素中 |
| 数据图表 Skill | 用 Matplotlib 实际生成 SVG/PDF/PNG；逐一比对四个数据点、原始 CSV 行与误差字段；检查像素尺寸及重复类目的拒绝路径 |
| 4 个 PPT Skill | 用真实合成模板生成 PPTX，逐个检查模板原有部件、slide layout 关系与讲者备注，定向改一个对象并检查未授权修改；验证二次错误替换被拒绝 |
| PowerPoint 渲染 | 4 个合成 PPTX 均实际导出了单页 PDF 和 PNG 预览 |
| Playground CLI 0.1.59 | 九题均用合成轨迹做本地 dry-run，确认 outputs/ 内有根目录 SKILL.md、GITHUB_URL.txt、辅助脚本和相对示例 |

## 本地复跑

在仓库目录运行以下命令。PyMuPDF 用于示意图的额外实际渲染。PPTX 预览需要本地 PowerPoint 或 LibreOffice，结构测试本身可离线执行。

```bash
python -m pip install "python-pptx==1.0.2" "matplotlib>=3.8,<4" PyYAML PyMuPDF
python check_skills.py --artifacts /path/to/smoke
```

将示例生成目录与正式题包分开。也可以按每个 Skill 的最小例子单独复跑，或换成不同的公开/自有材料测试证据字段、数据分组、局部编辑、输入缺失和真实渲染。比较效果时保持模型、案例、工具约束、语言、受众、导出条件与时间预算一致。记录实际任务完成度、关键事实错误、可回查比例、工具耗时和返工次数。用测试结果描述观察，正式分数以评测为准。
