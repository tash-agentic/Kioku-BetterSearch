"""Qt-free search utilities. Matching extracted from filter_dialog.py (GPL-3.0-or-later).
Original work copyright 2018 Rene Schallner, modified 2019- ijgnd.
"""
from contextlib import contextmanager
from copy import deepcopy


class PendingTriggerGuard:
    """One pending tick, followed by one active search (possibly several dialogs)."""

    def __init__(self):
        self.pending = self.active = self._writing = False

    def schedule(self):
        if self.pending or self.active or self._writing:
            return False
        self.pending = True
        return True

    def begin(self):
        if not self.pending:
            return False
        self.pending = False
        self.active = True
        return True

    def finish(self):
        self.active = False

    @contextmanager
    def writing(self):
        previous = self._writing
        self._writing = True
        try:
            yield
        finally:
            self._writing = previous


def backfill_missing_nested_keys(current_conf, default_conf):
    result = deepcopy(current_conf)
    changed = False
    if isinstance(default_conf, dict):
        for group, settings in result.items():
            defaults = default_conf.get(group)
            if isinstance(settings, dict) and isinstance(defaults, dict):
                for key, value in defaults.items():
                    if key not in settings:
                        settings[key] = deepcopy(value)
                        changed = True
    return result, changed


def compose_preedit_text(committed_text: str, cursor_pos: int, preedit_text: str) -> str:
    pos = max(0, min(cursor_pos, len(committed_text)))
    return committed_text[:pos] + preedit_text + committed_text[pos:]


def emc(s):
    return s.replace("*", "\\*").replace("_", "\\_")


def maybe_add_spaced_between(before, insert_space_at_pos_in_old):
    return "" if len(before.rsplit("\n", 1)[-1]) == abs(insert_space_at_pos_in_old) else " "


def format_note_card_or_field_result(term, before, after, chars_to_del, model, selection, negate):
    """Combine prefixed note/card strings or a note and an unprefixed field."""
    offset = 0
    if term == "dnf:":
        model = emc(model)
        if selection:
            selection = emc(selection) + ":**"
            offset = -2
        selection = f'"{selection}"'
    elif " " in selection:
        selection = f'"{selection}"'
    if " " in model:
        model = f'"{model}"'
    out = " ".join(part for part in (model, selection) if part)
    if not out:
        return None, None, None
    if negate:
        out = f"-({out})"
        offset -= 1
    spaces = maybe_add_spaced_between(before, chars_to_del)
    prefix = before[:-chars_to_del] + spaces + out
    return prefix + after, len(prefix) + offset, False


def apply_filter_dialog_result(before, after, vals, d, tag_search, do_tag_deck_search,
                               override_flags, modify_deck: bool):
    """Read a selection snapshot and preserve the upstream insertion and cursor rules."""
    line_only, _, override_add_star, negate = override_flags
    exclusion = d.neg or negate
    trigger = d.run_search_on_exit
    cut = vals["remove_from_end_of_before"]
    prefix = before[:cut] if cut else before
    kind = vals["dict_for_dialog"]
    quote = vals["surround_with_quotes"]
    if kind in ("cfn", "ffn"):
        name, note = map(emc, d.sel_value_from_dict)
        if kind == "cfn":
            result = prefix[:-4] + f'("card:{name}" and "note:{note}")'
            return result + after, len(result), trigger
        result = prefix[:-4] + f'"note:{note}" "{name}:**"'
        return result + after, len(result) - 2, False
    if kind in ("is_with_explanations", "prop"):
        size = 3 if kind == "is_with_explanations" else 5
        result = prefix[:-size] + ("-" if exclusion else "") + d.sel_value_from_dict
        return result + after, len(result), False
    if kind == "flags":
        members = [d.inputline if line_only or d.just_returned_input_line_content else d.sel_value_from_dict]
    else:
        members = [emc(key) for key in d.sel_keys_list]
        if tag_search and any("(" in key or ")" in key for key in members):
            quote = True

    joiner = " "
    star = "*" if d.addstar and not override_add_star else ""
    for index, member in enumerate(members):
        if member in ("none", "filtered", "tag:none", "deck:filtered", "re:"):
            continue
        if before.endswith("tag:"):
            prefix = prefix[:-4]
            joiner = " OR "
            member = "tag:" + member
        elif before.endswith(("card:", "note:")):
            member += star
        elif before.endswith("deck:") and modify_deck:
            joiner = " " if exclusion else " OR "
            prefix = prefix[:-5]
            member = "deck:" + member + star
        elif before.endswith("field:"):
            member += "**"
        elif do_tag_deck_search:
            member += star
        members[index] = member
    if quote:
        members = [f'"{member}"' for member in members]
    merged = joiner.join(members)
    if exclusion:
        merged = f"-({merged})" if len(members) > 1 else f"-{merged}"
    result = prefix + merged
    return result + after, len(result), trigger


