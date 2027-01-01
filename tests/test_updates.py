import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch
from zipfile import ZipFile

from src import updater as u
from tools.package import build


class Updates(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "addon"
        self.root.mkdir()
        (self.root / "version.txt").write_text("0.9.0")
        self.meta = b'{"config":{"updates":{"update_channel":"dev"}}}'
        (self.root / "meta.json").write_bytes(self.meta)

    def test_malformed_settings_use_stable_for_startup_and_menu(self):
        mw = Mock(taskman=None)
        for config in ({"updates": None}, {"updates": "broken"}, ["invalid"]):
            with self.subTest(config=config), patch.object(u.threading, "Thread") as worker:
                mw.addonManager.getConfig.return_value = config
                u.start(mw)
                menu_callback = mw.form.menuTools.addAction.call_args.args[1]
                menu_callback()
                self.assertEqual(worker.call_args_list, [
                    call(target=u.check, args=("stable", False), daemon=False),
                    call(target=u.check, args=("stable", True), daemon=False),
                ])
                self.assertEqual(worker.return_value.start.call_count, 2)

    def test_channels(self):
        def release(tag):
            return dict(tag_name=tag, draft=False, prerelease="-dev." in tag)
        stable = release("v1.0.0")
        with patch.object(u, "fetch", return_value=json.dumps(stable)) as fetch:
            self.assertEqual(u.candidate("stable", "v1.0.0-dev.4"), "v1.0.0")
            fetch.assert_called_once_with(u.API + "/latest")
        rows = [release("v1.1.0-dev.2"), release("v1.1.0-dev.10"), stable]
        with patch.object(u, "fetch", return_value=json.dumps(rows)):
            self.assertEqual(u.candidate("dev", "v1.0.0"), "v1.1.0-dev.10")
            self.assertIsNone(u.candidate("dev", "v1.1.0"))
        with patch.object(u, "fetch", return_value=json.dumps([stable])):
            self.assertEqual(u.candidate("dev", "v1.0.0-dev.1"), "v1.0.0")

    def test_packages(self):
        for tag in ("v1.0.0-dev.1", "v1.0.0"):
            path = build(tag, self.base)
            data = path.read_bytes()
            checksum = (self.base / (u.ASSET + ".sha256")).read_bytes()
            self.assertEqual(checksum.split()[0], hashlib.sha256(data).hexdigest().encode())
            with patch.object(u, "fetch", side_effect=[checksum, data]):
                u.install(self.root, u.download(tag), tag)
            self.assertEqual(u.installed(self.root), tag)
            self.assertEqual((self.root / "meta.json").read_bytes(), self.meta)
            with patch.object(u, "fetch", side_effect=[checksum, data + b"x"]):
                with self.assertRaises(ValueError):
                    u.download(tag)

    def test_rollback(self):
        tag = "v1.0.0"
        data = build(tag, self.base).read_bytes()
        rename = Path.rename

        def locked(path, target):
            if path.name == "new":
                raise PermissionError()
            return rename(path, target)

        with patch.object(Path, "rename", locked), self.assertRaises(PermissionError):
            u.install(self.root, data, tag)
        self.assertEqual(u.installed(self.root), "v0.9.0")
        self.assertEqual((self.root / "meta.json").read_bytes(), self.meta)

    def test_non_os_copy_failure_restores_installation(self):
        tag = "v1.0.0"
        data = build(tag, self.base).read_bytes()
        (self.root / "user_files").mkdir()
        with patch.object(u.shutil, "copytree", side_effect=RecursionError), self.assertRaises(RecursionError):
            u.install(self.root, data, tag)
        self.assertEqual(u.installed(self.root), "v0.9.0")
        self.assertEqual((self.root / "meta.json").read_bytes(), self.meta)

    def test_bad_paths(self):
        for name in ("../x", "meta.json", "C:/test", "user_files/x", "x\\test.py"):
            buf = io.BytesIO()
            with ZipFile(buf, "w") as archive:
                archive.writestr(name, "bad")
            with self.assertRaises(ValueError):
                u.install(self.root, buf.getvalue(), "v1.0.0")

    def test_offline_throttle_and_manual_override(self):
        with patch.object(u, "ROOT", self.root), patch.object(u, "fetch", side_effect=OSError) as fetch:
            u.check("stable")
            u.check("stable")
            self.assertEqual(fetch.call_count, 1)
            u.check("stable", True)
            self.assertEqual(fetch.call_count, 2)
