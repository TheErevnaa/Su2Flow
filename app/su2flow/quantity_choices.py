"""Update classic combo choices without owning Python wrappers for transient rows."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel


def enabled(combo, row):
    model = combo.model()
    return bool(model.flags(model.index(row, combo.modelColumn())) & Qt.ItemIsEnabled)


def mark(combo, row, reason):
    # QComboBox.clear() destroys the original items. PySide 6.9.2 can return
    # a stale QStandardItem wrapper as a later QEvent at the same address.
    # Work with QModelIndex and the standard model's flags role exclusively.
    model = combo.model()
    if not isinstance(model, QStandardItemModel):
        raise TypeError('The quantity selector needs its standard Qt model.')
    index = model.index(row, combo.modelColumn())
    flags = model.flags(index)
    desired = flags & ~Qt.ItemIsEnabled if reason else flags | Qt.ItemIsEnabled
    if flags != desired:
        combo.setItemData(row, desired.value, int(Qt.UserRole) - 1)
        if enabled(combo, row) == bool(reason):
            raise RuntimeError('Could not update the quantity availability flag.')
    if (combo.itemData(row, Qt.ToolTipRole) or '') != reason:
        combo.setItemData(row, reason, Qt.ToolTipRole)

