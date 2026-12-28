# Feature Brief & Architectural Proposal: Kioku (iPhone/iOS) Compatibility for BetterSearch

- **Target Repository:** `tash-agentic/Kioku-BetterSearch` (default branch: `master`)
- **Status:** Proposal / Pre-Spec — open for architectural exploration, pushback, and refinement
- **Intended Audience:** Architect (to inspect the live repo, challenge/build on these ideas, slice PRs, and draft a full implementation plan)

## 1. Goal

Make our fork of **BetterSearch** work reliably on **Kioku for iPhone (iOS)** while keeping **Desktop Anki (Windows/macOS/Linux)** 100% intact—and setting up a clean foundation so future enhancements can make the fork better than upstream on both platforms.

**Step 1 priority:** Fix the broken keyboard typing inside `FilterDialog` on Kioku iOS so typing to narrow down long lists of cards, tags, decks, note types, and fields actually works. Polish mobile layout/ergonomics next, without regressing PC behavior.

## 2. Observed Behavior on Kioku (iPhone)

Tested directly on iPhone running Kioku (which executes real Anki Desktop with Python 3.13 + Qt 6 on iOS):

- **Add-on loading:** Loads cleanly with zero startup or Browser errors.
- **Triggering popups:** Typing an operator like `card:` in the Browser search bar opens `FilterDialog` as expected, and Kioku fits the dialog to the iPhone screen.
- **Typing is completely broken (Primary Blocker):**
  - The filter input box (`PanelInputLine`) is visible at the top of `FilterDialog` with Qt's blue focus border, and the iOS on-screen keyboard is visibly open at the bottom.
  - Despite both being visible, **typing on the iOS keyboard produces zero text in the filter box**.
  - Tapping the filter input box pops up Qt's desktop right-click context menu (`Undo ⌘Z`, `Redo ⇧⌘Z`, `Cut ⌘X`, `Copy ⌘C`, `Paste ⌘V`, `Delete`, `Select All ⌘A`) right over the option list instead of letting the user type.
- **Scrolling and selection work (acceptable for now, room to improve):**
  - Swiping to scroll through the list works.
  - Single-tapping an item selects it (and tapping `OK` inserts it); double-tapping an item confirms and inserts it directly.
  - Without live typing to filter, scrolling through hundreds of tags/cards/decks is painful.
- **Mobile layout issues visible on screen:**
  - The bottom control bar clips both checkbox labels mid-word (`run search after c`, `prepend search v`) because checkboxes and `OK` / `Cancel` buttons are crammed into a single non-wrapping horizontal row.

## 3. Initial Code Findings & Root-Cause Hypotheses

These hypotheses come from reading `src/filter_dialog.py`, `src/onTextChange.py`, `src/ui_browser_modify_searchEdit.py`, `src/ui_browser.py`, `src/dialog__multi_line.py`, `src/dialog__date.py`, and `src/config.json`. Please verify against the live repository and challenge anything that looks off.

1. **Synchronous modal `exec()` inside `editTextChanged` + premature `setFocus()`:**
   - `ui_browser_modify_searchEdit.py` connects `Browser.form.searchEdit.editTextChanged` directly to `onBrowserSearchEditTextChange`, which synchronously calls `onSearchEditTextChange(...)` → `FilterDialog(...).exec()`.
   - Inside `FilterDialog.initUI()`, `self.input_line.setFocus()` is called *before* the dialog is shown.
   - Hypothesis: On Qt for iOS, launching a nested modal `QDialog.exec()` synchronously mid-keystroke while UIKit's first responder / `QIOSInputContext` is still bound to the Browser's `searchEdit` leaves the iOS keyboard pointing at the modal-blocked Browser window underneath—even though Qt paints the blue focus ring on `PanelInputLine`. Because Qt already thinks `PanelInputLine` has focus, tapping it fails to trigger a fresh focus handoff and instead triggers `QLineEdit`'s desktop context menu.
2. **Blocking `d.exec()` vs. non-blocking `d.open()`:**
   - Even outside `editTextChanged`, nested `QDialog.exec()` loops are notoriously fragile on iOS/touch platforms (and upstream `ui_browser.py` already had to special-case macOS with `if isMac: sbi.open()` for `SearchBox`).
   - Note that two-step flows (`dnf:` and `dnc:` in `onTextChange.py`) currently chain two synchronous `FilterDialog.exec()` calls sequentially, which is an important design trade-off if moving to async `open()`.
3. **iOS keyboard & case-sensitivity mismatch:**
   - `PanelInputLine` sets no mobile `Qt.InputMethodHint` flags, so iOS auto-capitalizes the first letter and uses predictive/Japanese IME preedit text.
   - `config.json` defaults `"filter dialog: ignore upper and lower case (case insensitive search)"` to `false`, and `process_search_string_withStart()` switches to case-sensitive matching whenever a term contains an uppercase letter.
   - Additionally, `QLineEdit.textChanged` only sees committed text, so Japanese IME or iOS predictive preedit text may not narrow the list live until committed.
4. **Hardcoded desktop geometry & crowded controls:**
   - `FilterDialog` calls `self.resize(800, 350)`, `restoreGeom(...)`, and `moveWindow()` (which computes X offsets from the desktop sidebar and cursor position and can produce negative coordinates on narrow screens).
   - All checkboxes and buttons live in a single `QHBoxLayout`, causing clipped labels on phone widths.
   - `FilterDialog.initUI()` pre-allocates `max_items` (default `750`) empty `QListWidgetItem`s and hides/shows them on every keystroke while painting matches via `HighlightDelegate` (`QTextDocument`).
   - `SearchBox` (`800×350`) and `DatesDialog` (`800×650`) have similar hardcoded desktop sizes and desktop-only keyboard shortcuts.

