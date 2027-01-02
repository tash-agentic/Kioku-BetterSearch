import copy

from aqt import mw
from aqt.utils import showInfo

from . import ADDON_NAME
from .config_validation import is_usable, repair_config, same_config, shipped_config
from .filter_logic import backfill_missing_nested_keys


old_conf_up_to_202303_to_new_conf_dict = {
    "--aliases Replace while typing": ["regex replacements while typing", "matching with normal strings: active"],
    "--aliases dictionary": ["regex replacements while typing", "matching with normal strings: dictionary"],
    "--aliases_regex Replace while typing": [
        "regex replacements while typing",
        "matching with regular expressions strings: active",
    ],
    "--aliases_regex dictionary": [
        "regex replacements while typing",
        "matching with regular expressions strings: dictionary",
    ],
    # "-Add Button to the Browser Search Bar": None,
    # "-Modify Search Bar": None,
    # "-Multiline bar Auto Search on space (only for Anki versions <=2.1.40)": None,
    # "-Multiline bar Height relative to default (when shown in Browser)": None,
    # "-Shortcut for Multi-bar mode: show fuzzy menu": None,
    "Multiline Dialog: use bigger typewriter font": [
        "multiline search window",
        "Multiline Dialog: use bigger typewriter font",
    ],
    "Multiline Dialog: shortcut: open window": ["browser shortcuts", "Multiline Dialog: shortcut: open window"],
    # "Multiline Dialog: show Filter Button (only for Anki versions <=2.1.40)": None,
    # "Multiline Dialog: show Button Bar": ["multiline search window", "Multiline Dialog: show Button Bar"],
    # "Multiline Dialog: Shortcut inside: Open History": None,  # do not reuse strange Alt+h
    # "also use in create filtered deck dialog": None,  # Now I always do this.
    # "autoadjust FilterDialog position": ["filter dialog", "autoadjust FilterDialog position"],
    "custom tag&deck string 1": ["custom search operators for custom filter dialogs", "custom tag&deck string 1"],
    "custom tag&deck string 2": ["custom search operators for custom filter dialogs", "custom tag&deck string 2"],
    "date range dialog for added: string": [
        "custom search operators for custom filter dialogs",
        "date range dialog for added: string",
    ],
    "date range dialog for edited: string": [
        "custom search operators for custom filter dialogs",
        "date range dialog for edited: string",
    ],
    "date range dialog for introduced: string": [
        "custom search operators for custom filter dialogs",
        "date range dialog for introduced: string",
    ],
    "date range dialog for rated: string": [
        "custom search operators for custom filter dialogs",
        "date range dialog for rated: string",
    ],
    "ignore upper and lower case (case insensitive search)": [
        "filter dialog",
        "filter dialog: ignore upper and lower case (case insensitive search)",
    ],
    "lines shown in filter dialog": ["filter dialog", "filter dialog: lines shown"],
    # "modifier for override autosearch default": None,
    # "modifier for override add * default":  None,
    # "modifier for negate": None,
    # "modifier for insert current text only": None,
    # "modify: window opened by search strings triggers search by default": None,
    "modify_card": ["open filter dialog after typing these search operators", "modify_card"],
    "modify_deck": ["open filter dialog after typing these search operators", "modify_deck"],
    "modify_field": ["open filter dialog after typing these search operators", "modify_field"],
    "modify_flag": ["open filter dialog after typing these search operators", "modify_flag"],
    "modify_is": ["open filter dialog after typing these search operators", "modify_is"],
    "modify_is__show_explanations": [
        "open filter dialog after typing these search operators",
        "modify_is__show_explanations",
    ],
    "modify_note": ["open filter dialog after typing these search operators", "modify_note"],
    "modify_props": ["open filter dialog after typing these search operators", "modify_props"],
    "modify_tag": ["open filter dialog after typing these search operators", "modify_tag"],
    # "shortcut - focus search box and card selector dialog": None,  # no one is using those and they might interfer with other addons
    # "shortcut - focus search box and deck selector dialog": None,
    # "shortcut - focus search box and note selector dialog": None,
    # "shortcut - focus search box and tag selector dialog": None,
    # "shortcut - focus search box and tag/deck selector dialog": None,
    # "shortcut - focus search box and prop dialog": None,
    # "shortcut - focus search box and is dialog": None,
    # "shortcut - focus search box and card from note dialog": None,
    # "shortcut - focus search box and field from note dialog": None,
    # "shortcut - focus search box and date added dialog": None,
    # "shortcut - focus search box and date edited dialog": None,
    # "shortcut - focus search box and date introduced dialog": None,
    # "shortcut - focus search box and date rated dialog": None,
    # "shortcut - select entry from history in fuzzy dialog": ["browser shortcuts", "shortcut - select entry from history in fuzzy dialog"],
    # "shortcuts trigger search by default": None,
    "tag dialog exit on re:": ["filter dialog", "filter dialog for tags: exit on typing re:"],
    # "tag insertion - add '*' to matches": None,
}


