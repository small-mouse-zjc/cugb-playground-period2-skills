"""Switch an existing PPTX into any real target template without flattening objects.

Uses OOXML package operations (lxml), not screenshots. Copies charts, workbooks,
media, speaker notes and relationship dependencies. The target's masters/layouts
and themes remain authoritative. Inspect and visually verify the exported deck.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path, PurePosixPath
import posixpath
import re
import uuid
import zipfile
from lxml import etree as E

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
   'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
   'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
   'rel':'http://schemas.openxmlformats.org/package/2006/relationships',
   'ct':'http://schemas.openxmlformats.org/package/2006/content-types'}
EMU=914400
SHAPES={'sp','pic','graphicFrame','grpSp','cxnSp','contentPart'}
def tag(prefix,name):return '{'+N[prefix]+'}'+name
def xml(data):return E.fromstring(data)
def serial(root):return E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
def find(root,path):return root.find(path,N)
def all_(root,path):return root.findall(path,N)
def relpath(part):return posixpath.join(posixpath.dirname(part),'_rels',posixpath.basename(part)+'.rels')
def resolve(part,target):return posixpath.normpath(posixpath.join(posixpath.dirname(part),target)) if not target.startswith('/') else target[1:]
def relative(part,target):return posixpath.relpath(target,posixpath.dirname(part))
def digest(data):return sha256(data).hexdigest()
def readjson(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def writejson(path,data):Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def package(path):
    with zipfile.ZipFile(path) as z:return {n:z.read(n) for n in z.namelist()}
def rels(pkg,part):
    return xml(pkg[relpath(part)]) if relpath(part) in pkg else E.Element(tag('rel','Relationships'),nsmap={None:N['rel']})
def relationship(root,kind):return [r for r in root if r.get('Type','').endswith('/'+kind)]
def ph(shape):return find(shape,'.//p:ph')
def ph_type(shape):
    node=ph(shape);return node.get('type','obj') if node is not None else None
def title(shape):return ph_type(shape) in ('title','ctrTitle')
def shape_text(shape):return '\n'.join(''.join(p.itertext()) for p in all_(shape,'.//a:t'))
def identity(shape):
    v=find(shape,'.//p:cNvPr');return v.get('id') if v is not None else None
def transform(shape):
    return find(shape,'p:spPr/a:xfrm') if shape.tag in (tag('p','sp'),tag('p','pic'),tag('p','cxnSp')) else find(shape,'p:xfrm') if shape.tag==tag('p','graphicFrame') else find(shape,'p:grpSpPr/a:xfrm')
def bounds(shape,fallback=None):
    tr=transform(shape)
    if tr is not None:
        off=find(tr,'a:off');ext=find(tr,'a:ext')
        if off is not None and ext is not None:return [int(off.get('x')),int(off.get('y')),int(ext.get('cx')),int(ext.get('cy'))]
    return fallback
def set_bounds(shape,box):
    tr=transform(shape)
    if tr is None:
        if shape.tag==tag('p','graphicFrame'):
            tr=E.SubElement(shape,tag('p','xfrm'))
        else:
            prop=find(shape,'p:spPr')
            if prop is None:prop=E.SubElement(shape,tag('p','spPr'))
            tr=E.SubElement(prop,tag('a','xfrm'))
    for name,keys,values in [('off',('x','y'),box[:2]),('ext',('cx','cy'),box[2:])]:
        el=find(tr,'a:'+name)
        if el is None:el=E.SubElement(tr,tag('a',name))
        for k,v in zip(keys,values):el.set(k,str(max(1,round(v)) if name=='ext' else round(v)))
    table=find(shape,'.//a:tbl')
    if table is not None:
        for elements,attr,total in [(all_(table,'a:tblGrid/a:gridCol'),'w',box[2]),(all_(table,'a:tr'),'h',box[3])]:
            oldsum=sum(int(e.get(attr,'0')) for e in elements)
            if oldsum:
                for e in elements:e.set(attr,str(max(1,round(int(e.get(attr,'0'))*total/oldsum))))
def slide_parts(pkg):
    prs=xml(pkg['ppt/presentation.xml']); rr={r.get('Id'):resolve('ppt/presentation.xml',r.get('Target')) for r in rels(pkg,'ppt/presentation.xml')}
    return [rr[e.get(tag('r','id'))] for e in all_(prs,'p:sldIdLst/p:sldId')]
def slide_size(pkg):
    n=find(xml(pkg['ppt/presentation.xml']),'p:sldSz');return [int(n.get('cx')),int(n.get('cy'))]
def master_for(pkg,layout):
    rr=relationship(rels(pkg,layout),'slideMaster')
    return resolve(layout,rr[0].get('Target')) if rr else None
def geometry(pkg,part,shape):
    direct=bounds(shape)
    if direct:return direct
    placeholder=ph(shape)
    if placeholder is None:return None
    index=placeholder.get('idx','0');kind=placeholder.get('type','obj')
    candidates=[]
    if '/slides/' in part:
        rr=relationship(rels(pkg,part),'slideLayout')
        if rr:candidates.append(resolve(part,rr[0].get('Target')))
    else:
        master=master_for(pkg,part)
        if master:candidates.append(master)
    for candidate in candidates:
        for s in all_(xml(pkg[candidate]),'p:cSld/p:spTree/*'):
            p=ph(s)
            if p is not None and (p.get('idx','0')==index or p.get('type','obj')==kind):
                value=bounds(s)
                if value:return value
        if '/slideLayouts/' in candidate:
            return geometry(pkg,candidate,shape)
    return None

def inspect(path):
    pkg=package(path);size=slide_size(pkg);layouts=[]
    for part in sorted(pkg):
        if not re.fullmatch(r'ppt/slideLayouts/[^/]+\.xml',part):continue
        root=xml(pkg[part]); c=find(root,'p:cSld')
        holders=[]
        for s in all_(root,'p:cSld/p:spTree/*'):
            p=ph(s)
            if p is None:continue
            holders.append({'idx':int(p.get('idx','0')),'type':p.get('type','obj'),'bounds':geometry(pkg,part,s)})
        layouts.append({'part':part,'name':c.get('name','') if c is not None else '',
                        'type':root.get('type'),'master':master_for(pkg,part),'placeholders':holders})
    slides=[]
    for part in slide_parts(pkg):
        shapes=all_(xml(pkg[part]),'p:cSld/p:spTree/*')
        slides.append({'part':part,'objects':[{'id':identity(s),'type':E.QName(s).localname,
                        'placeholder':ph_type(s),'text':shape_text(s),'bounds':geometry(pkg,part,s)} for s in shapes if E.QName(s).localname in SHAPES]})
    return {'size_emu':size,'layouts':layouts,'slides':slides,
            'template_sha256':{n:digest(v) for n,v in pkg.items() if re.fullmatch(r'ppt/(slideMasters|slideLayouts|theme)/[^/]+\.xml',n)}}

def choose_layout(layouts,role,explicit=None):
    if explicit:
        hits=[x for x in layouts if explicit in (x['part'],x['name'])]
        if len(hits)!=1:raise ValueError('Layout selector missing or ambiguous: '+explicit)
        return hits[0]
    def score(x):
        types=[p['type'] for p in x['placeholders']]
        titles=sum(t in ('title','ctrTitle') for t in types)
        bodies=sum(t in ('body','obj','pic','chart','tbl','subTitle') for t in types)
        if role=='cover':return 20*(x['type']=='title')+10*('ctrTitle' in types)+4*('subTitle'in types)
        if role=='section':return 20*(x['type']=='secHead')+4*titles
        if role=='comparison':return 10*titles+15*(bodies>=2)-abs(bodies-2)
        if role=='figure':return 10*titles+15*('pic'in types)+5*('obj'in types)
        return 10*titles+10*(bodies>=1)-abs(bodies-1)-20*(x['type']=='title')+5*(x['type'] in ('obj','tx'))-8*('vert' in (x['type'] or '').lower())
    return max(layouts,key=score)

def union(boxes):
    x=min(b[0] for b in boxes);y=min(b[1] for b in boxes)
    return [x,y,max(b[0]+b[2] for b in boxes)-x,max(b[1]+b[3] for b in boxes)-y]

def theme_text(shape,role,font_scale=1,forced_pt=None):
    """Remove source family/color overrides; preserve emphasis, formulas and levels."""
    for prop in all_(shape,'.//a:rPr')+all_(shape,'.//a:defRPr')+all_(shape,'.//a:endParaRPr'):
        for child in list(prop):
            if E.QName(child).localname in ('latin','ea','cs','solidFill','gradFill','effectLst','effectDag'):
                prop.remove(child)
        if forced_pt is not None:prop.set('sz',str(round(forced_pt*100)))
        elif 'sz' in prop.attrib:prop.set('sz',str(round(int(prop.get('sz'))*font_scale)))

class Copier:
    def __init__(self,source,target):
        self.source,self.target,self.mapping=source,target,{}
        self.sct=xml(source['[Content_Types].xml']);self.tct=xml(target['[Content_Types].xml'])
    def content_type(self,old,new):
        for entry in self.sct:
            if entry.get('PartName')=='/'+old:
                clone=deepcopy(entry);clone.set('PartName','/'+new);self.tct.append(clone);return
        ext=old.rsplit('.',1)[-1]
        if not any(e.get('Extension')==ext for e in self.tct):
            for entry in self.sct:
                if entry.get('Extension')==ext:self.tct.append(deepcopy(entry));return
    def copy(self,part):
        if part in self.mapping:return self.mapping[part]
        if part not in self.source:raise ValueError('Missing source dependency: '+part)
        name=posixpath.join(posixpath.dirname(part),'migrated_'+posixpath.basename(part))
        counter=1
        while name in self.target:
            name=posixpath.join(posixpath.dirname(part),f'migrated{counter}_'+posixpath.basename(part));counter+=1
        self.mapping[part]=name;self.target[name]=self.source[part];self.content_type(part,name)
        rr=rels(self.source,part)
        for r in rr:
            if r.get('TargetMode')=='External':continue
            old=resolve(part,r.get('Target'))
            new=self.copy(old)
            r.set('Target',relative(name,new))
        if len(rr):self.target[relpath(name)]=serial(rr)
        return name

def switch(source_path,template_path,output_path,plan=None):
    plan=plan or {};source=package(source_path);target=package(template_path)
    report=inspect(template_path);layouts=report['layouts']
    if not layouts:raise ValueError('Target has no real layouts')
    original=slide_parts(source)
    if not original:raise ValueError('Source contains no slides; author content from actual sources first')
    if plan.get('slide_count') and plan['slide_count']!=len(original):raise ValueError('Slide count differs from requested count')
    prs=xml(target['ppt/presentation.xml']);lst=find(prs,'p:sldIdLst')
    if lst is None:
        lst=E.Element(tag('p','sldIdLst'))
        following=next((c for c in prs if E.QName(c).localname in ('sldSz','notesSz','smartTags','embeddedFontLst','custShowLst','photoAlbum','custDataLst','kinsoku','defaultTextStyle','modifyVerifier','extLst')),None)
        if following is not None:prs.insert(prs.index(following),lst)
        else:prs.append(lst)
    for item in list(lst):lst.remove(item)
    pr=rels(target,'ppt/presentation.xml')
    for r in list(pr):
        if r.get('Type','').endswith('/slide'):pr.remove(r)
    # Remove sample slides and their notes; retain all target template resources.
    removed=[]
    for part in slide_parts(target):
        removed.extend([part,relpath(part)])
        for r in relationship(rels(target,part),'notesSlide'):
            notes=resolve(part,r.get('Target'));removed.extend([notes,relpath(notes)])
    for n in removed:target.pop(n,None)
    copier=Copier(source,target)
    for ct in list(copier.tct):
        if ct.get('PartName','')[1:] in removed:copier.tct.remove(ct)
    destination_parts=[f'ppt/slides/slide{i+1}.xml' for i in range(len(original))]
    copier.mapping.update(dict(zip(original,destination_parts)))
    # Rewrite internal slide hyperlinks to the new part IDs via the copy map.
    tw,th=slide_size(target);sw,sh=slide_size(source)
    pages=[]
    for index,(old,new) in enumerate(zip(original,destination_parts)):
        pageplan=next((p for p in plan.get('slides',[]) if p['slide']==index+1),{})
        src=xml(source[old]);source_shapes=[s for s in all_(src,'p:cSld/p:spTree/*') if E.QName(s).localname in SHAPES]
        role=pageplan.get('role','cover' if index==0 and any(ph_type(s)=='ctrTitle' for s in source_shapes) else 'content')
        layout=choose_layout(layouts,role,pageplan.get('layout'))
        lr=xml(target[layout['part']]); lshapes=[s for s in all_(lr,'p:cSld/p:spTree/*') if ph(s) is not None]
        lt=next((s for s in lshapes if title(s)),None)
        lbody=[s for s in lshapes if ph_type(s) in ('body','obj','pic','chart','tbl','subTitle')]
        titlebox=geometry(target,layout['part'],lt) if lt is not None else None
        if not titlebox or min(titlebox[2:])<=0:titlebox=[tw*.07,th*.05,tw*.86,th*.13]
        bodyboxes=[geometry(target,layout['part'],s) for s in lbody]
        bodyboxes=[b for b in bodyboxes if b and min(b[2:])>0]
        bodybox=union(bodyboxes) if bodyboxes else [tw*.07,th*.24,tw*.86,th*.63]
        root=E.Element(tag('p','sld'),nsmap={k:N[k] for k in ('a','r','p')})
        cs=E.SubElement(root,tag('p','cSld'));tree=E.SubElement(cs,tag('p','spTree'))
        source_tree=find(src,'p:cSld/p:spTree')
        for s in list(source_tree)[:2]:tree.append(deepcopy(s))
        clr=E.SubElement(root,tag('p','clrMapOvr'));E.SubElement(clr,tag('a','masterClrMapping'))
        rr=rels(source,old)
        for r in list(rr):
            kind=r.get('Type','').rsplit('/',1)[-1]
            if kind in ('slideLayout','tags','comments'):rr.remove(r);continue
            if r.get('TargetMode')!='External':
                r.set('Target',relative(new,copier.copy(resolve(old,r.get('Target')))))
        rid='rIdTemplateLayout'
        E.SubElement(rr,tag('rel','Relationship'),Id=rid,Type=N['r']+'/slideLayout',Target=relative(new,layout['part']))
        contents=[s for s in source_shapes if not title(s) and ph_type(s) not in ('dt','ftr','sldNum')]
        boxmap={identity(s):geometry(source,old,s) for s in contents}
        valid=[b for b in boxmap.values() if b and b[2]>0 and b[3]>0]
        sourcebox=union(valid) if valid else [0,0,sw,sh]
        scale=min(bodybox[2]/max(1,sourcebox[2]),bodybox[3]/max(1,sourcebox[3]))
        offset=[bodybox[0]+(bodybox[2]-sourcebox[2]*scale)/2,bodybox[1]+(bodybox[3]-sourcebox[3]*scale)/2]
        warnings=[];objects=[]
        for s in source_shapes:
            if ph_type(s) in ('dt','ftr','sldNum'):continue
            clone=deepcopy(s);oldbox=geometry(source,old,s)
            if title(s):
                newbox=titlebox
                if lt is not None:
                    newph=ph(lt);oldph=ph(clone)
                    if oldph is not None:oldph.attrib.clear();oldph.attrib.update(newph.attrib)
                theme_text(clone,'title',forced_pt=pageplan.get('title_pt'))
                # Native placeholder inheritance supplies target title typography.
                if pageplan.get('title_pt') is None:
                    for rpr in all_(clone,'.//a:rPr')+all_(clone,'.//a:defRPr')+all_(clone,'.//a:endParaRPr'):rpr.attrib.pop('sz',None)
            else:
                if oldbox is None:
                    oldbox=sourcebox;warnings.append('Missing geometry: '+str(identity(s)))
                newbox=[offset[0]+(oldbox[0]-sourcebox[0])*scale,offset[1]+(oldbox[1]-sourcebox[1])*scale,oldbox[2]*scale,oldbox[3]*scale]
                oldph=ph(clone)
                if oldph is not None:
                    oldph.getparent().remove(oldph)
                theme_text(clone,'body',scale,forced_pt=pageplan.get('body_pt'))
                # Preserve rich runs; font sizes scale uniformly with content geometry.
            set_bounds(clone,newbox)
            if plan.get('object_boxes',{}).get(f'{index+1}:{identity(s)}'):
                normalized=plan['object_boxes'][f'{index+1}:{identity(s)}']
                newbox=[normalized[0]*tw,normalized[1]*th,normalized[2]*tw,normalized[3]*th]
                if clone.tag==tag('p','pic') and oldbox:
                    k=min(newbox[2]/oldbox[2],newbox[3]/oldbox[3]);pw,phh=oldbox[2]*k,oldbox[3]*k
                    newbox=[newbox[0]+(newbox[2]-pw)/2,newbox[1]+(newbox[3]-phh)/2,pw,phh]
                set_bounds(clone,newbox)
            for rpr in all_(clone,'.//a:rPr')+all_(clone,'.//a:defRPr'):
                if int(rpr.get('sz','2400')) < plan.get('minimum_pt',12)*100:
                    warnings.append('Small text after scaling, reflow needed: '+str(identity(s)))
            tree.append(clone)
            objects.append({'id':identity(s),'type':E.QName(s).localname,'box':list(map(round,newbox)),'text':shape_text(s)})
        maxid=max([int(s.get('id','0')) for s in all_(src,'.//p:cNvPr')]+[1])+1
        for s in lshapes:
            if ph_type(s) not in ('dt','ftr','sldNum'):continue
            hf=find(lr,'p:hf')
            if hf is None and layout['master']:hf=find(xml(target[layout['master']]),'p:hf')
            enabled=hf is not None and hf.get(ph_type(s)) in ('1','true')
            if ph_type(s)=='sldNum' and plan.get('page_numbers'):enabled=True
            if not enabled:continue
            clone=deepcopy(s);cn=find(clone,'.//p:cNvPr');cn.set('id',str(maxid));maxid+=1
            inheritedbox=geometry(target,layout['part'],s)
            if inheritedbox:set_bounds(clone,inheritedbox)
            if ph_type(clone)=='sldNum':
                for t in all_(clone,'.//a:t'):t.text=str(index+1)
            tree.append(clone)
        if plan.get('page_numbers',False) and not any(ph_type(s)=='sldNum' for s in lshapes):
            s=E.SubElement(tree,tag('p','sp'));nv=E.SubElement(s,tag('p','nvSpPr'))
            E.SubElement(nv,tag('p','cNvPr'),id=str(maxid),name='Slide number');E.SubElement(nv,tag('p','cNvSpPr'));E.SubElement(nv,tag('p','nvPr'))
            E.SubElement(s,tag('p','spPr'));set_bounds(s,[tw*.9,th*.94,tw*.05,th*.035])
            tx=E.SubElement(s,tag('p','txBody'));E.SubElement(tx,tag('a','bodyPr'));E.SubElement(tx,tag('a','lstStyle'));p=E.SubElement(tx,tag('a','p'))
            fld=E.SubElement(p,tag('a','fld'),id='{'+str(uuid.uuid4()).upper()+'}',type='slidenum')
            E.SubElement(fld,tag('a','rPr'),sz='1200');E.SubElement(fld,tag('a','t')).text=str(index+1)
        target[new]=serial(root);target[relpath(new)]=serial(rr)
        E.SubElement(copier.tct,tag('ct','Override'),PartName='/'+new,ContentType='application/vnd.openxmlformats-officedocument.presentationml.slide+xml')
        prid='rIdMigrated'+str(index+1)
        E.SubElement(pr,tag('rel','Relationship'),Id=prid,Type=N['r']+'/slide',Target=relative('ppt/presentation.xml',new))
        E.SubElement(lst,tag('p','sldId'),id=str(256+index),attrib={tag('r','id'):prid})
        pages.append({'slide':index+1,'source':old,'layout':layout['part'],'master':layout['master'],
                      'role':role,'objects':objects,'warnings':warnings,'sources':pageplan.get('sources',[])})
    target['ppt/presentation.xml']=serial(prs);target[relpath('ppt/presentation.xml')]=serial(pr)
    # POTX is accepted as a template; emit a regular editable presentation.
    for ct in copier.tct:
        if ct.get('PartName')=='/ppt/presentation.xml':ct.set('ContentType','application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml')
    target['[Content_Types].xml']=serial(copier.tct)
    output_path=Path(output_path);output_path.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output_path,'w',zipfile.ZIP_DEFLATED) as z:
        for name,body in target.items():z.writestr(name,body)
    validation=validate(output_path,template_path)
    result={'source_sha256':digest(Path(source_path).read_bytes()),'template_sha256':digest(Path(template_path).read_bytes()),
            'pages':pages,'validation':validation,'notes':'Rendered inspection is still required; geometry checks do not prove scientific correctness.'}
    writejson(output_path.with_suffix('.mapping.json'),result)
    return result

def validate(path,template=None):
    pkg=package(path);report=inspect(path);errors=[]
    for name,body in pkg.items():
        if name.endswith('.xml') or name.endswith('.rels'):xml(body)
        if not name.endswith('.rels'):continue
        base=posixpath.join(posixpath.dirname(posixpath.dirname(name)),posixpath.basename(name)[:-5]) if name!='_rels/.rels' else ''
        for rel in xml(body):
            if rel.get('TargetMode')=='External':continue
            dest=resolve(base,rel.get('Target'))
            if dest not in pkg:errors.append('Missing relationship target: '+dest)
    w,h=report['size_emu']
    for page in report['slides']:
        rr=relationship(rels(pkg,page['part']),'slideLayout')
        if len(rr)!=1:errors.append('Missing unique layout: '+page['part'])
        ids=[o['id'] for o in page['objects']]
        if len(ids)!=len(set(ids)):errors.append('Duplicate shape IDs: '+page['part'])
        for obj in page['objects']:
            box=obj['bounds']
            if box and (box[0]<-10 or box[1]<-10 or box[0]+box[2]>w+10 or box[1]+box[3]>h+10):
                errors.append('Outside canvas: '+page['part']+'/'+obj['id'])
            if box and min(box[2:])<100:errors.append('Zero/degenerate object area: '+page['part']+'/'+obj['id'])
    unchanged=[]
    if template:
        expected=inspect(template)['template_sha256']
        for name,hash_ in expected.items():
            if name not in pkg or digest(pkg[name])!=hash_:errors.append('Target template part modified: '+name)
            else:unchanged.append(name)
    return {'ok':not errors,'errors':errors,'slide_count':len(report['slides']),
            'template_parts_preserved':len(unchanged),'native_charts':sum('/charts/' in n and n.endswith('.xml') for n in pkg),
            'embedded_workbooks':sum('/embeddings/' in n for n in pkg),'media_parts':sum('/media/' in n for n in pkg)}

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('inspect');s.add_argument('deck');s.add_argument('--out')
    s=sub.add_parser('switch');s.add_argument('source');s.add_argument('template');s.add_argument('output');s.add_argument('--plan')
    s=sub.add_parser('check');s.add_argument('deck');s.add_argument('--template')
    a=p.parse_args()
    if a.command=='inspect':
        result=inspect(a.deck)
        if a.out:writejson(a.out,result)
    elif a.command=='check':result=validate(a.deck,a.template)
    else:result=switch(a.source,a.template,a.output,readjson(a.plan) if a.plan else None)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if a.command=='check' and not result['ok']:raise SystemExit(2)

if __name__=='__main__':main()
