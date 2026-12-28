import re
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass

from .filter_logic import (
    PendingTriggerGuard,
    apply_filter_dialog_result,
    format_note_card_or_field_result,
    maybe_add_spaced_between,
)
from .platform_utils import is_mobile_mode

from . import in_full_anki_with_gui

if in_full_anki_with_gui:
    from aqt.qt import QGuiApplication, QTimer
    from aqt.utils import tooltip
    from .filter_dialog import FilterDialog
    from .overrides import overrides
    from .config import gc
else:
    from .config_substitute import gc

from .dialog__date import get_date_range_string, open_date_range_dialog_async
from .helpers import (
    # this is the order in helpers.py
    cardnames,
    decknames,
    tags,
    is_values,
    is_values_with_explanations,
    props,
    fieldnames,
    details_about_searching_fields,
)


class Object:
    pass


def get_filter_dialog_output(
    parent=None,
    parent_is_browser=False,
    values_as_list_or_dict=None,
    windowtitle="",
    adjPos=False,
    show_star=False,
    check_star=False,
    infotext="",
    show_prepend_minus_button=True,
    check_prepend_minus_button=False,
    show_run_search_on_exit=True,
    sort_vals=True,
    multi_selection_enabled=True,
    context="",
):
    if in_full_anki_with_gui:
        d = FilterDialog(
            parent=parent,
            parent_is_browser=parent_is_browser,
            values_as_list_or_dict=values_as_list_or_dict,
            windowtitle=windowtitle,
            adjPos=adjPos,
            show_star=show_star,
            check_star=check_star,
            infotext=infotext,
            show_prepend_minus_button=show_prepend_minus_button,
            check_prepend_minus_button=check_prepend_minus_button,
            show_run_search_on_exit=show_run_search_on_exit,
            sort_vals=sort_vals,
            multi_selection_enabled=multi_selection_enabled,
            context=context,
        )
        if d.exec():
            return d
        else:
            return None
    else:
        if isinstance(input.test_output_key_list, list) and isinstance(
            input.test_output_key_list[0], list
        ):  # nested lists only for dnf:/dnc:
            keylist = input.test_output_key_list[input.counter]
            input.counter += 1
        else:
            keylist = input.test_output_key_list
        d = Object()
        d.tooltip_after_exit_for_parent = None
        d.run_search_on_exit = True
        # class input is defined in code for testing
        d.just_returned_input_line_content = input.test_manual_regular_accept
        d.inputline = input.test_manual_just_line
        d.sel_keys_list = keylist
        d.sel_value_from_dict = input.test_output_sel_value_from_dict
        d.neg = (
            check_prepend_minus_button
            if not input.test_manual_override_in_dialog_for_neg
            else not check_prepend_minus_button
        )
        d.addstar = input.test_manual_override_in_dialog_for_star
        return d


def _note_selection(parent, values, title, info, prefix, sort, negate, context, all_value):
    d = yield dict(
        parent=parent, parent_is_browser=True, values_as_list_or_dict=values,
        windowtitle=title, infotext=info, sort_vals=sort,
        check_prepend_minus_button=negate, context=context,
    )
    if not d or not d.sel_keys_list:
        return None
    if d.sel_keys_list == [all_value]:
        return all_value, "", False
    line_only, _, toggle_star, override_negate = overrides()
    out = d.sel_value_from_dict or " ".join(d.sel_keys_list)
    if line_only or d.just_returned_input_line_content or (d.addstar ^ toggle_star):
        out += "*"
    return d.sel_keys_list[0], prefix + out, override_negate or d.neg


