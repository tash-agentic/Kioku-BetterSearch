"""Validation, repair and import of settings, without aqt or Qt."""
import copy
import unittest

from src.config_validation import (
    MAX_INTEGER,
    ignored_settings_message,
    import_config,
    repair_config,
    same_config,
    shipped_config,
)

LEGACY_SWITCH = "use gui config window instead of built-in dialog"
REPLACEMENTS = "matching with normal strings: dictionary"


class ConfigValidationTests(unittest.TestCase):
    def setUp(self):
        self.defaults, self.schema = shipped_config()
        self.current = copy.deepcopy(self.defaults)
        self.current["updates"] = {"auto_update": False, "update_channel": "nightly"}
        self.current["regex replacements while typing"][REPLACEMENTS] = {"a": "added:1"}

    def load(self, imported):
        return import_config(self.current, self.defaults, imported, self.schema)

    def test_shipped_defaults_pass_their_own_validation(self):
        result, ignored = self.load(self.defaults)
        self.assertEqual(result, self.defaults)
        self.assertEqual(ignored, [])
        self.assertTrue(same_config(repair_config(self.defaults, self.defaults, self.schema), self.defaults))

    def test_export_then_import_restores_every_setting(self):
        result, ignored = import_config(self.defaults, self.defaults, self.current, self.schema)
        self.assertEqual(result, self.current)
        self.assertEqual(ignored, [])

    def test_every_number_the_dialog_can_export_can_be_imported(self):
        for lines in (0, 9, 5001, 6000, MAX_INTEGER):
            with self.subTest(lines=lines):
                exported = copy.deepcopy(self.current)
                exported["filter dialog"]["filter dialog: lines shown"] = lines
                self.assertEqual(self.load(exported), (exported, []))

    def test_schema_allows_the_whole_range_of_the_dialog(self):
        lines = self.schema["properties"]["filter dialog"]["properties"]["filter dialog: lines shown"]
        self.assertEqual((lines["minimum"], lines["maximum"]), (0, MAX_INTEGER))

    def test_partial_import_keeps_current_settings_and_does_not_mutate_inputs(self):
        imported = {"misc": {"mobile mode": "on"}}
        snapshots = copy.deepcopy((self.current, self.defaults, imported))
        result, _ = self.load(imported)
        self.assertEqual((self.current, self.defaults, imported), snapshots)
        self.assertEqual(result["misc"]["mobile mode"], "on")
        self.assertEqual(result["updates"], self.current["updates"])

    def test_imported_replacements_replace_the_current_ones(self):
        group = "regex replacements while typing"
        result, _ = self.load({group: {REPLACEMENTS: {"b": "edited:1"}}})
        self.assertEqual(result[group][REPLACEMENTS], {"b": "edited:1"})

    def test_invalid_values_are_rejected_with_the_setting_name(self):
        lines = "filter dialog: lines shown"
        cases = (
            ("misc", "oops", "misc"),
            ("misc", None, "misc"),
            ("misc", {"mobile mode": "sometimes"}, "mobile mode"),
            ("misc", {"mobile mode": ["on"]}, "mobile mode"),
            ("updates", {"auto_update": 1}, "auto_update"),
            ("updates", {"auto_update": "false"}, "auto_update"),
            ("updates", {"update_channel": "beta"}, "update_channel"),
            ("updates", {"update_channel": None}, "update_channel"),
            ("filter dialog", {lines: True}, lines),
            ("filter dialog", {lines: 750.5}, lines),
            ("filter dialog", {lines: -1}, lines),
            ("filter dialog", {lines: MAX_INTEGER + 1}, lines),
            ("regex replacements while typing", {REPLACEMENTS: []}, REPLACEMENTS),
            ("regex replacements while typing", {REPLACEMENTS: {"a": 1}}, REPLACEMENTS),
        )
        for group, value, name in cases:
            with self.subTest(group=group, value=value):
                with self.assertRaises(ValueError) as caught:
                    self.load({group: value, "browser shortcuts": {}})
                self.assertIn(name, str(caught.exception))
                self.assertIn("Nothing was imported", str(caught.exception))

    def test_one_invalid_value_rejects_the_whole_file(self):
        with self.assertRaises(ValueError):
            self.load({"misc": {"mobile mode": "on"}, "updates": {"auto_update": "no"}})

    def test_empty_or_unrecognized_files_are_rejected(self):
        for value in ([], "text", None, 1, {}, {"misc": {}}, {"other": {"a": 1}},
                      {"misc": {"other": 1}}, {"misc": {LEGACY_SWITCH: True}}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.load(value)

    def test_unknown_entries_are_ignored_and_listed(self):
        result, ignored = self.load({"misc": {"mobile mode": "on", "other": None}, "gone": 1})
        self.assertEqual(ignored, ["misc > other", "gone"])
        self.assertNotIn("gone", result)
        self.assertNotIn("other", result["misc"])
        message = ignored_settings_message([f"entry {n}" for n in range(12)])
        self.assertIn("and 2 more", message)

    def test_old_exports_lose_the_removed_switch_and_old_channel_name(self):
        for channel in ("dev", "DEV", " Dev ", "Nightly"):
            with self.subTest(channel=channel):
                exported = copy.deepcopy(self.defaults)
                exported["updates"]["update_channel"] = channel
                exported["misc"][LEGACY_SWITCH] = False
                result, ignored = self.load(exported)
                self.assertEqual(result["updates"]["update_channel"], "nightly")
                self.assertNotIn(LEGACY_SWITCH, result["misc"])
                self.assertEqual(ignored, [])

    def test_repair_only_changes_unusable_values(self):
        broken = copy.deepcopy(self.current)
        broken["misc"] = "oops"
        broken["updates"]["update_channel"] = "beta"
        broken["filter dialog"]["filter dialog: lines shown"] = 200000
        broken["regex replacements while typing"][REPLACEMENTS] = {"a": "added:1", "b": 2}
        broken["custom group"] = {"kept": 1, "empty": None}
        broken["empty"] = None
        snapshot = copy.deepcopy(broken)
        result = repair_config(broken, self.defaults, self.schema)
        self.assertEqual(broken, snapshot)
        expected = copy.deepcopy(self.current)
        expected["updates"]["update_channel"] = "stable"
        expected["filter dialog"]["filter dialog: lines shown"] = 200000
        expected["custom group"] = {"kept": 1}
        self.assertEqual(result, expected)

    def test_import_also_repairs_broken_current_settings(self):
        self.current["misc"] = "oops"
        result, _ = self.load({"updates": {"auto_update": True}})
        self.assertEqual(result["misc"], self.defaults["misc"])


if __name__ == "__main__":
    unittest.main()
