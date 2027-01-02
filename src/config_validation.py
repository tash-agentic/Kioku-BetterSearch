"""Validate, repair and import saved settings. Keep this module free of aqt and Qt.

The shipped config.json decides which settings exist and what type each one has.
config.schema.json only adds limits (allowed values, minimum, maximum).
"""
import copy
import json
from pathlib import Path

# Settings that were removed from config.json but may still be saved by older installs.
REMOVED_SETTINGS = (
    ("misc", "use gui config window instead of built-in dialog"),
)
_CHANNEL_ALIASES = {"stable": "stable", "nightly": "nightly", "dev": "nightly"}
_MAX_LISTED = 10
# The largest whole number the settings dialog can show. config.schema.json uses it as well.
MAX_INTEGER = 99999


def shipped_config():
    """Return the packaged defaults and schema."""
    root = Path(__file__).resolve().parent
    return tuple(
        json.loads((root / name).read_text(encoding="utf-8"))
        for name in ("config.json", "config.schema.json")
    )


def _normalize_legacy(conf):
    """Return a copy without removed settings and with the current channel names."""
    result = copy.deepcopy(conf)
    for group, key in REMOVED_SETTINGS:
        if isinstance(result.get(group), dict):
            result[group].pop(key, None)
    updates = result.get("updates")
    if isinstance(updates, dict):
        channel = updates.get("update_channel")
        if isinstance(channel, str):
            updates["update_channel"] = _CHANNEL_ALIASES.get(channel.strip().lower(), channel)
    return result


def same_config(first, second):
    """Compare like JSON. Plain == would treat 1 and true as the same value."""
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def _limits(schema, group, key):
    node = schema
    for name in ("properties", group, "properties", key):
        node = node.get(name) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else {}


def type_problem(value, default):
    """Explain why a value has the wrong type for a setting, or return None."""
    # bool is a subclass of int, so it has to be handled first.
    if isinstance(default, bool):
        return None if isinstance(value, bool) else "must be true or false"
    if isinstance(default, int):
        return None if type(value) is int else "must be a whole number"
    if isinstance(default, float):
        return None if type(value) in (int, float) else "must be a number"
    if isinstance(default, str):
        return None if isinstance(value, str) else "must be text"
    if isinstance(default, list):
        return None if isinstance(value, list) else "must be a list"
    if isinstance(default, dict):
        # The only free-form objects are the text replacement dictionaries.
        if isinstance(value, dict) and all(isinstance(item, str) for item in value.values()):
            return None
        return "must be an object that maps text to text"
    return None


def _choice_problem(value, limits):
    choices = limits.get("enum")
    if choices and value not in choices:
        return "must be one of: " + ", ".join(str(choice) for choice in choices)
    return None


def _range_problem(value, limits):
    low, high = limits.get("minimum"), limits.get("maximum")
    if low is not None and value < low:
        return f"must be at least {low}"
    if high is not None and value > high:
        return f"must be at most {high}"
    return None


def is_usable(group, key, value, default_conf, schema=None):
    """Tell whether the add-on can work with a saved value. Ranges are not checked."""
    return not (type_problem(value, default_conf[group][key])
                or _choice_problem(value, _limits(schema, group, key)))


def repair_config(conf, default_conf, schema=None):
    """Return a usable copy of saved settings, changing only what is unusable.

    Settings the add-on does not know are kept. Numbers outside the supported
    range are kept too, because they may still work and the user may have chosen them.
    """
    if not isinstance(conf, dict):
        return copy.deepcopy(default_conf)
    result = _normalize_legacy(conf)
    for group, defaults in default_conf.items():
        if group not in result:
            continue
        settings = result[group]
        if not isinstance(settings, dict):
            result[group] = copy.deepcopy(defaults)
            continue
        for key, default in defaults.items():
            if key not in settings:
                continue
            value = settings[key]
            if is_usable(group, key, value, default_conf, schema):
                continue
            if isinstance(default, dict) and isinstance(value, dict):
                # Keep the usable replacements instead of discarding all of them.
                settings[key] = {k: v for k, v in value.items() if isinstance(v, str)}
            else:
                settings[key] = copy.deepcopy(default)
    # The settings dialog has no widget for null, so a leftover null stops it from opening.
    result = {group: value for group, value in result.items() if value is not None}
    for group, settings in result.items():
        if isinstance(settings, dict):
            result[group] = {key: value for key, value in settings.items() if value is not None}
    return result


def _listing(lines):
    shown = [f"- {line}" for line in lines[:_MAX_LISTED]]
    if len(lines) > _MAX_LISTED:
        shown.append(f"- and {len(lines) - _MAX_LISTED} more")
    return "\n".join(shown)


def _preview(value):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 40 else text[:37] + "..."


def import_config(current_conf, default_conf, imported_conf, schema=None):
    """Apply an imported JSON object to the current settings, all or nothing.

    Returns (new settings, names of ignored unknown settings). Settings missing from
    the import keep their current value. Raises ValueError with a message for the
    user if any recognized setting is invalid or nothing is recognized.
    """
    if not isinstance(imported_conf, dict):
        raise ValueError("Nothing was imported. The file must contain a JSON object with settings.")
    accepted, problems, ignored = [], [], []
    for group, settings in _normalize_legacy(imported_conf).items():
        if group not in default_conf:
            ignored.append(group)
            continue
        if not isinstance(settings, dict):
            problems.append(f"{group}: must be a group of settings, not {_preview(settings)}")
            continue
        for key, value in settings.items():
            if key not in default_conf[group]:
                ignored.append(f"{group} > {key}")
                continue
            limits = _limits(schema, group, key)
            problem = (type_problem(value, default_conf[group][key])
                       or _choice_problem(value, limits)
                       or _range_problem(value, limits))
            if problem:
                problems.append(f"{group} > {key}: {problem}, not {_preview(value)}")
            else:
                accepted.append((group, key, value))
    if problems:
        raise ValueError("Nothing was imported. Fix these settings in the file:\n\n" + _listing(problems))
    if not accepted:
        raise ValueError("Nothing was imported. The file contains no settings for this add-on.")
    result = repair_config(current_conf, default_conf, schema)
    for group, key, value in accepted:
        result.setdefault(group, {})[key] = copy.deepcopy(value)
    return result, ignored


def ignored_settings_message(ignored):
    return ("Settings imported. These entries were ignored because this version "
            "does not use them:\n\n" + _listing(ignored))
