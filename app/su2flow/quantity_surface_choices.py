"""Explain unavailable SU2 sampled-surface operations in the original Report type combo."""
from dataclasses import replace
from functools import wraps


def _window():
    from su2flow_ui.app import app
    return app.window if getattr(app.window, 'su2_document', None) is not None else None


def _reasons(window, options, choices):
    from su2flow_ui.services.results_api import _quantity as qc
    from . import quantity_sampled, quantity_times
    from .quantity_surface import WEIGHTED

    tokens = [s for s in qc.surfaceTokens(options) if s.startswith('scaffold:')]
    if not tokens:
        return {}
    try:
        region = quantity_times.region(window, options)
        dataset = window.su2_blocks[region]['internalMesh'].dataSet
        valid = {token for token, _ in quantity_sampled.choices(dataset)}
        for token in tokens:
            quantity_sampled.resolve(qc, token)
        if any(token not in valid for token in tokens):
            raise ValueError('This saved cut is unavailable on the current SU2 mesh or field data.')
    except (AttributeError, KeyError, ValueError, TypeError) as exc:
        return {key: f'{exc} Choose an available surface or zone.' for key, _ in choices}
    mass_types = WEIGHTED | {'massFlowRate', 'flowSplit'}
    reasons = {'heatTransferRate': 'Wall heat transfer requires a verified wall. Choose boundaries only.'}
    attrs = dataset.GetPointData()
    dim = dataset.GetCell(0).GetCellDimension() if dataset.GetNumberOfCells() else 3
    def vector(array):
        return (array is not None and array.GetNumberOfComponents() in (dim, 3)
                and array.GetNumberOfTuples() == dataset.GetNumberOfPoints())
    for mass, operations in [(False, {'volumeFlowRate'}), (True, mass_types)]:
        try:
            quantity_sampled.flow_arrays(dataset, mass)
        except ValueError as exc:
            reasons.update(dict.fromkeys(operations, str(exc)))
    if not any(vector(attrs.GetArray(i)) and not (attrs.GetArrayName(i) or '').startswith(
               ('Skin_Friction', 'Surface_Sensitivity', 'Mean_Skin_Friction', 'vtk'))
               for i in range(attrs.GetNumberOfArrays())):
        reasons['areaNormalAverage'] = 'Load an SU2 volume point vector to project onto the sampled surface normal.'
    return reasons


def install():
    """Only modify SU2 surface report choices. Keep every saved ID until explicitly changed."""
    from PySide6.QtCore import QSignalBlocker
    from su2flow_ui.view.results.workspace.quantity_forms import QuantityForm, _choices

    original = QuantityForm._fillCombo
    if getattr(original, 'su2_surface_choices', False):
        return

    from .desktop_quantities import options_for

    def multizone(form, window):
        return form._kind == 'surface' and len(getattr(window, 'su2_blocks', {}) or {}) > 1

    def scoped(form, window, key):
        try:
            return options_for(window, 'surface', key, form.data)
        except ValueError:
            return []

    checks = QuantityForm._ch

    @wraps(checks)
    def chips(form, row):
        if row.key != 'surfaces' or form._kind != 'surface':
            return checks(form, row)
        window = _window()
        if multizone(form, window):
            from su2flow_ui.services.results_api import _quantity as qc
            items = scoped(form, window, row.key)
            known = {token for token, _ in items}
            for token in qc.surfaceTokens(form.data):
                if token not in known:
                    items.append((token, form.tr('Unavailable in this zone ({0})').format(token)))
            row = replace(row, options=items)
        return checks(form, row)

    QuantityForm._ch = chips

    @wraps(original)
    def fill(form, combo, row):
        if form._kind == 'surface' and row.key in ('field', 'region', 'reportType'):
            window = _window()
            if multizone(form, window):
                if row.key != 'region':
                    items = scoped(form, window, row.key)
                    saved = form.data.get(row.key)
                    if row.key == 'field' and saved and saved not in dict(items):
                        items.append((saved, form.tr('{0} (unavailable in this zone)').format(saved)))
                    row = replace(row, options=items)
                elif not form.data.get('region'):
                    # Classic builds this combo before it fills the item list.
                    # Persist the default it shows even without an activation.
                    choices = _choices(row.options)
                    if choices:
                        form.data['region'] = choices[0][0]
                elif form.data['region'] not in window.su2_blocks:
                    saved = form.data['region']
                    row = replace(row, options=_choices(row.options) + [(saved, saved+' (unavailable)')])
        if form._kind != 'surface' or row.key != 'reportType':
            return original(form, combo, row)
        window = _window()
        if window is None:
            return original(form, combo, row)
        choices = _choices(row.options)
        saved = form.data.get(row.key)
        missing = saved and saved not in {key for key, _ in choices}
        if missing:
            choices.append((saved, form.tr('{0} (saved)').format(saved)))
        reasons = _reasons(window, form.data, choices)
        if missing:
            reasons[saved] = form.tr('This saved operation is unavailable for the current results. '
                                     'Restore its source data or choose another report type.')
        # The classic filter drops unavailable items and rewrites a missing ID to the
        # first item. Keep its normal combo builder but supply the full option list.
        extra = {k:v for k,v in row.extra.items() if k != 'filter'}
        original(form, combo, replace(row, options=choices, extra=extra))
        with QSignalBlocker(combo):
            for index in range(combo.count()):
                reason = reasons.get(combo.itemData(index))
                if reason:
                    from .quantity_choices import mark
                    mark(combo, index, reason)
            if saved:
                combo.setCurrentIndex(combo.findData(saved))
        reason = reasons.get(saved, '')
        if reason or row.key in getattr(form, '_inputErrors', {}):
            form._showInputError(row.key, combo, reason)

    fill.su2_surface_choices = True
    QuantityForm._fillCombo = fill
