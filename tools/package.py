"""Build only tracked runtime files, with the tag as the version authority."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from updater import ASSET, version


def build(tag, output):
    version(tag)
    output.mkdir(parents=True, exist_ok=True)
    package = output / ASSET
    source = ROOT / "src"
    files = subprocess.check_output(["git", "ls-files"], cwd=source,
                                    encoding="utf-8", errors="replace").splitlines()
    with ZipFile(package, "w", ZIP_DEFLATED) as archive:
        for name in files:
            if name == "manifest.json":
                manifest = json.loads((source / name).read_bytes())
                manifest["version"] = tag[1:]
                archive.writestr(name, json.dumps(manifest, indent=4))
            elif name == "version.txt":
                archive.writestr(name, tag[1:] + "\n")
            elif name.endswith((".py", ".css")) or name in (
                "config.json", "config.schema.json", "config.md", "LICENSE_AGPL", "LICENSE_GPL"
            ):
                archive.write(source / name, name)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    (output / (ASSET + ".sha256")).write_text(f"{digest}  {ASSET}\n", encoding="ascii")
    return package


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
