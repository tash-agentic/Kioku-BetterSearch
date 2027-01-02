# Kioku BetterSearch for iOS

- **Repository:** `tash-agentic/Kioku-BetterSearch` (default branch: `master`)
- **Proposal Reference:** `docs/kioku_bettersearch_mobile_compatibility_proposal.md`
- **Plan Audit Status:** **APPROVED** (fresh-context `/plan-audit` Cycle 3/3 — 0 blocking findings)

---

## Locked Decisions

1. **Mobile Dialog Presentation (Option A — Locked):** PR 1 uses non-blocking `d.open()` + `finished` callback on mobile for `FilterDialog` (including a 2-step callback chain for `dnf:` / `dnc:`), while keeping Desktop Anki 100% on its existing synchronous `d.exec()` path.
2. **Config Key Placement & Backfill (Locked):** Add `"mobile mode": "auto"` (`"auto" | "on" | "off"`) under `"misc"` in `src/config.json`, registered in `src/config.schema.json` (`enum`) and `src/config.py:79` (`allowed_values_dict`). All top-level keys in `src/config.json` remain dicts to preserve `src/config_update.py:119`, and `src/config_update.py` silently backfills missing nested keys from `default_conf` for existing installs without overwriting user values or showing a migration popup.
3. **UI Forms Packaging (Locked — Updated):** Keep separate `src/forms5/` and `src/forms6/` directories out of scope, while intentionally committing the generated top-level Qt5/Qt6-compatible form modules (`src/form_date_dialog.py` and `src/form_search_box.py`) alongside `designer/*.ui` so the packaged add-on starts cleanly without an external `pyuic` build step.
4. **Pure-Python Testability Boundary (Locked):** Place newly extracted pure logic (platform detection, preedit composition, search matching, `emc` / `maybe_add_spaced_between`, re-entrancy guard helper, nested-config backfill, and result formatting) in `aqt`-free modules (`src/platform_utils.py`, `src/filter_logic.py`) with zero top-level imports from `src/helpers.py` or `src/config.py`, and harden `src/__init__.py:115-120` so `mw is None` also sets `in_full_anki_with_gui = False`. This guarantees `tests/test_mobile_filter.py` runs in standard Python 3.12+ with zero `aqt`/`PyQt6` runtime requirements.

---

## Goal

Make `tash-agentic/Kioku-BetterSearch` work smoothly on **Kioku for iPhone (iOS, Python 3.13 + Qt 6.11)**—starting with reliable live English and Japanese IME keyboard typing and filtering inside `FilterDialog`—while preserving 100% Desktop Anki (Windows/macOS/Linux) parity and adding deterministic stdlib unit tests for non-GUI logic.

## Non-Goals

- Do not alter Desktop Anki default layouts, window positioning (`moveWindow`, `restoreGeom`/`saveGeom`), synchronous `exec()` flow, keyboard shortcuts (`Up`/`Down`/`Enter`/`Esc`), multi-select behavior, or existing user configs when mobile mode is off or not auto-detected.
- Do not rewrite `src/gui_config_dialog/` or `src/dialog__help.py` (`MiniHelpSearch`) in this milestone.
- Do not generate/commit separate `src/forms5/` or `src/forms6/` directories from `designer/*.ui` (the generated top-level `src/form_date_dialog.py` and `src/form_search_box.py` modules are intentionally committed instead).
- Do not add third-party Python dependencies, native ObjC (`rubicon-objc`) bridges, or paid external services.
- Do not force single-tap-to-confirm as a default (preserve tap-to-select + `OK` and double-tap-to-confirm).
- Do not refactor legacy `src/ui_browser_ComboReplacer.py` into async mode (only fix its removed Qt 5 enum names in PR 3).
- Do not modify `src/browser_shortcuts_for_insert_dialog.py` (all shortcuts default to `""` in `src/config.json:5-17`; Desktop keyboard-shortcut-only).
- Do not modify `.github/workflows/` in this milestone.

---

