"""Deterministic tests for the mobile filter, runnable without Anki or Qt."""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from src.filter_logic import (
    PendingTriggerGuard,
    apply_filter_dialog_result,
    format_note_card_or_field_result,
    backfill_missing_nested_keys,
    compose_preedit_text,
    process_search_string_withStart,
    split_search_terms_withStart,
)
from src.platform_utils import is_kioku_ios, is_mobile_mode


class PlatformTests(unittest.TestCase):
    def test_auto_detection_checks_each_platform_signal(self):
        cases = (
            ("ios", "", "", True),
            ("darwin", "IOS", "macos", True),
            ("darwin", "cocoa", "iOS", True),
            ("darwin", "cocoa", "macos", False),
            ("win32", "windows", "windows", False),
            ("linux", "xcb", "ubuntu", False),
        )

        for platform, qt_platform_name, qt_product_type, expected in cases:
            with self.subTest(platform=platform, qt=qt_platform_name, product=qt_product_type):
                self.assertEqual(
                    is_kioku_ios(platform, qt_platform_name, qt_product_type),
                    expected,
                )

    def test_reads_sys_platform_when_no_platform_is_supplied(self):
        with patch("sys.platform", "ios"):
            self.assertTrue(is_kioku_ios(qt_platform_name="", qt_product_type=""))

    def test_mode_overrides_or_falls_back_to_auto_detection(self):
        cases = (
            ("on", "win32", True),
            ("off", "ios", False),
            ("auto", "ios", True),
            ("auto", "win32", False),
            ("unknown", "ios", True),
            ("unknown", "win32", False),
        )

        for mode, platform, expected in cases:
            with self.subTest(mode=mode, platform=platform):
                self.assertEqual(
                    is_mobile_mode(mode, platform=platform, qt_platform_name="", qt_product_type=""),
                    expected,
                )

    def test_headless_mode_defaults_to_auto(self):
        with patch("src.in_full_anki_with_gui", False):
            self.assertTrue(is_mobile_mode(platform="ios", qt_platform_name="", qt_product_type=""))
            self.assertFalse(is_mobile_mode(platform="linux", qt_platform_name="", qt_product_type=""))


class ConfigBackfillTests(unittest.TestCase):
    def test_fills_missing_keys_in_existing_sections_without_mutating_input(self):
        current = {"misc": {"show help": False, "custom option": "keep"}}
        defaults = {
            "misc": {"show help": True, "mobile mode": "auto"},
            "missing section": {"option": True},
        }

        result, changed = backfill_missing_nested_keys(current, defaults)

        self.assertTrue(changed)
        self.assertEqual(
            result,
            {"misc": {"show help": False, "custom option": "keep", "mobile mode": "auto"}},
        )
        self.assertEqual(current, {"misc": {"show help": False, "custom option": "keep"}})

    def test_deep_copies_added_default_values(self):
        defaults = {"misc": {"nested": {"items": ["default"]}}}

        result, changed = backfill_missing_nested_keys({"misc": {}}, defaults)
        result["misc"]["nested"]["items"].append("user")

        self.assertTrue(changed)
        self.assertEqual(defaults, {"misc": {"nested": {"items": ["default"]}}})

    def test_no_change_if_key_is_present_or_defaults_are_invalid(self):
        current = {"misc": {"mobile mode": "off"}}

        for defaults in ({"misc": {"mobile mode": "auto"}}, None, ["invalid"]):
            with self.subTest(defaults=defaults):
                self.assertEqual(backfill_missing_nested_keys(current, defaults), (current, False))


class PreeditCompositionTests(unittest.TestCase):
    def test_inserts_preedit_at_clamped_cursor(self):
        cases = (
            ("hello", 2, "", "hello"),
            ("helo", 3, "l", "hello"),
            ("日本", 1, "go", "日go本"),
            ("日本", 1, "ご", "日ご本"),
            ("", 0, "かな", "かな"),
            ("cat", -2, "a ", "a cat"),
            ("cat", 99, "s", "cats"),
        )

        for committed, cursor, preedit, expected in cases:
            with self.subTest(committed=committed, cursor=cursor, preedit=preedit):
                self.assertEqual(compose_preedit_text(committed, cursor, preedit), expected)


