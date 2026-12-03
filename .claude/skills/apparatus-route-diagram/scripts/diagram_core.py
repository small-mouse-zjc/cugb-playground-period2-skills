"""Semantic graph geometry, editable SVG and source-preserving SVG edits.

This helper renders a reviewed scientific model. It never extracts scientific
claims from keywords. Adapters validate evidence and relation semantics first.
"""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET

NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
INK = '#24364b'
PALETTE = {'activate': '#237a6b', 'inhibit': '#ad4939', 'binding': '#6b4e8b',
           'association': '#637487', 'phosphorylate': '#39769c',
           'ubiquitinate': '#97601e', 'recruit': '#705aa0', 'transport': '#287c91',
           'material': '#207e91', 'signal': '#86579c', 'energy': '#a36a24',
           'control': '#715ea0', 'sequence': '#47657e', 'dependency': '#6a7384'}
ENDS = {'inhibit': 'bar', 'binding': 'none', 'association': 'none'}

def read(path):
    def invalid(value):raise ValueError('Non-finite JSON number: '+value)
    return json.loads(Path(path).read_text(encoding='utf-8-sig'),parse_constant=invalid)

def dump(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')

def el(parent, tag, text=None, **attrs):
    element = ET.SubElement(parent, '{'+NS+'}'+tag,
                            {k.replace('_', '-'): str(v) for k, v in attrs.items()})
    element.text = None if text is None else str(text)
    return element

def text_units(value):
    return sum(1 if unicodedata.east_asian_width(c) in ('W', 'F') else .57 for c in value)

def wrap(value, width, size):
    lines = []
    for para in str(value).split('\n'):
        line = ''
        for char in para:
            if text_units(line + char)*size > width and line:
                # Keep closing punctuation with the preceding line where possible.
                if char in '，。；：、）】》,.);:':
                    line += char
                    continue
                lines.append(line.rstrip())
                line = ''
            line += char
        lines.append(line)
    return lines

def label(parent, x, y, value, size=16, width=10000, anchor='start', **attrs):
    lines = wrap(value, width, size)
    block = el(parent, 'text', x=round(x, 2), y=round(y, 2), font_size=size,
               text_anchor=anchor, **attrs)
    for i, line in enumerate(lines):
        el(block, 'tspan', line, x=round(x, 2), dy=0 if not i else size*1.3)
    return len(lines)

def checked_ids(items):
    seen = set()
    for item in items:
        key = item['id']
        if not isinstance(key, str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_.-]*', key) or key in seen:
            raise ValueError(f'Invalid or duplicate ID: {key}')
        seen.add(key)
    return seen

def ranks(nodes, edges):
    """Condense strongly connected components, then rank the resulting DAG."""
    adjacency = {n['id']: [] for n in nodes}
    for e in edges:
        if e['from'] in adjacency and e['to'] in adjacency and e['kind'] not in ('binding', 'association'):
            adjacency[e['from']].append(e['to'])
    index, low, stack, active, components = {}, {}, [], set(), []
    def visit(v):
        index[v] = low[v] = len(index)
        stack.append(v); active.add(v)
        for w in adjacency[v]:
            if w not in index:
                visit(w); low[v] = min(low[v], low[w])
            elif w in active:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            group = []
            while True:
                w = stack.pop(); active.remove(w); group.append(w)
                if w == v:
                    break
            components.append(group)
    for key in adjacency:
        if key not in index:
            visit(key)
    component = {key: i for i, members in enumerate(components) for key in members}
    incoming = {i: set() for i in range(len(components))}
    for v, targets in adjacency.items():
        for w in targets:
            if component[v] != component[w]:
                incoming[component[w]].add(component[v])
    memo = {}
    def depth(i):
        if i not in memo:
            memo[i] = max((depth(j)+1 for j in incoming[i]), default=0)
        return memo[i]
    return {v: depth(component[v]) for v in adjacency}

def layout(model):
    """Adapt width and lane heights to topology and label lengths, never shrink type."""
    if model.get('layout_engine')=='apparatus-compact':
        from apparatus_layout import arrange
        return arrange(model,wrap,text_units,ranks)
    groups = deepcopy(model['groups'])
    positions, geometry = {}, []
    columns = {}
    node_width = max(160, min(260, max((text_units(n['label'])*16+32 for n in model['nodes']), default=160)))
    for g in groups:
        members = [n for n in model['nodes'] if n['group'] == g['id']]
        rr = ranks(members, model['edges'])
        cols = {}
        for n in members:
            cols.setdefault(rr[n['id']], []).append(n)
        if g.get('kind') == 'membrane':
            cols={i:[n] for i,n in enumerate(members)}
        columns[g['id']] = cols
    maxcols = max((max(c, default=0)+1 for c in columns.values()), default=1)
    width = max(850, maxcols*(node_width+145)+130)
    y = 82
    for g in groups:
        cols = columns[g['id']]
        rows = max((len(v) for v in cols.values()), default=1)
        maxlines = max((len(wrap(n['label'], node_width-30, 16)) for ns in cols.values() for n in ns), default=1)
        node_height = max(64, maxlines*21+30)
        gap_y = 64
        h = 72 + rows*(node_height+gap_y)
        if g.get('kind') == 'membrane':
            h = max(130, h-35)
        geometry.append(dict(g, box=[32, y, width-64, h]))
        for col, members in cols.items():
            for row, n in enumerate(members):
                positions[n['id']] = n.get('box', [88+col*(node_width+145), y+56+row*(node_height+gap_y), node_width, node_height])
        y += h+52
    return positions, geometry, [width, y+40]

def anchor(box, side, fraction=.5, gap=0):
    x,y,w,h = box
    return {'left':[x-gap,y+h*fraction], 'right':[x+w+gap,y+h*fraction],
            'top':[x+w*fraction,y-gap], 'bottom':[x+w*fraction,y+h+gap]}[side]

def inside(point, box, margin=0):
    x,y = point; a,b,w,h = box
    return a-margin < x < a+w+margin and b-margin < y < b+h+margin

def blocked(a, b, boxes):
    for x,y,w,h in boxes:
        if a[0] == b[0] and x < a[0] < x+w and max(min(a[1],b[1]),y) < min(max(a[1],b[1]),y+h):
            return True
        if a[1] == b[1] and y < a[1] < y+h and max(min(a[0],b[0]),x) < min(max(a[0],b[0]),x+w):
            return True
    return False

def route(start, end, boxes, width, height, used=()):
    """Sparse orthogonal visibility grid + Dijkstra; no path crosses a node box."""
    import heapq
    def penalty(a,b):
        total=0
        for c,d in used:
            if a[0]==b[0]==c[0]==d[0]:total+=12*max(0,min(max(a[1],b[1]),max(c[1],d[1]))-max(min(a[1],b[1]),min(c[1],d[1])))
            elif a[1]==b[1]==c[1]==d[1]:total+=12*max(0,min(max(a[0],b[0]),max(c[0],d[0]))-max(min(a[0],b[0]),min(c[0],d[0])))
            elif crossing(a,b,c,d):total+=80
        return total
    xs = sorted(v for v in ({start[0],end[0],16,width-16} | {v for x,y,w,h in boxes for v in (x-14,x+w+14)} | {a[0]+o for a,b in used if a[0]==b[0] for o in (-12,12)}) if 8<=v<=width-8)
    ys = sorted(v for v in ({start[1],end[1],64,height-16} | {v for x,y,w,h in boxes for v in (y-14,y+h+14)} | {a[1]+o for a,b in used if a[1]==b[1] for o in (-12,12)}) if 60<=v<=height-8)
    candidates=[[start,[start[0],end[1]],end],[start,[end[0],start[1]],end]]
    candidates += [[start,[x,start[1]],[x,end[1]],end] for x in xs]
    candidates += [[start,[start[0],y],[end[0],y],end] for y in ys]
    choices=[]
    for pts in candidates:
        pts=[p for i,p in enumerate(pts) if not i or p!=pts[i-1]]
        if any(blocked(a,b,boxes) for a,b in zip(pts,pts[1:])):continue
        if any(any(inside(p,box,2) for box in boxes) for p in pts):continue
        cost=sum(math.dist(a,b)+penalty(a,b) for a,b in zip(pts,pts[1:]))+30*(len(pts)-2)
        choices.append((cost,pts))
    if choices:return min(choices,key=lambda x:x[0])[1]
    points = {(i,j):(x,y) for i,x in enumerate(xs) for j,y in enumerate(ys)
              if not any(inside((x,y),b,3) for b in boxes)}
    si=(xs.index(start[0]),ys.index(start[1])); ti=(xs.index(end[0]),ys.index(end[1]))
    if si not in points or ti not in points:
        raise ValueError('A selected port is covered by another node')
    queue=[(0,si,0)]; costs={(si,0):0}; previous={}; final=None
    while queue:
        distance,key,direction=heapq.heappop(queue)
        if distance != costs.get((key,direction)):
            continue
        if key == ti:
            final=(key,direction); break
        for di,dj,nd in ((1,0,1),(-1,0,1),(0,1,2),(0,-1,2)):
            neighbor=(key[0]+di,key[1]+dj)
            if neighbor not in points or blocked(points[key],points[neighbor],boxes):
                continue
            step=abs(points[key][0]-points[neighbor][0])+abs(points[key][1]-points[neighbor][1])
            ndist=distance+step+penalty(points[key],points[neighbor])+(30 if direction and direction!=nd else 0)
            state=(neighbor,nd)
            if ndist < costs.get(state,float('inf')):
                costs[state]=ndist; previous[state]=(key,direction)
                heapq.heappush(queue,(ndist,neighbor,nd))
    if final is None:
        raise ValueError('No unobstructed route; adjust ports or node boxes')
    path=[]
    while final in previous:
        path.append(list(points[final[0]])); final=previous[final]
    path.append(start); path.reverse()
    compact=[]
    for p in path:
        if len(compact)>1 and ((compact[-2][0]==compact[-1][0]==p[0]) or (compact[-2][1]==compact[-1][1]==p[1])):
            compact[-1]=p
        else:
            compact.append(p)
    return compact

def crossing(a,b,c,d):
    if a[0]==b[0] and c[1]==d[1]:
        if min(a[1],b[1])<c[1]<max(a[1],b[1]) and min(c[0],d[0])<a[0]<max(c[0],d[0]):return [a[0],c[1]]
    if a[1]==b[1] and c[0]==d[0]:return crossing(c,d,a,b)
    return None

def compact_points(points):
    result=[]
    for p in points:
        if result and p==result[-1]:continue
        if len(result)>1:
            a,b=result[-2:]
            u=[b[0]-a[0],b[1]-a[1]];v=[p[0]-b[0],p[1]-b[1]]
            if u[0]*v[1]==u[1]*v[0] and u[0]*v[0]+u[1]*v[1]>=0:result.pop()
        result.append(p)
    return result

def default_sides(a,b,loop=False):
    if loop:return ('left','left') if b[0]+b[2]/2<=a[0]+a[2]/2 else ('right','right')
    if b[1]>=a[1]+a[3]:return ('bottom','top')
    if a[1]>=b[1]+b[3]:return ('left','left')
    dx=(b[0]+b[2]/2)-(a[0]+a[2]/2);dy=(b[1]+b[3]/2)-(a[1]+a[3]/2)
    if abs(dx)>abs(dy):return ('right','left') if dx>0 else ('left','right')
    return ('bottom','top') if dy>=0 else ('left','left')

def assign_ports(model,boxes):
    """Allocate drawing anchors; IDs/directions of physical ports stay intact."""
    slots={};resolved={};physical={}
    for e in model['edges']:
        sides=default_sides(boxes[e['from']],boxes[e['to']],e.get('is_loop',False) or e.get('return_flow',False))
        for i,end in enumerate(('from','to')):
            port=e.get(end+'_port',{});side=port.get('side','auto')
            if side=='auto':side=sides[i]
            if port.get('id'):
                side=physical.setdefault((e[end],port['id']),side)
            key=(e[end],port.get('id',e['id']+'-'+end),side)
            slots.setdefault((e[end],side),[])
            if key not in slots[(e[end],side)]:slots[(e[end],side)].append(key)
            resolved[(e['id'],end)]=(key,port)
    result={}
    for (eid,end),(key,port) in resolved.items():
        peers=slots[(key[0],key[2])]
        fraction=port.get('fraction',(peers.index(key)+1)/(len(peers)+1))
        result[(eid,end)]={'side':key[2],'fraction':fraction,'id':port.get('id')}
    return result

def tip(parent, points, kind, color):
    end=ENDS.get(kind,'arrow')
    if end=='none': return
    x,y=points[-1]
    a,b=next(p for p in reversed(points[:-1]) if p!=points[-1])
    size=9; length=math.hypot(x-a,y-b); ux,uy=(x-a)/length,(y-b)/length
    if end=='bar':
        el(parent,'line',x1=x-uy*7,y1=y+ux*7,x2=x+uy*7,y2=y-ux*7,stroke=color,stroke_width=2.8,data_tip='inhibit')
    else:
        coords=[(x,y),(x-size*ux+4*uy,y-size*uy-4*ux),(x-size*ux-4*uy,y-size*uy+4*ux)]
        el(parent,'polygon',points=' '.join(f'{a:.2f},{b:.2f}' for a,b in coords),fill=color,data_tip=kind)

def stroke_path(parent,points,color,dashed=False):
    # Explicit dash geometry keeps uncertainty visible in SVG renderers that
    # inconsistently implement stroke-dasharray.
    if not dashed:
        el(parent,'polyline',points=' '.join(f'{x},{y}' for x,y in points),fill='none',stroke=color,stroke_width=2.4)
        return
    for a,b in zip(points,points[1:]):
        length=math.dist(a,b)
        if not length:continue
        for start in range(0,math.ceil(length),11):
            stop=min(start+6,length)
            el(parent,'line',x1=a[0]+(b[0]-a[0])*start/length,y1=a[1]+(b[1]-a[1])*start/length,
               x2=a[0]+(b[0]-a[0])*stop/length,y2=a[1]+(b[1]-a[1])*stop/length,stroke=color,stroke_width=2.4)

def apparatus_symbol(parent, kind, x, y, stroke):
    """Small schematic glyph inside the editable label card."""
    common={'fill':'none','stroke':stroke,'stroke_width':1.8,'stroke_linejoin':'round'}
    if kind=='pump':
        el(parent,'circle',cx=x,cy=y,r=10,**common)
        el(parent,'polygon',points=f'{x-4},{y-5} {x+5},{y} {x-4},{y+5}',fill=stroke)
    elif kind=='valve':
        el(parent,'path',d=f'M{x-10},{y-6} L{x+10},{y+6} V{y-6} L{x-10},{y+6} Z',**common)
    elif kind=='vessel':
        el(parent,'rect',x=x-8,y=y-11,width=16,height=22,rx=5,**common)
        el(parent,'line',x1=x-6,y1=y+3,x2=x+6,y2=y+3,stroke=stroke,stroke_width=1.4)
    elif kind=='sensor':
        el(parent,'circle',cx=x,cy=y,r=8,**common)
        el(parent,'path',d=f'M{x-5},{y+1} h2 l2,-4 l2,6 l2,-3 h2',**common)
    elif kind=='decision':
        el(parent,'polygon',points=f'{x},{y-10} {x+10},{y} {x},{y+10} {x-10},{y}',**common)
    elif kind=='junction':
        el(parent,'circle',cx=x,cy=y,r=4,fill=stroke)
        el(parent,'path',d=f'M{x-10},{y} h20 M{x},{y} v-10',**common)
    elif kind=='phase':
        el(parent,'path',d=f'M{x-6},{y+10} V{y-10} H{x+8} L{x+4},{y-5} L{x+8},{y} H{x-6}',**common)
    else:
        el(parent,'rect',x=x-9,y=y-8,width=18,height=16,rx=2,**common)

def draw(model, folder):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    ids=checked_ids(model['groups']+model['nodes']+model['edges'])
    boxes,groups,canvas=layout(model)
    assigned=assign_ports(model,boxes)
    port_corridors=[]
    for e in model['edges']:
        for end in ('from','to'):
            pp=assigned[(e['id'],end)];aa=anchor(boxes[e[end]],pp['side'],pp['fraction']);bb=anchor(boxes[e[end]],pp['side'],pp['fraction'],26)
            port_corridors.append([min(aa[0],bb[0])-5,min(aa[1],bb[1])-5,abs(aa[0]-bb[0])+10,abs(aa[1]-bb[1])+10])
    width,height=canvas
    legend_types=list(dict.fromkeys((e['kind'],bool(e.get('undirected')),bool(e.get('reversible')),bool(e.get('uncertain'))) for e in model['edges']))
    legend_text=[]
    direction_labels=model.get('legend_direction_labels',{})
    for kind,undirected,reversible,uncertain in legend_types:
        suffix=direction_labels.get('unknown',' (direction unspecified)') if undirected else (
            direction_labels.get('bidirectional',' (bidirectional)') if reversible else '')
        legend_text.append(model.get('legend_labels',{}).get(kind,kind)+suffix)
    row_heights=[max(32,max(len(wrap(t,(width-80)/3-60,13))*17+8 for t in legend_text[i:i+3])) for i in range(0,len(legend_text),3)]
    legend_h=36+sum(row_heights)+(46 if model.get('encoding') else 0)
    physical_width=float(model.get('export_width_mm',width*25.4/96))
    if not math.isfinite(physical_width) or physical_width<=0:raise ValueError('export_width_mm must be positive')
    physical_height=physical_width*(height+legend_h)/width
    root=ET.Element('{'+NS+'}svg',{'viewBox':f'0 0 {width} {height+legend_h}',
        'width':f'{physical_width:.6f}mm','height':f'{physical_height:.6f}mm','font-family':model.get('font_family','Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif'),'fill':INK})
    el(root,'title',model['title']); el(root,'desc',model.get('description','Scientific diagram; see evidence.json for sources.'))
    el(root,'rect',x=0,y=0,width=width,height=height+legend_h,fill='white')
    label(root,32,38,model['title'],24,width=width-64,font_weight='bold')
    layers={k:el(root,'g',id='layer-'+k) for k in ('compartments','edges','nodes','annotations','legend')}
    for g in groups:
        x,y,w,h=g['box']; p=el(layers['compartments'],'g',id=g['id'])
        el(p,'rect',x=x,y=y,width=w,height=h,rx=9,fill=g.get('fill','#f3f6f9'),stroke='#a8b5c2',stroke_width=1)
        label(p,x+16,y+25,g['label'],15,width=w-32,font_weight='bold')
        if g.get('kind')=='membrane':
            cy=y+56+32
            for dy in (-8,8): el(p,'line',x1=x+1,y1=cy+dy,x2=x+w-1,y2=cy+dy,stroke='#94b6c9',stroke_width=4)
    routing=[]; occupied_labels=[];used_segments=[];crossings=[]
    allboxes=list(boxes.values())
    heading_boxes=[[g['box'][0]+12,g['box'][1]+6,min(g['box'][2]-24,text_units(g['label'])*15+12),
                    8+20*len(wrap(g['label'],g['box'][2]-32,15))] for g in groups]
    for number,e in enumerate(model['edges']):
        a,b=boxes[e['from']],boxes[e['to']]
        sp=assigned[(e['id'],'from')];tp=assigned[(e['id'],'to')]
        ss=sp['side'];ts=tp['side']
        sf=sp.get('fraction',.5); tf=tp.get('fraction',.5)
        start=anchor(a,ss,sf); end=anchor(b,ts,tf,6 if e['kind']=='inhibit' else 0)
        sa=anchor(a,ss,sf,20); ta=anchor(b,ts,tf,20)
        if e['from']==e['to'] and ss==ts and sf==tf:
            tf=.8; end=anchor(b,ts,tf); ta=anchor(b,ts,tf,20)
        obstacles=allboxes+heading_boxes+occupied_labels
        try:
            mid=None
            if (e.get('is_loop') or e.get('return_flow')) and ss==ts and ss in ('left','right'):
                group=next(n['group'] for n in model['nodes'] if n['id']==e['from'])
                peers=[boxes[n['id']] for n in model['nodes'] if n['group']==group]
                corridor=min(b[0] for b in peers)-32 if ss=='left' else max(b[0]+b[2] for b in peers)+32
                proposed=[sa,[corridor,sa[1]],[corridor,ta[1]],ta]
                if all(not blocked(c,d,obstacles) for c,d in zip(proposed,proposed[1:])):mid=proposed
            if mid is None:mid=route(sa,ta,obstacles,width,height,used_segments)
        except ValueError as error:raise ValueError(e['id']+': '+str(error)) from error
        points=compact_points([start]+mid+[end])
        color=PALETTE[e['kind']]
        p=el(layers['edges'],'g',id=e['id'],data_source=e['from'],data_target=e['to'],data_kind=e['kind'],data_evidence=json.dumps(e.get('sources',[]),ensure_ascii=False))
        if sp.get('id'):
            p.set('data-from-port',sp['id'])
        if tp.get('id'):
            p.set('data-to-port',tp['id'])
        dashed=e.get('uncertain',False) or e['kind'] in ('association','signal','control','dependency')
        for c,d in zip(points,points[1:]):
            for aa,bb in used_segments:
                cross=crossing(c,d,aa,bb)
                if cross:
                    # White interruption shows a crossing is not a junction.
                    el(p,'circle',cx=cross[0],cy=cross[1],r=5,fill='white',data_crossing='not-connected')
                    crossings.append({'edge':e['id'],'at':cross})
        stroke_path(p,points,color,dashed)
        if not e.get('undirected'):tip(p,points,e['kind'],color)
        if e.get('reversible'): tip(p,list(reversed(points)),e['kind'],color)
        used_segments.extend((c,d) for c,d in zip(points,points[1:]) if c!=d)
        caption=e.get('label') or {'phosphorylate':'P','ubiquitinate':'Ub','recruit':'recruit','transport':'transport'}.get(e['kind'],'')
        if caption:
            lw=min(240,max(40,text_units(caption)*13+12)); lh=18*len(wrap(caption,lw-10,13))+8
            candidates=[]
            for c,d in zip(points,points[1:]):
                length=math.dist(c,d)
                if length<35: continue
                for fraction in (.5,.25,.75):
                    cx=c[0]+(d[0]-c[0])*fraction;cy=c[1]+(d[1]-c[1])*fraction
                    if c[0]==d[0]:
                        for offset in (-lw-8,8):candidates.append((length,[cx+offset,cy-lh/2,lw,lh]))
                    else:
                        for offset in (-lh-6,8):candidates.append((length,[cx-lw/2,cy+offset,lw,lh]))
            chosen=None
            for _,rect in sorted(candidates,reverse=True):
                if rect[0]<10 or rect[1]<60 or rect[0]+lw>width-10 or rect[1]+lh>height: continue
                if any(overlap(rect,r) for r in allboxes+heading_boxes+occupied_labels+port_corridors): continue
                if any(blocked(c,d,[rect]) for c,d in used_segments):continue
                chosen=rect; break
            if chosen:
                x,y,w,h=chosen; occupied_labels.append(chosen)
                annotation=el(layers['annotations'],'g',data_edge=e['id'])
                el(annotation,'rect',x=x,y=y,width=w,height=h,fill='white',rx=3)
                label(annotation,x+5,y+16,caption,13,width=w-10)
            else:
                raise ValueError(f'Cannot place edge label {e["id"]}; use a shorter label and keep full details in evidence.json or adjust layout')
        routing.append({'id':e['id'],'from':e['from'],'to':e['to'],'points':points,'from_port':sp,'to_port':tp,
                        'label':caption,'direction':e.get('direction','forward')})
    for n in model['nodes']:
        x,y,w,h=boxes[n['id']]; p=el(layers['nodes'],'g',id=n['id'],data_group=n['group'],data_kind=n.get('kind','node'),data_evidence=json.dumps(n.get('sources',[]),ensure_ascii=False))
        attrs={'fill':n.get('fill','#ffffff'),'stroke':n.get('stroke','#42677e'),'stroke_width':1.8}
        kind=n.get('kind','node')
        compact_card=model.get('layout_engine')=='apparatus-compact'
        has_symbol=compact_card and (n.get('category') in ('device','phase') or kind=='decision')
        if kind in ('protein','metabolite'):
            el(p,'ellipse',cx=x+w/2,cy=y+h/2,rx=w/2,ry=h/2,**attrs)
        elif kind=='decision' and not has_symbol:
            el(p,'polygon',points=f'{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}',**attrs)
        else:
            el(p,'rect',x=x,y=y,width=w,height=h,rx=3 if kind in ('gene','receptor') else 12,**attrs)
        if kind=='complex' or (kind=='vessel' and not has_symbol):
            el(p,'rect',x=x+5,y=y+5,width=w-10,height=h-10,rx=8,fill='none',stroke=attrs['stroke'],stroke_width=1)
        fontsize=n.get('font_size',17)
        label_width=w-58 if has_symbol else w-32
        lines=wrap(n['label'],label_width,fontsize)
        if has_symbol:
            apparatus_symbol(p,kind,x+20,y+h/2,attrs['stroke'])
        label(p,x+w/2+(13 if has_symbol else 0),y+h/2-(len(lines)-1)*fontsize*.65+fontsize*.33,
              n['label'],fontsize,width=label_width,anchor='middle',font_style='italic' if kind=='gene' else 'normal')
        for port in n.get('ports',[]):
            anchors={(pp['side'],pp['fraction']) for e in model['edges'] for end in ('from','to')
                     if e[end]==n['id'] for pp in [assigned[(e['id'],end)]] if pp.get('id')==port['id']}
            for side,fraction in anchors:
                px,py=anchor(boxes[n['id']],side,fraction)
                el(p,'circle',cx=px,cy=py,r=3,fill=attrs['stroke'],data_port=port['id'])
        if n.get('value_label'):
            label(layers['annotations'],x+w/2,y+h+20,n['value_label'],13,anchor='middle')
    ly=height+10
    for i,(kind,undirected,reversible,uncertain) in enumerate(legend_types):
        x=40+(i%3)*(width-80)/3; y=ly+sum(row_heights[:i//3])
        p=layers['legend']; color=PALETTE[kind]; pts=[[x,y],[x+40,y]]
        stroke_path(p,pts,color,uncertain or kind in ('association','signal','control','dependency'))
        if not undirected:tip(p,pts,kind,color)
        if reversible:tip(p,list(reversed(pts)),kind,color)
        label(p,x+52,y+5,legend_text[i],13,width=(width-80)/3-60)
    if any(e.get('uncertain') for e in model['edges']):
        label(layers['legend'],40,height+legend_h-8,model.get('legend_uncertainty',
              'Dashed: signal/control or explicit uncertainty; see edge sources'),12,width=width-80)
    if model.get('encoding'):
        enc=model['encoding'];low,high=enc['range'];base=height+legend_h-47
        for j in range(80):
            t=j/79;color='#%02x%02x%02x' % (round(237-180*t),round(245-100*t),round(250-75*t))
            el(layers['legend'],'rect',x=40+j*3,y=base,width=3.1,height=10,fill=color)
        label(layers['legend'],40,base+26,f'{low:g}',12)
        label(layers['legend'],280,base+26,f'{high:g}',12,anchor='end')
        label(layers['legend'],300,base+12,f'{enc["field"]} ({enc["unit"]})',13)
    path=folder/'figure.svg'; ET.indent(root); ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
    dump(folder/'model.json',model)
    dump(folder/'geometry.json',{'canvas':[width,height+legend_h],'physical_mm':[physical_width,physical_height],'nodes':boxes,'groups':groups,'routes':routing,'edge_label_boxes':occupied_labels})
    dump(folder/'evidence.json',{'nodes':model['nodes'],
                               'edges':model['edges'],'uncertainties':model.get('uncertainties',[])})
    dump(folder/'layout-check.json',{'ok':True,'node_count':len(boxes),'edge_count':len(routing),
        'canvas':[width,height+legend_h],'crossings_marked_not_connected':crossings,
        'visible_font_size':model.get('layout',{}).get('font_size',17),
        'scope':'Node boxes/orthogonal routing/label placement checked; inspect original materials and rendered figure.'})
    return path

def overlap(a,b):
    return max(a[0],b[0])<min(a[0]+a[2],b[0]+b[2]) and max(a[1],b[1])<min(a[1]+a[3],b[1]+b[3])

def patch_svg(source, plan, destination):
    """Edit explicitly addressed attributes/text; preserve every unaddressed subtree."""
    source=Path(source)
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    if plan.get('source_sha256',source_hash)!=source_hash:
        raise ValueError('Starting SVG changed since inspection')
    tree=ET.parse(source); root=tree.getroot()
    before={e.get('id'):ET.tostring(e) for e in root.iter() if e.get('id')}
    if len(before)!=sum(1 for e in root.iter() if e.get('id')):
        raise ValueError('Starting SVG has duplicate IDs')
    changed=[];changes=[]
    allowed={'x','y','width','height','fill','stroke','stroke-width','points','d','transform','font-size',
             'x1','y1','x2','y2','marker-start','marker-end','stroke-dasharray','data-source','data-target',
             'data-from-port','data-to-port','data-kind'}
    if not plan.get('edits'):
        raise ValueError('Provide one or more explicit SVG edits')
    for edit in plan['edits']:
        hits=[e for e in root.iter() if e.get('id')==edit['id']]
        if len(hits)!=1: raise ValueError('Missing or ambiguous edit ID: '+edit['id'])
        target=hits[0]
        if 'expect_sha256' in edit and hashlib.sha256(ET.tostring(target)).hexdigest()!=edit['expect_sha256']:
            raise ValueError('Source version guard failed')
        record={'id':edit['id']}
        if 'text' in edit:
            hits=[e for e in target.iter() if e.tag.rsplit('}',1)[-1] in ('text','tspan') and e.text and e.text.strip()]
            if len(hits)!=1: raise ValueError('Address a specific text/tspan ID for a multi-run label')
            if 'expect_text' in edit and hits[0].text!=edit['expect_text']: raise ValueError('Text guard failed')
            if not isinstance(edit['text'],str):raise ValueError('Replacement text must be a string')
            record['text']={'before':hits[0].text,'after':edit['text']}
            hits[0].text=edit['text']
        record['attributes']={}
        for key,value in edit.get('attributes',{}).items():
            if key not in allowed:
                raise ValueError('Unsupported edit attribute: '+key)
            record['attributes'][key]={'before':target.get(key),'after':None if value is None else str(value)}
            if value is None:
                target.attrib.pop(key,None)
            else:
                target.set(key,str(value))
        changes.append(record)
        changed.append(edit['id'])
    Path(destination).parent.mkdir(parents=True,exist_ok=True)
    tree.write(destination,encoding='utf-8',xml_declaration=True)
    after={e.get('id'):ET.tostring(e) for e in root.iter() if e.get('id')}
    report={'requested_ids':changed,'changed_subtrees':[key for key in before if before[key]!=after[key]],
            'unchanged_id_subtrees':[key for key in before if before[key]==after[key]],
            'changes':changes,'source_sha256':source_hash,
            'edited_svg_sha256':hashlib.sha256(Path(destination).read_bytes()).hexdigest(),
            'scope':'Changed subtrees include ancestor groups. The operation log lists directly edited text and attributes.'}
    dump(Path(destination).with_suffix('.changes.json'),report)
    return report