## Caller Matrix (All `FilterDialog`, `DatesDialog`, `SearchBox`, & `onSearchEditTextChange` Entry Points)

| Entry Point (`file:line`) | PR 1 Behavior (Desktop) | PR 1 Behavior (Mobile Mode) | Later PR |
|---|---|---|---|
| `src/ui_browser_modify_searchEdit.py:33-50` (`Browser.onBrowserSearchEditTextChange`) | Unchanged sync `onSearchEditTextChange` (wrapped with exception-safe signal block on `searchEdit` & `le` + guard flag on `le.setText`) | Deferred via `QTimer.singleShot(0, ...)` + `PendingTriggerGuard` (guarded against `RuntimeError` if closed); reads live `le.text()`/`le.cursorPosition()`; clears focus + `inputMethod().reset()` **only** via `before_open` when a dialog actually opens; opens `FilterDialog` via `open()` + `finished` callback; no-op on non-triggers; sync fallback for `regex_replacements` and date triggers | PR 2 polishes layout; PR 3 upgrades date triggers to async `DatesDialog.open()` |
| `src/ui_filtered_decks_dialog.py:21-37` (`FilteredDeckConfigDialog.onDynSetupSearchEditTextChange`) | Unchanged sync `onSearchEditTextChange` + signal block guard | Captures `le = self.sender()` **synchronously** before `QTimer.singleShot(0, ...)`; validates `le` (handling `RuntimeError`) in callback; reads live `le.text()`/`le.cursorPosition()`; `before_open` clears focus only when dialog opens; async `open()` for `FilterDialog`; restores focus+cursor only when a dialog opened (ignores `triggersearch`) | PR 3 upgrades date triggers to async `DatesDialog.open()` |
| `src/onTextChange.py:466-969` (`onSearchEditTextChange`) | Unchanged public signature & synchronous return tuple `(newtext, newpos, triggersearch)` | Shared preparation + strictly pure formatting (`apply_filter_dialog_result`, preserving exact upstream parity) reused by new `open_search_edit_dialog_async(...)` (including 2-step `dnf:`/`dnc:` callback chain holding guard + dialog ref across Step 1 → Step 2 or early skip/cancel) | PR 3 fixes `src/onTextChange.py:495` bug and migrates `:498-518` date triggers to async `DatesDialog.open()` |
| `src/ui_browser.py:39-58` (`date_range_dialog_helper`) | Unchanged sync `get_date_range_string` | Unchanged in PR 1 (opened from menu, not `editTextChanged`) | PR 3 adapts `DatesDialog` sizing + async `open()` + strong ref + signal block on `le.setText` |
| `src/ui_browser.py:60-70` (`open_multiline_searchwindow`) & `src/dialog__multi_line.py:268-280` (`SearchBox.accept`) | Unchanged | Unchanged in PR 1 | PR 3 opens `SearchBox` via `open()` on mobile, updates `SearchBox.accept` / `finished` writeback (not gated solely on `isMac`), holds strong ref, blocks signals on `le.setText` |
| `src/ui_browser.py:72-94` (`search_history_helper`) | Unchanged sync `FilterDialog.exec()` | Unchanged in PR 1 (opened from menu) | PR 3 converts to mobile `open()` + strong ref + signal block on `le.setText` |
| `src/button_helper.py:5-66` & `src/dialog__multi_line.py:194-256` (`SearchBox.onButton`, `text_change_helper`, `on_history`, 5 date buttons) | Unchanged | Unchanged in PR 1 (inside `SearchBox`) | PR 3 converts `button_helper.py` (including `:5-15` focus/signal timing, `:216-224` `self.raise_()`, deferred mobile `text_change_helper`, and `RuntimeError` guard on `pte`) and `SearchBox.on_history` to mobile async `open()` for both `FilterDialog` & `DatesDialog` |
| `src/browser_shortcuts_for_insert_dialog.py:12-16` | Unchanged | Out of scope (Desktop keyboard shortcuts; all default to `""` in `src/config.json:5-17`) | Out of scope |
| `src/ui_browser_ComboReplacer.py:137-170` | Unchanged | Out of scope (legacy unused replacer) | PR 3 fixes Qt 5 enums at lines `137-140` |
| `src/onTextChange.py:970-1145` (offline harness) | Unchanged synchronous contract | Preserved unchanged | — |