## 4. Proposed Ideas (Starting Points — Not Locked In)

Treat everything below as raw material to build on, reshape, or replace with cleaner designs:

### A. Clean Desktop vs. Kioku/Mobile Mode Separation
- Introduce a lightweight platform-detection module (e.g., checking iOS/Kioku runtime signals) plus an optional config setting (`"mobile mode": "auto" | "on" | "off"`) so mobile UI/behavior can also be previewed on PC during development.
- Keep desktop Anki on its exact existing behavior unless a change clearly improves both platforms.

### B. Fixing iOS Keyboard Typing & Focus Handoff
- **Option 1 (Minimal / Surgical):** Defer triggering `onSearchEditTextChange` out of `editTextChanged` via `QTimer.singleShot(0, ...)` (with a re-entrancy guard), explicitly `clearFocus()` on the parent `searchEdit` before opening `FilterDialog` on mobile, and handle `activateWindow()` + `input_line.setFocus()` + `QGuiApplication.inputMethod().show()` inside `showEvent()` once the dialog is visible.
- **Option 2 (Structural / Non-blocking):** Refactor `FilterDialog` on Kioku/iOS (or cross-platform) from blocking `exec()` to non-blocking `open()` + `finished` callback, with a clean state-machine or callback chain for two-step `dnf:` / `dnc:` triggers.
- **Input Box Polish for Mobile:**
  - Disable desktop right-click context menu on `PanelInputLine` in mobile mode (`NoContextMenu`) so tapping the box never obscures the list with `Undo/Cut/Copy/Paste`.
  - Add `"Type to filter..."` placeholder text and `setClearButtonEnabled(True)` for a one-tap clear button.
  - Set `ImhNoAutoUppercase` and default mobile filtering to case-insensitive (or respect user config while preventing iOS auto-caps surprises).
  - Explore whether live filtering on `inputMethodEvent` preedit text is feasible/worthwhile for Japanese IME and iOS predictive typing.

### C. Mobile-Friendly Layout & Performance
- On Kioku/mobile, skip `resize(800, 350)`, `restoreGeom(...)`, and `moveWindow()` so Kioku's native phone window-fitting works cleanly with the iOS keyboard.
- Stack the bottom controls into a compact two-row layout on mobile (shortened/clean checkbox labels on row 1, generous touch-friendly `OK` and `Cancel` buttons on row 2) so nothing clips mid-word.
- Keep tap-to-select + `OK` and double-tap-to-confirm working as they do today (with optional touch-friendly row padding); keep single-tap-to-confirm as a potential future opt-in config rather than forcing it immediately.
- Consider trimming or lazy-populating the 750 pre-allocated `QListWidgetItem` rows if it improves popup open/filter responsiveness on mobile.

### D. Later / Follow-Up Scope (Secondary Dialogs & Future Fork Improvements)
- Mobile-friendly layout/sizing for `SearchBox` (Multiline Search) and `DatesDialog` (Date Picker).
- Any cross-platform search UX improvements that benefit both PC and Kioku once mobile parity is solid.

## 5. Open Questions for the Architect to Explore

1. **Sync deferred `exec()` vs. async `open()`:** Which approach gives the highest reliability on Qt 6 / Kioku iOS with the lowest regression risk—especially given two-step dialogs (`dnf:`, `dnc:`) and `FilteredDeckConfigDialog`? Should we ship deferred launch + focus handoff first or go straight to non-blocking `open()`?
2. **Kioku detection:** What is the cleanest, most reliable way to detect Kioku iOS (and distinguish it from desktop macOS/Windows/Linux) without brittle hacks?
3. **PR slicing:** What is the sharpest 1–3 PR sequence so the user can test the iPhone typing fix early on-device before polishing layout and secondary dialogs?
4. **Input / IME edge cases:** What happens with Japanese IME preedit, `editTextChanged` re-triggering when `le.setText(newtext)` writes the selected filter back, and restoring focus to the Browser search bar after closing `FilterDialog`?
5. **Hidden landmines:** Are there any other files, hooks, or Anki 26.x / Qt 6.11 compatibility issues in `Kioku-BetterSearch` we should address up front?

## 6. Must-Not-Break & Verification Boundaries

- **Desktop Anki parity:** Typing `card:`, `tag:`, `deck:`, `note:`, `field:`, `is:`, `prop:`, `flag:`, `cfn:`, `ffn:`, `xx`/`all:`, and date triggers on PC must keep working smoothly with keyboard navigation (`Up`/`Down`/`Enter`/`Esc`), multi-select, and existing user configs.
- **Repo governance:** Follow `AGENTS.md` (Conventional Branches off `master`, `python tests\test_repo_invariants.py`, no committed secrets, no symlinks under `.agents/`).
- **Honest verification split:**
  - **Automated (PC / CI):** Unit tests for platform detection, deferred trigger / re-entrancy guards, search string building, and case-insensitive filtering, plus repo invariant tests.
  - **Manual on-device (Required before merge):** Real iPhone testing in Kioku for typing, live filtering, selection/insertion, and layout above the iOS keyboard, plus Desktop Anki smoke testing on Windows.
