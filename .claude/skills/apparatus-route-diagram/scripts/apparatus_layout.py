"""Compact apparatus rows and top-down dependency ranks; no scientific inference."""
from copy import deepcopy
import math

def arrange(model,wrap,text_units,ranks):
    settings=model.get('layout',{})
    width=float(settings.get('width',1040))
    if not 600<=width<=2400:raise ValueError('layout.width must be 600..2400 SVG units')
    font=float(settings.get('font_size',17))
    if not 14<=font<=28:raise ValueError('layout.font_size must be 14..28; enlarge/reflow instead of tiny text')
    nodew=float(settings.get('node_width',205))
    if not 120<=nodew<=360:raise ValueError('layout.node_width must be 120..360')
    gutter=64;maxcols=max(1,int((width-144+gutter)//(nodew+gutter)))
    boxes={};groups=[];y=max(80,48+30*len(wrap(model['title'],width-64,24)))
    selected=[g for g in model['groups'] if any(n['group']==g['id'] for n in model['nodes'])]
    for group in selected:
        members=[n for n in model['nodes'] if n['group']==group['id']]
        eligible=[e for e in model['edges'] if not e.get('return_flow') and not e.get('is_loop')]
        order=ranks(members,eligible)
        ordered=sorted(enumerate(members),key=lambda row:(order[row[1]['id']],row[0]))
        is_device=all(n.get('category')=='device' for n in members)
        rows=[]
        if is_device:
            items=[n for _,n in ordered]
            for i in range(0,len(items),maxcols):rows.append(items[i:i+maxcols])
        else:
            for rank in sorted(set(order.values())):
                tier=[n for _,n in ordered if order[n['id']]==rank]
                rows.extend(tier[i:i+maxcols] for i in range(0,len(tier),maxcols))
        group_y=y;heading_lines=len(wrap(group['label'],width-96,16));y+=28+heading_lines*21+20
        for row_index,row in enumerate(rows):
            row=list(reversed(row)) if is_device and row_index%2 else row
            heights={n['id']:max(72,len(wrap(n['label'],nodew-(58 if n.get('category') in ('device','phase') or
                     n.get('kind')=='decision' else 32),font))*font*1.3+28) for n in row}
            rh=max(heights.values())
            if rh>300:raise ValueError('Visible node label is too long; put full method/evidence in ledger and choose a concise display label')
            span=len(row)*nodew+(len(row)-1)*gutter
            left=(width-span)/2
            for col,node in enumerate(row):
                h=heights[node['id']]
                boxes[node['id']]=node.get('box',[left+col*(nodew+gutter),y+(rh-h)/2,nodew,h])
                node['font_size']=font
            y+=rh+76
        y-=42
        groups.append(dict(deepcopy(group),box=[24,group_y,width-48,y-group_y]))
        y+=28
    canvas=[width,y+12]
    for n in model['nodes']:
        box=boxes[n['id']]
        if len(box)!=4 or any(not math.isfinite(float(v)) for v in box) or min(box[2:])<=0:
            raise ValueError('Invalid node box: '+n['id'])
        if box[0]<8 or box[1]<65 or box[0]+box[2]>width-8 or box[1]+box[3]>canvas[1]:
            raise ValueError('Node box outside canvas: '+n['id'])
        for key,other in boxes.items():
            if key==n['id']:continue
            if max(box[0],other[0])<min(box[0]+box[2],other[0]+other[2]) and max(box[1],other[1])<min(box[1]+box[3],other[1]+other[3]):
                raise ValueError('Overlapping node boxes: '+n['id']+' / '+key)
    return boxes,groups,canvas