def _note_dialogs(parent, col, term, before, after, chars_to_del, prefixed_with_minus):
    field = term == "dnf:"
    remaining = ("field (if the note has more than one field)." if field else
                 "only if the note has multiple cards/card templates.")
    all_notes = "--All Note Types--"
    first = yield from _note_selection(
        parent, [all_notes] + col.models.allNames(), "Anki: Step 1: Select Note Type to search",
        f"<span>In a first step select the note type to search. After this you'll see a dialog "
        f"to narrow by {remaining}</span>", "note:", True, prefixed_with_minus, "note", all_notes,
    )
    if not first:
        return None, None, None
    name, model, model_neg = first
    nt = col.models.byName(name) if model else None
    all_cards = "--All the Card Types--"
    selection, negate = "", False
    if field:
        # fieldnames() includes the separator for field:, but dnf: adds its own.
        fields = ([f["name"] for f in nt["flds"]] if nt else
                  [name.removesuffix(":") for name in fieldnames(col)])
        if not nt or len(fields) > 1:
            second = yield from _note_selection(
                parent, [all_cards] + fields if nt else fields,
                "Anki: Step 2: Select Field Name to search",
                'Select a field name. After closing this dialog, replace the text between '
                'the stars in "fieldname:**" to limit the search.',
                "", False, model_neg, "field", all_cards if nt else None,
            )
            if not second:
                return None, None, None
            _, selection, negate = second
    elif nt and nt["type"] == 1:
        tooltip("You selected a cloze note type. To match only c2 clozes add&nbsp;&nbsp;card:2",
                parent=parent)
    elif not nt or len(nt["tmpls"]) > 1:
        if nt:
            cards = {all_cards: all_cards}
            for index, template in enumerate(nt["tmpls"], 1):
                cards[f"{index:02}: {template['name']}"] = template["name"]
        else:
            cards = cardnames(col)
        second = yield from _note_selection(
            parent, cards, "Anki: Step 2: Select Card Type to search",
            "After having selected the note types to search now select the card template/type/name you want to search.",
            "card:", not nt, model_neg, "card", all_cards,
        )
        if not second:
            return None, None, None
        _, selection, negate = second
    return format_note_card_or_field_result(term, before, after, chars_to_del, model, selection, negate)


@dataclass
class _DateRequest:
    operator: str
    before: str
    after: str
    length: int
    negate: bool


def get_date_range(parent, col, search_operator, before, after, chars_to_del, prefixed_with_minus):
    if in_full_anki_with_gui:
        test_lower = test_upper = test_custom_datetime = None
    else:
        # class input is defined in testing code
        test_lower = input.test_date_lower
        test_upper = input.test_date_upper
        test_custom_datetime = input.test_custom_datetime

    success, searchtext, TriggerSearchAfter = get_date_range_string(
        parent, col, search_operator, prefixed_with_minus, test_lower, test_upper, test_custom_datetime
    )
    if not success:
        return (None, None, None)
    else:
        _, override_autosearch_default, _, _ = overrides()
        if override_autosearch_default:
            TriggerSearchAfter ^= True
        spaces = maybe_add_spaced_between(before, chars_to_del)
        remove_these = chars_to_del + 1 if prefixed_with_minus else chars_to_del
        new_text = before[:-remove_these] + spaces + searchtext + after
        if chars_to_del == len(before):  # whole before will be deleted -> no leading space required
            spaces = ""
        newpos = len(before[:-chars_to_del] + spaces + searchtext)
        return (new_text, newpos, TriggerSearchAfter)


def matches_search_operator(before, term):
    if before in [term, f"-{term}"]:
        return True
    # in my multiline dialog users can type RETURN or TAB
    if before[-(len(term) + 1) :] in [f" {term}", f"\n{term}", f"\t{term}"]:
        return True
    # handle -
    if before[-(len(term) + 2) :] in [f" -{term}", f"\n-{term}", f"\t-{term}"]:
        return True


def minus_precedes_search_operator(before, term):
    if before == f"-{term}":
        return True
    if before[-(len(term) + 2) :] in [f" -{term}", f"\n-{term}", f"\t-{term}"]:
        return True


