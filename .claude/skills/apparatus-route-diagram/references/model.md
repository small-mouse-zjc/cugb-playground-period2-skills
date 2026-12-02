# 设备与路线模型接口

由 Agent 阅读实际材料后创建，用户不必预先转 JSON。输入可只含 devices/connections（装置）、只含 steps（路线），或两者都有。

- devices：id、label、kind、sources、ports。kind 可为 vessel/pump/equipment/decision；仅是示意图形。ports 中每项有 id、side(left/right/top/bottom)、fraction(0..1，默认 0.5)、direction(in/out/bidirectional/unspecified)、可选 medium。设备可指定 group 和 box=[x,y,w,h]；默认共同进入 apparatus-panel。
- connections：id、from={device,port}、to={device,port}、kind(material/signal/energy/control)、sources，可选 medium/label/uncertain。端点必须真实存在，介质和方向矛盾会拒绝；没有端口事实时先回查或明确 unspecified，不能随意补管路。
- steps：id、label、sources，可选 number、stage、input、operation、output、condition、devices、depends_on。depends_on 元素为步骤 ID 或 {id,condition,sources}。不默认给相邻步骤加依赖；未给编号不自动编造原文编号。
- stage_labels 映射阶段 ID 到标题；groups 可预设布局带。loops：id、from、to、condition、sources，必须为实际明确的有条件循环。普通 depends_on 必须无环。

## 最小合成例

```json
{
 "title":"Synthetic flow",
 "devices":[
  {"id":"tank","label":"Tank","kind":"vessel","sources":["Synthetic sentence 1"],"ports":[{"id":"out","side":"right","direction":"out","medium":"water"}]},
  {"id":"cell","label":"Cell","sources":["Synthetic sentence 1"],"ports":[{"id":"in","side":"left","direction":"in","medium":"water"}]}
 ],
 "connections":[{"id":"p1","from":{"device":"tank","port":"out"},"to":{"device":"cell","port":"in"},"kind":"material","medium":"water","sources":["Synthetic sentence 1"]}],
 "steps":[
  {"id":"prepare","label":"Prepare sample","number":1,"sources":["Synthetic sentence 2"]},
  {"id":"measure","label":"Measure","number":2,"devices":["cell"],"depends_on":["prepare"],"sources":["Synthetic sentence 2"]}
 ]
}
```

保存 example.json，运行 `python scripts/apparatus.py build example.json example-output`；预期分别有物料网络和步骤依赖，管路从 tank.out 到 cell.in。再运行 vector.py 生成真实 PNG/PDF。这里是接口示例，不是正式案例结果。

局部修改：`{"edits":[{"id":"tank","expect_text":"Tank","text":"Feed tank"}]}`，运行 `apparatus.py edit 原图.svg edits.json 新图.svg`。支持具体 SVG 图元几何/样式属性及可选 expect_sha256，保留其余树结构。复杂多段标签需定位具体 text/tspan ID。对实际管线改变须一起修改端点、箭头和标签并查源，不可只更名。

默认路径避免穿设备；交叉歧义和边标签仍需真实看图。自定义 box 须避免重叠并保持画布内。
