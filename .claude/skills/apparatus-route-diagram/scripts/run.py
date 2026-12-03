"""Case-driven apparatus drawing and source-preserving edit entry point."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from apparatus import normalize
from diagram_core import draw, dump, patch_svg, read
from result import contract_errors, required_fields, safe_artifact
from source_index import audit, index_files
from vector import inspect_svg, render, verify_exports


TABLES = {
    'units.csv': ('devices', ('id', 'source_label', 'label', 'kind', 'quantity', 'group', 'ports', 'parameters', 'sources')),
    'pipes.csv': ('connections', ('id', 'reported_from', 'reported_to', 'from', 'to', 'from_port', 'to_port',
                                'kind', 'label', 'medium', 'direction', 'return_flow', 'parameters', 'sources')),
    'steps.csv': ('steps', ('id', 'number', 'label', 'stage', 'input', 'operation', 'output', 'condition',
                           'depends_on', 'devices', 'parameters', 'sources')),
    'phases.csv': ('phases', ('id', 'label', 'goal', 'method', 'input', 'output', 'milestone', 'depends_on', 'steps', 'sources')),
}
KNOWN_OUTPUTS={'figure.svg','figure.pdf','figure.png','figure.changes.json','model.json','evidence.json',
               'geometry.json','layout-check.json','source-audit.json','checks.json','export_report.md','revision_log.md'} | set(TABLES)
FILE_SUFFIXES={'.svg','.pdf','.png','.json','.md','.csv','.txt','.pptx','.drawio'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unresolved(case, message, status='partial'):
    return {'case_id': case['case_id'], 'status': status, 'uncertainties': [message], 'artifacts': []}


def material_index(args):
    files = [*args.source, *(a for a in args.visual_source if a not in args.source)]
    index = index_files(args.case.parent, files) if files else {'documents': [], 'records': []}
    if args.visual_source:
        visual = set(args.visual_source)
        # Preserve the text extract, adding a visual locator when the source has a text layer.
        for doc in index['documents']:
            if doc['file'] not in visual or any(r['file'] == doc['file'] and r['text'] is None for r in index['records']):
                continue
            index['records'].append({'id': 'visual-' + doc['sha256'][:14], 'file': doc['file'],
                                     'sha256': doc['sha256'], 'locator': 'provide page and region', 'text': None})
    dump(args.work / 'sources.json', index)
    return index


def write_tables(out, model):
    by_id = {item['id']: item for item in model['edges']}
    for filename, (collection, columns) in TABLES.items():
        with (out / filename).open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction='ignore')
            writer.writeheader()
            for source in model.get(collection, []):
                row = dict(source)
                if collection == 'connections':
                    edge = by_id[row['id']]
                    row.update(reported_from=source['from'], reported_to=source['to'],
                               **{key: edge.get(key) for key in ('from', 'to', 'from_port', 'to_port', 'direction')})
                writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict,list)) else value
                                 for key,value in row.items()})


def write_reports(out, summary):
    validation = summary['validation']
    lines = ['# Export verification', '', f"Execution status: {summary['status']}", '']
    for name in ('renderer', 'requested_raster_dpi', 'png_pixels', 'pdf_points', 'live_text_count'):
        if name in validation:
            lines.append(f'- {name}: {validation[name]}')
    lines += ['', 'Verify actual arrow directions, label legibility, grouping and type conventions on the rendered preview.']
    (out / 'export_report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    lines = ['# Source and revision record', '', f"Case: {summary['case_id']}", f"Mode: {summary['mode']}", '']
    for document in summary.get('sources', []):
        lines.append(f"- {document['file']} · SHA-256 `{document['sha256']}`")
    for change in summary.get('changes', []):
        lines.append(f"- `{change['id']}` · {json.dumps(change,ensure_ascii=False)}")
    if summary.get('uncertainties'):
        lines += ['', '## Unresolved', ''] + [f'- {item}' for item in summary['uncertainties']]
    (out / 'revision_log.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def finish_exports(out, svg, dpi):
    checks = inspect_svg(svg)
    with_staging = out / '.rendering'
    with_staging.mkdir(exist_ok=True)
    try:
        exports = render(svg, with_staging / 'figure', dpi)
        checks.update(exports)
        checks.update(verify_exports(svg, with_staging / 'figure', dpi))
        for extension in ('.pdf', '.png'):
            (with_staging / ('figure' + extension)).replace(out / ('figure' + extension))
    finally:
        shutil.rmtree(with_staging)
    return checks


def build(args, summary):
    model = normalize(read(args.model))
    summary['uncertainties'].extend(model.get('uncertainties', []))
    index = read(args.index) if args.index else material_index(args)
    summary['sources'] = index['documents']
    evidence = audit(model, index, strict=False)
    dump(args.out / 'source-audit.json', evidence)
    if evidence['errors']:
        dump(args.work / 'candidate-model.json',model)
        raise ValueError('Repair source-audit errors before drawing. ' + '; '.join(evidence['errors'][:6]))
    if evidence['warnings']:
        summary['evidence_review'] = evidence['warnings']
    svg = draw(model, args.out)
    write_tables(args.out, model)
    summary['validation'].update(read(args.out / 'layout-check.json'))
    return svg


def edit(args, summary):
    source = args.starting_svg.resolve()
    if not source.is_relative_to(args.case.parent.resolve()):
        raise ValueError('Use the actual starting SVG from the case input directory')
    relative = source.relative_to(args.case.parent.resolve()).as_posix()
    if relative not in args.source:
        args.source.append(relative)
    index = read(args.index) if args.index else material_index(args)
    summary['sources'] = index['documents']
    plan = read(args.plan)
    if not plan.get('source_sha256'):
        raise ValueError('Record the starting SVG SHA-256 in the edit plan')
    if not all(operation.get('sources') for operation in plan.get('edits', [])):
        raise ValueError('Each requested edit needs a source locator from the task or materials')
    evidence = audit({'nodes': plan.get('edits', [])}, index, strict=False)
    dump(args.out / 'source-audit.json', evidence)
    if evidence['errors']:
        raise ValueError('Repair source-audit errors before editing. ' + '; '.join(evidence['errors'][:6]))
    inspect_svg(source)
    svg = args.out / 'figure.svg'
    report = patch_svg(source, plan, svg)
    summary['changes'] = report['changes']
    summary['validation']['unchanged_id_subtree_count'] = len(report['unchanged_id_subtrees'])
    summary['validation']['starting_svg_sha256'] = report['source_sha256']
    summary['validation']['edited_svg_sha256'] = report['edited_svg_sha256']
    return svg


def copy_mapped_outputs(stage, mappings, summary):
    for spec in mappings:
        destination, separator, source=spec.partition('=')
        filename=Path(destination)
        if (not separator or not destination or '\\' in destination or ':' in destination or filename.is_absolute()
                or '..' in filename.parts or filename.name.startswith('.') or filename.name=='result.json'):
            raise ValueError(f'Expected --map requested/filename=generated/filename: {spec}')
        if (stage/filename).exists():
            raise ValueError(f'Output mapping would overwrite {destination}')
        if filename.suffix.lower()!=Path(source).suffix.lower():
            raise ValueError(f'Mapping cannot change file format: {spec}')
        try:
            original=safe_artifact(stage,source)
        except ValueError:
            if summary['status']=='completed':
                summary['status']='partial'
            summary['uncertainties'].append(f'Mapped output unavailable: {destination} ({source})')
            continue
        (stage/filename).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(original,stage/filename)


def finalize(case, summary, args, emitted):
    contract = case['output_contract']
    draft = dict(summary)
    # File-list contracts identify destination paths explicitly. Other field names
    # and nested types are read from the actual contract, with no guessed values.
    present = {name:args.out/name for name in emitted}
    draft['artifacts'] = [{'path': name, 'bytes': f.stat().st_size, 'sha256': digest(f)}
                          for name,f in sorted(present.items())]
    for name in sorted(required_fields(contract)):
        if Path(name).suffix.lower() in FILE_SUFFIXES:
            draft[name] = name if name in present else None
    dump(args.work / 'result-draft.json', draft)
    errors = contract_errors(draft, case, args.out)
    if errors:
        dump(args.work / 'contract-errors.json', errors)
        return errors
    temporary = args.out / '.result.tmp'
    dump(temporary, draft)
    temporary.replace(args.out / 'result.json')
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['inspect', 'build', 'edit', 'blocked'])
    parser.add_argument('--case', type=Path, default=Path('/input/case.json'))
    parser.add_argument('--work', type=Path, default=Path('/app/work'))
    parser.add_argument('--out', type=Path, default=Path('/app/output'))
    parser.add_argument('--source', action='append', default=[], help='explicit input path, relative to case.json')
    parser.add_argument('--visual-source', action='append', default=[])
    parser.add_argument('--index', type=Path)
    parser.add_argument('--model', type=Path)
    parser.add_argument('--starting-svg', type=Path)
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--dpi', type=int, default=300)
    parser.add_argument('--partial', action='append', default=[], help='unresolved task requirement and concrete cause')
    parser.add_argument('--map', action='append', default=[], help='requested/filename=generated/filename')
    args = parser.parse_args()
    case = read(args.case)
    if 'case_id' not in case or 'output_contract' not in case:
        parser.error('Read actual case.json with its case_id and output_contract')
    if args.mode == 'inspect':
        index = material_index(args)
        print(json.dumps({'case_id': case['case_id'], 'output_contract': case['output_contract'],
                          'documents': index['documents'], 'record_count': len(index['records'])}, ensure_ascii=False))
        return

    args.work.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    output=args.out.resolve()
    if args.case.resolve().is_relative_to(output):
        parser.error('Use a separate case output directory')
    initial = unresolved(case, 'Work in progress. Verified artifact inventory pending.')
    dump(args.work / 'run-state.json', initial)
    summary = {'case_id': case['case_id'], 'mode': args.mode, 'status': 'partial', 'uncertainties': list(args.partial),
               'validation': {}, 'input_version': digest(args.case)}
    error = None
    with tempfile.TemporaryDirectory(prefix='.apparatus-',dir=output) as directory:
        args.out=stage=Path(directory)
        try:
            if args.mode == 'blocked':
                if not args.partial:
                    raise ValueError('Explain the missing material or unresolved input condition with --partial')
                summary['status'] = 'cannot_determine'
            else:
                if not 72 <= args.dpi <= 1200:
                    raise ValueError('DPI must be 72..1200')
                if args.mode == 'build' and not args.model:
                    raise ValueError('--model is required for build')
                if args.mode == 'edit' and not (args.starting_svg and args.plan):
                    raise ValueError('--starting-svg and --plan are required for edit')
                svg = (build if args.mode == 'build' else edit)(args, summary)
                summary['main_result'] = svg.name
                summary['validation'].update(finish_exports(stage, svg, args.dpi))
                summary['status'] = 'partial' if args.partial else 'completed'
        except (ValueError,OSError,KeyError,TypeError,RuntimeError,ImportError,subprocess.SubprocessError) as failure:
            error = str(failure)
            summary['uncertainties'].append(error)
            summary['status'] = 'partial' if (stage / 'figure.svg').is_file() else 'failed'
        dump(stage / 'checks.json', summary['validation'])
        write_reports(stage, summary)
        try:
            copy_mapped_outputs(stage,args.map,summary)
        except (ValueError,OSError) as failure:
            error=str(failure)
            summary['uncertainties'].append(error)
        missing=sorted(name for name in required_fields(case['output_contract'])
                       if Path(name).suffix.lower() in FILE_SUFFIXES and not (stage/name).is_file())
        if missing and summary['status']=='completed':
            summary['status']='partial'
            summary['uncertainties'].append('Required outputs are still missing: '+', '.join(missing))
        if error and summary['status']=='completed':
            summary['status']='partial'
        write_reports(stage, summary)
        emitted=[]
        for artifact in sorted(stage.rglob('*')):
            if artifact.is_file():
                name=artifact.relative_to(stage).as_posix()
                destination=output/name
                if not destination.parent.resolve().is_relative_to(output):
                    raise ValueError(f'Output path must remain inside case output: {name}')
                destination.parent.mkdir(parents=True,exist_ok=True)
                artifact.replace(destination)
                emitted.append(name)
        # Remove only files identified as this runner's previous output by their hash.
        previous=output/'result.json'
        if previous.is_file():
            try:
                previous_result=read(previous)
            except (ValueError,OSError):
                previous_result={}
            if previous_result.get('case_id')==case['case_id'] and previous_result.get('mode') in ('build','edit','blocked'):
                known=KNOWN_OUTPUTS|{mapping.partition('=')[0] for mapping in args.map}
                for item in previous_result.get('artifacts',[]):
                    if isinstance(item,dict) and item.get('path') in known-set(emitted):
                        try:
                            stale=safe_artifact(output,item['path'])
                        except ValueError:
                            continue
                        if digest(stale)==item.get('sha256'):
                            stale.unlink()
                previous.unlink()
        args.out=output
    contract = finalize(case, summary, args, emitted)
    dump(args.work / 'run-state.json', summary)
    print(json.dumps({'case_id':case['case_id'], 'status':summary['status'],
                      'contract_errors':contract, 'uncertainties':summary['uncertainties']}, ensure_ascii=False))
    if error or contract:
        sys.exit(2)


if __name__ == '__main__':
    main()
