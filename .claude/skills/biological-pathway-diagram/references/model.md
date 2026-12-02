# 机制模型接口

模型是从实际材料提取后的中间表示，不能要求用户预先给出本格式，也不能用示例代替读取材料。

顶层 `title`、`groups`、`nodes`、`edges`。兼容 entities/relations/compartments 别名。每个对象 ID 全图唯一，以英文字母起始。groups 顺序是布局带顺序：id、label、可选 kind=membrane；具体节点可用 box=[x,y,width,height] 指定布局。

nodes：id、label、kind、group、sources；可选 aliases、species、state、value。sources 为真实文件+页/段/图/数据行定位的列表；相同标签但不同 ID 的对象不会合并。kind 支持 gene/protein/complex/receptor/metabolite/cell/phenotype/family。未知定位可省 group，进入 unlocalized。label 可包含换行，中文可用；字号保持 16 SVG 单位，长标签扩大高度。

edges：id、from、to、kind、sources；可选 label、direct、certainty、uncertain、reversible。from/to 优先稳定 ID；唯一别名可解析，有歧义则拒绝。关系支持 activate/inhibit/binding/association/phosphorylate/ubiquitinate/recruit/transport。direct=false 或 certainty=indirect/hypothesis/uncertain 使用虚线。from_port/to_port 可写 {side: left/right/top/bottom, fraction: 0..1} 调整图面端点。这不是生物学“真实端口”，只控制布局。

数值映射：encoding={field,unit,range:[min,max],source}，节点 value 使用该尺度；统一插值和色标，只接受范围内数值。缺数据不创建 encoding。其他科学编码由 Agent 按来源定制并在图例解释。

## 最小合成例

```json
{
  "title":"Synthetic pathway example",
  "groups":[{"id":"cyto","label":"Cytoplasm"}],
  "nodes":[
    {"id":"A","label":"Protein A","kind":"protein","group":"cyto","sources":["Synthetic example, sentence 1"]},
    {"id":"B","label":"Protein B","kind":"protein","group":"cyto","sources":["Synthetic example, sentence 1"]}
  ],
  "edges":[{"id":"ab","from":"A","to":"B","kind":"inhibit","sources":["Synthetic example, sentence 1"]}]
}
```

保存 example.json，运行 `python scripts/pathway.py build example.json example-output`，预期 SVG 中 A→B 为 T 端、两实体和边带来源、图例含 inhibit；运行 vector.py 得真实 PNG/PDF。该例不包含真实科学结论。

## 局部编辑

`{"edits":[{"id":"A","expect_text":"Protein A","text":"Protein A (revised)"}]}`。也可设 attributes，允许 x/y/width/height/fill/stroke/stroke-width/points/d/transform/font-size。复杂多段文字先给具体 text/tspan 添加唯一 ID。expect_sha256 可用于原子树的版本前置条件。返回 changes.json 记录请求 ID 和实际改变的祖先子树；这些祖先变化不是对其他实体的修改授权。

自动路由保证不穿节点矩形；不能证明线交叉、科学内容或读图可用性。必须真实渲染检查，按任务约束处理拥挤/分面。
