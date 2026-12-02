# 模型、来源与布局接口

由 Agent 阅读真实材料后建立模型，用户不需要预先转换 JSON。只画任务要求的装置、路线或组合图。

## 从原文到引用

运行 source_index.py --root 材料根目录 --file 相对文件 --out sources.json；可重复 --file。索引包含 records，每项给 id、file、sha256、locator、text。例：methods.txt 中“Tank T1 feeds Cell C1.”会取得一个实际 ref。下面的 SOURCEREF 必须替换为索引返回的 ID，不可照抄。

sources 可为 ["真实ref"]，推荐 [{"ref":"真实ref","quote":"该位置的原文片段"}]。对无文本原图用 {"ref":"真实ref","visual":{"region":"page 2, Fig.1 left panel","observation":"根据实际图面记录的连接"}}。visual 是人工/Agent观察，审计只验证定位结构，不声称自动理解图像。OCR 数字需对照原图。

source_label 为原文实体名称，用于验证名词确在引用处。设备别名/显示简称不要丢掉原名。

## 结构字段

- 顶层 title；可选 font_family、export_width_mm、layout、groups、stage_labels、required_elements、uncertainties。layout={width:1040,node_width:205,font_size:17}，width 支持600..2400，font_size14..28。export_width_mm 是要求的真实导出宽度，纵向按画布比例计算；不要盲改 DPI 来冒充尺寸适配。
- devices：id、label、sources、ports；可选 source_label、kind(vessel/pump/equipment/decision/junction/sensor/valve)、group、box、parameters。图形只是功能示意，具体设备外形仍须参照实际材料。ID 全局唯一，重复即报错，数量不能靠同 ID 覆盖。
- ports：id、direction(in/out/bidirectional/unspecified)、可选 medium、side(auto/left/right/top/bottom)、fraction(0..1)。auto 为图面排布，不推断真实物理接口。明确原图方位时保留指定 side。
- connections：id、from={device,port}、to={device,port}、kind(material/signal/energy/control)、sources；可选 medium、label、directed=false、reversible、return_flow、uncertain。无方向证据设 directed=false，双向必须有来源并设 reversible。明确回流设 return_flow=true，保留回流条件/标签。线与线交叉不是连接，真实合流用显式 junction 设备。
- steps：id、label、sources；可选 number、stage、input、operation、output、condition、devices、depends_on、display_lines、parameters。完整操作元数据只入账本，图面只显示 label、原编号、display_lines 和 show=true 的参数。display_lines最多三行，不截断必要条件；超长节点应重排或分面。原编号不擅自修改。
- depends_on 为实际先行步骤 ID 或 {id,condition,sources}，不能据画面位置补依赖。未给原编号不自动编造。多个依赖表示共同前置条件；OR 条件需显式 decision 节点或条件标签说明。
- loops：id、from(步骤 ID)、to、condition、sources。只表达明确有条件循环，普通依赖图仍必须无环。
- parameters：{name,value,unit,source_text,show}。value和unit在source_text中应连贯出现，且source_text确在该对象sources所引材料中。默认 show=false 保存证据，不挤进图；关键参数按任务设置show=true。
- required_elements：{devices:[ID],steps:[ID],connections:[ID],loops:[ID]}；源任务要求的项目不可漏。groups可预定义apparatus-panel并保留标题，不会重复添加；空组不画。

## 最小合成调用

保存 methods.txt：Tank T1 feeds Cell C1. Preparation precedes measurement.

    python scripts/source_index.py --root . --file methods.txt --out sources.json

读取索引返回的 ref，替换下面 SOURCEREF 后保存 model.json：

~~~json
{
 "title":"Synthetic apparatus",
 "devices":[
  {"id":"T1","label":"Tank T1","source_label":"Tank T1","kind":"vessel","sources":["SOURCEREF"],"ports":[{"id":"out","direction":"out"}]},
  {"id":"C1","label":"Cell C1","source_label":"Cell C1","sources":["SOURCEREF"],"ports":[{"id":"in","direction":"in"}]}
 ],
 "connections":[{"id":"flow","from":{"device":"T1","port":"out"},"to":{"device":"C1","port":"in"},"kind":"material","sources":[{"ref":"SOURCEREF","quote":"Tank T1 feeds Cell C1."}]}],
 "required_elements":{"devices":["T1","C1"],"connections":["flow"]}
}
~~~

    python scripts/apparatus.py build model.json out --sources sources.json --export --dpi 300

预期：T1到C1有一条有向物料线，源文件含两实体及一条关系的稳定 ID，sources 对应实际原句，figure.svg 可编辑、PDF/PNG真实可打开。此例不是真实实验结论或正式题答案。

## 局部编辑

edits.json例：{"edits":[{"id":"T1","expect_text":"Tank T1","text":"Feed tank T1"}]}。
运行 apparatus.py edit 原图.svg edits.json 新图.svg，再运行 vector.py 新图.svg --render-to 新图 --dpi 300。
可用 expect_sha256 保护原子树版本。复杂多段文字应定位具体 text/tspan ID，不整组覆盖；连线端点、箭头、标签需一致。

## 输出与限制

build 输出 model/evidence保留全部方法和参数，source-audit保存真实文件与定位，geometry保存对象和路线、物理尺寸，layout-check保存几何检查及非连接交叉，run保存导出器与真实像素。上述辅助JSON不是最终 result.json 合同，最终字段以实际案例为准。

静态审计不会证明句子语义足够支持图中关系，也不能判定实验合理性。布局不会把缺来源的关系“推断正确”。查看原文、按图追踪和检查真实导出仍是必要环节。无来源只允许明确标注为合成示例的本地测试省略 --sources，正式案例应提供来源索引。
