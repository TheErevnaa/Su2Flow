"""The colour range, Lock and Log scale follow the field picked in the graphic editor, before Save.

A typed or locked range and a Log scale belong to the field they were made for. They are switched off at the
moment another field is picked. What is typed after that is for the new field, and Save keeps it."""
from __future__ import annotations

import numpy as np

from su2flow_ui.base.graphic import props_xml as P
from su2flow_ui.view.results.graphics import colormap_range_modes as RM


class PickedGraphic:
    """A graphic as it will be with the picked field. All other values are those of the graphic."""

    def __init__(self, graphic, field, component):
        self.__dict__.update(_graphic=graphic, field=field, fieldComponent=component)

    def __getattr__(self, name):
        return getattr(self.__dict__['_graphic'], name)

    def getValueRange(self, *args):
        return type(self._graphic).getValueRange(self, *args)


def shown(dialog):
    """The graphic whose field the colour editor shows: the stored one, or one with the field picked now."""
    graphic = dialog._graphic
    pick = getattr(dialog, 'pickedField', None)
    field, component = pick() if pick is not None else (None, None)
    if field is None or (field == graphic.field and component in (None, graphic.fieldComponent)):
        return graphic
    return PickedGraphic(graphic, field, graphic.fieldComponent if component is None else component)


def resultValues(graphic) -> np.ndarray:
    """The finite values the graphic colours by. Without a surface yet: those of the whole loaded result."""
    from su2flow_ui.view.results.graphics.colormap_truth import loadedValues
    values = loadedValues(graphic)
    if values.size or getattr(graphic, 'displayItems', None):
        return values
    from su2flow.result_fields import SOURCE
    from su2flow_ui.app import app
    from su2flow_ui.base.constants import FieldType, VectorComponent
    from su2flow_ui.base.render import colormap_options as O
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    name = getSolverFieldName(graphic.field)
    component = None
    if graphic.field.type == FieldType.VECTOR:
        component = {VectorComponent.X: 0, VectorComponent.Y: 1, VectorComponent.Z: 2}.get(graphic.fieldComponent)
    found = []
    for block in (getattr(app.window, 'su2_blocks', None) or {}).values():
        data = getattr(block.get('internalMesh'), 'dataSet', None)
        for array in dict.fromkeys((name, SOURCE.get(name, name))):
            values = O.arrayValues(data, array, True, component)
            if values.size:
                found.append(values)
                break
    return np.concatenate(found) if found else np.zeros(0)


def shownBounds(graphic):
    """(min, max) of the field in the shown unit, or None without values."""
    from su2flow_ui.view.results.graphics import legend_units
    values = resultValues(graphic)
    if not values.size:
        return None
    return legend_units.shownRange(graphic, float(values.min()), float(values.max()))


