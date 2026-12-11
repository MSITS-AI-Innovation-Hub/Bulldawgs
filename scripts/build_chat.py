"""Build the chat Lambda ZIP in content/build."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    repo = args.repo.resolve()
    output = repo / "content/build/chat.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pi-chat-build-") as stage_name:
        stage = Path(stage_name)
        subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--target", str(stage),
                        "-r", str(repo / "chat_service/requirements.txt")], check=True)
        shutil.copytree(repo / "chat_service", stage / "chat_service", ignore=shutil.ignore_patterns("__pycache__"))
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                    info = zipfile.ZipInfo(path.relative_to(stage).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, path.read_bytes())
    print(f"Built {output} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
