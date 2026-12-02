# 动态模板切换

输入为实际 source.pptx 与 target.pptx/target.potx。输出 deck.pptx 与 deck.mapping.json。先 inspect 两者，使用返回的实际布局名/part 和对象 ID，不要照抄示例的 ID。

```json
{
 "slide_count":3,
 "minimum_pt":14,
 "page_numbers":true,
 "slides":[
   {"slide":1,"role":"cover","sources":["paper.pdf p1 title"]},
   {"slide":2,"role":"comparison","sources":["paper.pdf p5 Fig.2"]},
   {"slide":3,"role":"figure","sources":["paper.pdf p6 Fig.3"]}
 ],
 "object_boxes":{}
}
```

slide 为从 1 开始页码；role 影响自动选布局。可用 layout 精确指定 inspect 的布局名或 XML part。可选 title_pt/body_pt 为模板明确要求字号，不应随便全册硬编码。page_numbers=false 时仅保留模板已有页码占位符；true 时若缺则增加真实 slidenum 字段。页脚/日期优先来自目标布局。

object_boxes 用 `"页码:原对象ID":[x,y,w,h]`，坐标为目标画布比例 0..1。例如 `"2:5":[0.08,0.24,0.5,0.5]`；必须先检查实际对象 ID，图像和数据图应保持比例，不能通过非等比框制造拉伸。复杂两栏模板分别落位，避免把两栏中间的留白当内容区。模板背景标识由母版保留，正文不得遮盖。

命令：

    python scripts/template_switch.py inspect target.pptx --out target.json
    python scripts/template_switch.py switch source.pptx target.pptx adapted.pptx --plan plan.json
    python scripts/template_switch.py check adapted.pptx --template target.pptx

再次切换时把同一个 source.pptx 与另一 target-B.pptx 输入，重新 inspect。合成自测覆盖宽屏、4:3、竖版和不同占位符 idx；对真实模板仍须逐页渲染。

若缺起始稿，按实际材料创建内容稿，可用目录原有 deck.py：inspect 返回 master/layout/idx，make 接收 {slides:[{master,layout,text:{idx:内容},images:[{idx,path}],notes:来源}]}；之后使用模板切换流程。文字和图像必须来自实际案例。

## 检查边界

check 验证 ZIP/XML、内部关系目标、页数、布局关系、对象 ID、越界以及目标模板 master/layout/theme 指纹；mapping 记录对象、备注依赖和小字风险。它不会证明文本不溢出、源材料正确、动画可用或字体确实存在。必须真实 PowerPoint/LibreOffice 渲染并逐页看图，再按材料核对科学内容。外部链接/动画/特殊对象只保留可支持部分并明确限制，不伪造已完成状态。
