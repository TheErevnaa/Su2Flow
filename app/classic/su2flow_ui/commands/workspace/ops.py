# -*- coding: utf-8 -*-
"""The workspace operations (see the package docstring)."""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID
from su2flow_ui.base.graphic import level_counts

from ..errors import NotApplicable, NotFound, PersistenceFailed, ValidationFailed
from ..operations import Operation, Param
from . import rules

logger = logging.getLogger(__name__)
FAMILY = 'workspace'
_SRC = 'view.results.workspace.results_workspace_page.GraphicsObjectPanel'
SLOT = {'contour': '_onContourChanged', 'vectors': '_onVectorChanged',
        'pathlines': '_onPathlineChanged'}
OP_OF = {'contour': 'workspace.graphic.contour.set', 'vectors': 'workspace.graphic.vector.set',
         'pathlines': 'workspace.graphic.pathline.set'}


# --------------------------------------------------------------------------- the graphic
def _graphic(uid):
    try:
        key = UUID(str(uid))
    except (TypeError, ValueError, AttributeError):
        raise ValidationFailed(errors=[rules.FieldError('graphic', 'wrong_type', 'a graphic uuid')])
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    graphic = GraphicsDB().getVisualReports().get(key)
    if graphic is None:
        raise NotFound(f'no graphic {key}', graphic=str(key))
    return graphic


def _save(graphic) -> None:
    """Graphic.saveToCoreDB (its own transaction), then the update signal the
    views follow (Graphic.notifyReportUpdated, without a loop: no signal)."""
    try:
        graphic.saveToCoreDB()
    except Exception as exc:   # noqa: BLE001 - the store refused the element
        raise PersistenceFailed(f'the graphic was not saved: {exc}', reason='store_refused',
                                cause=exc, graphic=str(graphic.uuid))
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    from su2flow_ui.core_utils import tasks
    tasks.spawn(graphic.instanceUpdated.emit(graphic.uuid), owner=tasks.PROJECT,
                name='results graphic update')


def _after(graphic, group: str) -> None:
    from ..shell import host
    provider = host.attached(FAMILY)
    fn = getattr(provider, 'afterEdit', None)
    if fn is not None:
        try:
            fn(graphic=graphic, group=group)
        except Exception:   # noqa: BLE001 - the store write is done; the panel catches up on rebind
            logger.exception('workspace: the panel did not follow %s', group)


def _values_of(graphic, group):
    return rules.VALUES[group](graphic)


def _set(group: str, graphic: str, **given):
    g = _graphic(graphic)
    kind = rules.kind_of(g)
    if rules.GROUP_OF_KIND.get(kind) != group:
        raise NotApplicable(f'the graphic shows {kind}: the {group} controls do not apply',
                            graphic=str(g.uuid), kind=kind)
    values = dict(_values_of(g, group))
    values.update({k: v for k, v in given.items() if v is not None})
    if group == 'contour' and given.get('levels') is None:   # each mode keeps its own number
        values['levels'] = level_counts.shown(g, values['mode'])
    problems = rules.value_problems(group, values)
    if problems:
        raise ValidationFailed(errors=problems)
    rules.APPLY[group](g, rules.normalised(group, values))
    _save(g)
    _after(g, group)
    return {'graphic': str(g.uuid), 'kind': kind, 'values': _values_of(g, group)}


def properties(graphic: str) -> dict:
    """The panel values of a graphic: its kind, its group, and that group's values."""
    g = _graphic(graphic)
    kind = rules.kind_of(g)
    group = rules.GROUP_OF_KIND.get(kind)
    return {'graphic': str(g.uuid), 'name': getattr(g, 'name', ''), 'kind': kind, 'group': group,
            'operation': OP_OF.get(group), 'values': _values_of(g, group) if group else None}


# --------------------------------------------------------------------------- parameters
_TYPES = {'contour': {'levels': 'integer', 'legend_labels': 'integer'},
          'vectors': {'max': 'integer', 'stride': 'integer', 'clamp_min': 'number', 'clamp_max': 'number'},
          'pathlines': {'max_steps': 'integer', 'arrow_spacing': 'integer'}}