def regex_replacements(before, after):
    # This offers similar functionality to
    #     - my addon "browser search aliases/abbreviations", https://ankiweb.net/shared/info/546509374
    #       difference: the search aliases replaces only when you execute the search
    #       I'm not sure if this is worse, e.g. maybe I don't know that the orange flag has the number two.
    #       Direct replacements after each character typed means I'll never have an understandable term like "florange"
    #       in a longer search term that I might want to check ...
    #     - Symbols as you type, https://ankiweb.net/shared/info/2040501954
    #       difference: "Symbols as you type" does not offer a regex replacement in 2024-02
    #       Both addons can be used at the same time.

    if gc(["regex replacements while typing", "matching with normal strings: active"]) and not after:
        alias_dict = gc(["regex replacements while typing", "matching with normal strings: dictionary"])
        if alias_dict and isinstance(alias_dict, dict):
            """
            the following doesn't make sense here because I replace after each char typed
            so I can never get to longer strings (as in my separate alias addon)
            # sort dict by length of keys, so that "added:1" is replaced before "added:"
            # in python 3.7 keeps insertion order
            # for original in sorted(alias_dict, key=len, reverse=True):
            for abbrev in sorted(alias_dict, key=lambda k: len(alias_dict[k]), reverse=True):
                repl = alias_dict[abbrev]
                if ...
            """
            for abbrev, repl in alias_dict.items():
                if before == abbrev or before.endswith(f" {abbrev}"):
                    before = before.replace(abbrev, repl)
                    new_text = before + after
                    newpos = len(before + after)
                    return (new_text, newpos, False)  # False here means: do not trigger search

    """
    e.g.:

        --aliases_regex dictionary": {
            "aa(\\d{1,4})(?= |$)" : "added:\\1",
            "ee(\\d{1,4})(?= |$)" : "edited:\\1",
            "ii(\\d{1,4})(?= |$)" : "introduced:\\1",
            "rr(\\d{1,4})(?= |$|:)" : "rated:\\1",
            "nid(\\d{13})(?= |$)" : "nid:\\1",
            "cid(\\d{13})(?= |$)" : "cid:\\1",
            "due(\\!?=?>?<?-?)(?=\\d{1,4})" : "prop:due\\1",
            "laps(\\!?=?>?<?-?)(?=\\d{1,4})" : "prop:lapses\\1",
            "lapses(\\!?=?>?<?-?)(?=\\d{1,4})" : "prop:lapses\\1",
            "ease(\\!?=?>?<?-?)(?=\\d{1,4})" : "prop:ease\\1",
            "ivl(\\!?=?>?<?-?)(?=\\d{1,4})" : "prop:ivl\\1",
            "isdue(?= |$)": "is:due",
            "isnew(?= |$)": "is:new",
            "islearn(?= |$)" : "is:learn",
            "isreview(?= |$)" : "is:review",
            "issuspended(?= |$)" : "is:suspended",
            "issuspend(?= |$)" : "is:suspended",
            "isburied(?= |$)" : "is:buried",
            "isbury(?= |$)" : "is:buried",
            "flag(\\d{1,2})(?= |$)": "flag:\\1",
            "flred(?= |$)" : "flag:1",
            "florange(?= |$)" : "flag:2",
            "flgreen(?= |$)" : "flag:3",
            "flblue(?= |$)" : "flag:4",
            "flpink(?= |$)" : "flag:5",
            "flturquoise(?= |$)" : "flag:6",
            "fltur(?= |$)" : "flag:6",
            "flpurple(?= |$)" : "flag7",
            "flpurp(?= |$)" : "flag7",
            "flpur(?= |$)" : "flag7",
            "flpu(?= |$)" : "flag7",
            "flp(?= |$)" : "flag7",
            "retag:": "tag:re:"
        },
    """
    if gc(["regex replacements while typing", "matching with regular expressions strings: active"]) and not after:
        regex_alias_dict = gc(
            ["regex replacements while typing", "matching with regular expressions strings: dictionary"]
        )
        if regex_alias_dict and isinstance(regex_alias_dict, dict):
            for abbrev, repl in regex_alias_dict.items():
                before, number_replacements = re.subn(abbrev, repl, before)
                if number_replacements:
                    new_text = before + after
                    newpos = len(before + after)
                    return (new_text, newpos, False)


