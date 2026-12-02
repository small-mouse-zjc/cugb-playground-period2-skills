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
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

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

def route(start, end, boxes, width, height):
    """Sparse orthogonal visibility grid + Dijkstra; no path crosses a node box."""
    import heapq
    xs = sorted({start[0],end[0],16,width-16} | {v for x,y,w,h in boxes for v in (x-14,x+w+14)})
    ys = sorted({start[1],end[1],64,height-16} | {v for x,y,w,h in boxes for v in (y-14,y+h+14)})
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
            ndist=distance+step+(30 if direction and direction!=nd else 0)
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

def draw(model, folder):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    ids=checked_ids(model['groups']+model['nodes']+model['edges'])
    boxes,groups,canvas=layout(model)
    width,height=canvas
    legend_types=list(dict.fromkeys(e['kind'] for e in model['edges']))
    legend_h=36+math.ceil(len(legend_types)/3)*32+(46 if model.get('encoding') else 0)
    root=ET.Element('{'+NS+'}svg',{'viewBox':f'0 0 {width} {height+legend_h}',
        'width':str(width),'height':str(height+legend_h),'font-family':model.get('font_family','Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif'),'fill':INK})
    el(root,'title',model['title']); el(root,'desc',model.get('description','Scientific diagram; see evidence.json for sources.'))
    el(root,'rect',x=0,y=0,width=width,height=height+legend_h,fill='white')
    label(root,32,38,model['title'],24,width=width-64,font_weight='bold')
    layers={k:el(root,'g',id='layer-'+k) for k in ('compartments','edges','nodes','annotations','legend')}
    for g in groups:
        x,y,w,h=g['box']; p=el(layers['compartments'],'g',id=g['id'])
        el(p,'rect',x=x,y=y,width=w,height=h,rx=9,fill=g.get('fill','#f3f6f9'),stroke='#a8b5c2',stroke_width=1)
        label(p,x+16,y+25,g['label'],15,font_weight='bold')
        if g.get('kind')=='membrane':
            cy=y+56+32
            for dy in (-8,8): el(p,'line',x1=x+1,y1=cy+dy,x2=x+w-1,y2=cy+dy,stroke='#94b6c9',stroke_width=4)
    routing=[]; occupied_labels=[]
    allboxes=list(boxes.values())
    heading_boxes=[[g['box'][0]+12,g['box'][1]+6,text_units(g['label'])*15+12,25] for g in groups]
    for number,e in enumerate(model['edges']):
        a,b=boxes[e['from']],boxes[e['to']]
        same_lane=abs(a[1]-b[1])<max(a[3],b[3])
        sides=('right','left') if same_lane and b[0]>a[0] else ('bottom','top')
        if e['from']==e['to'] or b[1] < a[1]: sides=('right','right')
        if e['kind']=='inhibit' and b[1]<a[1]:sides=('left','left')
        sp=e.get('from_port',{}); tp=e.get('to_port',{})
        ss=sp.get('side',sides[0]); ts=tp.get('side',sides[1])
        sf=sp.get('fraction',.5); tf=tp.get('fraction',.5)
        start=anchor(a,ss,sf); end=anchor(b,ts,tf,6 if e['kind']=='inhibit' else 0)
        sa=anchor(a,ss,sf,20); ta=anchor(b,ts,tf,20)
        if e['from']==e['to'] and ss==ts and sf==tf:
            tf=.8; end=anchor(b,ts,tf); ta=anchor(b,ts,tf,20)
        mid=route(sa,ta,allboxes+heading_boxes,width,height)
        points=[start]+mid+[end]
        color=PALETTE[e['kind']]
        p=el(layers['edges'],'g',id=e['id'],data_source=e['from'],data_target=e['to'],data_kind=e['kind'],data_evidence=json.dumps(e.get('sources',[]),ensure_ascii=False))
        dashed=e.get('uncertain',False) or e['kind'] in ('association','signal','control','dependency')
        stroke_path(p,points,color,dashed)
        tip(p,points,e['kind'],color)
        if e.get('reversible'): tip(p,list(reversed(points)),e['kind'],color)
        caption=e.get('label') or {'phosphorylate':'P','ubiquitinate':'Ub','recruit':'recruit','transport':'transport'}.get(e['kind'],'')
        if caption:
            lw=min(240,max(40,text_units(caption)*13+12)); lh=18*len(wrap(caption,lw-10,13))+8
            candidates=[]
            for c,d in zip(points,points[1:]):
                length=math.dist(c,d)
                if length<35: continue
                for offset in (-lh-6,8): candidates.append((length,[(c[0]+d[0])/2-lw/2,(c[1]+d[1])/2+offset,lw,lh]))
            chosen=None
            for _,rect in sorted(candidates,reverse=True):
                if rect[0]<10 or rect[1]<60 or rect[0]+lw>width-10: continue
                if any(overlap(rect,r) for r in allboxes+occupied_labels): continue
                chosen=rect; break
            if chosen:
                x,y,w,h=chosen; occupied_labels.append(chosen)
                el(layers['annotations'],'rect',x=x,y=y,width=w,height=h,fill='white',rx=3)
                label(layers['annotations'],x+5,y+16,caption,13,width=w-10)
            else:
                raise ValueError(f'Cannot place edge label {e["id"]}; adjust layout')
        routing.append({'id':e['id'],'points':points,'from_port':ss,'to_port':ts})
    for n in model['nodes']:
        x,y,w,h=boxes[n['id']]; p=el(layers['nodes'],'g',id=n['id'],data_group=n['group'],data_kind=n.get('kind','node'),data_evidence=json.dumps(n.get('sources',[]),ensure_ascii=False))
        attrs={'fill':n.get('fill','#ffffff'),'stroke':n.get('stroke','#42677e'),'stroke_width':1.8}
        kind=n.get('kind','node')
        if kind in ('protein','metabolite','pump'):
            el(p,'ellipse',cx=x+w/2,cy=y+h/2,rx=w/2,ry=h/2,**attrs)
        elif kind=='decision':
            el(p,'polygon',points=f'{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}',**attrs)
        else:
            el(p,'rect',x=x,y=y,width=w,height=h,rx=3 if kind in ('gene','receptor') else 12,**attrs)
        if kind in ('complex','vessel'):
            el(p,'rect',x=x+5,y=y+5,width=w-10,height=h-10,rx=8,fill='none',stroke=attrs['stroke'],stroke_width=1)
        lines=wrap(n['label'],w-28,16)
        label(p,x+w/2,y+h/2-(len(lines)-1)*10.4+5,n['label'],16,width=w-28,anchor='middle',font_style='italic' if kind=='gene' else 'normal')
        for port in n.get('ports',[]):
            px,py=anchor(boxes[n['id']],port['side'],port.get('fraction',.5))
            el(p,'circle',cx=px,cy=py,r=3,fill=attrs['stroke'],data_port=port['id'])
        if n.get('value_label'):
            label(layers['annotations'],x+w/2,y+h+20,n['value_label'],13,anchor='middle')
    ly=height+10
    for i,kind in enumerate(legend_types):
        x=40+(i%3)*(width-80)/3; y=ly+(i//3)*32
        p=layers['legend']; color=PALETTE[kind]; pts=[[x,y],[x+40,y]]
        stroke_path(p,pts,color,kind in ('association','signal','control','dependency'));tip(p,pts,kind,color)
        label(p,x+52,y+5,model.get('legend_labels',{}).get(kind,kind),13)
    if any(e.get('uncertain') for e in model['edges']):
        label(layers['legend'],40,height+legend_h-8,'Dashed: uncertain/indirect evidence; see edge sources',12)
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
    dump(folder/'geometry.json',{'canvas':[width,height+legend_h],'nodes':boxes,'groups':groups,'routes':routing})
    dump(folder/'evidence.json',{'nodes':[{k:n.get(k) for k in ('id','label','kind','group','sources','aliases','value')} for n in model['nodes']],
                               'edges':model['edges'],'uncertainties':model.get('uncertainties',[])})
    return path

def overlap(a,b):
    return max(a[0],b[0])<min(a[0]+a[2],b[0]+b[2]) and max(a[1],b[1])<min(a[1]+a[3],b[1]+b[3])

def patch_svg(source, plan, destination):
    """Edit explicitly addressed attributes/text; preserve every unaddressed subtree."""
    tree=ET.parse(source); root=tree.getroot()
    before={e.get('id'):ET.tostring(e) for e in root.iter() if e.get('id')}
    changed=[]
    for edit in plan['edits']:
        hits=[e for e in root.iter() if e.get('id')==edit['id']]
        if len(hits)!=1: raise ValueError('Missing or ambiguous edit ID: '+edit['id'])
        target=hits[0]
        if 'expect_sha256' in edit and hashlib.sha256(ET.tostring(target)).hexdigest()!=edit['expect_sha256']:
            raise ValueError('Source version guard failed')
        if 'text' in edit:
            hits=[e for e in target.iter() if e.tag.rsplit('}',1)[-1] in ('text','tspan') and e.text and e.text.strip()]
            if len(hits)!=1: raise ValueError('Address a specific text/tspan ID for a multi-run label')
            if 'expect_text' in edit and hits[0].text!=edit['expect_text']: raise ValueError('Text guard failed')
            hits[0].text=edit['text']
        for key,value in edit.get('attributes',{}).items():
            if key not in {'x','y','width','height','fill','stroke','stroke-width','points','d','transform','font-size'}:
                raise ValueError('Unsupported edit attribute: '+key)
            target.set(key,str(value))
        changed.append(edit['id'])
    Path(destination).parent.mkdir(parents=True,exist_ok=True)
    tree.write(destination,encoding='utf-8',xml_declaration=True)
    after={e.get('id'):ET.tostring(e) for e in root.iter() if e.get('id')}
    report={'requested_ids':changed,'changed_subtrees':[key for key in before if before[key]!=after[key]],
            'source_sha256':hashlib.sha256(Path(source).read_bytes()).hexdigest()}
    dump(Path(destination).with_suffix('.changes.json'),report)
    return report
