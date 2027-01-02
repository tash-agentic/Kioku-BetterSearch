"""Config dialog helpers, defaults, schema, and mocked Qt dialog coverage."""

import ast
import copy
import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "src"


class _Signal:
    def __init__(self):
        self._slots = []

    def connect(self, slot):
        self._slots.append(slot)

    def emit(self, *args):
        for slot in list(self._slots):
            slot(*args)


class _Widget:
    def __init__(self, parent=None):
        self._parent = parent
        self._enabled = True
        self._stylesheet = ""

    def setEnabled(self, enabled):
        self._enabled = bool(enabled)

    def isEnabled(self):
        return self._enabled

    def setStyleSheet(self, stylesheet):
        self._stylesheet = stylesheet

    def styleSheet(self):
        return self._stylesheet


class _QDialog(_Widget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._title = ""
        self._min_width = 0
        self._accepted = False

    def setWindowTitle(self, title):
        self._title = title

    def setMinimumWidth(self, width):
        self._min_width = width

    def accept(self):
        self._accepted = True

    def reject(self):
        self._accepted = False

    def exec(self):
        return self._accepted


class _QVBoxLayout:
    def __init__(self, parent=None):
        self.widgets = []
        self._parent = parent
        self._spacing = None

    def setSpacing(self, spacing):
        self._spacing = spacing

    def addWidget(self, widget):
        self.widgets.append(widget)

    def addLayout(self, layout):
        self.widgets.append(layout)

    def addStretch(self, _factor=0):
        return None


class _QTabWidget(_Widget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._tabs = []

    def addTab(self, widget, title):
        self._tabs.append((widget, title))

    def count(self):
        return len(self._tabs)

    def tabText(self, index):
        return self._tabs[index][1]

    def widget(self, index):
        return self._tabs[index][0]


class _QComboBox(_Widget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []
        self._index = -1

    def addItem(self, label, data=None):
        self._items.append((label, data))
        if self._index < 0:
            self._index = 0

    def findData(self, data):
        for index, (_label, item_data) in enumerate(self._items):
            if item_data == data:
                return index
        return -1

    def setCurrentIndex(self, index):
        self._index = index

    def currentIndex(self):
        return self._index

    def currentData(self):
        if 0 <= self._index < len(self._items):
            return self._items[self._index][1]
        return None

    def currentText(self):
        if 0 <= self._index < len(self._items):
            return self._items[self._index][0]
        return ""

    def itemText(self, index):
        return self._items[index][0]

    def itemData(self, index):
        return self._items[index][1]

    def count(self):
        return len(self._items)


class _QCheckBox(_Widget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._text = text
        self._checked = False

    def setChecked(self, checked):
        self._checked = bool(checked)

    def isChecked(self):
        return self._checked

    def text(self):
        return self._text


class _QLabel(_Widget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._text = text
        self._wrap = False
        self._flags = None

    def setWordWrap(self, wrap):
        self._wrap = wrap

    def setTextInteractionFlags(self, flags):
        self._flags = flags

    def text(self):
        return self._text


class _QFormLayout:
    def __init__(self, parent=None):
        self.rows = []
        self._parent = parent

    def addRow(self, label, widget):
        self.rows.append((label, widget))


class _QGroupBox(_Widget):
    def __init__(self, title="", parent=None):
        super().__init__(parent)
        self._title = title


class _QPushButton(_Widget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._text = text
        self.clicked = _Signal()
        self._auto_default = True

    def setAutoDefault(self, enabled):
        self._auto_default = enabled

    def setText(self, text):
        self._text = text

    def text(self):
        return self._text


class _StandardButton:
    Ok = 1
    Cancel = 2


class _ButtonRole:
    ActionRole = 3


class _QDialogButtonBox(_Widget):
    StandardButton = _StandardButton
    ButtonRole = _ButtonRole

    def __init__(self, buttons=0, parent=None):
        super().__init__(parent)
        self._buttons = {}
        self.accepted = _Signal()
        self.rejected = _Signal()
        if buttons & _StandardButton.Ok:
            self._buttons[_StandardButton.Ok] = _QPushButton("OK")
        if buttons & _StandardButton.Cancel:
            self._buttons[_StandardButton.Cancel] = _QPushButton("Cancel")

    def button(self, which):
        return self._buttons.get(which)

    def addButton(self, button, _role):
        self._buttons[id(button)] = button


class _Qt:
    class TextInteractionFlag:
        TextSelectableByMouse = 1


def _install_mock_qt():
    aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
    qt = types.ModuleType("aqt.qt")
    qt.QCheckBox = _QCheckBox
    qt.QComboBox = _QComboBox
    qt.QDialog = _QDialog
    qt.QDialogButtonBox = _QDialogButtonBox
    qt.QFormLayout = _QFormLayout
    qt.QGroupBox = _QGroupBox
    qt.QLabel = _QLabel
    qt.QPushButton = _QPushButton
    qt.Qt = _Qt
    qt.QTabWidget = _QTabWidget
    qt.QVBoxLayout = _QVBoxLayout
    qt.QWidget = _Widget
    sys.modules["aqt"] = aqt
    sys.modules["aqt.qt"] = qt
    aqt.qt = qt
    return qt


def _try_real_qt():
    for package, widgets_name, core_name in (
        ("PyQt6", "PyQt6.QtWidgets", "PyQt6.QtCore"),
        ("PySide6", "PySide6.QtWidgets", "PySide6.QtCore"),
    ):
        try:
            widgets = importlib.import_module(widgets_name)
            core = importlib.import_module(core_name)
        except ImportError:
            continue
        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        qt = types.ModuleType("aqt.qt")
        for name in (
            "QCheckBox",
            "QComboBox",
            "QDialog",
            "QDialogButtonBox",
            "QFormLayout",
            "QGroupBox",
            "QLabel",
            "QPushButton",
            "QTabWidget",
            "QVBoxLayout",
            "QWidget",
        ):
            setattr(qt, name, getattr(widgets, name))
        qt.Qt = core.Qt
        sys.modules["aqt"] = aqt
        sys.modules["aqt.qt"] = qt
        aqt.qt = qt
        app = widgets.QApplication.instance() or widgets.QApplication([])
        return package, app
    return None, None


_QT_BACKEND, _QT_APP = _try_real_qt()
if _QT_BACKEND is None:
    _install_mock_qt()
    _QT_BACKEND = "mock"

from src import config_dialog as dialog_mod  # noqa: E402


class ConfigDefaultsTests(unittest.TestCase):
    def test_default_config_uses_stable_and_auto_update(self):
        config = json.loads((SOURCE / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["updates"]["update_channel"], "stable")
        self.assertIs(config["updates"]["auto_update"], True)

    def test_schema_channel_enum_and_default(self):
        schema = json.loads((SOURCE / "config.schema.json").read_text(encoding="utf-8"))
        channel = schema["properties"]["updates"]["properties"]["update_channel"]
        self.assertEqual(channel["enum"], ["stable", "nightly"])
        self.assertEqual(channel["default"], "stable")

    def test_recommendation_mentions_stable_for_regular_users(self):
        text = dialog_mod.UPDATE_CHANNEL_RECOMMENDATION
        self.assertIn("Stable", text)
        self.assertRegex(text, r"(?i)regular users should stay on")


class SettingsHelperTests(unittest.TestCase):
    def test_normalize_update_channel(self):
        self.assertEqual(dialog_mod.normalize_update_channel("stable"), "stable")
        self.assertEqual(dialog_mod.normalize_update_channel("nightly"), "nightly")
        self.assertEqual(dialog_mod.normalize_update_channel("Nightly"), "nightly")
        self.assertEqual(dialog_mod.normalize_update_channel("dev"), "nightly")
        self.assertEqual(dialog_mod.normalize_update_channel(" DEV "), "nightly")
        for value in (None, "", "beta", 1, True, ["nightly"]):
            with self.subTest(value=value):
                self.assertEqual(dialog_mod.normalize_update_channel(value), "stable")

    def test_extract_general_settings_defaults_and_reads_values(self):
        defaults = {"update_channel": "stable", "auto_update": True}
        for config in (
            None,
            {},
            {"updates": None},
            {"updates": "broken"},
            {"updates": {"update_channel": 1, "auto_update": "no"}},
            {"updates": {"update_channel": None, "auto_update": 0}},
        ):
            with self.subTest(config=config):
                self.assertEqual(dialog_mod.extract_general_settings(config), defaults)
        self.assertEqual(
            dialog_mod.extract_general_settings(
                {"updates": {"update_channel": "nightly", "auto_update": False}}
            ),
            {"update_channel": "nightly", "auto_update": False},
        )
        self.assertEqual(
            dialog_mod.extract_general_settings({"updates": {"update_channel": "dev"}}),
            {"update_channel": "nightly", "auto_update": True},
        )

    def test_apply_general_settings_preserves_unrelated_keys(self):
        original = {
            "updates": {
                "update_channel": "stable",
                "auto_update": True,
                "kept": "yes",
            },
            "misc": {"mobile mode": "auto"},
            "browser shortcuts": {"shortcut": "Alt+t,s"},
        }
        snapshot = copy.deepcopy(original)
        updated = dialog_mod.apply_general_settings(original, "Nightly", False)
        self.assertEqual(original, snapshot)
        self.assertIsNot(updated, original)
        self.assertEqual(updated["updates"]["update_channel"], "nightly")
        self.assertIs(updated["updates"]["auto_update"], False)
        self.assertEqual(updated["updates"]["kept"], "yes")
        self.assertEqual(updated["misc"], original["misc"])
        self.assertEqual(updated["browser shortcuts"], original["browser shortcuts"])
        replaced = dialog_mod.apply_general_settings({"updates": "broken", "misc": {}}, "dev", 1)
        self.assertEqual(replaced["updates"]["update_channel"], "nightly")
        self.assertIs(replaced["updates"]["auto_update"], True)
        self.assertEqual(replaced["misc"], {})
        empty = dialog_mod.apply_general_settings(None, "nope", False)
        self.assertEqual(
            empty,
            {"updates": {"update_channel": "stable", "auto_update": False}},
        )


class ConfigDialogUiTests(unittest.TestCase):
    def test_dialog_builds_general_tab_and_channel_controls(self):
        self.assertTrue(dialog_mod._QT_AVAILABLE)
        dialog = dialog_mod.BetterSearchConfigDialog(
            config={"updates": {"update_channel": "stable", "auto_update": True}}
        )
        self.assertIsInstance(dialog.tabs, dialog_mod.QTabWidget)
        self.assertGreaterEqual(dialog.tabs.count(), 1)
        self.assertEqual(dialog.tabs.tabText(0), "General")
        self.assertTrue(callable(dialog.add_settings_tab))
        extra = dialog_mod.QWidget()
        dialog.add_settings_tab("Search", extra)
        self.assertEqual(dialog.tabs.tabText(dialog.tabs.count() - 1), "Search")
        labels = [
            dialog.update_channel_combo.itemText(index)
            for index in range(dialog.update_channel_combo.count())
        ]
        values = [
            dialog.update_channel_combo.itemData(index)
            for index in range(dialog.update_channel_combo.count())
        ]
        self.assertEqual(labels, ["Stable", "Nightly"])
        self.assertEqual(values, ["stable", "nightly"])
        self.assertEqual(dialog.update_channel_combo.currentData(), "stable")
        self.assertEqual(dialog.update_channel_combo.currentText(), "Stable")
        self.assertTrue(dialog.auto_update_checkbox.isChecked())
        self.assertEqual(dialog.auto_update_checkbox.text(), "Automatic updates on startup")
        self.assertEqual(dialog.update_channel_note.text(), dialog_mod.UPDATE_CHANNEL_RECOMMENDATION)
        self.assertIn("Stable", dialog.update_channel_note.text())
        self.assertIn("gray", dialog.update_channel_note.styleSheet())
        expected_version = (SOURCE / "version.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(dialog.version_label.text(), f"Installed version: {expected_version}")
        self.assertEqual(dialog.update_channel_label.text(), "Update Channel")
        self.assertEqual(dialog.check_updates_button.text(), "Check for Updates Now")
        self.assertFalse(dialog.check_updates_button.isEnabled())
        auto_default = (
            dialog.check_updates_button.autoDefault()
            if hasattr(dialog.check_updates_button, "autoDefault")
            else dialog.check_updates_button._auto_default
        )
        self.assertFalse(auto_default)

    def test_read_installed_version_from_version_txt_and_manifest_fallback(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(dialog_mod.read_installed_version(root), "unknown")

            (root / "manifest.json").write_text(
                json.dumps({"version": "1.2.3"}), encoding="utf-8"
            )
            self.assertEqual(dialog_mod.read_installed_version(root), "1.2.3")

            (root / "version.txt").write_text("1.1.0-nightly.8\n", encoding="utf-8")
            self.assertEqual(dialog_mod.read_installed_version(root), "1.1.0-nightly.8")

            (root / "version.txt").write_text("v1.1.0-nightly.9\n", encoding="utf-8")
            self.assertEqual(dialog_mod.read_installed_version(root), "1.1.0-nightly.9")

            (root / "version.txt").write_bytes(b"\xff\xfe")
            self.assertEqual(dialog_mod.read_installed_version(root), "1.2.3")

            (root / "version.txt").write_text("   \n", encoding="utf-8")
            self.assertEqual(dialog_mod.read_installed_version(root), "1.2.3")

            (root / "manifest.json").write_text("{broken json", encoding="utf-8")
            self.assertEqual(dialog_mod.read_installed_version(root), "unknown")

    def test_dialog_displays_explicit_installed_version(self):
        dialog = dialog_mod.BetterSearchConfigDialog(
            config={"updates": {"update_channel": "nightly", "auto_update": True}},
            installed_version="v1.1.0-nightly.8",
        )
        self.assertEqual(dialog.version_label.text(), "Installed version: 1.1.0-nightly.8")

    def test_check_updates_button_uses_selected_channel_and_restores_state(self):
        captured = []

        def on_check(channel, on_complete):
            captured.append((channel, on_complete))

        dialog = dialog_mod.BetterSearchConfigDialog(
            config={"updates": {"update_channel": "stable", "auto_update": True}},
            on_check_updates=on_check,
        )
        self.assertTrue(dialog.check_updates_button.isEnabled())
        # Switch channel without clicking Save yet; button should check the selected channel.
        dialog.update_channel_combo.setCurrentIndex(
            dialog.update_channel_combo.findData("nightly")
        )
        dialog.check_updates_button.clicked.emit()
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0], "nightly")
        self.assertFalse(dialog.check_updates_button.isEnabled())
        self.assertEqual(dialog.check_updates_button.text(), "Checking for Updates...")

        captured[0][1]()
        self.assertTrue(dialog.check_updates_button.isEnabled())
        self.assertEqual(dialog.check_updates_button.text(), "Check for Updates Now")

    def test_check_updates_button_restores_on_error_and_ignores_deleted_widget(self):
        def failing_check(_channel, _on_complete):
            raise ValueError("boom")

        dialog = dialog_mod.BetterSearchConfigDialog(
            config={"updates": {"update_channel": "stable", "auto_update": True}},
            on_check_updates=failing_check,
        )
        with self.assertRaises(ValueError):
            dialog._check_for_updates()
        self.assertTrue(dialog.check_updates_button.isEnabled())
        self.assertEqual(dialog.check_updates_button.text(), "Check for Updates Now")

        callbacks = []
        dialog2 = dialog_mod.BetterSearchConfigDialog(
            config={"updates": {"update_channel": "stable", "auto_update": True}},
            on_check_updates=lambda _channel, done: callbacks.append(done),
        )
        dialog2._check_for_updates()
        deleted_button = Mock()
        deleted_button.setText.side_effect = RuntimeError("wrapped C/C++ object deleted")
        with patch.object(dialog2, "check_updates_button", deleted_button):
            callbacks[0]()

    def test_dialog_loads_nightly_settings(self):
        dialog = dialog_mod.BetterSearchConfigDialog(
            config={"updates": {"update_channel": "dev", "auto_update": False}}
        )
        self.assertEqual(dialog.update_channel_combo.currentData(), "nightly")
        self.assertFalse(dialog.auto_update_checkbox.isChecked())
        dialog.update_channel_combo.setCurrentIndex(
            dialog.update_channel_combo.findData("stable")
        )
        dialog.auto_update_checkbox.setChecked(True)
        self.assertEqual(
            dialog.updated_config()["updates"],
            {"update_channel": "stable", "auto_update": True},
        )

    def test_open_config_dialog_writes_only_on_accept(self):
        manager = Mock()
        current = {
            "updates": {"update_channel": "stable", "auto_update": True},
            "misc": {"mobile mode": "auto"},
        }
        manager.getConfig.return_value = current

        with patch.object(dialog_mod.BetterSearchConfigDialog, "exec", return_value=False):
            dialog_mod.open_config_dialog(
                addon_manager=manager, module_name="kioku_bettersearch"
            )
        manager.writeConfig.assert_not_called()

        def accept_after_nightly(self):
            self.update_channel_combo.setCurrentIndex(
                self.update_channel_combo.findData("nightly")
            )
            self.auto_update_checkbox.setChecked(False)
            return True

        with patch.object(dialog_mod.BetterSearchConfigDialog, "exec", accept_after_nightly):
            dialog_mod.open_config_dialog(
                addon_manager=manager, module_name="kioku_bettersearch"
            )
        manager.writeConfig.assert_called_once()
        written = manager.writeConfig.call_args.args[1]
        self.assertEqual(written["updates"]["update_channel"], "nightly")
        self.assertIs(written["updates"]["auto_update"], False)
        self.assertEqual(written["misc"], {"mobile mode": "auto"})
        self.assertEqual(current["updates"]["update_channel"], "stable")

    def _select_nightly_and_disable_auto_update(self, dialog):
        dialog.update_channel_combo.setCurrentIndex(
            dialog.update_channel_combo.findData("nightly")
        )
        dialog.auto_update_checkbox.setChecked(False)

    def test_advanced_cancel_preserves_unsaved_general_edits(self):
        stored = {
            "updates": {"update_channel": "stable", "auto_update": True},
            "misc": {"mobile mode": "auto"},
        }
        dialog = dialog_mod.BetterSearchConfigDialog(
            config=copy.deepcopy(stored),
            on_advanced=lambda: None,
            reload_config=lambda: copy.deepcopy(stored),
        )
        self._select_nightly_and_disable_auto_update(dialog)
        dialog._open_advanced()
        self.assertEqual(dialog.update_channel_combo.currentData(), "nightly")
        self.assertFalse(dialog.auto_update_checkbox.isChecked())

    def test_advanced_unrelated_save_preserves_general_edits_and_writes_both(self):
        manager = Mock()
        stored = {
            "updates": {"update_channel": "stable", "auto_update": True},
            "misc": {"mobile mode": "auto"},
        }
        manager.getConfig.side_effect = lambda _name: copy.deepcopy(stored)

        def save_unrelated_key():
            stored["misc"]["mobile mode"] = "on"

        def accept_after_advanced(dialog):
            self._select_nightly_and_disable_auto_update(dialog)
            dialog._open_advanced()
            self.assertEqual(dialog.update_channel_combo.currentData(), "nightly")
            self.assertFalse(dialog.auto_update_checkbox.isChecked())
            return True

        with patch.object(dialog_mod.BetterSearchConfigDialog, "exec", accept_after_advanced):
            dialog_mod.open_config_dialog(
                addon_manager=manager,
                module_name="kioku_bettersearch",
                on_advanced=save_unrelated_key,
            )
        manager.writeConfig.assert_called_once()
        written = manager.writeConfig.call_args.args[1]
        self.assertEqual(written["updates"]["update_channel"], "nightly")
        self.assertIs(written["updates"]["auto_update"], False)
        self.assertEqual(written["misc"]["mobile mode"], "on")

    def test_advanced_update_changes_reflect_in_general(self):
        stored = {
            "updates": {"update_channel": "stable", "auto_update": True},
        }

        def reload_config():
            return copy.deepcopy(stored)

        def change_channel():
            stored["updates"]["update_channel"] = "nightly"

        dialog = dialog_mod.BetterSearchConfigDialog(
            config=reload_config(),
            on_advanced=change_channel,
            reload_config=reload_config,
        )
        dialog._open_advanced()
        self.assertEqual(dialog.update_channel_combo.currentData(), "nightly")
        self.assertTrue(dialog.auto_update_checkbox.isChecked())

        def change_auto_update():
            stored["updates"]["auto_update"] = False

        dialog._on_advanced = change_auto_update
        dialog._open_advanced()
        self.assertEqual(dialog.update_channel_combo.currentData(), "nightly")
        self.assertFalse(dialog.auto_update_checkbox.isChecked())


class AdvancedSettingsNormalizationTests(unittest.TestCase):
    def test_on_advanced_settings_normalizes_legacy_dev_before_helper(self):
        mw = Mock()
        stored = {
            "updates": {"update_channel": "dev", "auto_update": True},
            "misc": {"config dialog style": "CollapsibleSections", "mobile mode": "auto"},
        }
        snapshot = copy.deepcopy(stored)
        mw.addonManager.getConfig.return_value = stored
        helper = Mock()
        order = []

        def write_config(_module, conf):
            order.append(("write", copy.deepcopy(conf)))

        def gui_config_helper(**_kwargs):
            order.append(("helper",))

        mw.addonManager.writeConfig.side_effect = write_config
        helper.side_effect = gui_config_helper

        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        previous_mw = getattr(aqt, "mw", None)
        had_mw = hasattr(aqt, "mw")
        aqt.mw = mw
        sys.modules["aqt"] = aqt
        gui_pkg = types.ModuleType("src.gui_config_dialog")
        gui_pkg.gui_config_helper = helper
        try:
            with patch.dict(sys.modules, {"src.gui_config_dialog": gui_pkg}):
                sys.modules.pop("src.config", None)
                config_mod = importlib.import_module("src.config")
                config_mod.on_advanced_settings()
        finally:
            if had_mw:
                aqt.mw = previous_mw
            elif hasattr(aqt, "mw"):
                delattr(aqt, "mw")

        self.assertEqual(stored, snapshot)
        self.assertEqual([step[0] for step in order], ["write", "helper"])
        written = order[0][1]
        self.assertEqual(written["updates"]["update_channel"], "nightly")
        self.assertIs(written["updates"]["auto_update"], True)
        self.assertEqual(written["misc"], snapshot["misc"])
        helper.assert_called_once()

    def test_on_settings_wires_check_updates_to_updater(self):
        mw = Mock()
        aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
        previous_mw = getattr(aqt, "mw", None)
        had_mw = hasattr(aqt, "mw")
        aqt.mw = mw
        sys.modules["aqt"] = aqt
        gui_pkg = types.ModuleType("src.gui_config_dialog")
        gui_pkg.gui_config_helper = Mock()
        try:
            with patch.dict(sys.modules, {"src.gui_config_dialog": gui_pkg}):
                sys.modules.pop("src.config", None)
                config_mod = importlib.import_module("src.config")
                with patch.object(config_mod, "open_config_dialog") as open_dialog, patch.object(
                    config_mod.updater, "launch_check"
                ) as launch_check:
                    config_mod.on_settings()
                    open_dialog.assert_called_once()
                    callback = open_dialog.call_args.kwargs["on_check_updates"]
                    done = Mock()
                    callback("nightly", done)
                    launch_check.assert_called_once_with(
                        mw, channel="nightly", manual=True, on_complete=done
                    )
        finally:
            if had_mw:
                aqt.mw = previous_mw
            elif hasattr(aqt, "mw"):
                delattr(aqt, "mw")


class ConfigRegistrationTests(unittest.TestCase):
    def test_config_py_registers_set_config_action_unconditionally(self):
        tree = ast.parse((SOURCE / "config.py").read_text(encoding="utf-8"))

        def _is_set_config_action(call):
            func = call.func
            return isinstance(func, ast.Attribute) and func.attr == "setConfigAction"

        module_level = [
            node.value
            for node in tree.body
            if isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and _is_set_config_action(node.value)
        ]
        nested = []
        for node in tree.body:
            if isinstance(node, (ast.If, ast.Try, ast.With, ast.FunctionDef, ast.AsyncFunctionDef)):
                nested.extend(
                    child
                    for child in ast.walk(node)
                    if isinstance(child, ast.Call) and _is_set_config_action(child)
                )
        self.assertEqual(len(module_level), 1)
        self.assertEqual(nested, [])
        register = module_level[0]
        self.assertEqual(len(register.args), 2)
        self.assertIsInstance(register.args[1], ast.Name)
        self.assertEqual(register.args[1].id, "on_settings")


_GUI_QT_NAMES = (
    "QAbstractAnimation",
    "QCursor",
    "QDoubleSpinBox",
    "QFontMetrics",
    "QFrame",
    "QGridLayout",
    "QHBoxLayout",
    "QKeySequenceEdit",
    "QLineEdit",
    "QMenu",
    "QParallelAnimationGroup",
    "QPropertyAnimation",
    "QScrollArea",
    "QSize",
    "QSizePolicy",
    "QSpacerItem",
    "QSpinBox",
    "QTextBrowser",
    "QTextEdit",
    "QToolButton",
)


def _ensure_gui_config_dialog_importable():
    try:
        importlib.import_module("markdown")
        importlib.import_module("markdown.extensions.md_in_html")
    except ImportError:
        markdown = types.ModuleType("markdown")
        extensions = types.ModuleType("markdown.extensions")
        md_in_html = types.ModuleType("markdown.extensions.md_in_html")
        markdown.extensions = extensions
        extensions.md_in_html = md_in_html
        sys.modules["markdown"] = markdown
        sys.modules["markdown.extensions"] = extensions
        sys.modules["markdown.extensions.md_in_html"] = md_in_html

    aqt = sys.modules.get("aqt") or types.ModuleType("aqt")
    sys.modules["aqt"] = aqt
    qt = sys.modules.get("aqt.qt")
    if qt is None:
        _install_mock_qt()
        qt = sys.modules["aqt.qt"]
    dummy = type("DummyQt", (), {})
    for name in _GUI_QT_NAMES:
        if not hasattr(qt, name):
            setattr(qt, name, dummy)
    if not hasattr(qt, "Qt"):
        qt.Qt = _Qt
    aqt.qt = qt

    if "aqt.theme" not in sys.modules:
        theme = types.ModuleType("aqt.theme")
        theme.theme_manager = Mock()
        sys.modules["aqt.theme"] = theme
        aqt.theme = theme
    if "aqt.utils" not in sys.modules:
        utils = types.ModuleType("aqt.utils")
        for name in (
            "askUser",
            "getFile",
            "getSaveFile",
            "openLink",
            "restoreGeom",
            "saveGeom",
            "showInfo",
            "showText",
            "tooltip",
        ):
            setattr(utils, name, Mock())
        sys.modules["aqt.utils"] = utils
        aqt.utils = utils
    elif not hasattr(sys.modules["aqt.utils"], "openLink"):
        sys.modules["aqt.utils"].openLink = Mock()
    if "aqt.webview" not in sys.modules:
        webview = types.ModuleType("aqt.webview")
        webview.AnkiWebView = dummy
        webview.AnkiWebViewKind = dummy
        sys.modules["aqt.webview"] = webview
        aqt.webview = webview
    if not hasattr(aqt, "mw"):
        aqt.mw = Mock()


class RemovedGuiWindowFlagTests(unittest.TestCase):
    def test_gui_config_window_flag_absent_from_defaults_and_schema(self):
        flag = "use gui config window instead of built-in dialog"
        config_text = (SOURCE / "config.json").read_text(encoding="utf-8")
        schema_text = (SOURCE / "config.schema.json").read_text(encoding="utf-8")
        self.assertNotIn(flag, config_text)
        self.assertNotIn(flag, schema_text)

    def test_on_advanced_settings_passes_empty_import_setting_text(self):
        tree = ast.parse((SOURCE / "config.py").read_text(encoding="utf-8"))
        func = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "on_advanced_settings"
        )
        calls = [
            node
            for node in ast.walk(func)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "gui_config_helper"
        ]
        self.assertEqual(len(calls), 1)
        keywords = {keyword.arg: keyword.value for keyword in calls[0].keywords}
        self.assertIn("import_setting_text", keywords)
        value = keywords["import_setting_text"]
        self.assertIsInstance(value, ast.Constant)
        self.assertEqual(value.value, "")


class ImportActionTests(unittest.TestCase):
    """The Import menu entry of Advanced Settings, from the chosen file to the saved result."""

    def setUp(self):
        _ensure_gui_config_dialog_importable()
        self.module = importlib.import_module("src.gui_config_dialog.gui_config_dialog")
        self.defaults = json.loads((SOURCE / "config.json").read_text(encoding="utf-8"))
        self.schema = json.loads((SOURCE / "config.schema.json").read_text(encoding="utf-8"))
        self.current = copy.deepcopy(self.defaults)
        self.current["updates"] = {"auto_update": False, "update_channel": "nightly"}

    def run_import(self, content):
        dialog = types.SimpleNamespace(
            addon_name="Kioku BetterSearch",
            dialog_dict_with_widgets={},
            gui_values__check_and_to_new_conf=Mock(return_value=copy.deepcopy(self.current)),
            default_conf=copy.deepcopy(self.defaults),
            schema=self.schema,
            accept=Mock(),
        )
        with patch.object(
            self.module, "gui_select_json_file_and_return_content", return_value=content
        ), patch.object(self.module, "showInfo") as show_info:
            self.module.ConfDialog.on_import(dialog)
        return dialog, show_info

    def test_invalid_empty_or_unrelated_files_save_nothing(self):
        for content in ({"misc": "oops"}, {}, [], "text", {"something": {"else": 1}},
                        {"updates": {"update_channel": "beta"}}):
            with self.subTest(content=content):
                dialog, show_info = self.run_import(content)
                dialog.accept.assert_not_called()
                self.assertFalse(hasattr(dialog, "new_conf"))
                self.assertFalse(hasattr(dialog, "_imported_config"))
                show_info.assert_called_once()
                self.assertIn("Nothing was imported", show_info.call_args.args[0])

    def test_cancelled_file_selection_changes_nothing(self):
        dialog, show_info = self.run_import(None)
        dialog.accept.assert_not_called()
        show_info.assert_not_called()
        self.assertFalse(hasattr(dialog, "new_conf"))

    def test_partial_import_keeps_other_current_settings(self):
        dialog, show_info = self.run_import({"misc": {"mobile mode": "on"}})
        dialog.accept.assert_called_once_with()
        show_info.assert_not_called()
        expected = copy.deepcopy(self.current)
        expected["misc"]["mobile mode"] = "on"
        self.assertEqual(dialog.new_conf, expected)

    def test_invalid_field_on_screen_stops_the_import(self):
        dialog = types.SimpleNamespace(
            dialog_dict_with_widgets={}, gui_values__check_and_to_new_conf=Mock(return_value=None)
        )
        with patch.object(self.module, "gui_select_json_file_and_return_content") as select:
            self.module.ConfDialog.on_import(dialog)
        select.assert_not_called()

    def test_dialog_rejects_edited_values_that_could_not_be_imported(self):
        def read(value):
            widgets = {"replacements": {"is_section": False, "widget": Mock(), "default_value": {}}}
            with patch.object(self.module, "get_value", return_value=(True, value)):
                return self.module.ConfDialog.gui_values__check_and_to_new_conf(Mock(), widgets)

        self.assertEqual(read({"a": "b"}), {"replacements": {"a": "b"}})
        for value in ({"a": 1}, [], "text"):
            with self.subTest(value=value):
                self.assertIsNone(read(value))

    def test_unknown_entries_are_reported_and_the_rest_is_imported(self):
        dialog, show_info = self.run_import({"misc": {"mobile mode": "on", "old": 1}, "gone": 2})
        dialog.accept.assert_called_once_with()
        self.assertNotIn("old", dialog.new_conf["misc"])
        self.assertNotIn("gone", dialog.new_conf)
        message = show_info.call_args.args[0]
        self.assertIn("misc > old", message)
        self.assertIn("gone", message)

    def test_file_containing_null_is_reported(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text("null", encoding="utf-8")
            with patch.object(self.module, "getFile", return_value=str(path)), patch.object(
                self.module, "showInfo"
            ) as show_info:
                self.assertIsNone(
                    self.module.gui_select_json_file_and_return_content(None, "Import")
                )
            show_info.assert_called_once()


class StartupMigrationTests(unittest.TestCase):
    def setUp(self):
        _ensure_gui_config_dialog_importable()
        self.module = importlib.import_module("src.config_update")
        self.defaults = json.loads((SOURCE / "config.json").read_text(encoding="utf-8"))

    def migrate(self, conf):
        mw = Mock()
        mw.addonManager.getConfig.return_value = conf
        with patch.object(self.module, "mw", mw), patch.object(self.module, "showInfo"):
            self.module.maybe_update_config()
        if not mw.addonManager.writeConfig.called:
            return None
        mw.addonManager.writeConfig.assert_called_once()
        return mw.addonManager.writeConfig.call_args.args[1]

    def test_valid_settings_are_not_rewritten(self):
        self.assertIsNone(self.migrate(copy.deepcopy(self.defaults)))

    def test_removed_switch_and_old_channel_name_are_migrated(self):
        conf = copy.deepcopy(self.defaults)
        conf["misc"]["use gui config window instead of built-in dialog"] = True
        conf["updates"]["update_channel"] = "dev"
        expected = copy.deepcopy(self.defaults)
        expected["updates"]["update_channel"] = "nightly"
        self.assertEqual(self.migrate(conf), expected)

    def test_malformed_values_do_not_reset_other_settings(self):
        for broken in ({"misc": "oops"}, {"stray": 1}, {"misc": None}):
            with self.subTest(broken=broken):
                conf = copy.deepcopy(self.defaults)
                conf["updates"] = {"auto_update": False, "update_channel": "nightly"}
                conf["browser shortcuts"]["Multiline Dialog: shortcut: open window"] = "Alt+x"
                expected = copy.deepcopy(conf)
                conf.update(broken)
                written = self.migrate(conf)
                result = conf if written is None else written
                for group in ("updates", "browser shortcuts", "misc"):
                    self.assertEqual(result[group], expected[group])

    def test_wrong_type_that_equals_the_default_is_still_saved(self):
        conf = copy.deepcopy(self.defaults)
        conf["updates"]["auto_update"] = 1
        self.assertIs(self.migrate(conf)["updates"]["auto_update"], True)

    def test_flat_format_is_still_converted(self):
        # Anki adds the default groups to a flat configuration when it loads the settings.
        conf = copy.deepcopy(self.defaults)
        conf.update({
            "lines shown in filter dialog": 42,
            "modify_card": False,
            "--aliases dictionary": {"a": "added:1"},
            "-Modify Search Bar": True,
        })
        expected = copy.deepcopy(self.defaults)
        expected["filter dialog"]["filter dialog: lines shown"] = 42
        expected["open filter dialog after typing these search operators"]["modify_card"] = False
        expected["regex replacements while typing"]["matching with normal strings: dictionary"] = {
            "a": "added:1"
        }
        self.assertEqual(self.migrate(conf), expected)

    def test_leftover_flat_setting_keeps_customized_groups(self):
        flat = "lines shown in filter dialog"
        for leftover, lines in ((42, 42), (None, 750), ("oops", 750)):
            with self.subTest(leftover=leftover):
                conf = copy.deepcopy(self.defaults)
                conf["updates"] = {"auto_update": False, "update_channel": "nightly"}
                conf["browser shortcuts"]["Multiline Dialog: shortcut: open window"] = "Alt+X"
                expected = copy.deepcopy(conf)
                expected["filter dialog"]["filter dialog: lines shown"] = lines
                conf[flat] = leftover
                self.assertEqual(self.migrate(conf), expected)

    def test_customized_grouped_value_wins_over_flat_value(self):
        conf = copy.deepcopy(self.defaults)
        conf["filter dialog"]["filter dialog: lines shown"] = 100
        expected = copy.deepcopy(conf)
        conf["lines shown in filter dialog"] = 42
        self.assertEqual(self.migrate(conf), expected)

    def test_every_flat_setting_maps_to_an_existing_setting(self):
        for group, key in self.module.old_conf_up_to_202303_to_new_conf_dict.values():
            self.assertIn(key, self.defaults[group])
