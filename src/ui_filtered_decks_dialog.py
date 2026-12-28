from anki.hooks import wrap

from .onTextChange import handle_line_edit_change


# TODO setup shortcuts


from aqt.filtered_deck import FilteredDeckConfigDialog


def dyn_setup_search(self):
    # self is filtered_deck.FilteredDeckConfigDialog
    self.form.search.textChanged.connect(self.onDynSetupSearchEditTextChange)
    self.form.search_2.textChanged.connect(self.onDynSetupSearchEditTextChange)


FilteredDeckConfigDialog._initial_dialog_setup = wrap(FilteredDeckConfigDialog._initial_dialog_setup, dyn_setup_search)


def onDynSetupSearchEditTextChange(self, arg):
    le = self.sender()  # sender() only exists while handling the signal
    if le is not None:
        handle_line_edit_change(self, le)


FilteredDeckConfigDialog.onDynSetupSearchEditTextChange = onDynSetupSearchEditTextChange
