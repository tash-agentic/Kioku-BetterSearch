import ast
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import ANY, Mock, call, patch
from urllib.error import HTTPError
from zipfile import ZipFile

from src import updater as u
from tools.package import _git_stable_tags, build, main, next_nightly_tag, nightly_release_tag


def _release(tag, draft=False, prerelease=None):
    if prerelease is None:
        prerelease = "-nightly." in tag or "-dev." in tag
    return dict(tag_name=tag, draft=draft, prerelease=prerelease)


class NightlyRetryTests(unittest.TestCase):
    """Retried workflow runs, checked against real Git history."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init")
        self.git("config", "user.name", "Kioku Test")
        self.git("config", "user.email", "kioku-test@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")
        patcher = patch("tools.package.ROOT", self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.base = self.commit("base")
        self.git("tag", "v1.0.0", self.base)

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, encoding="utf-8", stderr=subprocess.DEVNULL
        ).strip()

    def commit(self, name):
        self.git("commit", "--allow-empty", "-m", name)
        return self.git("rev-parse", "HEAD")

    def publish(self, commit, run):
        tag = nightly_release_tag("1.0.0", run, commit)
        if tag and tag not in self.git("tag").splitlines():
            self.git("tag", tag, commit)
        return tag

    def test_retry_after_stable_tag_never_outranks_newer_nightly(self):
        # The stable tag may land on the retried commit itself or on one of its ancestors.
        for stable_on_ancestor in (False, True):
            with self.subTest(stable_on_ancestor=stable_on_ancestor):
                self.setUp()
                ancestor = self.commit("ancestor")
                old = self.commit("old")
                new = self.commit("new")
                self.assertEqual(self.publish(old, 50), "v1.0.1-nightly.50")
                self.assertEqual(self.publish(new, 51), "v1.0.1-nightly.51")
                self.git("tag", "v1.0.1", ancestor if stable_on_ancestor else old)
                self.assertIsNone(self.publish(old, 50))
                self.assertEqual(self.publish(new, 51), "v1.0.1-nightly.51")
                newest = self.commit("newest")
                self.assertEqual(self.publish(newest, 52), "v1.0.2-nightly.52")

    def test_first_attempt_that_never_published_is_skipped_once_superseded(self):
        old = self.commit("old")
        new = self.commit("new")
        self.publish(new, 51)
        self.git("tag", "v1.0.1", old)
        self.assertIsNone(self.publish(old, 50))

    def test_late_run_still_publishes_when_newer_commit_has_no_nightly(self):
        old = self.commit("old")
        new = self.commit("new")
        self.git("tag", "v1.0.1", old)
        first, second = self.publish(old, 50), self.publish(new, 51)
        self.assertEqual((first, second), ("v1.0.2-nightly.50", "v1.0.2-nightly.51"))
        self.assertLess(u.version(first), u.version(second))

    def test_retry_keeps_published_tag_without_newer_nightly(self):
        only = self.commit("only")
        self.publish(only, 50)
        self.git("tag", "v1.0.1", only)
        self.assertEqual(self.publish(only, 50), "v1.0.1-nightly.50")

    def test_legacy_and_unrelated_tags_do_not_block_publishing(self):
        old = self.commit("old")
        new = self.commit("new")
        for tag in ("v1.0.0-dev.9", "v9-nightly.x", "v1.0.1"):
            self.git("tag", tag, new)
        self.assertEqual(self.publish(old, 50), "v1.0.1-nightly.50")

    def test_command_prints_nothing_when_superseded(self):
        (self.repo / "src").mkdir()
        (self.repo / "src" / "version.txt").write_text("1.0.0", encoding="utf-8")
        old = self.commit("old")
        self.publish(self.commit("new"), 51)
        for ref, expected in (("HEAD", "v1.0.1-nightly.51\n"), (old, "")):
            self.git("checkout", "--detach", ref)
            with self.subTest(ref=ref), patch("sys.stdout", new_callable=io.StringIO) as out, patch(
                "sys.stderr", new_callable=io.StringIO
            ):
                main(["--nightly-tag", "51"])
                self.assertEqual(out.getvalue(), expected)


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

    def test_normalize_channel(self):
        self.assertEqual(u.normalize_channel("stable"), "stable")
        self.assertEqual(u.normalize_channel("nightly"), "nightly")
        self.assertEqual(u.normalize_channel("Nightly"), "nightly")
        self.assertEqual(u.normalize_channel("dev"), "nightly")
        self.assertEqual(u.normalize_channel(" DEV "), "nightly")
        self.assertEqual(u.normalize_channel(None), "stable")
        for value in (1, True, ["nightly"], {"update_channel": "nightly"}, "", "beta"):
            with self.subTest(value=value):
                self.assertEqual(u.normalize_channel(value), "stable")

    def test_version_parsing_and_order(self):
        self.assertEqual(u.version("v1.0.0"), (1, 0, 0, True, 0, 0))
        self.assertEqual(u.version("v1.0.1-nightly.1"), (1, 0, 1, False, 1, 1))
        self.assertEqual(u.version("v1.0.1-nightly.10"), (1, 0, 1, False, 1, 10))
        self.assertEqual(u.version("v1.0.1-dev.1"), (1, 0, 1, False, 0, 1))
        ordered = (
            "v1.0.0",
            "v1.0.1-dev.1",
            "v1.0.1-nightly.1",
            "v1.0.1-nightly.2",
            "v1.0.1",
        )
        keys = [u.version(tag) for tag in ordered]
        self.assertEqual(keys, sorted(keys))
        for older, newer in zip(ordered, ordered[1:]):
            with self.subTest(older=older, newer=newer):
                self.assertLess(u.version(older), u.version(newer))
        self.assertLess(u.version("v1.0.1-nightly.2"), u.version("v1.0.1-nightly.10"))
        for tag in (
            "1.0.0",
            "v1.0",
            "v1.0.0-nightly",
            "v1.0.0-nightly.0",
            "v1.0.0-nightly.01",
            "v01.0.0",
            "v1.0.0-alpha.1",
            "",
        ):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                u.version(tag)
        with self.assertRaises((TypeError, ValueError)):
            u.version(None)

    def test_stable_candidate_uses_latest_and_never_downgrades(self):
        latest = _release("v1.0.0")
        with patch.object(u, "fetch", return_value=json.dumps(latest)) as fetch:
            self.assertEqual(u.candidate("stable", "v1.0.0-nightly.4"), "v1.0.0")
            fetch.assert_called_once_with(u.API + "/latest")
            self.assertIsNone(u.candidate("stable", "v1.0.0"))
            self.assertIsNone(u.candidate("stable", "v1.0.1"))
        with patch.object(u, "fetch", return_value=json.dumps(_release("v1.0.1", draft=True))):
            self.assertIsNone(u.candidate("stable", "v1.0.0"))
        with patch.object(u, "fetch", return_value=json.dumps(_release("v1.0.1-nightly.3"))):
            self.assertIsNone(u.candidate("stable", "v1.0.0"))
        with patch.object(
            u, "fetch", return_value=json.dumps(_release("v1.0.1", prerelease=True))
        ):
            self.assertIsNone(u.candidate("stable", "v1.0.0"))

    def test_nightly_candidate_picks_highest_matching_release(self):
        rows = [
            _release("v1.0.1-nightly.2"),
            _release("v1.0.1-nightly.10"),
            _release("v1.0.0"),
            _release("v1.0.1-nightly.11", draft=True),
            _release("v1.0.1-nightly.12", prerelease=False),
            _release("v1.0.2", prerelease=True),
            _release("not-a-tag"),
        ]
        with patch.object(u, "fetch", return_value=json.dumps(rows)) as fetch:
            self.assertEqual(u.candidate("nightly", "v1.0.0"), "v1.0.1-nightly.10")
            fetch.assert_called_with(u.API + "?per_page=100")
            self.assertEqual(u.candidate("Nightly", "v1.0.0"), "v1.0.1-nightly.10")
            self.assertEqual(u.candidate("dev", "v1.0.0"), "v1.0.1-nightly.10")
        with patch.object(
            u,
            "fetch",
            return_value=json.dumps([_release("v1.0.1-nightly.1"), _release("v1.0.1")]),
        ) as fetch:
            self.assertEqual(u.candidate("nightly", "v1.0.1-nightly.1"), "v1.0.1")
            fetch.assert_called_once_with(u.API + "?per_page=100")
            self.assertEqual(u.candidate("dev", "v1.0.1-nightly.1"), "v1.0.1")
        with patch.object(u, "fetch", return_value=json.dumps([_release("v1.0.0")])):
            self.assertEqual(u.candidate("nightly", "v1.0.0-nightly.1"), "v1.0.0")
            self.assertIsNone(u.candidate("nightly", "v1.0.0"))
            self.assertIsNone(u.candidate("nightly", "v1.0.1"))

    def test_check_runs_on_every_startup_without_throttle(self):
        with patch.object(u, "ROOT", self.root), patch.object(u, "fetch", side_effect=OSError) as fetch:
            self.assertIsNone(u.check("stable"))
            self.assertIsNone(u.check("stable"))
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(
                u.check("stable", True),
                "Could not check or install the update. Please retry later.",
            )
            self.assertEqual(fetch.call_count, 3)

    def test_automatic_check_messages(self):
        with patch.object(u, "ROOT", self.root), patch.object(u, "candidate", return_value=None):
            self.assertIsNone(u.check("stable"))
        with patch.object(u, "ROOT", self.root), patch.object(u, "candidate", side_effect=OSError):
            self.assertIsNone(u.check("stable"))
        with patch.object(u, "ROOT", self.root), patch.object(
            u, "candidate", return_value="v1.0.0"
        ), patch.object(u, "download", return_value=b"pkg"), patch.object(u, "install") as install:
            self.assertEqual(
                u.check("stable"),
                "Kioku BetterSearch v1.0.0 installed. Restart Anki to use it.",
            )
            install.assert_called_once_with(self.root, b"pkg", "v1.0.0")

    def test_manual_check_messages_and_lock(self):
        with patch.object(u, "ROOT", self.root), patch.object(u, "candidate", return_value=None):
            self.assertEqual(u.check("stable", True), "Kioku BetterSearch is up to date.")
        with patch.object(u, "ROOT", self.root), patch.object(
            u, "candidate", return_value="v1.0.1-nightly.1"
        ), patch.object(u, "download", return_value=b"pkg"), patch.object(u, "install"):
            self.assertEqual(
                u.check("nightly", True),
                "Kioku BetterSearch v1.0.1-nightly.1 installed. Restart Anki to use it.",
            )
        with patch.object(u, "ROOT", self.root), patch.object(u, "candidate", side_effect=OSError):
            self.assertEqual(
                u.check("stable", True),
                "Could not check or install the update. Please retry later.",
            )
        self.assertTrue(u.LOCK.acquire(blocking=False))
        try:
            self.assertEqual(u.check("stable", True), "An update check is already running.")
            self.assertIsNone(u.check("stable", False))
        finally:
            u.LOCK.release()

    def test_malformed_settings_use_stable_for_startup_and_menu(self):
        mw = Mock(taskman=None)
        for config in ({"updates": None}, {"updates": "broken"}, ["invalid"]):
            with self.subTest(config=config), patch.object(u.threading, "Thread") as worker:
                mw.addonManager.getConfig.return_value = config
                mw.form.menuTools.addAction.reset_mock()
                u.start(mw)
                menu_callback = mw.form.menuTools.addAction.call_args.args[1]
                menu_callback()
                self.assertEqual(worker.call_args_list, [
                    call(target=u.check, args=("stable", False), daemon=False),
                    call(target=u.check, args=("stable", True), daemon=False),
                ])
                self.assertEqual(worker.return_value.start.call_count, 2)

    def test_auto_update_false_skips_startup_but_keeps_menu(self):
        mw = Mock(taskman=None)
        mw.addonManager.getConfig.return_value = {
            "updates": {"update_channel": "nightly", "auto_update": False}
        }
        with patch.object(u.threading, "Thread") as worker:
            u.start(mw)
            worker.assert_not_called()
            mw.form.menuTools.addAction.assert_called_once()
            self.assertEqual(
                mw.form.menuTools.addAction.call_args.args[0],
                "Check for Updates (Kioku BetterSearch)",
            )
            mw.form.menuTools.addAction.call_args.args[1]()
            worker.assert_called_once_with(target=u.check, args=("nightly", True), daemon=False)
            worker.return_value.start.assert_called_once()

    def test_start_uses_nightly_and_legacy_dev_channels(self):
        mw = Mock(taskman=None)
        for channel, expected in (("nightly", "nightly"), ("Nightly", "nightly"), ("dev", "nightly")):
            with self.subTest(channel=channel), patch.object(u.threading, "Thread") as worker:
                mw.addonManager.getConfig.return_value = {"updates": {"update_channel": channel}}
                u.start(mw)
                worker.assert_called_once_with(
                    target=u.check, args=(expected, False), daemon=False
                )

    def test_background_checks_show_info_only_when_needed(self):
        show_info = Mock()
        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        utils = types.ModuleType("aqt.utils")
        utils.showInfo = show_info
        mw = Mock()
        mw.addonManager.getConfig.return_value = {"updates": {"update_channel": "stable"}}

        def run_with_result(message):
            def runner(worker, on_done, uses_collection=False):
                future = Mock()
                future.result.return_value = message
                on_done(future)

            mw.taskman.run_in_background.side_effect = runner

        with patch.dict(sys.modules, {"aqt": aqt, "aqt.utils": utils}):
            run_with_result(None)
            u.start(mw)
            show_info.assert_not_called()

            installed = "Kioku BetterSearch v1.0.0 installed. Restart Anki to use it."
            run_with_result(installed)
            mw.form.menuTools.addAction.reset_mock()
            u.start(mw)
            show_info.assert_called_once_with(installed)

            show_info.reset_mock()
            run_with_result("Kioku BetterSearch is up to date.")
            mw.form.menuTools.addAction.call_args.args[1]()
            show_info.assert_called_once_with("Kioku BetterSearch is up to date.")

    def test_start_schedules_without_collection_and_falls_back_for_legacy_taskman(self):
        show_info = Mock()
        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        utils = types.ModuleType("aqt.utils")
        utils.showInfo = show_info

        modern = Mock()
        modern.addonManager.getConfig.return_value = {"updates": {"update_channel": "stable"}}
        with patch.dict(sys.modules, {"aqt": aqt, "aqt.utils": utils}):
            u.start(modern)
        modern.taskman.run_in_background.assert_called_once_with(
            ANY, ANY, uses_collection=False
        )

        class LegacyTaskman:
            def __init__(self):
                self.attempts = []
                self.calls = []

            def run_in_background(self, *args, **kwargs):
                self.attempts.append((args, kwargs))
                if kwargs:
                    raise TypeError(
                        "run_in_background() got an unexpected keyword argument 'uses_collection'"
                    )
                self.calls.append(args)

        legacy = Mock()
        legacy.addonManager.getConfig.return_value = {"updates": {"update_channel": "stable"}}
        legacy.taskman = LegacyTaskman()
        with patch.dict(sys.modules, {"aqt": aqt, "aqt.utils": utils}):
            u.start(legacy)
        self.assertEqual(len(legacy.taskman.attempts), 2)
        first_args, first_kwargs = legacy.taskman.attempts[0]
        self.assertEqual(len(first_args), 2)
        self.assertEqual(first_kwargs, {"uses_collection": False})
        second_args, second_kwargs = legacy.taskman.attempts[1]
        self.assertEqual(second_kwargs, {})
        self.assertEqual(len(legacy.taskman.calls), 1)
        task, on_done = legacy.taskman.calls[0]
        self.assertEqual((task, on_done), second_args)
        self.assertTrue(callable(task))
        self.assertTrue(callable(on_done))

    def test_check_logs_unexpected_exceptions(self):
        retry = "Could not check or install the update. Please retry later."
        with patch.object(u, "ROOT", self.root), patch.object(
            u, "candidate", side_effect=RuntimeError("boom")
        ), patch.object(u.LOG, "exception") as logged:
            self.assertIsNone(u.check("stable"))
            logged.assert_called_with("Update check failed")
            self.assertEqual(u.check("stable", True), retry)
            self.assertEqual(logged.call_count, 2)
            logged.assert_called_with("Update check failed")

    def test_background_result_exception_logs_and_reports_manual_failures(self):
        retry = "Could not check or install the update. Please retry later."
        show_info = Mock()
        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        utils = types.ModuleType("aqt.utils")
        utils.showInfo = show_info
        mw = Mock()
        mw.addonManager.getConfig.return_value = {"updates": {"update_channel": "stable"}}

        def runner(worker, on_done, uses_collection=False):
            future = Mock()
            future.result.side_effect = RuntimeError("task failed")
            on_done(future)

        mw.taskman.run_in_background.side_effect = runner
        with patch.dict(sys.modules, {"aqt": aqt, "aqt.utils": utils}), patch.object(
            u.LOG, "exception"
        ) as logged:
            u.start(mw)
            logged.assert_called_with("Update check task failed")
            show_info.assert_not_called()

            logged.reset_mock()
            mw.form.menuTools.addAction.call_args.args[1]()
            logged.assert_called_with("Update check task failed")
            show_info.assert_called_once_with(retry)

    def test_launch_check_uses_explicit_channel_and_invokes_on_complete(self):
        show_info = Mock()
        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        utils = types.ModuleType("aqt.utils")
        utils.showInfo = show_info
        mw = Mock()
        mw.addonManager.getConfig.return_value = {
            "updates": {"update_channel": "stable", "auto_update": False}
        }
        seen_channels = []

        def fake_check(channel, manual):
            seen_channels.append((channel, manual))
            return "Kioku BetterSearch is up to date."

        def runner(worker, on_done, uses_collection=False):
            future = Mock()
            future.result.return_value = worker()
            on_done(future)

        mw.taskman.run_in_background.side_effect = runner
        done = Mock()
        with patch.dict(sys.modules, {"aqt": aqt, "aqt.utils": utils}), patch.object(
            u, "check", side_effect=fake_check
        ):
            u.launch_check(mw, channel="nightly", manual=True, on_complete=done)
        self.assertEqual(seen_channels, [("nightly", True)])
        show_info.assert_called_once_with("Kioku BetterSearch is up to date.")
        done.assert_called_once_with()

        # Also invokes on_complete if run_in_background raises synchronously.
        done.reset_mock()
        mw.taskman.run_in_background.side_effect = RuntimeError("scheduler down")
        with patch.dict(sys.modules, {"aqt": aqt, "aqt.utils": utils}):
            with self.assertRaises(RuntimeError):
                u.launch_check(mw, channel="stable", manual=True, on_complete=done)
        done.assert_called_once_with()

        # Fallback without taskman still starts thread and calls on_complete.
        done.reset_mock()
        mw_no_taskman = Mock(taskman=None)
        with patch.object(u.threading, "Thread") as worker:
            u.launch_check(mw_no_taskman, channel="nightly", manual=True, on_complete=done)
        worker.assert_called_once_with(target=u.check, args=("nightly", True), daemon=False)
        worker.return_value.start.assert_called_once_with()
        done.assert_called_once_with()

        # Automatic startup check skipped when auto_update is False still calls on_complete.
        done.reset_mock()
        mw_auto_off = Mock(taskman=None)
        mw_auto_off.addonManager.getConfig.return_value = {
            "updates": {"update_channel": "stable", "auto_update": False}
        }
        with patch.object(u.threading, "Thread") as worker:
            u.launch_check(mw_auto_off, channel=None, manual=False, on_complete=done)
        worker.assert_not_called()
        done.assert_called_once_with()

    def test_next_nightly_tag(self):
        self.assertEqual(next_nightly_tag("1.0.0", 42), "v1.0.1-nightly.42")
        self.assertEqual(next_nightly_tag("v1.2.3", 1), "v1.2.4-nightly.1")
        self.assertEqual(next_nightly_tag(" 1.0.0 ", 2), "v1.0.1-nightly.2")
        for base in ("1.0", "v1.0.0-nightly.1", "01.0.0", "", None, 100):
            with self.subTest(base=base), self.assertRaises(ValueError):
                next_nightly_tag(base, 1)
        for run_number in (0, -1, True, False, 1.5, "1"):
            with self.subTest(run_number=run_number), self.assertRaises(ValueError):
                next_nightly_tag("1.0.0", run_number)

    def test_stable_to_nightly_release_transition(self):
        self.assertEqual(
            next_nightly_tag(
                "1.0.0",
                50,
                stable_tags=["v1.0.0", "v1.0.1", "v1.0.2-nightly.9", "not-a-tag"],
            ),
            "v1.0.2-nightly.50",
        )
        rows = [
            _release("v1.0.0"),
            _release("v1.0.1"),
            _release("v1.0.2-nightly.9"),
            _release("not-a-tag"),
            _release("v1.0.2-nightly.50"),
        ]
        with patch.object(u, "fetch", return_value=json.dumps(rows)) as fetch:
            self.assertEqual(u.candidate("nightly", "v1.0.1"), "v1.0.2-nightly.50")
            fetch.assert_called_with(u.API + "?per_page=100")

    def test_packages(self):
        for tag in ("v1.0.0-nightly.1", "v1.0.0"):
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

    def test_commit_scoped_stable_tags_across_retries(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)

            def git(*args):
                subprocess.check_call(["git", *args], cwd=repo)

            git("init")
            git("config", "user.name", "Kioku Test")
            git("config", "user.email", "kioku-test@example.com")
            git("config", "commit.gpgsign", "false")
            git("commit", "--allow-empty", "-m", "A")
            commit_a = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=repo, encoding="utf-8"
            ).strip()
            git("tag", "v1.0.0")
            git("commit", "--allow-empty", "-m", "B")
            git("tag", "v1.0.1")
            git("commit", "--allow-empty", "-m", "C")
            commit_c = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=repo, encoding="utf-8"
            ).strip()

            with patch("tools.package.ROOT", repo):
                tags_a = _git_stable_tags(commit_a)
                self.assertIn("v1.0.0", tags_a)
                self.assertNotIn("v1.0.1", tags_a)
                self.assertEqual(
                    next_nightly_tag(
                        "1.0.0", 50, stable_tags=_git_stable_tags(commit_a)
                    ),
                    "v1.0.1-nightly.50",
                )
                tags_c = _git_stable_tags(commit_c)
                self.assertIn("v1.0.1", tags_c)
                self.assertEqual(
                    next_nightly_tag(
                        "1.0.0", 51, stable_tags=_git_stable_tags(commit_c)
                    ),
                    "v1.0.2-nightly.51",
                )

    def test_git_stable_tags_fail_fast_on_lookup_errors(self):
        for error in (
            subprocess.CalledProcessError(1, ["git", "tag"]),
            OSError("git unavailable"),
        ):
            with self.subTest(error=type(error).__name__), patch(
                "tools.package.subprocess.check_output", side_effect=error
            ):
                with self.assertRaises(RuntimeError):
                    _git_stable_tags()

    def test_git_stable_tags_empty_output_returns_empty_list(self):
        with patch("tools.package.subprocess.check_output", return_value=""):
            self.assertEqual(_git_stable_tags(), [])

    def test_packaged_addon_resolves_all_relative_imports(self):
        def _target_names(target):
            if isinstance(target, ast.Name):
                return {target.id}
            if isinstance(target, (ast.Tuple, ast.List)):
                out = set()
                for elt in target.elts:
                    out.update(_target_names(elt))
                return out
            if isinstance(target, ast.Starred):
                return _target_names(target.value)
            return set()

        def _top_level_names(stmts):
            defined = set()
            for stmt in stmts:
                if isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        defined.update(_target_names(target))
                elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
                    defined.update(_target_names(stmt.target))
                elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    defined.add(stmt.name)
                elif isinstance(stmt, ast.Import):
                    for alias in stmt.names:
                        defined.add(alias.asname or alias.name.split(".")[0])
                elif isinstance(stmt, ast.ImportFrom):
                    for alias in stmt.names:
                        if alias.name != "*":
                            defined.add(alias.asname or alias.name)
                elif isinstance(stmt, (ast.If, ast.While)):
                    defined.update(_top_level_names(stmt.body))
                    defined.update(_top_level_names(stmt.orelse))
                elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                    defined.update(_target_names(stmt.target))
                    defined.update(_top_level_names(stmt.body))
                    defined.update(_top_level_names(stmt.orelse))
                elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                    for item in stmt.items:
                        if item.optional_vars is not None:
                            defined.update(_target_names(item.optional_vars))
                    defined.update(_top_level_names(stmt.body))
                elif isinstance(stmt, ast.Try) or (
                    hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar)
                ):
                    defined.update(_top_level_names(stmt.body))
                    for handler in stmt.handlers:
                        if handler.name:
                            defined.add(handler.name)
                        defined.update(_top_level_names(handler.body))
                    defined.update(_top_level_names(stmt.orelse))
                    defined.update(_top_level_names(stmt.finalbody))
            return defined

        package_path = build("v1.0.1-nightly.99", self.base)
        with ZipFile(package_path) as archive:
            names = set(archive.namelist())
            self.assertIn("form_date_dialog.py", names)
            self.assertIn("form_search_box.py", names)

            init_exports = {}
            missing = []
            for name in sorted(names):
                if not name.endswith(".py"):
                    continue
                tree = ast.parse(archive.read(name).decode("utf-8"), filename=name)
                parts = Path(name).parts[:-1]
                for node in ast.walk(tree):
                    if not isinstance(node, ast.ImportFrom) or node.level == 0:
                        continue
                    up = node.level - 1
                    if up > len(parts):
                        missing.append(f"{name}: relative import escapes package")
                        continue
                    base_parts = parts[: len(parts) - up]
                    if node.module:
                        target_parts = base_parts + tuple(node.module.split("."))
                        candidates = [
                            "/".join(target_parts) + ".py",
                            "/".join(target_parts + ("__init__.py",)),
                        ]
                        if not any(c in names for c in candidates):
                            missing.append(f"{name}: unresolved from {'.' * node.level}{node.module}")
                    else:
                        for alias in node.names:
                            if alias.name == "*":
                                continue
                            target_parts = base_parts + (alias.name,)
                            candidates = [
                                "/".join(target_parts) + ".py",
                                "/".join(target_parts + ("__init__.py",)),
                            ]
                            if not any(c in names for c in candidates):
                                # Could be an attribute defined/imported at top level in __init__.py
                                init_name = "/".join(base_parts + ("__init__.py",))
                                if init_name not in names:
                                    missing.append(f"{name}: unresolved from {'.' * node.level} import {alias.name}")
                                    continue
                                if init_name not in init_exports:
                                    init_tree = ast.parse(
                                        archive.read(init_name).decode("utf-8"),
                                        filename=init_name,
                                    )
                                    init_exports[init_name] = _top_level_names(init_tree.body)
                                if alias.name not in init_exports[init_name]:
                                    missing.append(f"{name}: unresolved from {'.' * node.level} import {alias.name}")
            self.assertEqual(missing, [], f"Broken relative imports in packaged add-on: {missing}")

    def test_unpack_rejects_missing_ui_forms(self):
        package_path = build("v1.0.1-nightly.99", self.base)
        for omit in ("form_date_dialog.py", "form_search_box.py"):
            buf = io.BytesIO()
            with ZipFile(package_path) as src_zip, ZipFile(buf, "w") as dst_zip:
                for entry in src_zip.infolist():
                    if entry.filename != omit:
                        dst_zip.writestr(entry, src_zip.read(entry))
            with self.subTest(omit=omit), TemporaryDirectory() as dest:
                with self.assertRaises(ValueError):
                    u.unpack(buf.getvalue(), Path(dest), "v1.0.1-nightly.99")

    def test_stable_candidate_handles_404_when_no_stable_release_exists(self):
        err_404 = HTTPError(u.API + "/latest", 404, "Not Found", hdrs=None, fp=io.BytesIO())
        try:
            with patch.object(u, "fetch", side_effect=err_404):
                self.assertIsNone(u.candidate("stable", "v1.0.0"))
        finally:
            err_404.close()
        err_500 = HTTPError(u.API + "/latest", 500, "Server Error", hdrs=None, fp=io.BytesIO())
        try:
            with patch.object(u, "fetch", side_effect=err_500):
                with self.assertRaises(HTTPError):
                    u.candidate("stable", "v1.0.0")
        finally:
            err_500.close()
