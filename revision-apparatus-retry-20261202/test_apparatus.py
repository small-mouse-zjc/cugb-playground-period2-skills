"""Source-to-figure behavioral regression checks; no official test data."""
import copy
import os
import importlib.util
import json
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET

REPO=Path(__file__).resolve().parents[1]
SKILL=REPO/'.claude/skills/apparatus-route-diagram'
sys.path.insert(0,str(SKILL/'scripts'))
import apparatus
import diagram_core as core
import source_index
from vector import render,inspect_svg

ROOT=Path(os.environ.get('APPARATUS_TEST_OUT',str(REPO/'.test-output/apparatus-retry')));ROOT.mkdir(parents=True,exist_ok=True)
INPUT=ROOT/'input';INPUT.mkdir(exist_ok=True)
MATERIAL='''合成测试材料，不是真实实验建议或正式评测答案。
供液瓶 T1 经泵 P1 进入测量池 C1；水流方向为 T1 到 P1，再到 C1。
流量设为 2 mL/min，泵出口端连接测量池入口端。
测量池 C1 的电压信号送到记录仪 D1，信号不是水路。
步骤 1：配置样品。步骤 2a：测量样品；步骤 2b：测量参照。两项测量均在配置后独立进行。
步骤 3：汇总样品与参照结果。只有两项测量完成后才能汇总。
如果校准检查失败，从汇总阶段返回步骤 2a 再测量；通过则结束。
'''
(INPUT/'methods.txt').write_text(MATERIAL,encoding='utf-8')
INDEX=source_index.index_files(INPUT,['methods.txt']);core.dump(ROOT/'sources.json',INDEX)
def ref(text):
    record=next(r for r in INDEX['records'] if text in (r['text'] or ''))
    return {'ref':record['id'],'quote':text}

BASE={'title':'供液与测量流程（合成示例）','font_family':'Microsoft YaHei, sans-serif',
      'apparatus_label':'A  装置连接','stage_labels':{'route':'B  实验步骤'},
      'legend_labels':{'material':'水路','signal':'电压信号','sequence':'步骤依赖'},
      'layout':{'width':1040,'node_width':205,'font_size':17},
      'devices':[
       {'id':'tank','label':'供液瓶 T1','source_label':'供液瓶 T1','kind':'vessel','sources':[ref('供液瓶 T1')],
        'ports':[{'id':'out','direction':'out','medium':'water'}]},
       {'id':'pump','label':'泵 P1','source_label':'泵 P1','kind':'pump','sources':[ref('泵 P1'),ref('流量设为 2 mL/min')],
        'parameters':[{'name':'流量','value':2,'unit':'mL/min','source_text':'流量设为 2 mL/min','show':True}],
        'ports':[{'id':'in','direction':'in','medium':'water'},{'id':'out','direction':'out','medium':'water'}]},
       {'id':'cell','label':'测量池 C1','source_label':'测量池 C1','sources':[ref('测量池 C1')],
        'ports':[{'id':'in','direction':'in','medium':'water'},{'id':'data','direction':'out','medium':'voltage'}]},
       {'id':'logger','label':'记录仪 D1','source_label':'记录仪 D1','sources':[ref('记录仪 D1')],
        'ports':[{'id':'in','direction':'in','medium':'voltage'}]}],
      'connections':[
       {'id':'pipe1','from':{'device':'tank','port':'out'},'to':{'device':'pump','port':'in'},'kind':'material','label':'水','medium':'water','sources':[ref('水流方向为 T1 到 P1')]},
       {'id':'pipe2','from':{'device':'pump','port':'out'},'to':{'device':'cell','port':'in'},'kind':'material','label':'水','medium':'water','sources':[ref('泵出口端连接测量池入口端')]},
       {'id':'signal1','from':{'device':'cell','port':'data'},'to':{'device':'logger','port':'in'},'kind':'signal','label':'电压','medium':'voltage','sources':[ref('测量池 C1 的电压信号送到记录仪 D1')]}],
      'steps':[
       {'id':'prep','number':1,'label':'配置样品','stage':'route','sources':[ref('配置样品')],'operation':'完整操作细节保留在证据账本。'*70},
       {'id':'sample','number':'2a','label':'测量样品','stage':'route','devices':['cell'],'depends_on':['prep'],'sources':[ref('测量样品'),ref('两项测量均在配置后独立进行')]},
       {'id':'reference','number':'2b','label':'测量参照','stage':'route','depends_on':['prep'],'sources':[ref('测量参照'),ref('两项测量均在配置后独立进行')]},
       {'id':'summary','number':3,'label':'汇总结果','stage':'route','depends_on':['sample','reference'],'sources':[ref('只有两项测量完成后才能汇总')]}],
      'required_elements':{'devices':['tank','pump','cell','logger'],'steps':['prep','sample','reference','summary'],'connections':['pipe1','pipe2','signal1']}}