class SearchMatchingTests(unittest.TestCase):
    def test_desktop_smart_case_and_mobile_case_insensitivity(self):
        keys = ["Alpha", "alpha", "ALPHA", "beta"]

        self.assertEqual(process_search_string_withStart("Alpha", keys, "$$", "~", "^"), ["Alpha"])
        self.assertEqual(process_search_string_withStart("alpha", keys, "$$", "~", "^"), keys[:3])
        self.assertEqual(
            process_search_string_withStart("Alpha", keys, "$$", "~", "^", ignore_case=True),
            keys[:3],
        )

    def test_quotes_anchors_and_exclusion(self):
        keys = ["Alpha beta", "x Alpha beta", "Alpha beta x", "Alpha x beta", "Alpha x"]
        cases = (
            ('"alpha beta"', keys[:3]),
            ("^alpha", [keys[0], *keys[2:]]),
            ("beta$$", [keys[0], keys[1], keys[3]]),
            ("^alpha ~beta", [keys[4]]),
        )

        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(
                    process_search_string_withStart(query, keys, "$$", "~", "^"),
                    expected,
                )

    def test_parsed_terms_preserve_phrase_and_modifier_flags(self):
        self.assertEqual(
            split_search_terms_withStart('^"alpha beta" gamma$$ ~delta', "$$", "~", "^"),
            [(True, True, False, "alpha beta"), (True, False, True, "gamma"), (False, False, False, "delta")],
        )


class PendingTriggerGuardTests(unittest.TestCase):
    def test_coalesces_rapid_keystrokes_into_one_pending_callback(self):
        guard = PendingTriggerGuard()

        self.assertFalse(guard.begin())
        self.assertTrue(guard.schedule())
        self.assertFalse(guard.schedule())
        self.assertFalse(guard.schedule())
        self.assertTrue(guard.begin())
        self.assertFalse(guard.begin())
        guard.finish()
        self.assertFalse(guard.begin())
        self.assertTrue(guard.schedule())

    def test_suppresses_new_triggers_until_one_or_two_steps_complete(self):
        for steps in (1, 2):
            with self.subTest(steps=steps):
                guard = PendingTriggerGuard()
                self.assertTrue(guard.schedule())
                self.assertTrue(guard.begin())

                for _ in range(steps):
                    self.assertFalse(guard.schedule())
                    self.assertFalse(guard.begin())

                guard.finish()
                self.assertFalse(guard.begin())
                self.assertTrue(guard.schedule())

    def test_suppresses_programmatic_write_and_recovers_after_exception(self):
        guard = PendingTriggerGuard()

        with self.assertRaisesRegex(RuntimeError, "write failed"):
            with guard.writing():
                self.assertFalse(guard.schedule())
                raise RuntimeError("write failed")

        self.assertFalse(guard.begin())
        self.assertTrue(guard.schedule())


class FormattingTests(unittest.TestCase):
    def test_operator_results_and_cursor_positions(self):
        cases = [
            # trigger, remove, dictionary, quote, selections, mapped value, result, offset, run
            ("card:", 0, False, True, ["Card 1"], None, 'card:"Card 1"', 0, True),
            ("note:", 0, False, True, ["Basic"], None, 'note:"Basic"', 0, True),
            ("tag:", 0, False, False, ["A(B)", "C_D"], None, r'"tag:A(B)" OR "tag:C\_D"', 0, True),
            ("deck:", 0, False, True, ["A", "B"], None, '"deck:A" OR "deck:B"', 0, True),
            ("field:", -6, False, True, ["Front:"], None, '"Front:**"', 0, True),
            ("cfn:", 0, "cfn", True, [], ("A", "B"), '("card:A" and "note:B")', 0, True),
            ("ffn:", 0, "ffn", True, [], ("A", "B"), '"note:B" "A:**"', -2, False),
            ("is:", 0, "is_with_explanations", False, [], "is:new", "is:new", 0, False),
            ("is:", -3, False, False, ["is:new"], None, "is:new", 0, True),
            ("prop:", 0, "prop", False, [], "prop:due=", "prop:due=", 0, False),
            ("flag:", 0, "flags", False, [], "4", "flag:4", 0, True),
            ("xx", -2, False, True, ["deck:A", "tag:B"], None, '"deck:A" "tag:B"', 0, True),
            ("-tag:", -1, False, False, ["a", "b"], None, "-(tag:a OR tag:b)", 0, True),
            ("-deck:", -1, False, True, ["a", "b"], None, '-("deck:a" "deck:b")', 0, True),
        ]
        for op, cut, kind, quote, keys, value, expected, offset, run in cases:
            with self.subTest(op=op, kind=kind):
                vals = dict(remove_from_end_of_before=cut, dict_for_dialog=kind, surround_with_quotes=quote)
                original = vals.copy()
                d = SimpleNamespace(sel_keys_list=keys, sel_value_from_dict=value, neg=op.startswith("-"),
                                    addstar=False, just_returned_input_line_content=False, run_search_on_exit=True)
                result = apply_filter_dialog_result(op, " tail", vals, d, op.endswith("tag:"), op == "xx",
                                                    (False,) * 4, modify_deck=True)
                self.assertEqual(result, (expected + " tail", len(expected) + offset, run))
                self.assertEqual(vals, original)

    def test_note_with_field_or_card_and_skip(self):
        for op, selection, neg, expected, offset in [
            ("dnf:", "A_B", False, r'"note:New Type" "A\_B:**"', -2),
            ("dnc:", "card:Card 1", True, '-("note:New Type" "card:Card 1")', -1),
            ("dnc:", "", False, '"note:New Type"', 0),
            ("dnf:", "", False, '"note:New Type" ""', 0),
        ]:
            with self.subTest(selection=selection, op=op):
                result = format_note_card_or_field_result(op, op, " tail", len(op), "note:New Type", selection, neg)
                self.assertEqual(result, (expected + " tail", len(expected) + offset, False))


