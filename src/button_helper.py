from aqt.qt import QTimer

from .onTextChange import (
    blocked_signals,
    onSearchEditTextChange,
    open_search_edit_dialog_async,
    release_input,
    restore_input,
    trigger_guard,
    window_visible,
)
from .platform_utils import is_mobile_mode


def button_helper(pte, parent, mw, col, arg, remove_on_cancel=True):
    """Insert a button trigger and report whether focus belongs to a child sheet."""
    mobile = is_mobile_mode()
    if mobile and trigger_guard(parent).active:
        return True
    with blocked_signals(pte):
        opened = _button_helper(pte, parent, mw, col, arg, remove_on_cancel)
    if not opened:
        pte.setFocus()
    return opened


def _button_helper(pte, parent, mw, col, arg, remove_on_cancel):
    all_text = pte.toPlainText()
    pos = pte.textCursor().position()
    before = all_text[:pos]
    after = all_text[pos:]

    if after:
        after = " " + after

    if all_text == "" or before.endswith("\n"):  # if empty or on newline
        spacer = ""
    else:
        spacer = "\n"

    new = before + spacer + arg + after
    pte.setPlainText(new)

    newpos = pos + len(arg) + len(spacer)
    cursor = pte.textCursor()
    cursor.setPosition(newpos)
    pte.setTextCursor(cursor)

    if not remove_on_cancel:
        all_text = new
        pos = newpos

    return text_change_helper(pte, parent, mw, col, before=all_text, before_pos=pos, from_button=True)


def _write_text(pte, text, pos):
    with blocked_signals(pte):
        pte.setPlainText(text)
        cursor = pte.textCursor()
        cursor.setPosition(pos)
        pte.setTextCursor(cursor)


def text_change_helper(pte, parent, mw, col, before=None, before_pos=None, from_button=False):
    if not is_mobile_mode():
        newtext, newpos, _ = onSearchEditTextChange(
            parent, False, True, pte.toPlainText(), pte.textCursor().position(), from_button
        )
        if newtext is not None:
            _write_text(pte, newtext, newpos)
        elif before is not None:
            _write_text(pte, before, before_pos)
        return False

    guard = trigger_guard(parent)

    def complete(newtext, newpos, triggersearch, dialog_opened):
        try:
            if not window_visible(parent) or not window_visible(pte):
                return
            with guard.writing():
                if newtext is not None:
                    _write_text(pte, newtext, newpos)
                elif before is not None:
                    _write_text(pte, before, before_pos)
            if dialog_opened:
                restore_input(parent, pte)
        finally:
            guard.finish()

    def run():
        if not guard.begin():
            return False
        opened = False
        try:
            if not window_visible(parent) or not window_visible(pte):
                return False
            try:
                text, pos = pte.toPlainText(), pte.textCursor().position()
            except RuntimeError:
                # A deferred edit can outlive its wrapped editor.
                return False
            opened = open_search_edit_dialog_async(
                parent, False, True, text, pos, complete,
                before_open=lambda: release_input(pte), from_button=from_button,
            )
            # Disabled / empty button triggers have no completion callback.
            if not opened and before is not None and guard.active:
                complete(None, None, False, False)
            return opened
        finally:
            if not opened:
                guard.finish()

    if from_button:
        # A tap supersedes the queued edit. That tick will find no pending work.
        if guard.pending or guard.schedule():
            return run()
        return guard.active
    if guard.schedule():
        QTimer.singleShot(0, run)
    return False