CHECKS=[]
def check(value,message):
    if not value:raise AssertionError(message)
    CHECKS.append(message)
def reject(fn,value,message):
    try:fn(value)
    except (ValueError,KeyError):CHECKS.append(message);return
    raise AssertionError('Did not reject: '+message)

def build(name,raw,index=None):
    start=time.monotonic();m=apparatus.normalize(raw)
    if index:check(source_index.audit(m,index)['ok'],name+': actual locator and quoted text audit')
    dest=ROOT/name;dest.mkdir(exist_ok=True);core.draw(m,dest)
    check(len(m['nodes'])==len(raw.get('devices',[]))+len(raw.get('steps',[])),name+': all requested objects retained')
    geo=core.read(dest/'geometry.json');check(geo['canvas'][0]<=1040,name+': bounded readable canvas width')
    boxes=list(geo['nodes'].values())
    for route in geo['routes']:
        for a,b in zip(route['points'],route['points'][1:]):
            check(not core.blocked(a,b,boxes),name+': route avoids every device/step '+route['id'])
    check(max(b[3] for b in boxes)<300,name+': long source details do not inflate nodes')
    report=inspect_svg(dest/'figure.svg');check(report['live_text_count']>=len(m['nodes']),name+': live editable text')
    rendered=render(dest/'figure.svg',dest/'figure',160)
    check(rendered['png_pixels'][0]>1000,name+': real PDF and PNG export')
    check(abs(rendered['png_pixels'][0]-geo['physical_mm'][0]/25.4*160)<=2,name+': pixel width matches physical width and requested DPI')
    check(time.monotonic()-start<60,name+': completes within 60 seconds')
    return m,geo

