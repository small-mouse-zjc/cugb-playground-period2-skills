"""Source-bound biological graph adaptation, layout, rendering and SVG editing."""
import argparse
from copy import deepcopy
from pathlib import Path
from diagram_core import read, dump, checked_ids, draw, patch_svg, PALETTE

KINDS={'activation':'activate','activates':'activate','激活':'activate','促进':'activate',
       'inhibition':'inhibit','inhibits':'inhibit','抑制':'inhibit',
       'binds':'binding','结合':'binding','关联':'association','correlation':'association',
       'phosphorylation':'phosphorylate','磷酸化':'phosphorylate',
       'ubiquitination':'ubiquitinate','泛素化':'ubiquitinate','募集':'recruit',
       'translocation':'transport','转运':'transport'}
ENTITIES={'gene','protein','complex','receptor','metabolite','cell','phenotype','family'}

def normalize(source):
    data=deepcopy(source)
    data['nodes']=data.get('nodes',data.get('entities',[]))
    data['edges']=data.get('edges',data.get('relations',[]))
    data['groups']=data.get('groups',data.get('compartments',[]))
    if not data['nodes']: raise ValueError('No biological entities provided')
    checked_ids(data['groups']+data['nodes']+data['edges'])
    groups={g['id'] for g in data['groups']}
    nodes={n['id']:n for n in data['nodes']}
    aliases={}
    unknown=False
    data.setdefault('uncertainties',[])
    for n in nodes.values():
        n['kind']=n.get('kind',n.get('type','protein'))
        if n['kind'] not in ENTITIES: raise ValueError('Unknown entity kind: '+n['kind'])
        if not n.get('sources'): raise ValueError('Entity needs a source locator: '+n['id'])
        n['group']=n.get('group',n.get('compartment','unlocalized'))
        if n['group']=='unlocalized':
            unknown=True
            data['uncertainties'].append(n['id']+': localization not supplied; kept in unlocalized band')
        elif n['group'] not in groups: raise ValueError('Unknown compartment: '+n['group'])
        for name in [n['id'],n['label']]+n.get('aliases',[]): aliases.setdefault(name,[]).append(n['id'])
        if n.get('value') is not None:
            encoding=data.get('encoding')
            if not encoding or not encoding.get('source') or not encoding.get('field') or not encoding.get('unit'):
                raise ValueError('Quantitative values require field, unit and source in encoding')
            value=float(n['value']); lo,hi=encoding['range']
            if not lo <= value <= hi or hi<=lo: raise ValueError('Value is outside declared scale')
            t=(value-lo)/(hi-lo)
            # Exactly the same interpolation is recorded in the scale legend.
            n['fill']='#%02x%02x%02x' % (round(237-180*t),round(245-100*t),round(250-75*t))
            n['value_label']=f'{encoding["field"]}: {value:g} {encoding["unit"]}'
    if unknown and 'unlocalized' not in groups:
        data['groups'].append({'id':'unlocalized','label':'Localization not specified'})
    def resolve(value):
        if value in nodes:return value
        matches=list(dict.fromkeys(aliases.get(value,[])))
        if len(matches)!=1: raise ValueError('Ambiguous/missing entity alias; use stable ID: '+value)
        return matches[0]
    for e in data['edges']:
        e['from']=resolve(e.get('from',e.get('source')))
        e['to']=resolve(e.get('to',e.get('target')))
        raw=e.get('kind',e.get('type',''))
        e['kind']=KINDS.get(raw,raw)
        if e['kind'] not in set(PALETTE)-{'material','signal','energy','control','sequence','dependency'}:
            raise ValueError('Specify a supported, source-backed relationship: '+raw)
        if not e.get('sources'): raise ValueError('Edge needs source locator: '+e['id'])
        if e.get('direct') is False or e.get('certainty') in ('hypothesis','uncertain','indirect'):
            e['uncertain']=True
        if e['kind']=='transport' and nodes[e['from']]['group']==nodes[e['to']]['group'] and not e.get('label'):
            raise ValueError('Transport requires compartment states or a source-backed location label')
        if e['kind'] in ('phosphorylate','ubiquitinate'):
            e['label']=e.get('label') or ('P' if e['kind']=='phosphorylate' else 'Ub')
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    for mode in ('build','check'):
        s=sub.add_parser(mode); s.add_argument('model',type=Path); s.add_argument('out',type=Path)
    s=sub.add_parser('edit');s.add_argument('source',type=Path);s.add_argument('plan',type=Path);s.add_argument('out',type=Path)
    args=p.parse_args()
    if args.command=='edit':
        print(patch_svg(args.source,read(args.plan),args.out));return
    model=normalize(read(args.model))
    if args.command=='check':
        dump(args.out,{'valid':True,'nodes':len(model['nodes']),'edges':len(model['edges']),'uncertainties':model['uncertainties']})
    else:
        print(draw(model,args.out))

if __name__=='__main__': main()