---

## 3-PR Vertical Jump Breakdown

### PR 1 (`feat/kioku-filter-typing`) — Platform Detection + Live iPhone Keyboard Typing in `FilterDialog`

1. **Multi-Signal Platform Detection (`src/platform_utils.py`, new; zero top-level `aqt` imports):**
   - `is_kioku_ios(platform=None, qt_platform_name=None, qt_product_type=None) -> bool`:
     - Checks `sys.platform == "ios"` (PEP 730 on Python 3.13), lazy-checked `QGuiApplication.platformName().lower() == "ios"`, and lazy-checked `QSysInfo.productType().lower() == "ios"`.
     - Explicitly never treats `sys.platform == "darwin"` or `anki.utils.isMac` as iOS (protects desktop macOS).
   - `is_mobile_mode(config_mode=None, **detect_kwargs) -> bool`:
     - When `config_mode is None`, checks `in_full_anki_with_gui` and guards lazy `from .config import gc` + `gc(["misc", "mobile mode"], "auto")` in `try/except Exception` before falling back to `"auto"`.
     - Resolves `"on"` → `True`, `"off"` → `False`, `"auto"` (or unknown) → `is_kioku_ios(...)`.

2. **Config Registration & Safe Nested Backfill (`src/config.json`, `src/config.schema.json`, `src/config.py`, `src/config_update.py`):**
   - Add `"mobile mode": "auto"` inside `"misc"` in `src/config.json`.
   - Add `"mobile mode"` (`"type": "string"`, `"enum": ["auto", "on", "off"]`, `"default": "auto"`) inside `"misc.properties"` in `src/config.schema.json`.
   - Add `("misc", "mobile mode"): ["auto", "on", "off"]` to `allowed_values_dict` in `src/config.py:79`.
   - In `src/config_update.py:114-122` (`all(...)` at `:119`): when `all(isinstance(val, dict) for val in old_conf.values())` is `True`, fetch `default_conf` (guarding `not isinstance(default_conf, dict)`), call pure `backfill_missing_nested_keys(old_conf, default_conf)` (using `copy.deepcopy` for defaulted nested values) to silently add missing keys inside existing level-1 dicts without modifying existing user values and without triggering the 2024 `showInfo` popup; call `writeConfig` only if at least one key was added.

3. **Headless Import Hardening (`src/__init__.py`):**
   - At `src/__init__.py:115-120`, check `if mw is None: in_full_anki_with_gui = False` before importing GUI modules, so `unittest discover` works cleanly even inside a venv with `aqt` installed.

4. **Pure Filter, Config-Backfill & Search-Formatting Logic (`src/filter_logic.py`, new; zero `aqt`/`helpers`/`config` imports):**
   - Define pure `emc` and `maybe_add_spaced_between` directly in `src/filter_logic.py` (no import from `src/helpers.py`).
   - `compose_preedit_text(committed_text: str, cursor_pos: int, preedit_text: str) -> str`: inserts active IME preedit text at clamped `cursor_pos`.
   - `split_search_terms_withStart(...)` and `process_search_string_withStart(search_terms, keys, endswith_sign, exclude_sign, startswith_sign, ignore_case=False)`: moved here and re-exported in `src/filter_dialog.py` (preserving exact upstream matching semantics in PR 1; exclusion fix deferred to PR 3).
   - `apply_filter_dialog_result(..., modify_deck: bool)` and `format_note_card_or_field_result(...)`: strictly pure extraction from `src/onTextChange.py:828-969` and `216-336` (copy `vals["surround_with_quotes"]` to a local bool rather than mutating caller `vals`, and pass `modify_deck: bool` explicitly instead of calling `gc(...)`), preserving exact upstream Desktop parity.
   - `PendingTriggerGuard`: pure state machine handling deferred trigger scheduling/coalescing, active-dialog suppression (spanning 1-step and 2-step flows), and programmatic write-back suppression.
   - `backfill_missing_nested_keys(current_conf, default_conf) -> tuple[dict, bool]`: pure nested-dict backfill helper (deep-copying default values) used by `src/config_update.py`.

