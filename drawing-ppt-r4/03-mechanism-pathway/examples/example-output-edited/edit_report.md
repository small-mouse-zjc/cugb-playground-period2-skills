# 编辑报告

## 生效的操作

- set_title：None（"TGF-β/SMAD 通路驱动肌成纤维细胞活化的机制图" → "TGF-β/SMAD 通路驱动肌成纤维细胞活化的机制图（修订版）"）
- rename：E8（{"display": "SKI", "kind": "protein", "compartment": "nucleus", "expr": -1.4, "italic": false} → {"display": "SKI", "kind": "protein", "compartment": "nucleus", "expr": -1.4, "italic": false}）
- set_kind：E10（{"display": "ACTA2", "kind": "protein", "compartment": "cytosol", "expr": 1.6, "italic": false} → {"display": "ACTA2", "kind": "protein", "compartment": "cytosol", "expr": 1.6, "italic": false}）
- set_evidence：SMAD4 → SERPINE1（moderate → strong）
- add_edge：SMAD3 -[activate]-> SERPINE1
- remove_edge：COL1A1 -[activate]-> 肌成纤维细胞活化
- note：示例编辑：改标题、提证据等级、补一条弱边、删一条表型边

## 跳过的操作（没做就是没做，不静默吞）

- 无

## 重算后的检查

| 检查 | 结果 |
|---|---|
| 文字压框 | 0 |
| 连线穿节点 | 0 |
| 区室错误 | 0 |
| 图例一致 | OK |
| 可追溯率 | 100% |

几何是按改后的模型**整份重算**的：节点宽高随新文字重算，区室带高度、走线通道、图例行数跟着联动，所以不会出现「文字撑出框」「图例少一行」这类手改才会有的问题。
