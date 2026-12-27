"""STANDARD_AIR has its own gas values. Their boxes show what SU2 uses and cannot be changed."""
from PySide6.QtWidgets import QFormLayout, QLabel, QLineEdit

from su2flow_ui.view.theming import status_colors

from .fluid_models import standard_air


def lock(body, case, scope):
    """Close the boxes of the fixed values in ``body`` and say why, with what the file holds when it differs."""
    fixed = standard_air(case, scope)
    boxes = {key: body.findChild(QLineEdit, 'su2_'+key) for key in fixed}
    boxes = {key: box for key, box in boxes.items() if box is not None}
    if not boxes:
        return
    names, ignored = {'GAMMA_VALUE': 'ratio of specific heats', 'GAS_CONSTANT': 'gas constant'}, []
    for key, box in boxes.items():
        held = case.get(key, scope)
        if held.is_set and held.value != fixed[key]:
            ignored.append(f'the {names[key]} {held.value:g}')
        box.setText(f'{fixed[key]:g}')
        box.setStyleSheet(f'color: {status_colors.muted()};')    # grey, as every number the file does not give
        box.setEnabled(False)
    text = 'Fixed for standard air. Choose ideal gas to change them.'
    if ignored:
        text += f' The configuration has {" and ".join(ignored)}, which the solver does not use.'
    line = QLabel(text, objectName='fixedGasLine', wordWrap=True)
    box = list(boxes.values())[-1]
    for form in body.findChildren(QFormLayout):
        row, _ = form.getWidgetPosition(box)
        if row >= 0:
            form.insertRow(row+1, line)
            break