5. **Deferred Trigger, Re-Entrancy Guard & Non-Blocking Mobile Presentation (`src/ui_browser_modify_searchEdit.py`, `src/ui_filtered_decks_dialog.py`, `src/onTextChange.py`):**
   - **`src/ui_browser_modify_searchEdit.py:33-50` (`Browser.onBrowserSearchEditTextChange`):**
     - Guard programmatic `le.setText(newtext)` write-back with exception-safe `blockSignals` (restoring prior blocked state on both `self.form.searchEdit` and `le` in `try/finally`) plus the guard's programmatic-write flag.
     - When `not is_mobile_mode()`: preserve exact synchronous `onSearchEditTextChange(...)` flow.
     - When `is_mobile_mode()`: coalesce & defer via `QTimer.singleShot(0, ...)` through `PendingTriggerGuard` (one guard per `Browser`). Inside the deferred callback, catch `RuntimeError` if `Browser`/`le` closed before the tick, read **live** `le.text()` and `le.cursorPosition()`, and invoke `open_search_edit_dialog_async(..., before_open=..., on_complete=...)`, releasing the guard cleanly in `try/finally` when no async dialog opens.
     - Post-close `on_complete(newtext, newpos, triggersearch, dialog_opened)` on mobile: always release guard + strong dialog ref; if `newtext is not None`, write `newtext`/`newpos` with signals blocked; if `triggersearch` is `True`, call `self.onSearchActivated()` and `QGuiApplication.inputMethod().hide()`; if `triggersearch` is `False` and `dialog_opened` is `True`, restore focus & cursor to `le` (no-op on ordinary non-trigger keystrokes).
   - **`src/ui_filtered_decks_dialog.py:21-37` (`FilteredDeckConfigDialog.onDynSetupSearchEditTextChange`):**
     - Capture `le = self.sender()` **synchronously** before `QTimer.singleShot(0, ...)`; validate `le is not None` and guard `RuntimeError` in callback; read **live** `le.text()` / `le.cursorPosition()`; apply exception-safe signal-blocked write-back; release guard in `try/finally`; restore focus + cursor to `le` only when `dialog_opened` is `True` (never hide keyboard, since `FilteredDeckConfigDialog` ignores `triggersearch`).
   - **`src/onTextChange.py`:**
     - Preserve `onSearchEditTextChange(...)` synchronous signature and return tuple for Desktop and the offline test harness (`src/onTextChange.py:970-1145`).
     - Add `open_search_edit_dialog_async(parent, move_dialog_in_browser, include_filtered_in_deck, input_text, cursorpos, on_complete, before_open=None, from_button=False) -> bool`:
       - Returns `True` if an async dialog is now open (caller keeps guard until `on_complete`), or `False` if handled synchronously or no trigger matched.
       - Runs `regex_replacements` synchronously if matched (does **not** call `before_open`; invokes `on_complete(newtext, newpos, False, dialog_opened=False)` and returns `False`).
       - If no trigger matches: does **not** call `before_open` or `on_complete` and returns `False`.
       - Single-step triggers (`card:`, `tag:`, `deck:`, `note:`, `field:`, `is:`, `prop:`, `flag:`, `cfn:`, `ffn:`, `xx`/`all:`): calls `before_open()` right before opening (so `clearFocus()` + `inputMethod().reset()` **only** run when a dialog actually opens), creates `FilterDialog`, holds a strong reference on the active controller/parent until `finished`, connects `d.finished` → calls `apply_filter_dialog_result(...)` → clears strong ref → calls `on_complete(newtext, newpos, triggersearch, dialog_opened=True)`, calls `d.open()`, and returns `True`.
       - Two-step triggers (`dnf:`, `dnc:`): calls `before_open()` before Step 1 `FilterDialog.open()` and returns `True`. On Step 1 `finished`: if rejected, releases ref and calls `on_complete(None, None, False, dialog_opened=True)`; if accepted and Step 2 is skipped (cloze, single card template, or single field — `src/onTextChange.py:190-208,293-302`), formats result and calls `on_complete(..., dialog_opened=True)`; if Step 2 is needed, schedules Step 2 `d2.open()` via `QTimer.singleShot(0, ...)` (holding `PendingTriggerGuard` and strong ref continuously across the tick to avoid iOS modal sheet dismissal/presentation races), and resolves `on_complete(..., dialog_opened=True)` on Step 2 `finished`.
       - Date triggers (`dadded:`, etc., `:498-518`): invokes existing `get_date_range` inside the deferred callback, passes result to `on_complete(..., dialog_opened=True)`, and returns `False` (upgraded to async `DatesDialog.open()` in PR 3).

