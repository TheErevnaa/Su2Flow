"""Filters > Threshold: the list of result fields, their values, and what a typed name or range leaves."""
from __future__ import annotations

import numpy as np

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox


def _drawn(dataSet) -> bool:
    from su2flow_ui.base.render.warp_validation import _leaves
    return any(getattr(leaf, 'GetNumberOfPoints', int)() for leaf in _leaves(dataSet)) if dataSet is not None else False


def _meshes(dataSet) -> list:
    """The drawn surface, or the volumes of the loaded result while nothing is drawn or the surface is empty."""
    if _drawn(dataSet):
        return [dataSet]
    from su2flow_ui.app import app
    blocks = getattr(app.window, 'su2_blocks', None) or {}
    found = (getattr(block.get('internalMesh'), 'dataSet', None) for block in blocks.values())
    return [data for data in found if data is not None]


def _arrays(dataSet) -> dict:
    """{name: number of components}, point values before cell values."""
    from su2flow_ui.base.render.warp_validation import _leaves
    found = {}
    for mesh in _meshes(dataSet):
        for leaf in _leaves(mesh):
            for data in (leaf.GetPointData(), leaf.GetCellData()) if hasattr(leaf, 'GetPointData') else ():
                for i in range(data.GetNumberOfArrays()):
                    array = data.GetArray(i)        # None for text
                    if array is not None and array.GetName():
                        found.setdefault(array.GetName(), array.GetNumberOfComponents())
    return found


def values(dataSet, name) -> np.ndarray | None:
    """The finite values the threshold compares: of a vector the first component. None when there is no such field."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from su2flow_ui.base.render.warp_validation import _leaves
    parts = []
    for mesh in _meshes(dataSet):
        for leaf in _leaves(mesh):
            if not hasattr(leaf, 'GetPointData'):
                continue
            array = leaf.GetPointData().GetArray(name) or leaf.GetCellData().GetArray(name)
            if array is not None:
                part = vtk_to_numpy(array)
                parts.append(part[:, 0] if part.ndim > 1 else part)
    if not parts:
        return None
    found = np.concatenate(parts).astype(float)
    return found[np.isfinite(found)]


class ThresholdField(QComboBox):
    """The fields of the result, with room to type a name. ``text()`` is the array name, as of the text box it was."""

    editingFinished = Signal()

    def __init__(self, dataSet, parent=None):
        super().__init__(parent)
        from su2flow.result_fields import HIDDEN, SOURCE
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.textChanged = self.editTextChanged
        for name, size in _arrays(dataSet).items():
            if size in (1, 3) and name not in HIDDEN and not name.startswith('vtk'):
                self.addItem(SOURCE.get(name, name) + (' (X)' if size == 3 else ''), name)
        self.setCurrentIndex(-1)
        self.lineEdit().editingFinished.connect(self.editingFinished)
        self.activated.connect(lambda _index: self.editingFinished.emit())

    def text(self):
        shown = self.currentText().strip()
        at = self.findText(shown, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchCaseSensitive)
        return self.itemData(at) if shown and at >= 0 else shown

    def setText(self, name):
        at = self.findData(name) if name else -1
        self.setCurrentIndex(at)
        if at < 0:
            self.setEditText(name)

    def setPlaceholderText(self, text):
        self.lineEdit().setPlaceholderText(text)


def problem(dataSet, name, low, high) -> str:
    """Why the threshold would leave nothing to see, or nothing."""
    if not name or low > high or not _meshes(dataSet):
        return ''               # said by the other checks, or nothing is loaded to compare with
    found = values(dataSet, name)
    if found is None:
        return f'Threshold: the result has no field named "{name}". Choose one from the list.'
    if not _drawn(dataSet) or not found.size or ((found >= low) & (found <= high)).any():
        return ''
    return (f'Threshold: no value lies between Min and Max. The field runs from {found.min():.6g} to '
            f'{found.max():.6g} on this surface.')
