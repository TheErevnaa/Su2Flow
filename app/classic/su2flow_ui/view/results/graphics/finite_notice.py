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


def text(graphic, count: int) -> str:
    from su2flow_ui.base.constants import FieldType
    places = '1 point' if count == 1 else f'{count} points'
    words = (f'{graphic.name}: {graphic.field.text} is infinite or not a number at {places} of the drawn surfaces. '
             'The colour range covers the finite values only.')
    if graphic.field.type == FieldType.VECTOR:
        words += ' Those points are drawn as 0.'
    return words


def tell(view) -> None:
    """Once for each graphic, field and result."""
    from su2flow_ui.app import app
    from su2flow_ui.services.results.results_service import ResultsService
    from su2flow_ui.view.results.graphics import results_notice
    from su2flow_ui.view.results.graphics.scene_scales import shownGraphics
    try:
        for graphic in shownGraphics(view):
            count = badPoints(graphic)
            if count and ResultsService.instance().notice_once(
                    ('not finite', str(graphic.uuid), graphic.field.codeName, count,
                     id(getattr(app.window, 'su2_snapshot', None)))):
                results_notice.tell(text(graphic, count), view)
    except Exception:       # noqa: BLE001 - the check never blocks the view
        logger.debug('check for infinite values failed', exc_info=True)
