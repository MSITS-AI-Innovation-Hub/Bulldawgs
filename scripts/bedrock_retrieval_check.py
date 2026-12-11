"""Run retrieval checks against the knowledge base without printing corpus text."""
import argparse
import json
import re
import subprocess
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aws', required=True)
    parser.add_argument('--knowledge-base-id', required=True)
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    summary = []
    for case in json.loads(args.cases.read_text(encoding='utf-8')):
        config = {'numberOfResults': case.get('number_of_results', 15)}
        if 'filter' in case:
            config['filter'] = case['filter']
        request = {'knowledgeBaseId': args.knowledge_base_id, 'retrievalQuery': {'text': case['question']},
                   'retrievalConfiguration': {'managedSearchConfiguration': config}}
        result = subprocess.run([args.aws, 'bedrock-agent-runtime', 'retrieve', '--cli-input-json', json.dumps(request),
                                 '--region', 'us-east-1', '--no-cli-pager'], capture_output=True, text=True, encoding='utf-8')
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
        response = json.loads(result.stdout)
        (args.output / f'{case["id"]}.json').write_text(json.dumps(response, ensure_ascii=False, indent=2), encoding='utf-8')
        results = response.get('retrievalResults', [])
        def uri(row):
            return row.get('location', {}).get('s3Location', {}).get('uri', '')
        matching = [r for r in results if re.search(case.get('source_pattern', '.*'), uri(r))]
        text = '\n'.join(r.get('content', {}).get('text', '') for r in matching)
        checks = {'expected_source': bool(matching)}
        for pattern in case.get('required_patterns', []):
            checks[pattern] = bool(re.search(pattern, text, re.I | re.S))
        for key, value in case.get('expected_metadata', {}).items():
            checks['metadata:' + key] = bool(matching) and all(r.get('metadata', {}).get(key) == value for r in matching)
        if case.get('all_results_metadata'):
            checks['metadata_filter'] = bool(results) and all(all(r.get('metadata', {}).get(k) == v for k, v in case['all_results_metadata'].items()) for r in results)
        record = {'id': case['id'], 'passed': all(checks.values()), 'checks': checks, 'results': len(results),
                  'matching_source_ranks': [i + 1 for i, r in enumerate(results) if r in matching],
                  'sources': [uri(r) for r in results], 'scores': [r.get('score') for r in results]}
        summary.append(record)
        (args.output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(case['id'], 'PASS' if record['passed'] else 'FAIL', len(results), 'results', flush=True)
    print(f'{sum(r["passed"] for r in summary)}/{len(summary)} retrieval checks passed', flush=True)

if __name__ == '__main__':
    main()
