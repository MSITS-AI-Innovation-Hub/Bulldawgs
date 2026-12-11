"""Prepare a retrieval package from standardized chapters and law texts."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def statements(node):
    if isinstance(node, dict):
        if 'source' in node and 'text' in node:
            yield node
        else:
            for value in node.values():
                yield from statements(value)
    elif isinstance(node, list):
        for value in node:
            yield from statements(value)

def prepare(repo, content, authority, output, bucket):
    sys.path.insert(0, str(repo))
    from pi_standardize.convert import read_blocks
    from pi_standardize.gaps import find_gaps
    from pi_standardize.template import load_template, validate_chapter, load_register
    if output.exists():
        raise ValueError('Refusing to overwrite an existing package: ' + str(output))
    template = load_template()
    catalog = json.loads((authority / 'source-catalog.json').read_text(encoding='utf-8'))
    contradictions_file = content / 'contradictions.yaml'
    contradictions = yaml.safe_load(contradictions_file.read_text(encoding='utf-8')) if contradictions_file.exists() else []
    chapters = {p.stem: yaml.safe_load(p.read_text(encoding='utf-8')) for p in sorted((content / 'chapters').glob('*.yaml'))}
    for d, chapter in chapters.items():
        assert not validate_chapter(chapter), d
        assert not chapter['unmapped'], d
        blocks = {b.id: b for b in read_blocks(content / f'blocks/{d}.jsonl')}
        for st in statements(chapter):
            source = blocks[st['source']]
            assert not source.struck
            assert (st['text'] if st['status'] == 'verbatim' else st['original_text']) == source.text
    output.mkdir(parents=True)
    payload = output / 'payload'
    records = []
    register = {r['id']: r['citation'] for r in load_register()}
    created = datetime.now(timezone.utc).isoformat()
    def write(relative, text, attrs, provenance):
        target = payload / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text.rstrip() + '\n', encoding='utf-8')
        attrs = {'environment': 'development', 'approval_status': 'not_approved', **attrs}
        # S3 connectors reject boolean metadata values.
        attrs = {key: str(value).lower() if isinstance(value, bool) else value for key, value in attrs.items()}
        metadata = target.with_name(target.name + '.metadata.json')
        metadata.write_text(json.dumps({'metadataAttributes': attrs}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        assert metadata.stat().st_size <= 10240
        records.append({'path': relative, 'sha256': sha(target), 'metadata_sha256': sha(metadata), 'provenance': provenance})
    def body(value, required=True):
        if value == 'not_applicable':
            return 'Not applicable.\n'
        if isinstance(value, dict):
            return 'See Program Evaluation — Steps Common to All Reviews.\n'
        if not value:
            return 'Not provided: input required from the agency.\n' if required else ''
        return '\n\n'.join('[Image in source draft not reproduced. Alternative text required from the agency.]' if st['kind'] == 'image' else ('- ' if st['kind'] == 'list_item' else '') + st['text'] for st in value)
    for doc_id, chapter in chapters.items():
        source_hash = sha(content / f'chapters/{doc_id}.yaml')
        blocks = read_blocks(content / f'blocks/{doc_id}.jsonl')
        gaps = find_gaps(chapter, template, blocks, contradictions)
        groups = []
        sections = template.part1 if chapter['part'] == 'part1' else template.division
        for section in sections:
            if section.id == 'processes':
                for index, proc in enumerate(chapter.get('processes', []), 1):
                    parts = []
                    for field in template.process_block:
                        value = proc['fields'].get(field.id)
                        if value is None and not field.required:
                            continue
                        parts.append('## ' + field.heading + '\n\n' + body(value, field.required))
                    groups.append((f'process-{index}', 'Processes > ' + proc['name'], '\n\n'.join(parts), list(statements(proc))))
            elif section.id == 'shared_steps':
                shared = chapter.get('shared_steps', {})
                if shared:
                    groups.append((section.id, section.heading, '\n\n'.join(body(v) for v in shared.values()), list(statements(shared))))
            elif section.id == 'extras':
                for index, extra in enumerate(chapter.get('extras', []), 1):
                    groups.append((f'extra-{index}', 'Division-Specific Procedures > ' + extra['heading'], body(extra['statements']), list(statements(extra))))
            elif section.id != 'extras':
                value = chapter['sections'].get(section.id)
                if value is None and not section.required:
                    continue
                groups.append((section.id, section.heading, body(value, section.required), list(statements(value))))
        for key, heading, text, items in groups:
            notes = [g.detail for g in gaps if g.location == heading or g.location.startswith(heading + ' >') or g.location.startswith(heading + ' (')]
            header = [f'# {chapter["title"]} — {heading}', '', 'Status: DRAFT — development testing only; not approved by the agency.',
                      'Review notes identify unresolved source issues; proposed corrections in those notes are not approved operating instructions.',
                      'Referenced program manuals and blank instruments are not supplied in this collection; a name-only reference does not supply their contents.',
                      'Chapter authority references: ' + '; '.join(register.get(a, a) for a in chapter['authority']),
                      '']
            if notes:
                header += ['## Unresolved review notes', '', *['- ' + n for n in dict.fromkeys(notes)], '']
            header += ['## Agency draft content', '', text, '', 'Source blocks: ' + ', '.join(s['source'] for s in items)]
            write(f'manual/{doc_id}-{key}.md', '\n'.join(header),
                  {'document_type': 'manual', 'division': doc_id, 'section': heading,
                   'source_document': chapter['title'], 'chapter_sha256': source_hash, 'has_review_notes': bool(notes)},
                  {'chapter': str(content / f'chapters/{doc_id}.yaml'), 'source_blocks': [s['source'] for s in items], 'review_notes': notes})
        all_text = '\n'.join((payload / r['path']).read_text(encoding='utf-8') for r in records if r['path'].startswith(f'manual/{doc_id}-'))
        assert all(st['text'] in all_text for st in statements(chapter)), doc_id
    selected = []
    for item in catalog['downloaded_documents']:
        if not item.get('exclude_from_retrieval'):
            source = authority / item['text_file']
            assert sha(source) == item['text_sha256'], item['id']
            selected.append(item)
            citation = item.get('citation', item['id'])
            text = source.read_text(encoding='utf-8')
            prefix = '\n'.join([f'# {citation}', '', 'Collection status for this copy: selected for development retrieval; not approved by the agency.',
                                'Recorded edition or snapshot is not certification of current law. Any older "not ingested" line below describes collection-time status.',
                                'This is external authority text, not a description of agency operating procedures.', ''])
            attrs = {'document_type': 'authority', 'citation': citation, 'source_url': item['source_url'],
                     'retrieved_at_recorded': item['retrieved_at_utc'], 'text_sha256': item['text_sha256'],
                     'currency_status': item.get('currency_status', 'snapshot_recorded_not_certified_current')}
            for field in ('requested_snapshot_date', 'edition_as_displayed', 'history_as_displayed'):
                if item.get(field):
                    attrs[field] = str(item[field])
            write(f'authority/{item["id"]}.md', prefix + '\n' + text, attrs, item)
    files = [{'path': str(p.relative_to(payload)).replace('\\', '/'), 'sha256': sha(p), 'bytes': p.stat().st_size} for p in sorted(payload.rglob('*')) if p.is_file()]
    assert len({r['sha256'] for r in records}) == len(records)
    manifest = {'created_at_utc': created, 'bucket': bucket, 's3_prefix': 'retrieval/dev/',
                'bedrock_ingested': False, 'documents': records, 'files': files, 'authority_records': len(selected),
                'manual_statement_occurrences': sum(len(list(statements(c))) for c in chapters.values()),
                'ingestion_prefixes': ['retrieval/dev/manual/', 'retrieval/dev/authority/'],
                'excluded': ['Authority documents marked exclude_from_retrieval in the source catalog',
                             'Original DOCX and JSONL copies already represented by the standardized manual text'],
                'limitations': ['All manual text is draft', 'Agency program manuals and blank instruments are reference-only',
                                'Recorded law editions are not certification of current law']}
    (output / 'package-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'documents': len(records), 'manual_documents': len(records)-len(selected), 'authority_documents': len(selected),
                      'files': len(files), 'bytes': sum(f['bytes'] for f in files), 'statement_occurrences': manifest['manual_statement_occurrences']}, indent=2))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--content', type=Path, required=True)
    parser.add_argument('--authority', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--bucket', required=True, help='Content bucket, from terraform -chdir=infra output -raw bucket_name')
    args = parser.parse_args()
    prepare(Path(__file__).resolve().parents[1], args.content.resolve(), args.authority.resolve(), args.output.resolve(), args.bucket)
