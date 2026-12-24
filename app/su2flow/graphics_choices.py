"""Keep original graphic field headings without wrapping short-lived Qt rows."""
from functools import wraps

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel


class _Heading:
    def __init__(self, combo, row):
        self.combo = combo
        self.row = row

    def setFlags(self, flags):
        # Standard model flags role, also used in quantity_choices.mark.
        self.combo.setItemData(self.row, flags.value, int(Qt.UserRole) - 1)

    def setFont(self, font):
        self.combo.setItemData(self.row, font, Qt.FontRole)


class _Picker:
    """Narrow facade for populate only. All widget state stays on the combo."""
    def __init__(self, combo):
        self.combo = combo

    def __getattr__(self, name):
        return getattr(self.combo, name)

    @property
    def _ffHeadingSnap(self):
        return getattr(self.combo, '_ffHeadingSnap', False)

    @_ffHeadingSnap.setter
    def _ffHeadingSnap(self, value):
        self.combo._ffHeadingSnap = value

    def model(self):
        # The only model operation in the original picker is item(row).
        return self

    def item(self, row):
        return _Heading(self.combo, row)


def install():
    from su2flow_ui.view.results.graphics import field_picker

    populate = field_picker.populate
    if getattr(populate, '_su2_heading_roles', False):
        return

    @wraps(populate)
    def safe_populate(combo, *args, **kwargs):
        if isinstance(combo.model(), QStandardItemModel):
            combo = _Picker(combo)
        return populate(combo, *args, **kwargs)

    safe_populate._su2_heading_roles = True
    field_picker.populate = safe_populate
