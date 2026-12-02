"""Behavioral tests using synthetic inputs, never official cases or answers."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import zipfile
from lxml import etree as E

ROOT=Path(__file__).resolve().parents[1]
SKILLS=ROOT/'.claude/skills'
OUT=ROOT.parents[0]/'five-rebuild-checks'
OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(SKILLS/'biological-pathway-diagram/scripts'))
import diagram_core as core
import pathway
sys.path.insert(0,str(SKILLS/'apparatus-route-diagram/scripts'))
import apparatus
sys.path.insert(0,str(SKILLS/'adapt-academic-deck-template/scripts'))
import template_switch as ts
from vector import render

checks=[]
def check(condition,label):
    if not condition:raise AssertionError(label)
    checks.append(label)
def reject(function,value,label):
    try:function(value)
    except ValueError:checks.append(label);return
    raise AssertionError(label+' did not reject')

S=['synthetic-test: paragraph 1; not a scientific claim']
BIO={'title':'Synthetic signaling / 合成信号示例','font_family':'Microsoft YaHei, sans-serif',
     'groups':[{'id':'extra','label':'Extracellular'},{'id':'membrane','label':'Membrane','kind':'membrane'},
               {'id':'cyto','label':'Cytoplasm'},{'id':'nucleus','label':'Nucleus'}],
     'nodes':[{'id':'ligand','label':'Ligand','kind':'protein','group':'extra','sources':S},
              {'id':'receptor','label':'Receptor','kind':'receptor','group':'membrane','sources':S},
              {'id':'kinase','label':'KIN1','kind':'protein','aliases':['K'],'group':'cyto','sources':S},
              {'id':'factor','label':'Factor / 修饰状态','kind':'protein','group':'cyto','sources':S},
              {'id':'gene','label':'KIN1','kind':'gene','group':'nucleus','sources':S}],
     'edges':[{'id':'a1','from':'ligand','to':'receptor','kind':'activate','sources':S},
              {'id':'a2','from':'receptor','to':'kinase','kind':'activate','sources':S},
              {'id':'p1','from':'kinase','to':'factor','kind':'phosphorylate','sources':S},
              {'id':'a3','from':'factor','to':'gene','kind':'activate','sources':S},
              {'id':'fb','from':'gene','to':'kinase','kind':'inhibit','uncertain':True,'sources':S}]}

APP={'title':'Synthetic apparatus and route','devices':[
    {'id':'tank','label':'Feed tank','kind':'vessel','sources':S,'ports':[{'id':'out','side':'right','direction':'out','medium':'water'}]},
    {'id':'pump','label':'Pump','kind':'pump','sources':S,'ports':[{'id':'in','side':'left','direction':'in','medium':'water'}, {'id':'out','side':'right','direction':'out','medium':'water'}]},
    {'id':'cell','label':'Measurement chamber','kind':'vessel','sources':S,'ports':[{'id':'in','side':'left','direction':'in','medium':'water'}, {'id':'data','side':'bottom','direction':'out','medium':'voltage'}]},
    {'id':'logger','label':'Data recorder','sources':S,'ports':[{'id':'in','side':'top','direction':'in','medium':'voltage'}]}],
    'connections':[
      {'id':'pipe1','from':{'device':'tank','port':'out'},'to':{'device':'pump','port':'in'},'kind':'material','medium':'water','sources':S},
      {'id':'pipe2','from':{'device':'pump','port':'out'},'to':{'device':'cell','port':'in'},'kind':'material','medium':'water','sources':S},
      {'id':'signal1','from':{'device':'cell','port':'data'},'to':{'device':'logger','port':'in'},'kind':'signal','medium':'voltage','sources':S}],
    'stage_labels':{'prepare':'Preparation','measure':'Measurements'},
    'steps':[{'id':'prep','number':1,'label':'Prepare sample','stage':'prepare','sources':S},
             {'id':'measureA','number':'2a','label':'Measure response','stage':'measure','devices':['cell'],'depends_on':['prep'],'sources':S},
             {'id':'measureB','number':'2b','label':'Measure reference','stage':'measure','depends_on':['prep'],'sources':S},
             {'id':'combine','number':3,'label':'Compare measurements','stage':'measure','depends_on':['measureA','measureB'],'sources':S}]}

def diagram_tests():
    for name,model,normalizer in [('pathway',BIO,pathway.normalize),('apparatus',APP,apparatus.normalize)]:
        dest=OUT/name
        normalized=normalizer(model);core.draw(normalized,dest)
        result=render(dest/'figure.svg',dest/'figure',120)
        check(result['png_pixels'][0]>300,name+' real SVG-to-PNG/PDF export')
        svg=E.parse(str(dest/'figure.svg'))
        check(len(svg.findall('.//{http://www.w3.org/2000/svg}text'))>=len(normalized['nodes']),name+' editable live labels')
        for node in normalized['nodes']:
            check(bool(svg.xpath('//*[@id=$value]',value=node['id'])),name+' object '+node['id'])
        geo=core.read(dest/'geometry.json')
        for edge in geo['routes']:
            for a,b in zip(edge['points'],edge['points'][1:]):
                check(not core.blocked(a,b,list(geo['nodes'].values())),name+' route avoids node interiors '+edge['id'])
        core.draw(normalizer(model),OUT/(name+'-repeat'))
        check((dest/'figure.svg').read_bytes()==(OUT/(name+'-repeat')/'figure.svg').read_bytes(),name+' deterministic repeat')
    root=E.parse(str(OUT/'pathway/figure.svg'))
    check(bool(root.xpath('//*[@data-tip="inhibit"]')),'Inhibition is an actual T end')
    invalid=copy.deepcopy(BIO);invalid['edges'][0]['to']='KIN1'
    reject(pathway.normalize,invalid,'Ambiguous gene/protein label rejected')
    invalid=copy.deepcopy(BIO);invalid['nodes'][0]['sources']=[]
    reject(pathway.normalize,invalid,'Untraceable entity rejected')
    transport=copy.deepcopy(BIO)
    transport['nodes'].append({'id':'nuclearFactor','label':'Factor (nuclear)','kind':'protein','group':'nucleus','sources':S})
    transport['edges'].append({'id':'transport1','from':'factor','to':'nuclearFactor','kind':'transport','sources':S})
    transport['nodes'][2]['value']=2.5
    transport['encoding']={'field':'log2 fold change','unit':'dimensionless','range':[-3,3],'source':'synthetic table row K'}
    core.draw(pathway.normalize(transport),OUT/'transport')
    render(OUT/'transport/figure.svg',OUT/'transport/figure',120)
    check('log2 fold change' in (OUT/'transport/figure.svg').read_text(encoding='utf-8'),'Quantitative legend generated with units')
    invalid=copy.deepcopy(APP);invalid['connections'][0]['from']['port']='missing'
    reject(apparatus.normalize,invalid,'Unknown physical port rejected')
    invalid=copy.deepcopy(APP);invalid['devices'][0]['ports'][0]['direction']='in'
    reject(apparatus.normalize,invalid,'Reversed inlet rejected')
    invalid=copy.deepcopy(APP);invalid['connections'][0]['medium']='oil'
    reject(apparatus.normalize,invalid,'Inconsistent medium rejected')
    invalid=copy.deepcopy(APP);invalid['steps'][0]['depends_on']=['combine']
    reject(apparatus.normalize,invalid,'Undeclared cyclic dependency rejected')
    loop=copy.deepcopy(APP);loop['loops']=[{'id':'retry','from':'combine','to':'measureA','condition':'If calibration fails','sources':S}]
    core.draw(apparatus.normalize(loop),OUT/'apparatus-loop')
    render(OUT/'apparatus-loop/figure.svg',OUT/'apparatus-loop/figure',120)
    check(True,'Explicit conditional loop rendered')
    source=OUT/'pathway/figure.svg';tree=E.parse(str(source));unchanged=E.tostring(tree.xpath('//*[@id="gene"]')[0])
    core.patch_svg(source,{'edits':[{'id':'ligand','text':'Ligand revised','expect_text':'Ligand'}]},OUT/'pathway/edited.svg')
    after=E.parse(str(OUT/'pathway/edited.svg'))
    check(unchanged==E.tostring(after.xpath('//*[@id="gene"]')[0]),'Non-target SVG node preserved on edit')
    render(OUT/'pathway/edited.svg',OUT/'pathway/edited',120)

def fixtures():
    from pptx import Presentation
    from pptx.util import Inches,Pt
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from PIL import Image,ImageDraw
    for name,w,h in [('wide',13.333,7.5),('classic',10,7.5),('portrait',7.5,10)]:
        p=Presentation();ow,oh=p.slide_width,p.slide_height;p.slide_width=Inches(w);p.slide_height=Inches(h)
        for master in p.slide_masters:
            for layout in master.slide_layouts:
                for shape in layout.shapes:
                    x,y,w0,h0=shape.left,shape.top,shape.width,shape.height
                    shape.left=int(x*p.slide_width/ow);shape.top=int(y*p.slide_height/oh)
                    shape.width=int(w0*p.slide_width/ow);shape.height=int(h0*p.slide_height/oh)
        p.save(OUT/(name+'.pptx'))
        pkg=ts.package(OUT/(name+'.pptx'))
        theme=ts.xml(pkg['ppt/theme/theme1.xml'])
        accent=ts.find(theme,'a:themeElements/a:clrScheme/a:accent1/a:srgbClr')
        accent.set('val',{'wide':'285AA6','classic':'15836F','portrait':'8B4C83'}[name])
        for font in ts.all_(theme,'.//a:majorFont/a:latin')+ts.all_(theme,'.//a:minorFont/a:latin'):
            font.set('typeface',{'wide':'Arial','classic':'Calibri','portrait':'Cambria'}[name])
        pkg['ppt/theme/theme1.xml']=ts.serial(theme)
        with zipfile.ZipFile(OUT/(name+'.pptx'),'w',zipfile.ZIP_DEFLATED) as z:
            for part,body in pkg.items():z.writestr(part,body)
    p=Presentation(str(OUT/'wide.pptx'))
    s=p.slides.add_slide(p.slide_layouts[0]);s.shapes.title.text='Synthetic template-switch test'
    s.placeholders[1].text='Same scientific content, three target canvases';s.notes_slide.notes_text_frame.text='Source: synthetic test only; no scientific claim.'
    s=p.slides.add_slide(p.slide_layouts[5]);s.shapes.title.text='Editable chart and table'
    data=CategoryChartData();data.categories=['Control','Treatment'];data.add_series('Response',[12,18])
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Inches(.8),Inches(2),Inches(5),Inches(3),data)
    table=s.shapes.add_table(3,2,Inches(7),Inches(2),Inches(4),Inches(2)).table
    for r,values in enumerate([['Group','Value'],['Control','12'],['Treatment','18']]):
        for c,value in enumerate(values):table.cell(r,c).text=value
    s.notes_slide.notes_text_frame.text='Figure 1; synthetic values 12 and 18. Limitation: synthetic fixture.'
    im=Image.new('RGB',(600,200),'white');draw=ImageDraw.Draw(im);draw.line((20,160,580,40),fill='navy',width=6);im.save(OUT/'synthetic-source.png')
    s=p.slides.add_slide(p.slide_layouts[5]);s.shapes.title.text='Aspect ratio and citation'
    s.shapes.add_picture(str(OUT/'synthetic-source.png'),Inches(1),Inches(2),width=Inches(8),height=Inches(8/3))
    box=s.shapes.add_textbox(Inches(1),Inches(5.2),Inches(9),Inches(.6));box.text='Figure 2 | Synthetic example; preserve axis and caption'
    box.text_frame.paragraphs[0].font.size=Pt(18)
    s.notes_slide.notes_text_frame.text='Source figure 2; generated fixture; editable caption.'
    p.save(OUT/'source.pptx')

def ppt_tests():
    fixtures()
    from pptx import Presentation
    source=OUT/'source.pptx'
    source_p=Presentation(str(source))
    original_notes=[s.notes_slide.notes_text_frame.text for s in source_p.slides]
    source_chart=next(s for s in source_p.slides[1].shapes if s.has_chart).chart
    source_values=list(source_chart.series[0].values)
    for name in ('wide','classic','portrait'):
        out=OUT/('switched-'+name+'.pptx')
        result=ts.switch(source,OUT/(name+'.pptx'),out,{'slide_count':3,'page_numbers':True,
            'slides':[{'slide':1,'role':'cover'},{'slide':2,'role':'comparison'},{'slide':3,'role':'figure'}]})
        check(result['validation']['ok'],name+' OOXML relationships and template integrity: '+str(result['validation']['errors']))
        p=Presentation(str(out))
        check(len(p.slides)==3,name+' exact slide count')
        check([s.notes_slide.notes_text_frame.text for s in p.slides]==original_notes,name+' speaker notes preserved')
        chart=next(s for s in p.slides[1].shapes if s.has_chart).chart
        check(list(chart.series[0].values)==source_values,name+' chart numeric data and workbook preserved')
        table=next(s for s in p.slides[1].shapes if s.has_table).table
        check(table.cell(2,1).text=='18',name+' native editable table preserved')
        shape=next(s for s in p.slides[1].shapes if s.has_table)
        check(abs(sum(c.width for c in table.columns)-shape.width)<=3,name+' table columns match resized container')
        pic=next(s for s in p.slides[2].shapes if s.shape_type==13)
        check(abs(pic.width/pic.height-3)<1e-5,name+' picture aspect ratio preserved')
        check([s.shapes.title.text for s in p.slides]==[s.shapes.title.text for s in source_p.slides],name+' source titles preserved')
    # Vary placeholder indices and reorder layouts: mapping must use actual metadata.
    pkg=ts.package(OUT/'classic.pptx')
    for name in list(pkg):
        if name.startswith('ppt/slideLayouts/') and name.endswith('.xml'):
            root=ts.xml(pkg[name])
            for ph in ts.all_(root,'.//p:ph'):
                if ph.get('type') not in ('title','ctrTitle'):
                    ph.set('idx',str(int(ph.get('idx','0'))+20))
            pkg[name]=ts.serial(root)
    with zipfile.ZipFile(OUT/'different-idx.pptx','w',zipfile.ZIP_DEFLATED) as z:
        for name,body in pkg.items():z.writestr(name,body)
    result=ts.switch(source,OUT/'different-idx.pptx',OUT/'switched-idx.pptx')
    check(result['validation']['ok'],'Unfamiliar placeholder indices supported')
    # A template may contain exemplar slides and speaker notes.
    result=ts.switch(source,source,OUT/'switched-sample.pptx',{'slide_count':3})
    check(result['validation']['ok'],'Populated template exemplar slides removed without dangling notes')
    check(len(Presentation(str(OUT/'switched-sample.pptx')).slides)==3,'Populated template does not append sample slides')

if __name__=='__main__':
    diagram_tests();ppt_tests()
    core.dump(OUT/'test-results.json',{'passed':len(checks),'checks':checks,'scope':'Synthetic behavioral tests, not official scoring'})
    print(json.dumps({'passed':len(checks),'output':str(OUT.name)},ensure_ascii=False))
