"""Index only explicitly supplied materials and check source-bound diagram claims.

Text extraction is mechanical. It never infers equipment, direction, order or
scientific conclusions. OCR and image-only evidence need a declared manual locator.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

def dump(path,data):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def pdf_pages(path):
    try:
        import pymupdf
    except ImportError:
        executable = shutil.which('pdftotext')
        if not executable:
            raise ValueError('Read PDFs using the installed tool and register visual page evidence; no local PDF extractor found')
        result = subprocess.run([executable, '-layout', str(path), '-'], capture_output=True, check=True, timeout=45)
        return result.stdout.decode('utf-8', errors='replace').rstrip('\f').split('\f')
    with pymupdf.open(path) as pdf:
        return [page.get_text(sort=True) for page in pdf]

def index_files(root,files):
    root=Path(root).resolve();records=[];documents=[]
    for filename in dict.fromkeys(files):
        path=(root/filename).resolve()
        if not path.is_relative_to(root) or not path.is_file():raise ValueError('Material missing/outside input root: '+str(filename))
        relative=path.relative_to(root).as_posix();body=path.read_bytes()
        digest=hashlib.sha256(body).hexdigest();prefix='src-'+hashlib.sha256(relative.encode()).hexdigest()[:10]
        doc={'file':relative,'sha256':digest,'bytes':len(body),'text_available':True}
        suffix=path.suffix.lower();rows=[]
        if suffix=='.pdf':
            try:
                pages=pdf_pages(path)
            except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                pages=[]
                doc['text_available']=False
                doc['note']=f'Could not extract PDF text ({type(error).__name__}). Inspect original pages.'
            for number,value in enumerate(pages,1):
                rows.append((f'p{number}',f'page {number}',value if value.strip() else None))
                for line,text in enumerate(value.splitlines(),1):
                    if text.strip():rows.append((f'p{number}-l{line}',f'page {number}, extracted line {line}',text))
            if not rows:
                rows=[('visual','PDF; provide page and region',None)]
        elif suffix in ('.csv','.tsv'):
            for number,row in enumerate(csv.reader(body.decode('utf-8-sig').splitlines(),delimiter='\t' if suffix=='.tsv' else ','),1):
                rows.append((f'r{number}',f'row {number}', '\t'.join(row)))
                for column,value in enumerate(row,1):rows.append((f'r{number}-c{column}',f'row {number}, column {column}',value))
        elif suffix=='.svg':
            tree=ET.fromstring(body)
            rows.append(('visual','SVG; provide object ID or region',None))
            for i,node in enumerate(tree.iter(),1):
                if node.tag.rsplit('}',1)[-1] in ('text','title','desc'):
                    rows.append((f'e{i}',f'SVG object {node.get("id",i)}',''.join(node.itertext())))
        elif suffix in ('.txt','.md','.json','.yaml','.yml'):
            rows=[(f'l{i}',f'line {i}',text) for i,text in enumerate(body.decode('utf-8-sig').splitlines(),1) if text.strip()]
        else:
            doc['text_available']=False
            rows=[('visual','whole file; provide region/page and observation',None)]
        for key,locator,text in rows:
            records.append({'id':prefix+'-'+key,'file':relative,'sha256':digest,'locator':locator,'text':text})
        doc['records']=len(rows);documents.append(doc)
    if not records:raise ValueError('No source records extracted; inspect actual input files')
    return {'version':1,'documents':documents,'records':records,
            'notice':'PDF extraction line numbers are not printed source line numbers. Read original page/figure for semantic interpretation.'}

def compact(text):return re.sub(r'\s+','',str(text))

def audit(model,index,strict=True):
    records={r['id']:r for r in index['records']};errors=[];warnings=[];citations=[]
    objects=model.get('nodes',[])+model.get('edges',[])
    for item in objects:
        available=[]
        for raw in item.get('sources',[]):
            ref={'ref':raw} if isinstance(raw,str) else raw
            record=records.get(ref.get('ref'))
            if record is None:
                errors.append(item['id']+': unknown source ref '+str(ref.get('ref')));continue
            quote=ref.get('quote');visual=ref.get('visual')
            if quote and (record['text'] is None or compact(quote) not in compact(record['text'])):
                errors.append(item['id']+': quoted text absent at '+record['id'])
            if visual:
                if not isinstance(visual,dict) or not visual.get('region') or not visual.get('observation'):
                    errors.append(item['id']+': visual evidence needs region and observation')
                else:available.append(str(visual['observation']));warnings.append(item['id']+': visual observation requires source-page verification')
            elif record['text'] is None:errors.append(item['id']+': source has no text; inspect original image/PDF and supply visual locator')
            available.append(quote or record['text'] or '')
            citations.append({'object_id':item['id'],'ref':record['id'],'file':record['file'],
                              'sha256':record['sha256'],'locator':record['locator'],'quote':quote,'visual':visual})
        if not available:errors.append(item['id']+': no usable evidence')
        combined='\n'.join(available)
        if item.get('source_label') and compact(item['source_label']) not in compact(combined):
            errors.append(item['id']+': source_label not found in cited evidence')
        for quantity in item.get('parameters',[]):
            raw=quantity.get('source_text')
            if not raw or compact(raw) not in compact(combined):
                errors.append(item['id']+': parameter source_text absent at cited location')
            elif not re.search(r'(?<![\d.+-])'+re.escape(compact(str(quantity['value'])+quantity.get('unit','')))+r'(?![A-Za-z0-9])',compact(raw)):
                errors.append(item['id']+': parameter value/unit differs from source_text')
    result={'ok':not errors,'errors':errors,'warnings':list(dict.fromkeys(warnings)),
            'citations':citations,'source_documents':index['documents'],
            'scope':'Locators/quotes/value strings checked; scientific relationship meaning still requires reading the original materials.'}
    if strict and errors:raise ValueError('Evidence audit failed: '+'; '.join(errors[:8]))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    p.add_argument('--file',action='append',required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();result=index_files(a.root,a.file);dump(a.out,result)
    print(json.dumps({'documents':len(result['documents']),'records':len(result['records']),'index':a.out.name}))
if __name__=='__main__':main()