6. **Mobile Focus Handoff, Geometry Bypass & IME Ergonomics in `FilterDialog` (`src/filter_dialog.py`):**
   - Initialize `self.is_mobile = is_mobile_mode()`, `self._current_search_text = ""`, and `self._did_mobile_focus_handoff = False` **before** calling `self.initUI()` (`:149`, which calls `self.update_listwidget()` at `:242`).
   - When `self.is_mobile` is `True`:
     - Skip `self.resize(800, 350)` (`:244`), `restoreGeom(...)` (`:245`), `self.moveWindow()` (`:151`), and `self.input_line.setFocus()` inside `initUI()` (`:254`) so `hasFocus()` is **not** already `True` before presentation.
     - Gate `saveGeom(...)` on `not self.is_mobile` at **all four** sites (`:280, 289, 307, 356`) via `self._save_geom()`.
     - Add `return` immediately after `QDialog.accept(self)` in the `re:` early-exit branch (`:357`) so async `open()` does not fall through into filtering/repainting an already-accepted dialog.
     - Override `showEvent(self, event)`: call `super().showEvent(event)`; when `self.is_mobile and not event.spontaneous() and not self._did_mobile_focus_handoff`: mark `self._did_mobile_focus_handoff = True` and schedule `QTimer.singleShot(0, self._focus_input_for_mobile)`. Inside `_focus_input_for_mobile()`: return immediately if `not self.isVisible()`, otherwise call `self.raise_()`, `self.activateWindow()`, `self.input_line.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)`, `self.input_line.setFocus(Qt.FocusReason.PopupFocusReason)`, and `QGuiApplication.inputMethod().show()` + `update(Qt.InputMethodQuery.ImQueryAll)`.
     - Configure `PanelInputLine` in mobile mode:
       - `setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)` (eliminates desktop `Undo/Cut/Copy/Paste` context menu popup on tap).
       - `setPlaceholderText("Type to filter...")` and `setClearButtonEnabled(True)`.
       - `setInputMethodHints(self.input_line.inputMethodHints() | Qt.InputMethodHint.ImhNoAutoUppercase)` (prevents iOS auto-caps without disabling Japanese IME).
   - **IME Preedit Live Filtering & Highlight Sync (`PanelInputLine` & `FilterDialog`):**
     - `PanelInputLine` adds `filter_text_changed = pyqtSignal(str)` and tracks `_last_emitted_filter_text`.
     - In `PanelInputLine.inputMethodEvent(self, event)`: call `super().inputMethodEvent(event)` **first**, compute `composed = compose_preedit_text(self.text(), self.cursorPosition(), event.preeditString())`, and emit `filter_text_changed` only if `composed != self._last_emitted_filter_text` (likewise deduplicate in `textChanged`).
     - `FilterDialog` updates `self._current_search_text` in `text_changed(self, search_string=None)` (using `search_string` when provided, else `self.input_line.text()`), and passes `self._current_search_text` into both `process_search_string_withStart(...)` and `update_listwidget()`'s `split_search_terms_withStart(...)` (`:326-332`) so match highlighting stays synchronized with live preedit text.
     - Case-insensitivity rule:
       `ignore_case = self.is_mobile or bool(gc(["filter dialog", "filter dialog: ignore upper and lower case (case insensitive search)"], False))`.

