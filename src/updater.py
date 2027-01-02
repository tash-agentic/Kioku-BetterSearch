"""Public GitHub releases. Keep imports independent of BetterSearch and Qt."""
import hashlib
import io
import json
import logging
from pathlib import Path
import re
import shutil
import tempfile
import threading
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
REPO = "tash-agentic/Kioku-BetterSearch"
API = "https://api.github.com/repos/" + REPO + "/releases"
ASSET = "kioku-better-search.ankiaddon"
LIMIT = 8 * 1024 * 1024
LOCK = threading.Lock()
LOG = logging.getLogger(__name__)


def normalize_channel(value):
    if isinstance(value, str) and value.strip().lower() in ("nightly", "dev"):
        return "nightly"
    return "stable"


def version(tag):
    match = re.fullmatch(
        r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(nightly|dev)\.([1-9][0-9]*))?",
        tag,
    )
    if not match:
        raise ValueError("invalid release tag")
    major, minor, patch, prerelease_kind, prerelease_num = match.groups()
    return (
        int(major),
        int(minor),
        int(patch),
        prerelease_kind is None,
        1 if prerelease_kind == "nightly" else 0,
        int(prerelease_num or 0),
    )


def fetch(url, limit=LIMIT):
    with urlopen(url, timeout=15) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversized response")
        return data


def candidate(channel, current):
    nightly = normalize_channel(channel) == "nightly"
    try:
        releases = json.loads(fetch(API + ("?per_page=100" if nightly else "/latest")))
    except HTTPError as exc:
        if not nightly and exc.code == 404:
            return None
        raise
    best = version(current)
    selected = None
    for release in releases if nightly else [releases]:
        tag = release["tag_name"]
        try:
            key = version(tag)
        except ValueError:
            continue
        if release["draft"]:
            continue
        if nightly:
            if release["prerelease"] != (not key[3]):
                continue
        elif release["prerelease"] or not key[3]:
            continue
        if key > best:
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
    for name in ("__init__.py", "updater.py", "ui_browser.py", "config.json", "form_date_dialog.py", "form_search_box.py"):
        if not (dest / name).is_file() or not (dest / name).stat().st_size:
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
    channel = normalize_channel(channel)
    if not LOCK.acquire(blocking=False):
        return "An update check is already running." if manual else None
    try:
        tag = candidate(channel, installed(ROOT))
        if not tag:
            return "Kioku BetterSearch is up to date." if manual else None
        install(ROOT, download(tag), tag)
        return f"Kioku BetterSearch {tag} installed. Restart Anki to use it."
    except Exception:
        LOG.exception("Update check failed")
        return "Could not check or install the update. Please retry later." if manual else None
    finally:
        LOCK.release()


def _run_in_background(taskman, task, on_done):
    try:
        taskman.run_in_background(task, on_done, uses_collection=False)
    except TypeError:
        taskman.run_in_background(task, on_done)


def launch_check(mw, channel=None, manual=False, on_complete=None):
    if channel is None:
        config = mw.addonManager.getConfig(__name__) or {}
        settings = config.get("updates", {}) if isinstance(config, dict) else {}
        if not isinstance(settings, dict):
            settings = {}
        channel = normalize_channel(settings.get("update_channel"))
        auto_update = settings.get("auto_update", True) is not False
        if not manual and not auto_update:
            if on_complete is not None:
                on_complete()
            return
    else:
        channel = normalize_channel(channel)
    if hasattr(getattr(mw, "taskman", None), "run_in_background"):
        from aqt.utils import showInfo

        def on_done(future):
            try:
                message = future.result()
            except Exception:
                LOG.exception("Update check task failed")
                if manual:
                    showInfo("Could not check or install the update. Please retry later.")
            else:
                if message:
                    showInfo(message)
            finally:
                if on_complete is not None:
                    on_complete()

        try:
            _run_in_background(mw.taskman, lambda: check(channel, manual), on_done)
        except Exception:
            if on_complete is not None:
                on_complete()
            raise
    else:
        try:
            threading.Thread(target=check, args=(channel, manual), daemon=False).start()
        finally:
            if on_complete is not None:
                on_complete()


def start(mw):
    try:
        launch_check(mw, manual=False)
    finally:
        mw.form.menuTools.addAction(
            "Check for Updates (Kioku BetterSearch)",
            lambda *args: launch_check(mw, manual=True),
        )
