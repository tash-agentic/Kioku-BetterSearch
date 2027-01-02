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


def next_nightly_tag(base_version: str, run_number: int, stable_tags=None) -> str:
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
    best_major, best_minor, best_patch = (int(part) for part in match.groups())
    if stable_tags is not None:
        for tag in stable_tags:
            try:
                key = version(tag)
            except (TypeError, ValueError):
                continue
            if not key[3]:
                continue
            candidate = (key[0], key[1], key[2])
            if candidate > (best_major, best_minor, best_patch):
                best_major, best_minor, best_patch = candidate
    tag = f"v{best_major}.{best_minor}.{best_patch + 1}-nightly.{run_number}"
    version(tag)
    return tag


def _git_tags(relation, ref):
    try:
        output = subprocess.check_output(
            ["git", "tag", relation, ref, "--list", "v*"],
            cwd=ROOT,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"failed to list git tags ({relation} {ref}): {exc}") from exc
    return [line.strip() for line in output.splitlines() if line.strip()]


def _git_stable_tags(ref="HEAD"):
    return _git_tags("--merged", ref)


def _git_nightly_tags(relation, ref):
    found = set()
    for tag in _git_tags(relation, ref):
        try:
            version(tag)
        except ValueError:
            continue
        if "-nightly." in tag:
            found.add(tag)
    return found


def nightly_release_tag(base_version, run_number, ref="HEAD"):
    """Return the Nightly tag for a commit, or None if newer code is already published.

    A retry can run after Stable tags were added to this commit or its ancestors, so
    recomputing the tag could rank old code above a newer Nightly. Published tags decide.
    """
    published = _git_nightly_tags("--points-at", ref)
    if _git_nightly_tags("--contains", ref) - published:
        return None
    if published:
        return max(published, key=version)
    return next_nightly_tag(base_version, run_number, stable_tags=_git_stable_tags(ref))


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
        tag = nightly_release_tag(base_version, run_number)
        if tag is None:
            print("A Nightly with newer code is already published. Nothing to release.", file=sys.stderr)
        else:
            print(tag)
        return
    if len(argv) != 2:
        raise SystemExit("usage: python tools/package.py <tag> <output_dir>")
    build(argv[0], Path(argv[1]))


if __name__ == "__main__":
    main()