7. **Automated Unit Tests (`tests/test_mobile_filter.py`, new; stdlib `unittest`, zero `aqt` imports):**
   - Platform detection matrix (`sys.platform="ios"`, Qt `platformName="ios"`, `productType="ios"`, macOS `"darwin"/"cocoa"/"macos"` → `False`, Windows/Linux → `False`, config `"on"/"off"/"auto"` and headless fallback → `"auto"`).
   - `backfill_missing_nested_keys` (existing `"misc"` dict gets `"mobile mode": "auto"` without touching existing user settings, deep-copied values, no-op when already present, non-dict `default_conf` guard).
   - `compose_preedit_text` (empty preedit, mid-string insertion, Japanese Romaji/Kana preedit, out-of-range cursor clamping).
   - `process_search_string_withStart` (desktop smart-case vs `ignore_case=True`, quotes, `^`, `$$`, `~`).
   - `PendingTriggerGuard` (rapid keystroke coalescing, active-dialog suppression across 1-step & 2-step flows, programmatic write-back suppression).
   - `apply_filter_dialog_result` (including non-mutation of `vals`) & `format_note_card_or_field_result` across `card:`, `tag:`, `deck:`, `note:`, `field:`, `cfn:`, `ffn:`, `is:`, `prop:`, `flag:`, `xx`, `dnf:`, `dnc:`, negation, and multi-select.

---

### PR 2 (`feat/kioku-filter-layout`) — Mobile Layout Polish & List Responsiveness in `FilterDialog`
- **Scope (`src/filter_dialog.py`, `src/highlight_delegate.py`, `tests/test_mobile_filter.py`):**
  - This checkpoint also updates `spec.md` to reflect the landed PR 1 code and the plan audit findings.
  - In mobile mode only (Desktop layout and geometry untouched):
    - Replace the single cramped `QHBoxLayout` (`src/filter_dialog.py:266-275`) with a compact two-row bottom control area:
      - Row 1: short, non-clipping toggle labels (`Auto-search`, `Negate (-)`, and optional `Add *`).
      - Row 2: generous touch-friendly `Cancel` and `OK` buttons (minimum height ~40px; `OK (only current Text)` compact/optional when `show_star` is active).
    - Collapse verbose top `infotext` (especially `details_about_searching_fields` in `src/helpers.py:94-239` used by `field:` and `ffn:`) behind a compact `? Help` toggle button on mobile so the input line and option list stay visible above the iOS keyboard.
    - Include optional bottom search instructions in the same scrollable disclosure. Keep the over-limit warning compact and wrapping, and verify it with more keys than the display limit.
    - Apply touch-friendly list row minimum height + horizontal-only padding (`min-height: 36px; padding: 0 10px;`) via `QListWidget` stylesheet (so touch targets work with or without `HighlightDelegate`, `src/filter_dialog.py:207-209`), and align vertical centering in `HighlightDelegate.paint` (`src/highlight_delegate.py:61-65`) relative to `textRect.height()` so mobile row text is never pushed downward or clipped. Size and center multiline highlighted rows using the full document height, including every line.
    - Batch `update_listwidget()` with exception-safe `setUpdatesEnabled(False/True)` in `try/finally`, and enable `self.list_widget.setUniformItemSizes(True)` **only** when all items are single-line (`not any("\n" in str(k) for k in self.keys)`) and **after** delegate/stylesheet sizing is configured, so multi-line search history entries (`src/ui_browser.py:76`, `src/dialog__multi_line.py:239`) are never clipped. Add headless regression cases for row sizing selection and update restoration after exceptions.

---