def main():
    core.dump(ROOT/'model-input.json',BASE)
    model,geo=build('combined',BASE,INDEX)
    check(len(next(n for n in model['nodes'] if n['id']=='prep')['operation'])>500,'Full method retained in machine-readable evidence')
    check(geo['nodes']['sample'][1]==geo['nodes']['reference'][1],'Parallel steps align on same rank')
    check(geo['nodes']['summary'][1]>geo['nodes']['sample'][1],'Join follows both parallel steps')
    repeat=ROOT/'repeat';core.draw(apparatus.normalize(BASE),repeat)
    check((repeat/'figure.svg').read_bytes()==(ROOT/'combined/figure.svg').read_bytes(),'Deterministic redraw')
    explicit=copy.deepcopy(BASE);explicit['groups']=[{'id':'apparatus-panel','label':'Custom apparatus panel'}]
    check(apparatus.normalize(explicit)['groups'][0]['label']=='Custom apparatus panel','Predefined apparatus group retained without duplicate')
    loop=copy.deepcopy(BASE);loop['loops']=[{'id':'retry','from':'summary','to':'sample','condition':'校准失败','sources':[ref('如果校准检查失败，从汇总阶段返回步骤 2a 再测量')]}]
    build('conditional-loop',loop,INDEX)
    route=copy.deepcopy(BASE);route['devices']=[];route['connections']=[];route['required_elements']={};route['title']='并行测量与汇总（合成示例）'
    for step in route['steps']:step.pop('devices',None)
    build('route-only',route,INDEX)
    # Twelve devices force wrapping; no spatial adjacency is invented as a link.
    chain={'title':'12-unit layout stress test (synthetic)','devices':[],'connections':[]}
    for i in range(12):
        chain['devices'].append({'id':f'd{i}','label':f'Unit {i+1}','sources':['synthetic stress fixture'],
            'ports':[{'id':'in','direction':'in'},{'id':'out','direction':'out'}]})
        if i:chain['connections'].append({'id':f'e{i}','from':{'device':f'd{i-1}','port':'out'},'to':{'device':f'd{i}','port':'in'},'kind':'material','sources':['synthetic stress fixture']})
    build('twelve-devices',chain)
    branch=copy.deepcopy(chain);branch['devices']=branch['devices'][:6];branch['connections']=[]
    for i,(a,b) in enumerate([(0,1),(1,2),(1,3),(2,4),(3,4),(4,5)]):
        branch['connections'].append({'id':f'b{i}','from':{'device':f'd{a}','port':'out'},'to':{'device':f'd{b}','port':'in'},'kind':'material','sources':['synthetic split/join fixture']})
    branch['connections'].append({'id':'return','from':{'device':'d5','port':'out'},'to':{'device':'d0','port':'in'},'kind':'material','return_flow':True,'label':'Return','sources':['synthetic return fixture']})
    build('split-join-return',branch)
    nondirectional=copy.deepcopy(BASE);nondirectional['connections'][0]['directed']=False
    m,gg=build('unknown-direction',nondirectional,INDEX)
    tree=ET.parse(ROOT/'unknown-direction/figure.svg');edge=next(e for e in tree.iter() if e.get('id')=='pipe1')
    check(not any(e.get('data-tip') for e in edge.iter()),'Unspecified direction has no invented arrowhead')
    duplicate=copy.deepcopy(BASE);duplicate['devices'].append(dict(duplicate['devices'][0],label='overwritten'))
    reject(apparatus.normalize,duplicate,'Duplicate device ID rejected before dictionary conversion')
    bad=copy.deepcopy(BASE);bad['connections'][0]['from']['port']='missing';reject(apparatus.normalize,bad,'Unknown port rejected')
    bad=copy.deepcopy(BASE);bad['devices'][0]['ports'][0]['direction']='in';reject(apparatus.normalize,bad,'Reversed port direction rejected')
    bad=copy.deepcopy(BASE);bad['connections'][0]['medium']='gas';reject(apparatus.normalize,bad,'Medium mismatch rejected')
    bad=copy.deepcopy(BASE);bad['steps'][0]['depends_on']=['summary'];reject(apparatus.normalize,bad,'Undeclared dependency cycle rejected')
    bad=copy.deepcopy(BASE);bad['required_elements']['devices'].append('missing');reject(apparatus.normalize,bad,'Missing requested component rejected')
    bad=copy.deepcopy(model);bad['nodes'][0]['sources'][0]['quote']='不存在的引文'
    reject(lambda m:source_index.audit(m,INDEX),bad,'Fabricated quote rejected at exact source location')
    bad=copy.deepcopy(model);bad['nodes'][1]['parameters'][0]['value']=20
    reject(lambda m:source_index.audit(m,INDEX),bad,'Parameter 2 changed to 20 rejected')
    bad=copy.deepcopy(model);bad['nodes'][1]['parameters'][0]['unit']='L/min'
    reject(lambda m:source_index.audit(m,INDEX),bad,'Incorrect unit rejected')
    bad=copy.deepcopy(model);bad['nodes'][0]['source_label']='Unknown reservoir'
    reject(lambda m:source_index.audit(m,INDEX),bad,'Unsupported extracted entity name rejected')
    bad=copy.deepcopy(BASE);bad['devices'][0]['box']=[0,0,100,100]
    reject(lambda m:core.draw(apparatus.normalize(m),ROOT/'bad-box'),bad,'Manual off-canvas/header box rejected')
    core.patch_svg(ROOT/'combined/figure.svg',{'edits':[{'id':'tank','expect_text':'供液瓶 T1','text':'供液瓶 T1（标注修订）'}]},ROOT/'combined/edited.svg')
    old=ET.parse(ROOT/'combined/figure.svg');new=ET.parse(ROOT/'combined/edited.svg')
    a=next(e for e in old.iter() if e.get('id')=='logger');b=next(e for e in new.iter() if e.get('id')=='logger')
    check(ET.tostring(a)==ET.tostring(b),'Non-target SVG source subtree preserved')
    # Index text and tabular cells independently, preserving units and row/column locators.
    (INPUT/'values.csv').write_text('name,value,unit\nflow,2,mL/min\n',encoding='utf-8')
    idx=source_index.index_files(INPUT,['values.csv'])
    check(any(r['text']=='mL/min' and r['locator']=='row 2, column 3' for r in idx['records']),'CSV exact cell locator and unit retained')
    import pymupdf
    with pymupdf.open() as pdf:
        page=pdf.new_page();page.insert_text((40,60),'Synthetic source: pump flow is 2 mL/min.');pdf.save(INPUT/'source.pdf')
    idx=source_index.index_files(INPUT,['source.pdf'])
    check(any('2 mL/min' in (r['text'] or '') and r['locator'].startswith('page 1') for r in idx['records']),'Actual PDF extraction retains page locator and quantity')
    with pymupdf.open(ROOT/'combined/figure.pdf') as pdf:
        check(abs(pdf[0].rect.width-geo['physical_mm'][0]/25.4*72)<.1,'PDF physical width agrees with SVG width')
    core.dump(ROOT/'test-results.json',{'passed':len(CHECKS),'checks':CHECKS,'source':'Synthetic inputs only; no official score claims'})
    print(json.dumps({'passed':len(CHECKS),'figures':['combined','conditional-loop','route-only','twelve-devices']},ensure_ascii=False))
if __name__=='__main__':main()