def _search_steps(
    parent, move_dialog_in_browser, include_filtered_in_deck, input_text, cursorpos, from_button=False
):
    """
    parent: Browser, filtered_deck.FilteredDeckConfigDialog
    """
    col = parent.col

    if cursorpos is None:
        before = input_text
        after = ""
    else:
        before = input_text[:cursorpos]
        after = input_text[cursorpos:]

    did_regex_replacements = regex_replacements(before, after)
    if did_regex_replacements:
        # new_text, newpos, do_not_trigger_search
        return (did_regex_replacements[0], did_regex_replacements[1], False)

    if after and not after.startswith(" "):
        after = " " + after

    vals = {}

    for abbrev in ["dnf:", "dnc:"]:
        if before[-4:] == abbrev:
            prefixed_with_minus = True if minus_precedes_search_operator(before, abbrev) else False
            char_to_del = len(abbrev) + 1 if prefixed_with_minus else len(abbrev)
            return (yield from _note_dialogs(parent, col, abbrev, before, after, char_to_del, prefixed_with_minus))

    for dialog_abbrev, anki_search_operator in {
        gc(
            ["custom search operators for custom filter dialogs", "date range dialog for added: string"]
        ): "added",  # dadded:
        gc(
            ["custom search operators for custom filter dialogs", "date range dialog for edited: string"]
        ): "edited",  # dedited:
        gc(
            ["custom search operators for custom filter dialogs", "date range dialog for rated: string"]
        ): "rated",  # drated:
        gc(
            ["custom search operators for custom filter dialogs", "date range dialog for introduced: string"]
        ): "introduced",  # dintroduced:
        gc(
            ["custom search operators for custom filter dialogs", "date range dialog for resched: string"]
        ): "resched",  # dresched, resched: introduced for 2.1.41
    }.items():
        if dialog_abbrev and matches_search_operator(before, dialog_abbrev):
            length = len(dialog_abbrev)
            prefixed_with_minus = True if minus_precedes_search_operator(before, dialog_abbrev) else False
            return (yield _DateRequest(anki_search_operator, before, after, length, prefixed_with_minus))

    do_tag_deck_search = False
    for tag_deck_term in [
        gc(["custom search operators for custom filter dialogs", "custom tag&deck string 1"], ""),
        gc(["custom search operators for custom filter dialogs", "custom tag&deck string 2"], ""),
    ]:
        if tag_deck_term and tag_deck_term == before[-len(tag_deck_term) :]:
            do_tag_deck_search = tag_deck_term
            prefixed_with_minus = True if minus_precedes_search_operator(before, tag_deck_term) else False
            remove_from_end = len(tag_deck_term) + 1 if prefixed_with_minus else len(tag_deck_term)
            break
    if do_tag_deck_search:
        """
        vals = {
            "remove_from_end_of_before": number of characters to delete from the text before inserting
                                    the selection. E.g. if the user had typed in "xx" and then
                                    "tag:hallo" will be inserted the "xx" part must be removed
                                    beforehand
                                    if nothing to remove you must set it to "0".
            "insert_space_at_pos_in_before": before inserting selected additional search string

            "dict_for_dialog": if True use a string that describes it: I use this string for
                            an if-loop after the dialog closes.
            "values_for_filter_dialog": tags(col, True) + decknames(col, include_filtered_in_deck, True),
            "surround_with_quotes": ,
            "infotext": text that is shown over the filterbar
            "windowtitle":
            "show_prepend_minus_button": whether the checkbox left from the ok button is SHOWN
            "check_prepend_minus_button": whether the checkbox left from the ok button is CHECKED
            "show_star": whether the checkbox left from the ok button is SHOWN
            "check_star": whether the checkbox left from the ok button is CHECKED
            "sort_vals": whether vals are sorted alphabetically in the filter dialog
        }
        """

        vals = {
            "remove_from_end_of_before": int(f"-{remove_from_end}"),
            "insert_space_at_pos_in_before": 0,
            "dict_for_dialog": False,
            "values_for_filter_dialog": tags(col, True) + decknames(col, include_filtered_in_deck, True),
            "surround_with_quotes": True,
            "infotext": False,
            "windowtitle": "Anki: Select from decks and tags",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,  # deck: and tag: also match subdecks, * only needed for exclusion: -deck:xyz::*
            "check_star": False,
            "sort_vals": True,
            "context": "tag_and_deck_xx",
        }

    if matches_search_operator(before, "field:") and (
        gc(["open filter dialog after typing these search operators", "modify_field"]) or from_button
    ):
        field_infotext = """
<div><b>This dialog inserts the field name to search. After closing the dialog you <br>
should enter the actual search term for the field</b>. By default this add-on adds "**"
which doesn't limit your search. You must put your search term between the "**".</div>
"""
        prefixed_with_minus = True if minus_precedes_search_operator(before, "field:") else False
        vals = {
            "remove_from_end_of_before": -7 if prefixed_with_minus else -6,
            "insert_space_at_pos_in_before": -6,
            "dict_for_dialog": False,
            "values_for_filter_dialog": fieldnames(col),
            "surround_with_quotes": True,
            "infotext": field_infotext + details_about_searching_fields,
            "windowtitle": "Anki: Select field to search",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": True,
            "check_star": False,
            "sort_vals": True,
            "context": "field",
        }

    if matches_search_operator(before, "prop:") and (
        gc(["open filter dialog after typing these search operators", "modify_props"]) or from_button
    ):
        it = "<b>After closing the dialog you must adjust what's inserted with your numbers</b>"
        prefixed_with_minus = True if minus_precedes_search_operator(before, "prop:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -5,
            "dict_for_dialog": "prop",
            "values_for_filter_dialog": props(),
            "surround_with_quotes": False,
            "infotext": it,
            "windowtitle": "Anki: Select properties to search",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": False,
            "context": "prop",
        }

    if matches_search_operator(before, "is:") and (
        gc(["open filter dialog after typing these search operators", "modify_is"]) or from_button
    ):
        expl = gc(["open filter dialog after typing these search operators", "modify_is__show_explanations"])
        prefixed_with_minus = True if minus_precedes_search_operator(before, "is:") else False
        vals = {
            "remove_from_end_of_before": (0 if expl else -3) - (1 if prefixed_with_minus else 0),
            "insert_space_at_pos_in_before": -3,
            "dict_for_dialog": "is_with_explanations" if expl else False,
            "values_for_filter_dialog": is_values_with_explanations() if expl else is_values(),
            "surround_with_quotes": False,
            "infotext": False,
            "windowtitle": "Anki: Search by Card State",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": True,
            "context": "is",
        }

    if matches_search_operator(before, "flag:") and (
        gc(["open filter dialog after typing these search operators", "modify_flag"]) or from_button
    ):
        prefixed_with_minus = True if minus_precedes_search_operator(before, "flag:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -5,
            "dict_for_dialog": "flags",
            "values_for_filter_dialog": {
                "red": "1",
                "orange": "2",
                "green": "3",
                "blue": "4",
                "pink": "5",
                "turquoise": "6",
                "purple": "7",
            },
            "surround_with_quotes": False,
            "infotext": False,
            "windowtitle": "Anki: Search by Flag",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": True,
            "context": "flag",
        }

    tag_search = matches_search_operator(before, "tag:") and (
        gc(["open filter dialog after typing these search operators", "modify_tag"]) or from_button
    )
    if tag_search:
        prefixed_with_minus = True if minus_precedes_search_operator(before, "tag:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -4,
            "dict_for_dialog": False,
            "values_for_filter_dialog": tags(col),
            "surround_with_quotes": False,
            "infotext": False,
            "windowtitle": "Anki: Select tag to search",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,  # since at least 2.1.50 searching for tag:aa also matches tag:aa:bb etc.
            "check_star": False,
            "sort_vals": True,
            "multi_selection_enabled": True,
            "context": "tag",
        }

    elif matches_search_operator(before, "note:") and (
        gc(["open filter dialog after typing these search operators", "modify_note"]) or from_button
    ):
        prefixed_with_minus = True if minus_precedes_search_operator(before, "note:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -5,
            "dict_for_dialog": False,
            "values_for_filter_dialog": col.models.allNames(),
            "surround_with_quotes": True,
            "infotext": False,
            "windowtitle": "Anki: Select Note Type to search",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": True,
            "context": "note",
        }

    elif matches_search_operator(before, "card:") and (
        gc(["open filter dialog after typing these search operators", "modify_card"]) or from_button
    ):
        prefixed_with_minus = True if minus_precedes_search_operator(before, "card:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -5,
            "dict_for_dialog": False,
            "values_for_filter_dialog": cardnames(col),
            "surround_with_quotes": True,
            "infotext": False,
            "windowtitle": "Anki: Select Card (Type) Name to search",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": True,
            "context": "card",
        }

    elif matches_search_operator(before, "cfn:"):  # cards from note

        def cardnames_modelname_dict():
            d = {}
            for m in col.models.all():
                modelname = m["name"]
                for t in m["tmpls"]:
                    d[t["name"] + " (" + modelname + ")"] = (t["name"], modelname)
            return d

        prefixed_with_minus = True if minus_precedes_search_operator(before, "cfn:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -4,
            "dict_for_dialog": "cfn",
            "values_for_filter_dialog": cardnames_modelname_dict(),
            "surround_with_quotes": True,
            "infotext": False,
            "windowtitle": "Anki: Select Card (Type) Name from selected Note Type",
            # doesn't really make sense, so I also remove a preceeding - ???
            "show_prepend_minus_button": False,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": True,
            "context": "card_from_note_cfn",
        }

    if matches_search_operator(before, "ffn:"):
        ffn_infotext = (
            "<b>"
            "Besides the note type name this dialog only inserts the field name to search. After closing "
            "the dialog you must enter the actual search term for the field between '**'.<br>"
            "</b>"
        )

        def fieldnames_modelname_dict():
            d = {}
            for m in col.models.all():
                modelname = m["name"]
                for f in m["flds"]:
                    d[f["name"] + " (" + modelname + ")"] = (f["name"], modelname)
            return d

        prefixed_with_minus = True if minus_precedes_search_operator(before, "ffn:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -4,
            "dict_for_dialog": "ffn",
            "values_for_filter_dialog": fieldnames_modelname_dict(),
            "surround_with_quotes": True,
            "infotext": ffn_infotext + details_about_searching_fields,
            "windowtitle": "Anki: Select Field to search from selected Note Type",
            "show_prepend_minus_button": False,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,
            "check_star": False,
            "sort_vals": True,
            "context": "field_from_note_ffn",
        }

    elif matches_search_operator(before, "deck:") and gc(
        ["open filter dialog after typing these search operators", "modify_deck"]
    ):
        prefixed_with_minus = True if minus_precedes_search_operator(before, "deck:") else False
        vals = {
            "remove_from_end_of_before": -1 if prefixed_with_minus else 0,
            "insert_space_at_pos_in_before": -5,
            "dict_for_dialog": False,
            "values_for_filter_dialog": decknames(col, include_filtered_in_deck),
            "surround_with_quotes": True,
            "infotext": False,
            "windowtitle": "Anki: Select Deck to search",
            "show_prepend_minus_button": True,
            "check_prepend_minus_button": prefixed_with_minus,
            "show_star": False,  # deck also match subdecks, * only needed for exclusion: -deck:xyz::*
            "check_star": False,
            "sort_vals": True,
            "multi_selection_enabled": vals.get("multi_selection_enabled"),
            "context": "deck",
        }

    if not vals:
        return (None, None, None)

    d = yield dict(
        parent=parent,
        parent_is_browser=move_dialog_in_browser,
        values_as_list_or_dict=vals["values_for_filter_dialog"],
        windowtitle=vals["windowtitle"],
        adjPos=True if gc(["filter dialog", "autoadjust FilterDialog position"]) else False,
        show_star=vals["show_star"],
        check_star=vals["check_star"],
        infotext=vals["infotext"],
        show_prepend_minus_button=vals["show_prepend_minus_button"],
        check_prepend_minus_button=vals["check_prepend_minus_button"],
        sort_vals=vals["sort_vals"],
        multi_selection_enabled=vals.get("multi_selection_enabled"),
        context=vals.get("context"),
    )
    if not d:
        return None, None, None
    if d.tooltip_after_exit_for_parent:
        tooltip(d.tooltip_after_exit_for_parent, period=6000)
    return apply_filter_dialog_result(
        before, after, vals, d, tag_search, do_tag_deck_search, overrides(),
        modify_deck=gc(["open filter dialog after typing these search operators", "modify_deck"]),
    )