def process_search_string_withStart(search_terms, keys, endswith_sign, exclude_sign, startswith_sign, ignore_case=False):
    """inspired by find_in_files from sublimelesszk"""
    if ignore_case:
        search_terms = search_terms.lower()
    search_terms = split_search_terms_withStart(search_terms, endswith_sign, exclude_sign, startswith_sign)
    results = []
    for elem in keys:
        for presence, atstart, atend, term in search_terms:
            if term.islower():
                i = elem.lower()
            else:
                i = elem

            if presence:
                if term not in i:
                    break
                elif atstart and not i.startswith(term):
                    break
                elif atend and not i.endswith(term):
                    break
            else:  # Exclude only matches satisfying every requested anchor.
                if atstart and atend:
                    if i.startswith(term) and i.endswith(term):
                        break
                elif atstart:
                    if i.startswith(term):
                        break
                elif atend:
                    if i.endswith(term):
                        break
                elif term in i:
                    break
        else:
            results.append(elem)
    return results


def split_search_terms_withStart(search_string, endswith_sign, exclude_sign, startswith_sign):
    """
    Split a search-spec (for find in files) into tuples:
    (in_neg, at_start, at_end, string)
    in_neg: True: must be contained, False must not be contained
    at_start:
    at_end:
    string: what must (not) be contained
    """
    in_quotes = False
    in_neg = False

    at_start = False
    at_end = False

    pos = 0
    str_len = len(search_string)
    results = []
    current_snippet = ""

    literal_quote_sign = '"'

    while pos < str_len:
        if search_string[pos:].startswith(literal_quote_sign):
            in_quotes = not in_quotes
            if not in_quotes:
                # finish this snippet
                if current_snippet:
                    if current_snippet.endswith(endswith_sign):
                        current_snippet = current_snippet[: -len(endswith_sign)]
                        at_end = True
                    results.append((in_neg, at_start, at_end, current_snippet))
                    at_end = False
                in_neg = False
                current_snippet = ""
            pos += 1
        elif search_string[pos:].startswith(exclude_sign) and not in_quotes and not current_snippet:
            in_neg = True
            pos += 1
        elif search_string[pos:].startswith(startswith_sign) and not in_quotes and not current_snippet:
            at_start = True
            pos += 1
        elif search_string[pos] in (" ", "\t") and not in_quotes:
            # push current snippet
            if current_snippet:
                if current_snippet.endswith(endswith_sign):
                    current_snippet = current_snippet[: -len(endswith_sign)]
                    at_end = True
                results.append((in_neg, at_start, at_end, current_snippet))
                at_end = False
            in_neg = False
            at_start = False
            current_snippet = ""
            pos += 1
        else:
            current_snippet += search_string[pos]
            pos += 1
    if current_snippet:
        if current_snippet.endswith(endswith_sign):
            current_snippet = current_snippet[: -len(endswith_sign)]
            at_end = True
        results.append((in_neg, at_start, at_end, current_snippet))
    return [(not in_neg, at_start, at_end, s) for in_neg, at_start, at_end, s in results]