class FieldFollower:
    def __init__(self, editor, dialog, data, rangeBox):
        self.editor, self.dialog, self.data, self.box = editor, dialog, data, rangeBox
        self.key = self.start = self.picked()
        self.note = ''          # the message about a Log scale switched off
        self.kept = None        # the range and Log scale of the field the editor opened with
        dialog.pickedField = self.picked
        data.rangeFollowsField = True       # Save must not switch the range off a second time
        data._ui.field.currentIndexChanged.connect(self.changed)
        data._ui.fieldComponent.currentIndexChanged.connect(self.changed)

    def picked(self):
        from su2flow_ui.base.constants import FieldType
        field = self.data._ui.field.currentData()
        if field is None:
            return None, None
        return field, self.data._ui.fieldComponent.currentData() if field.type == FieldType.VECTOR else None

    def changed(self, *_):
        key = self.picked()
        if key[0] is None or key == self.key:       # a heading row of the list is no field
            return
        if self.key == self.start:
            self.kept = self.state()
        self.key = key
        from su2flow_ui.view.results.graphics import colormap_truth
        dialog, extras = self.dialog, self.extras()
        dialog._stagedRange = None
        if extras is not None:
            extras._lockedAtOpen = None
        colormap_truth.showData(dialog)
        if key == self.start and self.kept is not None:
            self.put(self.kept)
        else:
            self.newField()
        if extras is not None:
            extras.refreshHistogram()
        self.editor._refreshForms()

    def extras(self):
        return getattr(self.dialog, '_p4Extras', None)

    def state(self) -> dict:
        ui, extras = self.dialog._ui, self.extras()
        return {'mode': self.box.currentData(), 'low': ui.customRangeMin.text(), 'high': ui.customRangeMax.text(),
                'log': self.dialog._logScale.isChecked(),
                'lock': extras is not None and extras.lockRange.isChecked(),
                'locked': getattr(extras, '_lockedAtOpen', None)}

    def put(self, state) -> None:
        ui, extras = self.dialog._ui, self.extras()
        ui.customRangeMin.setText(state['low'])
        ui.customRangeMax.setText(state['high'])
        self.box.setCurrentIndex(self.box.findData(state['mode']))
        if extras is not None:
            extras._lockedAtOpen = state['locked']
            extras.lockRange.setChecked(state['lock'])
        self.dialog._logScale.setChecked(state['log'])
        self.tell('')

    def newField(self) -> None:
        from su2flow_ui.view.results.graphics import colormap_truth
        dialog, ui, extras = self.dialog, self.dialog._ui, self.extras()
        if self.box.currentData() == RM.CUSTOM:
            options = dialog._graphic.renderOptions
            self.box.setCurrentIndex(self.box.findData(
                RM.VISIBLE if ui.relevantScaffoldsOnly.isChecked()
                else RM.ALL_TIMES if P.getStr(options, RM.RANGE_KEY, '') == 'global' else RM.TIME))
        if extras is not None:
            extras.lockRange.setChecked(False)
        bounds = shownBounds(shown(dialog))
        if bounds is not None:      # the numbers of the former field say nothing about this one
            ui.customRangeMin.setText(P.numberText(bounds[0]))
            ui.customRangeMax.setText(P.numberText(bounds[1]))
        reason = colormap_truth.refusal(dialog) if dialog._logScale.isChecked() else ''
        if reason:
            dialog._logScale.setChecked(False)
            reason = dialog.tr('Log scale was switched off for this field.') + ' ' + reason
        self.tell(reason)

    def tell(self, reason) -> None:
        from su2flow_ui.view.results.graphics import colormap_truth
        if self.note:
            self.editor.clearInputMessage(self.note)
        self.note = reason
        if reason:
            self.editor.showInputMessage(reason)
        colormap_truth._say(self.dialog, reason or colormap_truth.refusal(self.dialog)
                            if reason or self.dialog._logScale.isChecked() else '')

    def problems(self) -> list[str]:
        extras = self.extras()
        if (self.key == self.start or extras is None or not extras.lockRange.isChecked()
                or self.box.currentData() == RM.CUSTOM or resultValues(shown(self.dialog)).size):
            return []
        return [self.dialog.tr('Lock current range: the range of this field is not known yet. '
                               'Save the graphic with this field first, then lock the range.')]


def follow(editor, rangeBox) -> None:
    """Called by the Colour tab once its Range box stands."""
    dialog, data = editor._panels.get('colour'), editor._panels.get('graphic')
    if dialog is None or getattr(getattr(data, '_ui', None), 'field', None) is None:
        return
    editor._fieldFollower = follower = FieldFollower(editor, dialog, data, rangeBox)
    editor._checks.append(lambda problems: problems.extend(follower.problems()))


def dropLog(graphic) -> str:
    """After a change of the field: Log scale off when its range starts at 0 or below. The sentence for the user."""
    from su2flow_ui.base.render.colormap_options import effectiveRange
    drawn = effectiveRange(graphic)
    if not P.getBool(graphic.renderOptions, 'colormap.log') or drawn is None or drawn[0] > 0:
        return ''
    graphic.renderOptions['colormap.log'] = 'false'
    return f'{graphic.name}: Log scale was switched off. {graphic.fieldDisplayName} starts at or below 0.'


def tellLogDropped(graphic) -> None:
    text = dropLog(graphic)
    if text:
        from su2flow_ui.view.results.graphics import results_notice
        results_notice.tell(text)
