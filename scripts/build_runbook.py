"""Build the runbook Lambda ZIP in content/build."""
import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    repo = args.repo.resolve()
    output = repo / "content/build/runbook.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pi-runbook-build-") as stage_name:
        stage = Path(stage_name)
        subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--quiet",
                        "--target", str(stage), "--platform", "manylinux2014_x86_64", "--implementation", "cp",
                        "--python-version", "3.12", "--only-binary=:all:",
                        "-r", str(repo / "runbook_service/requirements.txt")], check=True)
        shutil.copytree(repo / "runbook_service", stage / "runbook_service", ignore=shutil.ignore_patterns("__pycache__"))
        (stage / "template").mkdir()
        shutil.copy(repo / "template/runbook_processes.yaml", stage / "template/runbook_processes.yaml")
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                    info = zipfile.ZipInfo(path.relative_to(stage).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o644 << 16
                    archive.writestr(info, path.read_bytes())
    print(f"[BUILD] {output} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
