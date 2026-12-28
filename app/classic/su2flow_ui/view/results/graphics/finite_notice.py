"""A field with infinite or invalid values, as a diverged run writes them, is drawn and the user is told."""
from __future__ import annotations

import logging

import numpy as np

logger = logging.getLogger(__name__)


def badPoints(graphic) -> int:
    """How many values of the colour field on the drawn surfaces are infinite or not a number."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from su2flow.result_fields import SOURCE
    from su2flow_ui.base.render.warp_validation import _leaves
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    field = getattr(graphic, 'field', None)
    if field is None:
        return 0
    name = getSolverFieldName(field)
    count = 0
    for item in graphic.displayItems.values():
        if item.solidColor and not item.vectorsOn and not item.streamlinesOn:
            continue
        for leaf in _leaves(getattr(item, 'dataSet', None)):
            if not hasattr(leaf, 'GetPointData'):
                continue
            points = leaf.GetPointData()
            array = points.GetArray(SOURCE.get(name, name)) or points.GetArray(name) or leaf.GetCellData().GetArray(name)
            if array is None:
                continue
            values = vtk_to_numpy(array)
            sound = np.isfinite(values)
            count += len(values) - int((sound.all(axis=1) if values.ndim > 1 else sound).sum())
    return count


def zonesWithout(graphic, blocks) -> list:
    """The zones that do not have the field at all, as the solid zones of a heat case have no velocity."""
    from su2flow.graphic_volume import point_fields
    from su2flow.result_fields import SOURCE
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    if len(blocks or ()) < 2:
        return []
    name = getSolverFieldName(graphic.field)
    missing = [zone for zone, block in blocks.items()
               if not {name, SOURCE.get(name, name)} & set(point_fields(block['internalMesh'].dataSet))]
    return missing if len(missing) < len(blocks) else []


def text(graphic, count: int, without=()) -> str:
    from su2flow_ui.base.constants import FieldType
    places = '1 point' if count == 1 else f'{count} points'
    if without:
        names = ', '.join(without)
        return (f'{graphic.name}: {graphic.field.text} does not exist in {names} (no flow is solved there). '
                f'{places} of the drawn surfaces have no value and are left out of the colour range.')
    words = (f'{graphic.name}: {graphic.field.text} is infinite or not a number at {places} of the drawn surfaces. '
             'The colour range covers the finite values only.')
    if graphic.field.type == FieldType.VECTOR:
        words += ' Those points are drawn as 0.'
    return words


FEW_POINTS = 100


def tinyVortex(graphic) -> list:
    """(surface name, points) of the drawn vortex surfaces that are too small to be seen: one spike in Q sets the
    largest value, and the automatic value is a tenth of it."""
    from su2flow_ui.base.render.warp_validation import _leaves
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    found = []
    for key, item in graphic.displayItems.items():
        scaffold = ScaffoldsDB().findScaffold(key)
        if getattr(getattr(scaffold, 'field', None), 'codeName', None) not in ('Q', 'lambda2', 'swirlingStrength'):
            continue
        if not hasattr(scaffold, 'isoValues'):
            continue
        points = sum(leaf.GetNumberOfPoints() for leaf in _leaves(getattr(item, 'dataSet', None))
                     if hasattr(leaf, 'GetNumberOfPoints'))
        if 0 < points < FEW_POINTS:
            found.append((scaffold.name, points))
    return found


def tell(view) -> None:
    """Once for each graphic, field and result."""
    from su2flow_ui.app import app
    from su2flow_ui.services.results.results_service import ResultsService
    from su2flow_ui.view.results.graphics import results_notice
    from su2flow_ui.view.results.graphics.scene_scales import shownGraphics
    try:
        for graphic in shownGraphics(view):
            for name, points in tinyVortex(graphic):
                if ResultsService.instance().notice_once(('tiny vortex', str(graphic.uuid), name, points,
                                                          id(getattr(app.window, 'su2_snapshot', None)))):
                    results_notice.tell(f'{graphic.name}: the surface {name} has only {points} points, so there may '
                                        'be little to see. Type a smaller Iso-value.', view)
            count = badPoints(graphic)
            if count and ResultsService.instance().notice_once(
                    ('not finite', str(graphic.uuid), graphic.field.codeName, count,
                     id(getattr(app.window, 'su2_snapshot', None)))):
                results_notice.tell(text(graphic, count, zonesWithout(graphic, getattr(app.window, 'su2_blocks', None))),
                                    view)
    except Exception:       # noqa: BLE001 - the check never blocks the view
        logger.debug('check for infinite values failed', exc_info=True)