def _sync_date(parent, request):
    return get_date_range(parent, parent.col, request.operator, request.before, request.after,
                          request.length, request.negate)


def onSearchEditTextChange(
    parent, move_dialog_in_browser, include_filtered_in_deck, input_text, cursorpos, from_button=False
):
    """Drive the shared search steps synchronously on Desktop and in the offline harness."""
    steps = _search_steps(parent, move_dialog_in_browser, include_filtered_in_deck,
                          input_text, cursorpos, from_button)
    result = None
    while True:
        try:
            request = steps.send(result)
        except StopIteration as done:
            return done.value
        if isinstance(request, _DateRequest):
            result = _sync_date(parent, request)
        else:
            result = get_filter_dialog_output(**request)


def open_search_edit_dialog_async(
    parent, move_dialog_in_browser, include_filtered_in_deck, input_text, cursorpos,
    on_complete, before_open=None, from_button=False,
):
    """Resume the same search on finished, keeping the first dialog alive between sheets."""
    steps = _search_steps(parent, move_dialog_in_browser, include_filtered_in_deck,
                          input_text, cursorpos, from_button)

    def complete(result, opened):
        parent._bettersearch_dialog = None
        text, pos, trigger = result
        on_complete(text, pos, bool(trigger), dialog_opened=opened)

    def present(request):
        if not window_visible(parent):
            complete((None, None, False), True)
            return False
        try:
            dialog = FilterDialog(**request)
        except Exception:
            complete((None, None, False), True)
            raise
        parent._bettersearch_dialog = dialog

        def finished(code):
            dialog.finished.disconnect(finished)
            try:
                second = steps.send(dialog if code else None)
            except StopIteration as done:
                complete(done.value, True)
            except Exception:
                complete((None, None, False), True)
                raise
            else:
                QTimer.singleShot(0, lambda: present(second))
            finally:
                dialog.deleteLater()

        dialog.finished.connect(finished)
        try:
            dialog.open()
        except Exception:
            complete((None, None, False), True)
            raise
        return True

    try:
        request = next(steps)
    except StopIteration as done:
        if done.value[0] is not None:
            complete(done.value, False)
        return False
    if before_open:
        before_open()
    if isinstance(request, _DateRequest):
        def date_finished(success, searchtext, trigger):
            if not success:
                complete((None, None, False), True)
                return
            if overrides()[1]:
                trigger = not trigger
            cut = request.length + int(request.negate)
            prefix = request.before[:-cut] + searchtext
            complete((prefix + request.after, len(prefix), trigger), True)

        return open_date_range_dialog_async(
            parent, parent.col, request.operator, request.negate, date_finished
        )
    return present(request)


