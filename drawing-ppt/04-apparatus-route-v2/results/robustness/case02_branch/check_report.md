# 自检报告

状态：**pass**（13/13 项通过）

| 检查项 | 结果 | 说明 |
|---|---|---|
| TRACE_ENTITY | PASS | 12/12 实体可回溯到输入指针或原文引文 |
| ENTITY_COUNT | PASS | 绘制单元 12 / IR 实体 12 |
| CONN_ENDPOINTS | PASS | 10 条连接端点全部落在实体表内 |
| ARROW_GEOMETRY | PASS | 10 条箭头线：起点/终点分别贴合源单元出口与目标单元入口 |
| ARROW_DIRECTION | PASS | 箭头方向与 IR 中的 src→dst 一致（正向向右，回流向左） |
| NO_DANGLING_ARROW | PASS | 所有箭头终点落在目标单元的边框/接口上，无断头箭头 |
| STEP_NUMBERING | PASS | 步骤编号连续且与正文顺序一致：[1, 2, 3, 4, 5, 6, 7, 8] |
| STAGE_ORDER | PASS | 阶段分栏自左向右推进，栏内步骤自上而下递增 |
| LEGEND_COVERAGE | PASS | 图例覆盖图中出现的 8 类单元图形 |
| TEXT_FIT | PASS | 所有文字位于所属框体内且未越出画布 |
| NO_OVERLAP | PASS | 单元框互不重叠 |
| IR_TABLES | PASS | 四表齐全：entities=12, connections=10, steps=8, flows=12, stages=3 |
| FLOW_CONSISTENCY | PASS | 12 条流向记录的端点与实体表一致 |

## 导出检查

- PDF 字体嵌入：True [{'name': 'BZWJZZ+BousungEG-Light-GB', 'type': 'CID TrueType', 'emb': 'yes yes yes'}]
- SVG 文本元素：81（中文为 `<text>`，未转曲）
- SVG `<path>` 元素：21（仅线条与箭头）
