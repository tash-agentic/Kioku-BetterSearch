"""Build only tracked runtime files, with the tag as the version authority."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from updater import ASSET, version

_BASE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_RELEASE_TAG = re.compile(
    r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-(?:nightly|dev)\.[1-9][0-9]*)?"
)


def _accept_tag(tag):
    try:
        version(tag)
    except ValueError:
        # updater.version is gaining -nightly.<N>; keep packaging usable meanwhile.
        if not (isinstance(tag, str) and "-nightly." in tag and _RELEASE_TAG.fullmatch(tag)):
            raise


def next_nightly_tag(base_version: str, run_number: int) -> str:
    if type(run_number) is not int or run_number < 1:
        raise ValueError("invalid run number")
    if not isinstance(base_version, str):
        raise ValueError("invalid base version")
    text = base_version.strip()
    if text.startswith("v"):
        text = text[1:]
    match = _BASE_VERSION.fullmatch(text)
    if not match:
        raise ValueError("invalid base version")
    major, minor, patch = (int(part) for part in match.groups())
    tag = f"v{major}.{minor}.{patch + 1}-nightly.{run_number}"
    _accept_tag(tag)
    return tag


def build(tag, output):
    _accept_tag(tag)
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


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["--nightly-tag"]:
        if len(argv) != 2:
            raise SystemExit("usage: python tools/package.py --nightly-tag <run_number>")
        try:
            run_number = int(argv[1])
        except ValueError as exc:
            raise SystemExit("invalid run number") from exc
        base_version = (ROOT / "src" / "version.txt").read_text(encoding="utf-8")
        print(next_nightly_tag(base_version, run_number))
        return
    if len(argv) != 2:
        raise SystemExit("usage: python tools/package.py <tag> <output_dir>")
    build(argv[0], Path(argv[1]))


if __name__ == "__main__":
    main()
