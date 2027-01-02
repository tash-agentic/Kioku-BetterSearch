"""Tabbed BetterSearch config dialog and aqt-free settings helpers."""

import copy

DEFAULT_UPDATE_CHANNEL = "stable"
UPDATE_CHANNELS = (("stable", "Stable"), ("nightly", "Nightly"))
UPDATE_CHANNEL_RECOMMENDATION = (
    "Recommended: Regular users should stay on the Stable update channel. "
    "Nightly releases are published automatically from new pull requests "
    "and may include experimental changes."
)

try:
    from aqt.qt import (
        QCheckBox,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QGroupBox,
        QLabel,
        QPushButton,
        Qt,
        QTabWidget,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    QCheckBox = None
    QComboBox = None
    QDialog = object
    QDialogButtonBox = None
    QFormLayout = None
    QGroupBox = None
    QLabel = None
    QPushButton = None
    Qt = None
    QTabWidget = None
    QVBoxLayout = None
    QWidget = object
    _QT_AVAILABLE = False
else:
    _QT_AVAILABLE = True


def normalize_update_channel(value) -> str:
    if isinstance(value, str) and value.strip().lower() in ("nightly", "dev"):
        return "nightly"
    return DEFAULT_UPDATE_CHANNEL


def extract_general_settings(config) -> dict:
    updates = {}
    if isinstance(config, dict):
        raw_updates = config.get("updates")
        if isinstance(raw_updates, dict):
            updates = raw_updates

    auto_update = True
    if "auto_update" in updates:
        raw_auto_update = updates.get("auto_update")
        if isinstance(raw_auto_update, bool):
            auto_update = raw_auto_update

    return {
        "update_channel": normalize_update_channel(
            updates.get("update_channel", DEFAULT_UPDATE_CHANNEL)
        ),
        "auto_update": auto_update,
    }


def apply_general_settings(config, update_channel, auto_update) -> dict:
    updated = copy.deepcopy(config) if isinstance(config, dict) else {}
    updates = updated.get("updates")
    if not isinstance(updates, dict):
        updates = {}
        updated["updates"] = updates
    updates["update_channel"] = normalize_update_channel(update_channel)
    updates["auto_update"] = bool(auto_update)
    return updated


class BetterSearchConfigDialog(QDialog):
    """Extensible tabbed settings dialog for Anki's Add-ons -> Config screen."""

    def __init__(self, parent=None, config=None, on_advanced=None, reload_config=None):
        if not _QT_AVAILABLE:
            raise RuntimeError("Qt is required to open the BetterSearch config dialog")
        super().__init__(parent)
        self._config = config
        self._on_advanced = on_advanced
        self._reload_config = reload_config
        self.setWindowTitle("Kioku BetterSearch Settings")
        self.setMinimumWidth(480)
        self._build_ui()
        self._load_general_settings()

    def add_settings_tab(self, title: str, widget: QWidget):
        self.tabs.addTab(widget, title)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs)
        self._build_tabs()

        buttons = QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        self.button_box = QDialogButtonBox(buttons)
        ok_button = self.button_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setText("Save")
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)

        if self._on_advanced is not None:
            advanced_button = QPushButton("Advanced Settings...", self)
            advanced_button.setAutoDefault(False)
            self.button_box.addButton(
                advanced_button,
                QDialogButtonBox.ButtonRole.ActionRole,
            )
            advanced_button.clicked.connect(self._open_advanced)

        layout.addWidget(self.button_box)

    def _build_tabs(self):
        self._build_general_tab()

    def _build_general_tab(self):
        tab = QWidget(self.tabs)
        tab_layout = QVBoxLayout(tab)

        updates_group = QGroupBox("Updates", tab)
        updates_layout = QVBoxLayout(updates_group)

        form = QFormLayout()
        self.update_channel_combo = QComboBox(updates_group)
        for value, label in UPDATE_CHANNELS:
            self.update_channel_combo.addItem(label, value)
        form.addRow("Update Channel", self.update_channel_combo)
        updates_layout.addLayout(form)

        self.update_channel_note = QLabel(UPDATE_CHANNEL_RECOMMENDATION, updates_group)
        self.update_channel_note.setWordWrap(True)
        self.update_channel_note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        updates_layout.addWidget(self.update_channel_note)

        self.auto_update_checkbox = QCheckBox(
            "Check for updates automatically on startup",
            updates_group,
        )
        updates_layout.addWidget(self.auto_update_checkbox)

        tab_layout.addWidget(updates_group)
        tab_layout.addStretch(1)
        self.add_settings_tab("General", tab)

    def _load_general_settings(self):
        settings = extract_general_settings(self._config)
        index = self.update_channel_combo.findData(settings["update_channel"])
        if index < 0:
            index = self.update_channel_combo.findData(DEFAULT_UPDATE_CHANNEL)
        self.update_channel_combo.setCurrentIndex(max(index, 0))
        self.auto_update_checkbox.setChecked(settings["auto_update"])

    def updated_config(self) -> dict:
        return apply_general_settings(
            self._config,
            self.update_channel_combo.currentData(),
            self.auto_update_checkbox.isChecked(),
        )

    def _open_advanced(self):
        if self._on_advanced is None:
            return
        before = self._reload_config() if self._reload_config is not None else self._config
        self._on_advanced()
        if self._reload_config is None:
            return
        after = self._reload_config()
        if after == before:
            return
        self._config = after
        before_general = extract_general_settings(before)
        after_general = extract_general_settings(after)
        if after_general["update_channel"] != before_general["update_channel"]:
            index = self.update_channel_combo.findData(after_general["update_channel"])
            if index < 0:
                index = self.update_channel_combo.findData(DEFAULT_UPDATE_CHANNEL)
            self.update_channel_combo.setCurrentIndex(max(index, 0))
        if after_general["auto_update"] != before_general["auto_update"]:
            self.auto_update_checkbox.setChecked(after_general["auto_update"])


def open_config_dialog(parent=None, addon_manager=None, module_name=None, on_advanced=None):
    if not _QT_AVAILABLE:
        raise RuntimeError("Qt is required to open the BetterSearch config dialog")

    def reload_config():
        if addon_manager is not None and module_name is not None:
            return addon_manager.getConfig(module_name)
        return None

    config = reload_config()
    dialog = BetterSearchConfigDialog(
        parent=parent,
        config=config,
        on_advanced=on_advanced,
        reload_config=reload_config,
    )
    if dialog.exec():
        if addon_manager is not None and module_name is not None:
            latest = reload_config()
            updated = apply_general_settings(
                latest if isinstance(latest, dict) else dialog._config,
                dialog.update_channel_combo.currentData(),
                dialog.auto_update_checkbox.isChecked(),
            )
            addon_manager.writeConfig(module_name, updated)
    return dialog