def open_child_dialog(parent, dialog, on_finished):
    """Own a menu or history sheet until its result has been consumed."""
    parent._bettersearch_child = dialog

    def finished(code):
        dialog.finished.disconnect(finished)
        parent._bettersearch_child = None
        try:
            if window_visible(parent):
                on_finished(code)
        finally:
            dialog.deleteLater()

    dialog.finished.connect(finished)
    try:
        dialog.open()
    except Exception:
        parent._bettersearch_child = None
        raise
    return True


def window_visible(widget):
    try:
        return widget.isVisible()
    except RuntimeError:
        # A queued callback can outlive the wrapped C++ window.
        return False


@contextmanager
def blocked_signals(*widgets):
    with ExitStack() as stack:
        for widget in widgets:
            previous = widget.blockSignals(True)
            stack.callback(widget.blockSignals, previous)
        yield


def trigger_guard(owner):
    if not hasattr(owner, "_bettersearch_guard"):
        owner._bettersearch_guard = PendingTriggerGuard()
    return owner._bettersearch_guard


def release_input(widget):
    widget.clearFocus()
    QGuiApplication.inputMethod().reset()


def restore_input(parent, widget):
    parent.raise_()
    parent.activateWindow()
    widget.setFocus()


def handle_line_edit_change(parent, le, browser=False):
    guard = trigger_guard(parent)
    mobile = is_mobile_mode()
    if not guard.schedule():
        return

    def run():
        if not guard.begin():
            return
        opened = False
        try:
            try:
                text, pos = le.text(), le.cursorPosition()
                if mobile and not window_visible(parent):
                    return
            except RuntimeError:
                # The window may have been deleted before the deferred tick.
                return

            def complete(newtext, newpos, triggersearch, dialog_opened):
                try:
                    if mobile and (not window_visible(parent) or not window_visible(le)):
                        return
                    if newtext is not None:
                        widgets = (parent.form.searchEdit, le) if browser else (le,)
                        with guard.writing(), blocked_signals(*widgets):
                            le.setText(newtext)
                            if newpos is not None:
                                le.setCursorPosition(newpos)
                    if browser and triggersearch:
                        parent.onSearchActivated()
                        if mobile:
                            QGuiApplication.inputMethod().hide()
                    elif mobile and dialog_opened:
                        restore_input(parent, le)
                        le.setCursorPosition(newpos if newpos is not None else pos)
                finally:
                    guard.finish()

            if mobile:
                opened = open_search_edit_dialog_async(
                    parent, browser, browser, text, pos, complete, before_open=lambda: release_input(le)
                )
            else:
                complete(*onSearchEditTextChange(parent, browser, browser, text, pos), dialog_opened=False)
        finally:
            if not opened:
                guard.finish()

    if mobile:
        QTimer.singleShot(0, run)
    else:
        run()


