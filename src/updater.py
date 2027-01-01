"""Public GitHub releases. Keep imports independent of BetterSearch and Qt."""
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
REPO = "tash-agentic/Kioku-BetterSearch"
API = "https://api.github.com/repos/" + REPO + "/releases"
ASSET = "kioku-better-search.ankiaddon"
LIMIT = 8 * 1024 * 1024
LOCK = threading.Lock()


def version(tag):
    match = re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-dev\.([1-9][0-9]*))?", tag)
    if not match:
        raise ValueError("invalid release tag")
    major, minor, patch, dev = match.groups()
    return int(major), int(minor), int(patch), dev is None, int(dev or 0)


def fetch(url, limit=LIMIT):
    with urlopen(url, timeout=15) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversized response")
        return data


def candidate(channel, current):
    dev = channel == "dev"
    releases = json.loads(fetch(API + ("?per_page=100" if dev else "/latest")))
    best = version(current)
    selected = None
    for release in releases if dev else [releases]:
        tag = release["tag_name"]
        try:
            key = version(tag)
        except ValueError:
            continue
        if release["draft"] or release["prerelease"] != (not key[3]):
            continue
        if key > best and (dev or key[3]):
            best, selected = key, tag
    return selected


def download(tag):
    url = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}"
    checksum = fetch(url + ".sha256", 256).decode("ascii").split()
    data = fetch(url)
    if checksum != [hashlib.sha256(data).hexdigest(), ASSET]:
        raise ValueError("checksum mismatch")
    return data


def unpack(data, dest, tag):
    seen = set()
    with ZipFile(io.BytesIO(data)) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > LIMIT:
            raise ValueError("oversized archive")
        for entry in archive.infolist():
            name = entry.filename
            if (not re.fullmatch(r"(?:gui_config_dialog/)?[a-zA-Z0-9_-]+(?:\.py|\.css)?|config(?:\.schema)?\.json|config\.md|manifest\.json|version\.txt", name)
                    or name.lower() in seen or re.search(r"(?i)(^|/)(con|nul|prn|aux|com[0-9]|lpt[0-9])($|\.)", name)):
                raise ValueError("invalid archive path")
            seen.add(name.lower())
            target = dest / name
            target.parent.mkdir(exist_ok=True)
            payload = archive.read(entry)
            if name.endswith(".py"):
                compile(payload, name, "exec")
            target.write_bytes(payload)
    for name in ("__init__.py", "updater.py", "ui_browser.py", "config.json"):
        if not (dest / name).stat().st_size:
            raise ValueError("incomplete package")
    manifest = json.loads((dest / "manifest.json").read_bytes())
    if (manifest["package"] != "kioku_bettersearch" or manifest["version"] != tag[1:]
            or installed(dest) != tag):
        raise ValueError("incorrect package or version")


def installed(root):
    # Some installers consume manifest.json instead of extracting it.
    return "v" + (root / "version.txt").read_text(encoding="ascii").strip()


def install(root, data, tag):
    # Stage on the same volume. Never put a second importable add-on at top level.
    work = Path(tempfile.mkdtemp(dir=root.parent, prefix=".bettersearch-"))
    old, new = work / "old", work / "new"
    try:
        new.mkdir()
        unpack(data, new, tag)
        if version(installed(root)) >= version(tag):
            return
        root.rename(old)
        try:
            for name in ("meta.json", "user_files"):
                source = old / name
                if source.exists():
                    if source.is_dir():
                        shutil.copytree(source, new / name)
                    else:
                        shutil.copy2(source, new / name)
            new.rename(root)
        except Exception:
            try:
                old.rename(root)
            except OSError:
                # A scanner may hold the directory open. Retain the backup
                # even if copying back is interrupted or denied too.
                shutil.copytree(old, root)
            raise
    finally:
        if not old.exists() or not new.exists():
            shutil.rmtree(work, ignore_errors=True)


def check(channel, manual=False):
    if not LOCK.acquire(blocking=False):
        return "An update check is already running."
    try:
        stamp = ROOT / "user_files" / ("last-check-" + channel)
        if not manual and stamp.exists() and 0 <= time.time() - stamp.stat().st_mtime < 86400:
            return
        stamp.parent.mkdir(exist_ok=True)
        stamp.touch()
        tag = candidate(channel, installed(ROOT))
        if not tag:
            return "Kioku BetterSearch is up to date."
        install(ROOT, download(tag), tag)
        return f"Kioku BetterSearch {tag} installed. Restart to use it."
    except Exception:
        return "Could not check or install the update. Please retry later."
    finally:
        LOCK.release()


def start(mw):
    def launch(manual=False):
        config = mw.addonManager.getConfig(__name__) or {}
        settings = config.get("updates", {}) if isinstance(config, dict) else {}
        if not isinstance(settings, dict):
            settings = {}
        channel = "dev" if settings.get("update_channel") == "dev" else "stable"
        if not manual and not settings.get("auto_update", True):
            return
        if manual and hasattr(getattr(mw, "taskman", None), "run_in_background"):
            from aqt.utils import showInfo
            mw.taskman.run_in_background(lambda: check(channel, True),
                                         lambda future: showInfo(future.result()))
        else:
            threading.Thread(target=check, args=(channel, manual), daemon=False).start()

    try:
        launch()
    finally:
        mw.form.menuTools.addAction("Check for Updates (Kioku BetterSearch)", lambda *args: launch(True))
