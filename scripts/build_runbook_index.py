"""Build the runbook planner's file index from a retrieval package and optionally upload it."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from runbook_service import index  # noqa: E402


def collect(payload):
    """key -> (text, metadataAttributes or None) for every .md file under payload/manual and payload/authority."""
    files = {}
    for path in sorted(payload.rglob("*.md")):
        key = str(path.relative_to(payload)).replace("\\", "/")
        if not key.startswith(("manual/", "authority/")):
            continue
        meta_path = path.with_name(path.name + ".metadata.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")).get("metadataAttributes") if meta_path.exists() else None
        files[key] = (path.read_text(encoding="utf-8"), meta)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--package", type=Path, required=True, help="retrieval package folder (holds payload/)")
    parser.add_argument("--upload", action="store_true", help="also upload to S3")
    parser.add_argument("--profile", default=None, help="AWS profile for --upload")
    args = parser.parse_args()
    data = index.build(collect(args.package / "payload"))
    out = args.package / "runbook-index.json"
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    sections = sum(len(f.get("sections", [])) for f in data["files"])
    print(f"[INDEX] {len(data['files'])} files, {sections} law sections -> {out}")
    if args.upload:
        import boto3
        session = boto3.Session(profile_name=args.profile, region_name="us-east-1")
        account = session.client("sts").get_caller_identity()["Account"]
        bucket = f"pi-assistant-content-{account}"
        session.client("s3").put_object(Bucket=bucket, Key="retrieval/dev/" + index.KEY, Body=out.read_bytes(),
                                        ContentType="application/json")
        print(f"[INDEX] uploaded to s3://{bucket}/retrieval/dev/{index.KEY}")


if __name__ == "__main__":
    main()