_STATIC_CHOICES = {'contour': {'mode': rules.CONTOUR_MODES, 'legend_orientation': rules.ORIENTATIONS},
                   'vectors': {'style': rules.VECTOR_STYLES, 'sampling': rules.VECTOR_SAMPLING},
                   'pathlines': {'style': rules.LINE_STYLES, 'pattern': rules.LINE_PATTERNS,
                                 'direction': rules.DIRECTIONS}}
_DESC = {
    'contour': {'levels': 'Levels of the mode in use (1-256): colours when filled, else each item\'s contour.bands',
                'mode': 'Contour lines: "" (none), lines, banded, both',
                'explicit_levels': 'explicit contour values (text, as typed)',
                'colormap': 'colour map: a ColormapScheme name',
                'legend_title': 'legend title ("" or the field name: follows the field)',
                'legend_labels': 'legend labels (2-64)', 'legend_format': 'label format ("": %-#6.5g)',
                'legend_orientation': 'horizontal or vertical', 'manual_range': 'Use custom range',
                'range_min': 'Min (text; a finite number)', 'range_max': 'Max (text; a finite number, > Min '
                'while the range is manual)', 'clip': 'Clip to range'},
    'vectors': {'scale': 'Scale (text, as typed, greater than zero; "": automatic)', 'style': 'arrow, cone, line or sphere',
                'max': 'Max vectors (1-1000000)', 'sampling': 'random, stride or volume',
                'stride': 'Stride (1-100000)', 'fixed_length': 'Fixed length',
                'color_by': 'Colour by field ("": the graphic field)',
                'clamp_min': 'Clamp min (0-1e12)', 'clamp_max': 'Clamp max (0-1e12)'},
    'pathlines': {'step_size': 'Step size (text, as typed; "": the unit default)',
                  'max_steps': 'Max steps (1-1000000)', 'max_length': 'Max length (text; "": default)',
                  'accuracy': 'Accuracy control (the adaptive rk45 method)',
                  'tolerance': 'Tolerance (text; "": 1.0e-6)', 'style': 'line, ribbon or tube',
                  'line_width': 'Line width (text; "": default)', 'pattern': 'solid, dashed or dotted',
                  'arrows': 'Arrows', 'arrow_spacing': 'Arrow spacing (1-1000000)',
                  'direction': 'forward, backward or both'},
}
_GRAPHIC = Param('graphic', 'string', description='the graphic uuid (GraphicsDB)')


def _params(group: str) -> tuple:
    out = [_GRAPHIC]
    for name in rules.keys(group):
        ptype = _TYPES[group].get(name) or ('boolean' if name in rules.FLAGS[group] else 'string')
        out.append(Param(name, ptype, required=False, default=None, nullable=True,
                         choices=tuple(_STATIC_CHOICES[group].get(name, ())),
                         description=_DESC[group][name] + ' (null: keep)'))
    return tuple(out)


def _op(group: str) -> Operation:
    def fn(graphic, **values):
        return _set(group, graphic, **values)
    fn.__name__ = OP_OF[group].replace('.', '_')
    return Operation(OP_OF[group], FAMILY, fn, _params(group), result='object',
                     errors=('validation_failed', 'not_found', 'not_applicable', 'persistence_failed'),
                     description=f'edit: the Results workspace property panel, {group} group. '
                                 'Values left null keep the graphic\'s own. Result {graphic, kind, values}',
                     writes=True, transaction='layer', source=f'{_SRC}.{SLOT[group]}')


def operations() -> list:
    return [_op(g) for g in OP_OF] + [
        Operation('workspace.graphic.properties', FAMILY, properties, (_GRAPHIC,), result='object',
                  errors=('validation_failed', 'not_found'),
                  description='query: what the property panel shows for a graphic. Result '
                              '{graphic, name, kind, group, operation, values}',
                  source=f'{_SRC}.bind'),
    ]
