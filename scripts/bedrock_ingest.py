"""Start and monitor explicitly selected Bedrock data-source ingestion jobs."""
import argparse
import json
import subprocess
import time
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aws', required=True)
    parser.add_argument('--knowledge-base-id', required=True)
    parser.add_argument('--source', action='append', required=True, help='label=data-source-id')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit('Refusing to overwrite an ingestion receipt')
    def cli(operation, source, *extra):
        result = subprocess.run([args.aws, 'bedrock-agent', operation, '--knowledge-base-id', args.knowledge_base_id,
                                 '--data-source-id', source, *extra, '--region', 'us-east-1', '--no-cli-pager'],
                                capture_output=True, text=True, encoding='utf-8')
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
        return json.loads(result.stdout)['ingestionJob']
    jobs = {}
    for selection in args.source:
        label, source = selection.split('=', 1)
        jobs[label] = cli('start-ingestion-job', source)
        print(label, jobs[label]['ingestionJobId'], jobs[label]['status'], flush=True)
    deadline = time.monotonic() + 900
    while True:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(jobs, indent=2), encoding='utf-8')
        if all(job['status'] in ('COMPLETE', 'FAILED', 'STOPPED') for job in jobs.values()):
            break
        if time.monotonic() > deadline:
            raise TimeoutError('Jobs still running; resume monitoring the saved job IDs')
        time.sleep(15)
        for label, job in jobs.items():
            if job['status'] not in ('COMPLETE', 'FAILED', 'STOPPED'):
                jobs[label] = cli('get-ingestion-job', job['dataSourceId'], '--ingestion-job-id', job['ingestionJobId'])
                print(label, jobs[label]['status'], jobs[label].get('statistics', {}), flush=True)
    if not all(j['status'] == 'COMPLETE' and j.get('statistics', {}).get('numberOfDocumentsFailed', 0) == 0 for j in jobs.values()):
        raise RuntimeError('Ingestion did not complete cleanly; inspect the receipt')
    print('Both ingestion jobs completed without failed documents', flush=True)

if __name__ == '__main__':
    main()
