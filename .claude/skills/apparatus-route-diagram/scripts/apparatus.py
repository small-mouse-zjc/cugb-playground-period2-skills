"""Compile port-aware apparatus networks and dependency-aware technical routes."""
import argparse
from copy import deepcopy
from pathlib import Path
import json
import hashlib
import sys
from diagram_core import read,dump,draw,patch_svg,checked_ids

FLOWS={'material','signal','control','energy'}

def normalize(source):
    data=deepcopy(source)
    data.setdefault('title','Apparatus and technical route')
    data.setdefault('uncertainties',[])
    groups=deepcopy(data.get('groups',[]))
    checked_ids(groups+data.get('devices',[])+data.get('steps',[])+data.get('connections',[])+data.get('loops',[]))
    nodes=[];edges=[]
    if data.get('devices') and 'apparatus-panel' not in {g['id'] for g in groups}:
        groups.append({'id':'apparatus-panel','label':data.get('apparatus_label','Apparatus / connections')})
    devices={d['id']:d for d in data.get('devices',[])}
    for d in devices.values():
        if not d.get('sources'): raise ValueError('Device needs source locator: '+d['id'])
        d.setdefault('group','apparatus-panel');d.setdefault('kind','equipment');d['category']='device'
        if not isinstance(d.get('label'),str) or not d['label'].strip():raise ValueError('Device needs a nonempty label')
        if d['kind'] not in ('vessel','pump','equipment','decision','junction','sensor','valve'):
            raise ValueError('Unsupported device symbol: '+d['kind'])
        ports=d.get('ports',[])
        if len({p['id'] for p in ports}) != len(ports): raise ValueError('Duplicate port ID')
        for port in ports:
            if port.get('side','auto') not in ('auto','top','bottom','left','right'): raise ValueError('Invalid port side')
            if not 0<=port.get('fraction',.5)<=1: raise ValueError('Port fraction outside [0,1]')
            if port.get('direction') not in ('in','out','bidirectional','unspecified'): raise ValueError('Specify port direction')
        nodes.append(d)
    for conn in data.get('connections',[]):
        e=deepcopy(conn)
        if e['kind'] not in FLOWS:raise ValueError('A connection must state material/signal/control/energy')
        if not e.get('sources'):raise ValueError('Connection needs source locator')
        for side in ('from','to'):
            raw=e[side]
            if not isinstance(raw,dict) or raw.get('device') not in devices:raise ValueError('Connection endpoint needs device and port')
            device=devices[raw['device']]
            ports=[p for p in device.get('ports',[]) if p['id']==raw.get('port')]
            if len(ports)!=1:raise ValueError('Unknown endpoint port')
            port=ports[0]
            forbidden='in' if side=='from' else 'out'
            if port['direction']==forbidden:raise ValueError('Connection contradicts port direction')
            if port.get('medium') and e.get('medium') and port['medium']!=e['medium']:
                raise ValueError('Connection medium conflicts with port medium')
            e[side]=device['id'];e[side+'_port']=deepcopy(port)
        if not e.get('label'):e['label']=e.get('medium','')
        if e.get('directed') is False:e['undirected']=True
        if e.get('return_flow') and not e.get('label'):raise ValueError('Return flow needs a descriptive label')
        edges.append(e)
    steps=data.get('steps',[])
    stages=list(dict.fromkeys(s.get('stage','route-panel') for s in steps))
    for stage in stages:
        if stage not in {g['id'] for g in groups}:groups.append({'id':stage,'label':data.get('stage_labels',{}).get(stage,stage)})
    sid={s['id'] for s in steps};depends={}
    for s in steps:
        if not s.get('sources'):raise ValueError('Step needs source locator: '+s['id'])
        for device in s.get('devices',[]):
            if device not in devices:raise ValueError('Step references unknown device: '+device)
        s['group']=s.get('stage','route-panel');s.setdefault('kind','step');s['category']='step'
        if not isinstance(s.get('label'),str) or not s['label'].strip():raise ValueError('Step needs a nonempty label')
        s['original_label']=s['label']
        # Keep reported numbering. Never renumber parallel branches arbitrarily.
        if s.get('number') is not None:s['label']=str(s['number'])+'. '+s['label']
        # All method/input/output text remains in model/evidence, not squeezed
        # into visible boxes. Only explicitly selected display lines appear.
        display=s.get('display_lines',[])
        if not isinstance(display,list) or len(display)>3:raise ValueError('display_lines must contain at most three short strings')
        if display:s['label']+='\n'+'\n'.join(str(v) for v in display)
        nodes.append(s)
        depends[s['id']]=[]
        for dep in s.get('depends_on',[]):
            dep={'id':dep} if isinstance(dep,str) else dep
            if dep['id'] not in sid:raise ValueError('Unknown step dependency')
            depends[s['id']].append(dep['id'])
            edges.append({'id':f'dep-{dep["id"]}-{s["id"]}','from':dep['id'],'to':s['id'],
                          'kind':'sequence','label':dep.get('condition',''),'sources':dep.get('sources',s['sources'])})
    visiting=set();visited=set()
    def visit(v):
        if v in visiting:raise ValueError('Cyclic step dependencies: put an explicit conditional loop in loops')
        if v in visited:return
        visiting.add(v)
        for w in depends[v]:visit(w)
        visiting.remove(v);visited.add(v)
    for v in depends:visit(v)
    for loop in data.get('loops',[]):
        if loop['from'] not in sid or loop['to'] not in sid or not loop.get('condition') or not loop.get('sources'):
            raise ValueError('Loop requires step endpoints, condition and source')
        edges.append(dict(loop,kind='sequence',label=loop['condition'],is_loop=True))
    if not nodes:raise ValueError('Provide devices and/or steps')
    checked_ids(groups+nodes+edges)
    gids={g['id'] for g in groups}
    if any(n['group'] not in gids for n in nodes):raise ValueError('Unknown group')
    for item in nodes+edges:
        if not isinstance(item.get('sources'),list) or not item['sources']:raise ValueError('sources must be a nonempty list: '+item['id'])
        for parameter in item.get('parameters',[]):
            if not all(key in parameter for key in ('name','value','unit','source_text')):
                raise ValueError('Parameter needs name/value/unit/source_text: '+item['id'])
            if parameter.get('show',False):
                item['label']+='\n'+str(parameter['name'])+': '+str(parameter['value'])+' '+parameter['unit']
    required=data.get('required_elements',{})
    present={n['id'] for n in nodes}|{e['id'] for e in edges}
    for key in ('devices','steps','connections','loops'):
        absent=set(required.get(key,[]))-present
        if absent:raise ValueError('Requested elements omitted: '+', '.join(sorted(absent)))
    data['layout_engine']='apparatus-compact'
    return dict(data,groups=groups,nodes=nodes,edges=edges)

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    for mode in ('build','check'):
        s=sub.add_parser(mode);s.add_argument('model',type=Path);s.add_argument('out',type=Path)
        s.add_argument('--sources',type=Path)
        if mode=='build':s.add_argument('--export',action='store_true');s.add_argument('--dpi',type=int,default=300)
    s=sub.add_parser('edit');s.add_argument('source',type=Path);s.add_argument('plan',type=Path);s.add_argument('out',type=Path)
    a=p.parse_args()
    if a.command=='edit':print(patch_svg(a.source,read(a.plan),a.out));return
    model=normalize(read(a.model))
    evidence=None
    if a.sources:
        from source_index import audit
        evidence=audit(model,read(a.sources))
    summary={'valid':True,'nodes':len(model['nodes']),'edges':len(model['edges']),
             'source_audit':evidence or {'ok':None,'warning':'No source index supplied; citations not independently located'}}
    if a.command=='check':dump(a.out,summary)
    else:
        a.out.mkdir(parents=True,exist_ok=True)
        dump(a.out/'model.json',model)
        dump(a.out/'source-audit.json',summary['source_audit'])
        result={'status':'building','model_sha256':hashlib.sha256(a.model.read_bytes()).hexdigest(),'rendered':False}
        dump(a.out/'run.json',result)
        try:
            path=draw(model,a.out);result['svg']=path.name
            if a.export:
                if not 72<=a.dpi<=1200:raise ValueError('DPI must be 72..1200')
                from vector import render
                result.update(render(path,a.out/'figure',a.dpi));result['rendered']=True
            result['status']='completed'
        except Exception as error:
            result.update(status='failed',error=str(error));dump(a.out/'run.json',result);raise
        dump(a.out/'run.json',result)
        print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,OSError) as error:
        print('Input/layout/export error: '+str(error),file=sys.stderr);raise SystemExit(2)