if not in_full_anki_with_gui:
    # if not __name__.startswith("1052724801"):
    # if __name__ == "__main__" doesn't work with relative imports outside of a module
    # To run this code/file outside of anki:
    #     1. set cwd to addon repo
    #     2. python3 -m src.onTextChange "collection_path"
    # see e.g. https://stackoverflow.com/questions/16981921/relative-imports-in-python-3
    # to load the collection without the gui, see: https://addon-docs.ankiweb.net/command-line-use.html

    # this add-on has three error-prone parts:
    #    1. the matching inside the filter_dialog with filter_dialog.process_search_string_withStart
    #    2. how the date string is generated for upper and lower dates from dialog__date.date_range_string_from_upper_and_lower
    #    3. if onSearchEditTextChange from this file works correctly (assuming what 1 and 2 return are correct)
    #       here you can test 2 implicitly by running it with "dadded:" and so on.

    # instead of learning about gui testing (@mock.patch decorator?) or completly rewriting this file so that I have smaller/more specialized functions
    # I minimally refactored the code so that gui dialog inputs are hidden behind these functions:
    #   onTextChange.get_filter_dialog_output
    #   onTextChange.get_date_range in combination with dialog_date.get_date_range_string
    # When I'm running outside the regular gui-anki these functions get the output of the gui dialogs from the variable input that
    # references a class that I define below

    import datetime
    import dataclasses
    import sys

    # override some functions:
    def tooltip(text, parent=None, period=3000):
        print(text)

    def overrides():
        lineonly = False
        override_autosearch_default = False
        override_add_star = False
        negate = False
        return lineonly, override_autosearch_default, override_add_star, negate

    @dataclasses.dataclass
    class Input:
        input_text: str = ""
        cursorpos: int = 0
        test_output_key_list: list = dataclasses.field(
            default_factory=list
        )  # for dnf/dnc that use two dialogs nested list
        test_output_sel_value_from_dict: dict = dataclasses.field(default_factory=dict)
        test_manual_override_in_dialog_for_neg: bool = False
        test_manual_override_in_dialog_for_star: bool = False
        test_manual_regular_accept: bool = False
        test_manual_just_line: bool = False
        test_date_lower: int | None = None
        test_date_upper: int | None = None
        test_custom_datetime: datetime.datetime | None = None

    test_cases = [
        [
            Input(
                input_text="-tag:",
                cursorpos=len("-tag:"),
                test_output_key_list=["aa", "bb"],
                test_output_sel_value_from_dict=None,
                test_manual_override_in_dialog_for_neg=False,
                test_manual_override_in_dialog_for_star=False,
                test_manual_regular_accept=True,
                test_manual_just_line=False,
                test_date_lower=None,
                test_date_upper=None,
                test_custom_datetime=None,
            ),
            # new_text, newpos, TriggerSearchAfter
            ["-(tag:aa OR tag:bb)", 19, True],
        ],
        [
            Input(
                input_text="tag:",
                cursorpos=len("tag:"),
                test_output_key_list=["!My_Tags::Jacob::!Expansion::Step_01::#NBME::24"],
                test_output_sel_value_from_dict=None,
                test_manual_override_in_dialog_for_neg=False,
                test_manual_override_in_dialog_for_star=False,
                test_manual_regular_accept=True,
                test_manual_just_line=False,
                test_date_lower=None,
                test_date_upper=None,
                test_custom_datetime=None,
            ),
            # new_text, newpos, TriggerSearchAfter
            [
                r"tag:!My\_Tags::Jacob::!Expansion::Step\_01::#NBME::24",
                len(r"tag:!My\_Tags::Jacob::!Expansion::Step\_01::#NBME::24"),
                True,
            ],
        ],
        [
            Input(
                input_text="ffn:",
                cursorpos=len("ffn:"),
                test_output_key_list=None,
                test_output_sel_value_from_dict=("Back", "Basic"),
                test_manual_override_in_dialog_for_neg=False,
                test_manual_override_in_dialog_for_star=False,
                test_manual_regular_accept=True,
                test_manual_just_line=False,
                test_date_lower=None,
                test_date_upper=None,
                test_custom_datetime=None,
            ),
            # new_text, newpos, TriggerSearchAfter
            ['"note:Basic" "Back:**"', len('"note:Basic" "Back:**"') - 2, False],
        ],
        [
            Input(
                input_text="dadded:",
                cursorpos=len("dadded:"),
                test_output_key_list=None,
                test_output_sel_value_from_dict=None,
                test_manual_override_in_dialog_for_neg=False,
                test_manual_override_in_dialog_for_star=False,
                test_manual_regular_accept=True,
                test_manual_just_line=False,
                test_date_lower=5,
                test_date_upper=4,
                test_custom_datetime=None,
            ),
            # new_text, newpos, TriggerSearchAfter
            ["added:5 -added:3", len("added:5 -added:3"), True],
        ],
        [
            Input(
                input_text="dnf:",
                cursorpos=len("dnf:"),
                test_output_key_list=[["Basic"], ["Back"]],
                test_output_sel_value_from_dict=None,
                test_manual_override_in_dialog_for_neg=False,
                test_manual_override_in_dialog_for_star=False,
                test_manual_regular_accept=True,
                test_manual_just_line=False,
                test_date_lower=5,
                test_date_upper=4,
                test_custom_datetime=None,
            ),
            # new_text, newpos, TriggerSearchAfter
            ['note:Basic "Front:**"', len('note:Basic "Front:**"'), False],
        ],
    ]

    from anki.collection import Collection

    col = Collection(sys.argv[1])
    parent = Object()
    parent.col = col
    if not isinstance(col, Collection):
        print("error on loading the collection. Aborting ...")
        sys.exit()

    test_count = 0
    for input, expected_output in test_cases:
        input.counter = 0
        newtext, newpos, triggersearch = onSearchEditTextChange(
            parent=parent,
            move_dialog_in_browser=False,
            include_filtered_in_deck=True,
            input_text=input.input_text,
            cursorpos=input.cursorpos,
            from_button=True,
        )
        print(
            f"\n\n\nrunning test {test_count} for ||{input.input_text}|| and filter dialog output||{input.test_output_key_list if input.test_output_key_list else input.test_output_sel_value_from_dict}|| ..."
        )
        test_count += 1
        for idx, elem in enumerate([newtext, newpos, triggersearch]):
            if elem == expected_output[idx]:
                print(f'        {["newtext", "newpos", "triggersearch"][idx]}✓')
            else:
                print("\nERROR")
                print(f"   ||{elem}||")
                print(f"   ||{expected_output[idx]}||")
