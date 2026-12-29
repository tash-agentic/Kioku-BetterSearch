"""Keep the fork separate from AnkiWeb's numeric BetterSearch package."""

import json
import unittest
from pathlib import Path

from src import ADDON_NAME


SOURCE = Path(__file__).resolve().parents[1] / "src"


class AddonIdentityTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))

    def test_manual_updates_keep_the_same_non_ankiweb_package(self):
        # Anki uses the install directory to select IDs for its update request.
        self.assertEqual(self.manifest["package"], "kioku_bettersearch")
        self.assertNotIn("branch_index", self.manifest)
        self.assertEqual(self.manifest["homepage"], "https://github.com/tash-agentic/Kioku-BetterSearch")
        self.assertFalse((SOURCE / "meta.json").exists(), "Anki owns per-install metadata")

    def test_legacy_package_is_only_a_conflict(self):
        conflicts = self.manifest["conflicts"]
        self.assertIn("1052724801", conflicts)
        self.assertNotIn(self.manifest["package"], conflicts)
        other_fields = {k: v for k, v in self.manifest.items() if k != "conflicts"}
        self.assertNotIn("1052724801", json.dumps(other_fields))

    def test_installer_dialogs_and_settings_agree(self):
        schema = json.loads((SOURCE / "config.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(ADDON_NAME, "Kioku BetterSearch")
        self.assertEqual(self.manifest["name"], ADDON_NAME)
        self.assertEqual(schema["title"], ADDON_NAME)