# Flat settings without a grouped replacement.
obsolete_flat_settings = (
    "-Add Button to the Browser Search Bar",
    "-Modify Search Bar",
    "-Multiline bar Auto Search on space (only for Anki versions <=2.1.40)",
    "-Multiline bar Height relative to default (when shown in Browser)",
    "-Shortcut for Multi-bar mode: show fuzzy menu",
    "Multiline Dialog: show Filter Button (only for Anki versions <=2.1.40)",
    "Multiline Dialog: show Button Bar",
    "Multiline Dialog: Shortcut inside: Open History",
    "also use in create filtered deck dialog",
    "autoadjust FilterDialog position",
    "modifier for override autosearch default",
    "modifier for override add * default",
    "modifier for negate",
    "modify: window opened by search strings triggers search by default",
    "shortcut - focus search box and card selector dialog",
    "shortcut - focus search box and deck selector dialog",
    "shortcut - focus search box and note selector dialog",
    "shortcut - focus search box and tag selector dialog",
    "shortcut - focus search box and tag/deck selector dialog",
    "shortcut - focus search box and prop dialog",
    "shortcut - focus search box and is dialog",
    "shortcut - focus search box and card from note dialog",
    "shortcut - focus search box and field from note dialog",
    "shortcut - focus search box and date added dialog",
    "shortcut - focus search box and date edited dialog",
    "shortcut - focus search box and date introduced dialog",
    "shortcut - focus search box and date rated dialog",
    "shortcut - select entry from history in fuzzy dialog",
    "shortcuts trigger search by default",
    "tag insertion - add '*' to matches",
)


##### update to new config from 2024-04


def migrate_flat_settings(conf, default_conf, schema=None):
    """Move flat settings into their groups without touching anything else.

    Returns (new settings, whether flat settings were found). A grouped value that
    differs from the default is newer than the flat one and wins.
    """
    result = copy.deepcopy(conf)
    found = False
    for old_key, (group, key) in old_conf_up_to_202303_to_new_conf_dict.items():
        if old_key not in result:
            continue
        found = True
        value = result.pop(old_key)
        default = default_conf[group][key]
        settings = result.setdefault(group, {})
        if (same_config(settings.get(key, default), default)
                and is_usable(group, key, value, default_conf, schema)):
            settings[key] = value
    for old_key in obsolete_flat_settings:
        if old_key in result:
            found = True
            del result[old_key]
    return result, found


def maybe_update_config():
    old_conf = mw.addonManager.getConfig(__name__)
    if not old_conf:
        return

    default_conf, schema = shipped_config()
    repaired = repair_config(old_conf, default_conf, schema)
    migrated, found_flat_settings = migrate_flat_settings(repaired, default_conf, schema)
    new_conf, _ = backfill_missing_nested_keys(migrated, default_conf)
    if same_config(new_conf, old_conf):
        return
    mw.addonManager.writeConfig(__name__, new_conf)
    if found_flat_settings:
        showInfo(f"{ADDON_NAME} updated your configuration. Please review the settings.")
