"""Bridge the original Curve pathline row to recorded SU2 vectors."""

from functools import wraps

import numpy as np


def _point_vectors(dataset, name):
    """The dataset with ``name`` as point data. Cell vectors are averaged to the points."""
    if dataset.GetPointData().HasArray(name):
        return dataset
    if not dataset.GetCellData().HasArray(name):
        raise ValueError(f"No vector field {name} in this SU2 solution. Choose Velocity.")
    from vtkmodules.vtkFiltersCore import vtkCellDataToPointData

    convert = vtkCellDataToPointData()
    convert.SetInputData(dataset)
    convert.PassCellDataOn()
    convert.Update()
    return convert.GetOutput()


def prepare(dataset, seed, field="U"):
    """A private copy with one finite XYZ point vector, and the name of that vector."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy

    from .quantity_streamline import _velocity

    b = dataset.GetBounds()
    dim = 2 if b[4] == b[5] else 3
    if not np.isfinite(seed).all():
        raise ValueError("Enter a finite XYZ seed point.")
    if field == "U" and not (
        dataset.GetPointData().HasArray("U") or dataset.GetCellData().HasArray("U")
    ):
        field = "Velocity"
    if field == "Velocity":
        if dataset.GetCellData().HasArray(field):
            dataset = _point_vectors(dataset, field)
        values = _velocity(dataset, dim)
    else:
        dataset = _point_vectors(dataset, field)
        values = vtk_to_numpy(dataset.GetPointData().GetArray(field))
        if values.ndim != 2 or values.shape[1] not in (dim, 3) or not np.isfinite(values).all():
            raise ValueError(f"Choose a finite {dim}D velocity vector, not {field}.")
        if values.shape[1] == 2:
            values = np.column_stack((values, np.zeros(len(values))))
        if dim == 2 and np.any(values[:, 2]):
            raise ValueError("Choose an in-plane velocity for a planar mesh.")
    prepared = dataset.NewInstance()
    prepared.ShallowCopy(dataset)
    vectors = numpy_to_vtk(np.ascontiguousarray(values, dtype=float), deep=True)
    vectors.SetName(field)
    prepared.GetPointData().AddArray(vectors)
    return prepared, field


def trace(dataset, seed, field="U", direction="forward", maxLength=None, maxPoints=200):
    from su2flow_ui.base.plot import plot_pathline

    prepared, field = prepare(dataset, seed, field)
    return plot_pathline.tracePathline(prepared, seed, field, direction, maxLength, maxPoints)


def install():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QStyledItemDelegate, QStyleOptionViewItem
    from .held_volume import on_worker
    from .plot_coordinates import register
    from su2flow_ui.view.results.plots import plot_p4_panels as panels

    init = panels.PathlineRow.__init__
    if getattr(init, "su2_pathline", False):
        return
    original_trace = panels.PathlineRow.trace
    trace_on = panels.tracePathlineOn

    @wraps(trace_on)
    async def su2_trace(volume, seed, field="U", direction="forward", region="", **options):
        # Case volumes arrive as a VolumeRef. SU2 passes its own grid.
        if hasattr(volume, "GetPointData"):
            volume, field = await on_worker(prepare, volume, seed, field)
        return await trace_on(volume, seed, field, direction, region, **options)

    @wraps(original_trace)
    async def checked_trace(row):
        problem = row.seed_inputs.problem()
        if problem:
            row._editor._status.setText(problem)
            return None
        return await original_trace(row)

    class DirectionLabel(QStyledItemDelegate):
        """Keep the model, popup and automation text intact at narrow widths."""

        def paint(self, painter, option, index):
            if isinstance(option.widget, QComboBox):
                opt = QStyleOptionViewItem(option)
                self.initStyleOption(opt, index)
                if opt.fontMetrics.horizontalAdvance(opt.text) + 6 > opt.rect.width():
                    opt.text = {"forward": "Downstream", "backward": "Upstream", "both": "Both ways"}[
                        index.data(Qt.ItemDataRole.UserRole)
                    ]
                    from PySide6.QtWidgets import QStyle

                    opt.widget.style().drawControl(
                        QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget
                    )
                    return
            super().paint(painter, option, index)

    @wraps(init)
    def setup(row, editor):
        init(row, editor)
        row.seed_inputs = register(editor, row.seed, "Seed point")
        row.field.setToolTip("Velocity field. U uses recorded SU2 Velocity when U is absent.")
        combo = row.direction
        combo.setMinimumContentsLength(7)
        combo.currentTextChanged.connect(combo.setToolTip)
        combo.setToolTip(combo.currentText())
        for i in range(combo.count()):
            combo.setItemData(i, combo.itemText(i), Qt.ItemDataRole.ToolTipRole)
        combo.view().setMinimumWidth(
            max(combo.fontMetrics().horizontalAdvance(combo.itemText(i)) for i in range(combo.count()))
            + 42
        )
        if hasattr(QComboBox, "LabelDrawingMode"):
            combo.setItemDelegate(DirectionLabel(combo))
            combo.setLabelDrawingMode(QComboBox.LabelDrawingMode.UseDelegate)

    setup.su2_pathline = True
    panels.PathlineRow.__init__ = setup
    panels.PathlineRow.trace = checked_trace
    panels.tracePathlineOn = su2_trace
