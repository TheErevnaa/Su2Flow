"""Mesh > Scale, Translate and Rotate check every box before they close, so nothing has to be typed again."""
import math

from PySide6.QtWidgets import QDialogButtonBox, QLabel, QToolTip

from . import mesh_scale
from .field_errors import mark, problem

BOXES = dict(
    scale=[('factor'+a, f'Scale factor {a}') for a in 'XYZ'],
    translate=[('offset'+a, f'Offset {a}') for a in 'XYZ'],
    rotate=[('rotationAngle', 'Rotation angle'), *(('origin'+a, f'Origin {a}') for a in 'XYZ'),
            *(('axis'+a, f'Axis {a}') for a in 'XYZ')])


def prepare(dialog, kind):
    """Name the boxes and give lengths the unit of the mesh file: inches in a case with Unit System US."""
    window = dialog.parent()
    session = getattr(getattr(window, 'su2_document', None), 'session', None)
    if mesh_scale.us(getattr(session, 'case', None)):
        for label in dialog.findChildren(QLabel):
            label.setText(label.text().replace('(m)', '(in)'))
    for name, text in BOXES[kind]:
        box = getattr(dialog._ui, name)
        box.setAccessibleName(text)
        box.textEdited.connect(lambda _, box=box: mark([box], ['']))
        box.textChanged.connect(lambda _: offer(dialog, kind))
    offer(dialog, kind)


def changes(kind, texts):
    """False when these values leave every point where it is. A wrong entry counts: OK then says what is wrong."""
    try:
        values = [float(t) for t in texts]
    except ValueError:
        return True
    if kind == 'scale':
        return values != [1, 1, 1]
    if kind == 'translate':
        return any(values)
    return values[0] % 360 != 0


def offer(dialog, kind):
    """OK is grey until a value changes the mesh."""
    ok = dialog._ui.buttonBox.button(QDialogButtonBox.StandardButton.Ok)
    ok.setEnabled(changes(kind, [getattr(dialog._ui, name).text() for name, _ in BOXES[kind]]))


def problems(kind, texts, flat):
    """One message per box, empty when it is right. ``flat``: the mesh is 2D."""
    names = [name for _, name in BOXES[kind]]
    found = [problem(name, text, optional=False) for name, text in zip(names, texts)]
    found = [m or ('' if math.isfinite(float(t)) else f'{n} needs a finite number.') for m, t, n in zip(found, texts, names)]
    if any(found):
        return found
    values = [float(t) for t in texts]
    if kind == 'scale':
        return ['' if v > 0 else f'{n} must be larger than 0. A negative factor turns the cells inside out.'
                for v, n in zip(values, names)]
    if kind == 'translate':
        return ['', '', 'A 2D mesh stays in its XY plane. Enter 0 here.' if flat and values[2] else '']
    axis = values[4:]
    if not any(axis):
        return ['']*4+['The rotation axis needs a direction. One of its three values must differ from 0.']*3
    return ['']*4+['A 2D mesh turns about Z only. Enter 0 here.' if flat and v else '' for v in axis[:2]]+['']


def right(dialog, kind):
    """Flag the wrong boxes and go to the first one. The dialog stays open with everything that was typed."""
    boxes = [getattr(dialog._ui, name) for name, _ in BOXES[kind]]
    geometry = getattr(dialog.parent(), 'su2_geometry', None)
    flat = bool(geometry) and any(z.ndime == 2 for z in geometry[1].zones)
    found = problems(kind, [b.text() for b in boxes], flat)
    mark(boxes, found)
    for box, message in zip(boxes, found):
        if message:
            box.setFocus()
            box.selectAll()
            QToolTip.showText(box.mapToGlobal(box.rect().bottomLeft()), message, box)
            return False
    return True