### PR 3 (`feat/kioku-secondary-dialogs`) — Secondary Dialogs (`SearchBox` & `DatesDialog`) + Targeted Upstream Bug Fixes
- **Scope (`spec.md`, `src/dialog__multi_line.py`, `src/dialog__date.py`, `src/ui_browser.py`, `src/button_helper.py`, `src/onTextChange.py`, `src/filter_logic.py`, `src/ui_browser_ComboReplacer.py`, `tests/test_mobile_filter.py`):**
  - **Checkpoint after PR 2** — The caller matrix above uses original line numbers. PR 1 now yields `_DateRequest` from `_search_steps`. Keep the Desktop driver synchronous and replace only the mobile dispatch at `src/onTextChange.py:757-759`. Reuse the guard and signal helpers in that module. Use the active SearchBox as the parent for its mobile child sheets so they do not overwrite the Browser’s reference to the SearchBox. Cover cancellation, the five date routes, delayed focus and writeback with headless stand-ins.
  - **Mobile sizing & non-blocking `DatesDialog` + `SearchBox`:**
    - Skip hardcoded `800×350` / `800×650` and `restoreGeom`/`saveGeom` in mobile mode for `SearchBox` (`src/dialog__multi_line.py:81-82,263,269`) and `DatesDialog` (`src/dialog__date.py:122-123,190,202`).
    - Adapt narrow-screen ergonomics for `SearchBox` button rows and `DatesDialog` side-by-side calendars (stacked or scrollable on mobile). Account for the Designer minimum widths, long labels, and the rescheduled date button. Keep calendar and day-counter changes synchronized by accepting the integer emitted by `valueChanged` separately from the captured calendar widget. Verify the resulting date insertion and cursor position, including a minus prefix.
    - Add a mobile async helper `open_date_range_dialog_async(...)` in `src/dialog__date.py:41-62` (using `d.open()` + `finished` callback + strong ref, keeping Desktop sync `get_date_range_string` intact).
    - Upgrade `open_search_edit_dialog_async`'s date-trigger branch (`src/onTextChange.py:338-362,498-518`) from PR 1's sync `get_date_range` fallback to `open_date_range_dialog_async(...)` (holding `PendingTriggerGuard` + strong ref until `finished`), covering typed `dadded:`..`dresched:` and all 5 `SearchBox` date buttons (`src/dialog__multi_line.py:194-214`).
    - Update `open_multiline_searchwindow` (`src/ui_browser.py:60-70`) and `SearchBox.accept` (`src/dialog__multi_line.py:268-280`) so mobile mode (not solely `isMac`) uses `open()` with a strong reference on `browser`, writes back to `le.setText(...)` with exception-safe signal blocking on `searchEdit` & `le`, and runs `onSearchActivated()`.
    - Update `search_history_helper` (`src/ui_browser.py:72-94`), `date_range_dialog_helper` (`src/ui_browser.py:39-58`), and `SearchBox.on_history` (`src/dialog__multi_line.py:239-256`) to use non-blocking mobile `open()`, strong references, and exception-safe signal-blocked write-backs.
    - Update `src/button_helper.py:5-66` and `src/dialog__multi_line.py:216-224` (`SearchBox.onButton`, `text_change_helper`): on mobile, defer `SearchBox.text_change_helper` (`pte.textChanged`) via `QTimer.singleShot(0, ...)` + `PendingTriggerGuard`, wrap async `on_complete` write-back (`pte.setPlainText` + cursor restore) in exception-safe `pte.blockSignals` + `RuntimeError` guard (in case `SearchBox` closed early), return whether an async dialog opened, and defer `pte.setFocus()` + `SearchBox.raise_()` into `on_complete`—skipping synchronous `pte.setFocus()` (`src/button_helper.py:14`) and `self.raise_()` (`src/dialog__multi_line.py:220`) whenever an async dialog is open.
  - **Targeted pre-existing upstream bug fixes with regression unit tests:**
    - `src/onTextChange.py:338` (originally 495): fix `if minus_precedes_search_operator` (function truthiness bug) → `if prefixed_with_minus`.
    - `src/filter_logic.py` (originally `src/filter_dialog.py:422-428`, fixing both inverted `not` on `:427` and unanchored fallthrough): replace `else: # not in` branch with:
      - `if atstart and atend:` break if `i.startswith(term) and i.endswith(term)`
      - `elif atstart:` break if `i.startswith(term)`
      - `elif atend:` break if `i.endswith(term)`
      - `else:` break if `term in i`
    - `src/ui_browser_ComboReplacer.py:137-140`: replace removed Qt 5 enums (`Qt.AltModifier`, `Qt.Key_Return`, `Qt.Key_Enter`) with Qt 6 `Qt.KeyboardModifier.AltModifier`, `Qt.Key.Key_Return`, `Qt.Key.Key_Enter`.

