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
- connections：id、from={device,port}、to={device,port}、kind(material/signal/energy/control)、sources。原文没有端口名时省略 `port`，保留证实的设备级连接。`direction` 为 forward/reverse/bidirectional/unknown，reverse 会交换有效出入端，证据表保留原始两端。旧模型的 directed=false 和 reversible 仍可读取。可选 medium、label、return_flow、uncertain。明确回流设 return_flow=true，保留回流条件或标签。真实分流或合流用显式 junction。
- steps：id、label、sources；可选 number、stage、input、operation、output、condition、devices、depends_on、display_lines、parameters。完整操作元数据只入账本，图面只显示 label、原编号、display_lines 和 show=true 的参数。display_lines最多三行，不截断必要条件；超长节点应重排或分面。原编号不擅自修改。
- depends_on 为实际先行步骤 ID 或 {id,condition,sources}，不能据画面位置补依赖。未给原编号不自动编造。多个依赖表示共同前置条件；OR 条件需显式 decision 节点或条件标签说明。
- loops：id、from(步骤 ID)、to、condition、sources。只表达明确有条件循环，普通依赖图仍必须无环。
- phases：id、label、sources，可选 goal、method、input、output、milestone、steps、display_lines 和 depends_on。`steps` 按 ID 引用已记录步骤。`depends_on` 用阶段 ID 或 `{id,condition,sources}`。存在阶段级依赖证据才连线。阶段面板配置 `phase_label`，`display_lines` 可选择 1–3 条简短的目标、方法或里程碑。
- parameters：{name,value,unit,source_text,show}。value和unit在source_text中应连贯出现，且source_text确在该对象sources所引材料中。默认 show=false 保存证据，不挤进图；关键参数按任务设置show=true。
- required_elements：{devices:[ID],steps:[ID],connections:[ID],loops:[ID],phases:[ID]}。每类单独验证其 ID。`groups` 可预定义 apparatus-panel 或 technical-route-panel 并保留标题。空组不画。

## 最小合成调用

保存 methods.txt，内容为 `Tank T1 feeds Cell C1. Preparation precedes measurement.` 这是合成的教学示例。新建一份最小 `case.json`。

~~~json
{"case_id":"synthetic-t1","output_contract":{"figure.svg":"editable source","figure.pdf":"single page","figure.png":"300 dpi preview","pipes.csv":"source-linked physical connections"}}
~~~

    python scripts/run.py inspect --case case.json --work stage --source methods.txt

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

    python scripts/run.py build --case case.json --work stage --out out --model model.json --index stage/sources.json --dpi 300

预期：T1到C1有一条有向物料线，源文件含两实体及一条关系的稳定 ID，sources 对应实际原句，figure.svg 可编辑、PDF/PNG真实可打开。此例不是真实实验结论或正式题答案。

## 局部编辑

`edits.json` 中写 `source_sha256`，`edits` 数组每项用稳定 ID、现有文字或对象摘要、修改内容和源定位。例如 `{"id":"T1","expect_text":"Tank T1","text":"Feed tank T1","sources":["ACTUAL_TASK_REF"]}`。复杂多段文字应定位具体 text/tspan ID，连线端点、箭头和标签应一起检查。属性需要删除时可赋 `null`。检查源图哈希、编辑图哈希、目标修改记录和未变 ID 的对象。若 Edit 合同还要求填写结构化模型与表格，按任务从修改后的成图和所引证据实际提取，不能复制一份与当前图不一致的旧模型。

## 输出与限制

`model.json` 和 `evidence.json` 保留完整方法与参数，`source-audit.json` 保存真实文件与定位，`geometry.json` 保存对象坐标、路线及调入的物理尺寸，`layout-check.json` 保存几何检查及断开的非连接交叉，`checks.json` 记录使用的导出器和实际解析到的像素、PDF尺寸与DPI。最终 `result.json` 的字段结构来自实际案例。`--map requested/figure.svg=figure.svg` 可复制实际产物到指定相对路径。文件型合同的已完成结果必须为必需文件提供真实路径。若结构化字段含自定义类型，依据经过核对的工件和证据调整工作目录中的草稿后运行 `result.py finish`。

静态审计不会证明句子语义足够支持图中关系，也不能判定实验合理性。布局不会把缺来源的关系“推断正确”。查看原文、按图追踪和检查真实导出仍是必要环节。无来源只允许明确标注为合成示例的本地测试省略 --sources，正式案例应提供来源索引。
