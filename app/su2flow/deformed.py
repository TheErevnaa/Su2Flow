"""The deformed shape of a structure result: the Warp filter with the displacement, its factor and the note of it."""

FIELD = 'Displacement'
SHARE = 0.1         # the offered factor: the largest displacement becomes this share of the size of the part


def field_name(data):
    """The displacement vector on ``data``, else None."""
    from su2flow_ui.base.render.warp_validation import pointArrayComponents
    for name, count in pointArrayComponents(data).items():
        if count == 3 and name.lower().startswith('displacement'):
            return name
    return None


def offered_factor(data) -> float:
    from su2flow_ui.base.render.warp_validation import _leaves
    name = field_name(data)
    if name is None:
        return 1.0
    bounds = data.GetBounds()
    size = max(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4])
    top = max((leaf.GetPointData().GetArray(name).GetFiniteRange(-1)[1] for leaf in _leaves(data)
               if leaf.GetNumberOfPoints()), default=0.0)
    return float(f'{SHARE * size / top:.3g}') if size > 0 and top > 0 else 1.0


def properties(factor: float, name: str = FIELD) -> dict:
    """The warp values of one surface; factor 0 is the shape without displacement."""
    if not factor:
        return {'warp.mode': None, 'warp.field': None, 'warp.factor': None}
    return {'warp.mode': 'vector', 'warp.field': name, 'warp.factor': f'{factor:g}'}


def shown_factor(items) -> float:
    """The factor of the deformed shape that is drawn, 0 when none is."""
    for item in items:
        values = item.properties
        if getattr(item, 'visibility', True) and values.get('warp.mode') == 'vector' and (
                values.get('warp.field') or FIELD).lower().startswith('displacement'):
            return float(values.get('warp.factor') or 1.0)
    return 0.0


def note(graphic) -> str:
    """The line under the legend title, so that a picture says how far the shape is exaggerated."""
    factor = shown_factor(getattr(graphic, 'displayItems', {}).values())
    return f'shape x {factor:g}' if factor else ''


def add_row(editor, form, panel, data) -> None:
    """"Show deformed" on the Data tab of a contour. It drives the Warp controls of the Filters tab."""
    from PySide6.QtWidgets import QCheckBox, QPushButton
    from su2flow_ui.view.results.workspace.input_feedback import ExactSpinBox

    name = field_name(data)
    if name is None or panel is None:
        return
    mode, field, factor = panel._warpMode, panel._warpField, panel._warpFactor
    shown = QCheckBox(editor.tr('Show deformed'), editor)
    shown.setObjectName('results.graphicEditor.deformed')
    box = ExactSpinBox(editor, decimals=6, minimum=0.0, maximum=1e9)
    box.setObjectName('results.graphicEditor.deformedFactor')
    box.setToolTip(editor.tr('Factor on the displacement. 1 is the true size.'))
    offer = QPushButton(editor.tr('Enlarged'), editor)
    offer.setToolTip(editor.tr('Largest displacement drawn as 10 % of the size of the part'))
    true = QPushButton(editor.tr('True size'), editor)

    def follow(*_args):
        on = mode.currentData() == 'vector' and (field.text().strip() or name).lower().startswith('displacement')
        shown.blockSignals(True)
        shown.setChecked(on)
        shown.blockSignals(False)
        box.blockSignals(True)
        box.setValue(factor.value() if on else offered_factor(data))
        box.blockSignals(False)

    def write(on):
        if on:
            field.setText(name)
            factor.setValue(box.value())
        mode.setCurrentIndex(mode.findData('vector' if on else ''))

    def choose(value):
        box.setValue(value)
        shown.setChecked(True)
        write(True)

    follow()
    shown.toggled.connect(write)
    box.valueChanged.connect(lambda value: shown.isChecked() and factor.setValue(value))
    mode.currentIndexChanged.connect(follow)
    factor.valueChanged.connect(follow)
    offer.clicked.connect(lambda: choose(offered_factor(data)))
    true.clicked.connect(lambda: choose(1.0))
    form.row('Deformed', [shown, box, offer, true])