---

## Independent add-on identity

The original build used the numeric AnkiWeb package for BetterSearch. Anki selects updates by the installed folder name. Keep the package stable as `kioku_bettersearch` and display **Kioku BetterSearch** in the installer, Browser, dialogs, settings and exports. Link to the fork and keep the upstream ID only in the manifest's conflicts list. Preserve original author and license credits.

Verify clean installation and installation alongside the old copy in a temporary add-ons folder. The fork must have no AnkiWeb ID. A disabled old copy may still be offered updates until the user removes it. Reinstalling the fork must preserve its own settings. Do not change the global updater or copy, delete or edit the old add-on's preferences.

## Files in Scope

- **PR 1:** `spec.md`, `docs/kioku_bettersearch_mobile_compatibility_proposal.md`, `src/__init__.py`, `src/platform_utils.py`, `src/filter_logic.py`, `src/filter_dialog.py`, `src/ui_browser_modify_searchEdit.py`, `src/ui_filtered_decks_dialog.py`, `src/onTextChange.py`, `src/config.json`, `src/config.schema.json`, `src/config.py`, `src/config_update.py`, `tests/test_mobile_filter.py`
- **PR 2:** `spec.md`, `src/filter_dialog.py`, `src/highlight_delegate.py`, `tests/test_mobile_filter.py`
- **PR 3:** `spec.md`, `src/dialog__multi_line.py`, `src/dialog__date.py`, `src/ui_browser.py`, `src/button_helper.py`, `src/onTextChange.py`, `src/filter_logic.py`, `src/ui_browser_ComboReplacer.py`, `tests/test_mobile_filter.py`
- **Independent identity** — `README.md`, `ankiweb.html`, `spec.md`, `docs/kioku_bettersearch_mobile_compatibility_proposal.md`, `src/manifest.json`, `src/__init__.py`, `src/config.md`, `src/config.py`, `src/config.schema.json`, `src/config_update.py`, `src/gui_config_dialog/__init__.py`, `src/gui_config_dialog/gui_config_dialog.py`, `src/ui_browser.py`, `src/help_text.py`, `src/dialog__help.py`, `src/dialog__date.py`, `src/dialog__multi_line.py`, `src/filter_dialog.py`, `src/onTextChange.py`, `tests/test_addon_identity.py`.

---

## Verification Command

- **Working directory:** repository root (`Kioku-BetterSearch`)
- **Prerequisites:** Python `3.12+` (stdlib only; zero `aqt`/PyQt6/third-party packages required)
- **Windows PowerShell (one-liner):**
  - `python tests\test_repo_invariants.py; python -m unittest discover -s tests -p "test_*.py" -v`
- **Cloud Linux / macOS:**
  - `python3 tests/test_repo_invariants.py && python3 -m unittest discover -s tests -p "test_*.py" -v`
- **Honest verification boundaries:**
  - **Verified by automated command:** Governance invariants + pure-Python logic (`platform_utils`, nested-config backfill, preedit composition, case-insensitive/smart-case filtering, `PendingTriggerGuard`, search-result formatting, and PR 3 logic bug fixes).
  - **Not verified here (manual on-device verification):** Live Kioku iOS (iPhone) keyboard focus & English/Japanese IME live filtering, zero desktop context menu popups, touch layout above iOS keyboard, and Desktop Anki (Windows) full operator/shortcut regression check + `"mobile mode": "on"` preview via `AddonSettings`.