class SearchFlowTests(unittest.TestCase):
    """Run the actual trigger drivers with stand-ins for Anki's GUI imports."""

    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "src" / "onTextChange.py"
        spec = importlib.util.spec_from_file_location("src._test_search", path)
        search = self.search = importlib.util.module_from_spec(spec)
        modules = {
            "src.dialog__date": Mock(),
            "src.config": Mock(),
            "src.filter_dialog": Mock(),
            "src.overrides": Mock(),
            "src.helpers": Mock(),
            "aqt.qt": Mock(),
            "aqt.utils": Mock(),
            spec.name: search,
        }
        with patch("src.in_full_anki_with_gui", True), patch.dict(sys.modules, modules):
            spec.loader.exec_module(search)
        search.overrides.return_value = (False,) * 4
        search.gc.side_effect = lambda keys, default=False: {
            "modify_tag": True, "date range dialog for added: string": "dadded:",
        }.get(keys[-1], default)
        self.pending = []
        search.QTimer.singleShot.side_effect = lambda delay, fn: self.pending.append(fn)
        self.parent = Mock(spec=["form", "col", "isVisible", "onSearchActivated"])
        self.parent.col.models.allNames.return_value = ["Basic"]
        self.parent.col.models.byName.return_value = {
            "type": 0, "flds": [{"name": "Front"}, {"name": "Back"}], "tmpls": [{"name": "One"}],
        }
        self.complete = Mock()
        self.before = Mock()
        self.dialogs = []

        def create(**kwargs):
            dialog = Mock(neg=False, addstar=False, sel_value_from_dict=None, tooltip_after_exit_for_parent="",
                          just_returned_input_line_content=False, run_search_on_exit=True)
            self.dialogs.append(dialog)
            return dialog

        search.FilterDialog.side_effect = create

    def start(self, text):
        return self.search.open_search_edit_dialog_async(
            self.parent, True, True, text, len(text), self.complete, self.before
        )

    def finish(self, key=None):
        dialog = self.dialogs[-1]
        dialog.sel_keys_list = [key]
        dialog.finished.connect.call_args.args[0](int(key is not None))

    def test_ordinary_typing_and_replacement_keep_focus(self):
        self.assertFalse(self.start("ordinary"))
        self.complete.assert_not_called()
        self.search.regex_replacements = Mock(return_value=("done", 4, False))
        self.assertFalse(self.start("alias"))
        self.complete.assert_called_once_with("done", 4, False, dialog_opened=False)
        self.before.assert_not_called()

    def test_step_two_is_deferred_and_retains_reference(self):
        self.assertTrue(self.start("-dnf:"))
        self.finish("Basic")
        self.assertIs(self.parent._bettersearch_dialog, self.dialogs[0])
        self.complete.assert_not_called()
        self.assertEqual(len(self.dialogs), 1)
        self.pending.pop()()
        self.dialogs[1].open.assert_called_once()
        self.finish("Front")
        self.assertIsNone(self.parent._bettersearch_dialog)
        out = 'note:Basic "Front:**"'
        self.complete.assert_called_once_with(out, len(out) - 2, False, dialog_opened=True)
        self.before.assert_called_once()

    def test_all_note_types_inserts_one_field_separator(self):
        self.search.fieldnames.return_value = ["Front:", "Back:"]
        expected = '"Front:**"'
        self.assertTrue(self.start("-dnf:"))
        self.finish("--All Note Types--")
        self.pending.pop()()
        options = self.search.FilterDialog.call_args.kwargs["values_as_list_or_dict"]
        self.assertEqual(options, ["Front", "Back"])
        self.finish(options[0])
        self.complete.assert_called_once_with(expected, len(expected) - 2, False, dialog_opened=True)

        first, second = self.dialogs
        self.search.get_filter_dialog_output = Mock(side_effect=[first, second])
        result = self.search.onSearchEditTextChange(self.parent, True, True, "-dnf:", 5)
        self.assertEqual(result, (expected, len(expected) - 2, False))
        self.assertEqual(self.search.get_filter_dialog_output.call_args.kwargs["values_as_list_or_dict"], options)

    def test_cancel_either_step_and_skip_single_card(self):
        self.assertTrue(self.start("-dnf:"))
        self.finish()
        self.complete.assert_called_once_with(None, None, False, dialog_opened=True)
        self.complete.reset_mock()
        self.assertTrue(self.start("-dnf:"))
        self.finish("Basic")
        self.pending.pop()()
        self.finish()
        self.complete.assert_called_once_with(None, None, False, dialog_opened=True)
        self.complete.reset_mock()
        self.assertTrue(self.start("-dnc:"))
        self.finish("Basic")
        self.complete.assert_called_once_with("note:Basic", 10, False, dialog_opened=True)
        self.assertFalse(self.pending)

    def test_mobile_reads_live_line_and_restores_prior_signal_states(self):
        le = self.parent.form.searchEdit.lineEdit()
        le.text.return_value = "ta"
        le.cursorPosition.return_value = 4
        le.blockSignals.return_value = False
        self.parent.form.searchEdit.blockSignals.return_value = True
        self.search.is_mobile_mode = lambda: True
        for _ in range(3):
            self.search.handle_line_edit_change(self.parent, le, True)
        self.assertEqual(len(self.pending), 1)
        le.text.return_value = "tag:"
        self.pending.pop()()
        le.clearFocus.assert_called_once()
        self.finish("blue")
        le.setText.assert_called_once_with("tag:blue")
        self.assertEqual(le.blockSignals.call_args.args, (False,))
        self.assertEqual(self.parent.form.searchEdit.blockSignals.call_args.args, (True,))
        self.parent.onSearchActivated.assert_called_once()
        self.assertFalse(self.parent._bettersearch_guard.active)

    def test_desktop_keeps_exec_and_tuple(self):
        self.search.FilterDialog.side_effect = None
        d = self.search.FilterDialog.return_value
        d.sel_keys_list, d.neg, d.addstar = ["blue"], False, False
        d.run_search_on_exit = True
        result = self.search.onSearchEditTextChange(self.parent, True, True, "tag:", 4)
        self.assertEqual(result, ("tag:blue", 8, True))
        d.exec.assert_called_once()
        d.open.assert_not_called()


class MobileLayoutTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "src" / "filter_dialog.py"
        spec = importlib.util.spec_from_file_location("src._test_layout", path)
        module = importlib.util.module_from_spec(spec)
        qt = Mock(QDialog=object, QLineEdit=object)
        modules = {"aqt": Mock(), "aqt.qt": qt, "aqt.utils": Mock(),
                   "src.config": Mock(), "src.highlight_delegate": Mock()}
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(module)
        self.dialog = module.FilterDialog.__new__(module.FilterDialog)
        self.dialog.is_mobile = True
        self.dialog.list_widget = Mock()

    def test_uniform_rows_only_for_single_line_results(self):
        for keys, uniform in [(["a", "b"], True), (["a", "b\nsecond line"], False)]:
            with self.subTest(keys=keys):
                self.dialog.keys = keys
                self.dialog._configure_mobile_list()
                self.dialog.list_widget.setUniformItemSizes.assert_called_with(uniform)

    def test_failed_refresh_restores_previous_paint_state(self):
        widget = self.dialog.list_widget
        self.dialog._refresh_items = Mock(side_effect=ValueError("row"))
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                widget.reset_mock()
                widget.updatesEnabled.return_value = enabled
                with self.assertRaisesRegex(ValueError, "row"):
                    self.dialog.update_listwidget()
                self.assertEqual(widget.setUpdatesEnabled.call_args_list, [call(False), call(enabled)])

    def test_over_limit_warning_is_compact_and_clears_after_filtering(self):
        d = self.dialog
        d.label_not_all_shown = Mock()
        d.max_items = 750
        d.matched_items_in_list_widget = list(range(751))
        d.maybe_show_warning_about_hidden_tags()
        d.label_not_all_shown.setText.assert_called_once_with("Showing 750 of 751 matches")
        d.label_not_all_shown.setVisible.assert_called_with(True)
        d.matched_items_in_list_widget.pop()
        d.maybe_show_warning_about_hidden_tags()
        d.label_not_all_shown.setVisible.assert_called_with(False)
