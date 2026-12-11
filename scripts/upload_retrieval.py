"""Upload a retrieval package to S3 with the AWS CLI."""
import argparse
import concurrent.futures
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def expected_bucket(account):
    """Content bucket name for an AWS account (matches infra/main.tf)."""
    return f'pi-assistant-content-{account}'

def stale_keys(before, prefix, expected, replace):
    """Keys under prefix to delete after an upload; refuses a non-empty prefix unless replacing."""
    existing = {o['Key'] for o in before if o['Key'].startswith(prefix)}
    if existing and not replace:
        raise ValueError('Destination is not empty; rerun with --replace to update it')
    return sorted(existing - set(expected))

def upload(package, aws, replace=False):
    manifest = json.loads((package / 'package-manifest.json').read_text(encoding='utf-8'))
    bucket, prefix = manifest['bucket'], manifest['s3_prefix']
    assert prefix == 'retrieval/dev/'
    def cli(*args, json_output=True):
        command = [str(aws), *map(str, args), '--region', 'us-east-1', '--no-cli-pager']
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8')
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
        return json.loads(result.stdout) if json_output else result.stdout
    identity = cli('sts', 'get-caller-identity')
    assert bucket == expected_bucket(identity['Account']), 'Manifest bucket does not belong to the signed-in account'
    before = cli('s3api', 'list-objects-v2', '--bucket', bucket).get('Contents', [])
    snapshot = package / 's3-before-upload.json'
    if snapshot.exists():
        raise ValueError('A prior upload attempt exists; inspect its receipt before resuming')
    expected = {prefix + f['path'] for f in manifest['files']}
    stale = stale_keys(before, prefix, expected, replace)
    snapshot.write_text(json.dumps(before, indent=2), encoding='utf-8')
    actual = {str(p.relative_to(package / 'payload')).replace('\\', '/') for p in (package / 'payload').rglob('*') if p.is_file()}
    assert actual == {f['path'] for f in manifest['files']}
    for f in manifest['files']:
        assert f['path'].startswith(('manual/', 'authority/'))
        assert '..' not in Path(f['path']).parts and not Path(f['path']).is_absolute()
        assert sha(package / 'payload' / f['path']) == f['sha256']
    def put(f):
        path = package / 'payload' / f['path']
        content_type = 'application/json' if path.name.endswith('.json') else 'text/markdown; charset=utf-8'
        guard = [] if replace else ['--if-none-match', '*']
        response = cli('s3api', 'put-object', '--bucket', bucket, '--key', prefix + f['path'],
                       '--body', path, *guard, '--content-type', content_type,
                       '--metadata', 'sha256=' + f['sha256'])
        return {'key': prefix + f['path'], 'etag': response['ETag'], 'sha256': f['sha256']}
    written = []
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(put, f): f for f in manifest['files']}
            for future in concurrent.futures.as_completed(futures):
                written.append(future.result())
                if len(written) % 40 == 0:
                    print(f'Uploaded {len(written)}/{len(futures)} objects', flush=True)
    finally:
        (package / 'upload-attempt.json').write_text(json.dumps({'uploaded': written}, indent=2), encoding='utf-8')
    for key in stale:
        cli('s3api', 'delete-object', '--bucket', bucket, '--key', key)
    downloaded = package / 'download-verification'
    assert not downloaded.exists()
    cli('s3', 'cp', f's3://{bucket}/{prefix}', str(downloaded) + '/', '--recursive', '--no-progress', '--only-show-errors', json_output=False)
    for f in manifest['files']:
        assert sha(downloaded / f['path']) == f['sha256'], f['path']
    after = cli('s3api', 'list-objects-v2', '--bucket', bucket).get('Contents', [])
    after_by_key = {o['Key']: o for o in after}
    outside = [o for o in before if not o['Key'].startswith(prefix)]
    unchanged = all(after_by_key.get(o['Key']) == o for o in outside)
    assert unchanged, 'Objects outside the retrieval prefix changed'
    assert {o['Key'] for o in after if o['Key'].startswith(prefix)} == expected
    receipt = {'verified_at_utc': datetime.now(timezone.utc).isoformat(), 'bucket': bucket, 'prefix': prefix,
               'uploaded_objects': len(written), 'replaced': replace, 'deleted_objects': stale, 'verified_sha256_objects': len(manifest['files']),
               'bytes': sum(f['bytes'] for f in manifest['files']), 'objects_outside_prefix_unchanged': len(outside),
               'manual_documents': sum(r['path'].startswith('manual/') for r in manifest['documents']),
               'authority_documents': manifest['authority_records'], 'bedrock_ingested': False,
               'manifest_sha256': sha(package / 'package-manifest.json'), 'objects': written}
    (package / 'upload-verification.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in receipt.items() if k != 'objects'}, indent=2), flush=True)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--aws', type=Path, required=True)
    parser.add_argument('--replace', action='store_true', help='Update a non-empty retrieval/dev/ prefix')
    args = parser.parse_args()
    # Keep the aws path unresolved (snap installs are symlinks).
    upload(args.package.resolve(), args.aws, replace=args.replace)
