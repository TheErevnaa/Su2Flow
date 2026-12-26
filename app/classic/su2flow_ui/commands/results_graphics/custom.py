# -*- coding: utf-8 -*-
"""Operations of the workspace graphic editor's custom kinds (S6-3 part 2).

* ``results.graphic_edit.surface_iso_set`` -- the vortex kind's iso-value
  (``ResultsObjectsService.update_scaffold`` of the vortex iso-surface with
  the new ``isoValues``);
* ``quality_fields_write`` -- "Generate Mesh-Quality Fields" / "Write the fields
  now": the chosen fields calculated from the SU2 mesh (su2flow.desktop_quality_fields),
  then the Results field list is told (``ResultsService.fields_written``);
* ``results.graphic_edit.copy_settings`` -- "Copy settings to...": the
  graphic's settings copied onto other graphics of its kind, each saved and
  redrawn (``copy_settings.copyTo``).

* ``results.graphic_edit.wall_shear_stress_announce`` -- tells the views that the
  wall shear stress of the oil-flow trace is there. While it runs ``own_wall_shear_stress_write()`` is true, so the
  graphic view does not re-trace for the write its own trace made.

Re-reading the graphic's mesh after the write stays in the window (the
loaded mesh is the window's).
"""
from __future__ import annotations

import dataclasses
from uuid import UUID

from ..errors import ExecutionFailed, FieldError, NotFound, ValidationFailed
from ..operations import Operation, Param

FAMILY = 'results.graphic_edit'


def _bad(field, code, message, **extra):
    return ValidationFailed(message, errors=[FieldError(field, code, message, **extra)])


def _scaffold(scaffold):
    if hasattr(scaffold, 'uuid') and dataclasses.is_dataclass(scaffold):
        return scaffold
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    try:
        uid = UUID(str(scaffold))
    except ValueError:
        raise _bad('scaffold', 'wrong_type', 'scaffold must be a surface uuid') from None
    found = ScaffoldsDB().findScaffold(uid)
    if found is None:
        raise NotFound(f'no surface {uid}', field='scaffold', reason='unknown_surface', id=str(uid))
    return found


async def surface_iso_set(scaffold, iso_values: str) -> dict:
    """Store the iso-values of an iso-surface (the vortex kind's iso-value)."""
    from su2flow_ui.services.results.results_objects_service import ResultsObjectsService
    stored = _scaffold(scaffold)
    if not hasattr(stored, 'isoValues'):
        raise _bad('scaffold', 'not_a_choice', f'surface {stored.name!r} is not an iso-surface', rule='wrong_kind')
    text = str(iso_values)
    try:
        await ResultsObjectsService.update_scaffold(stored, dataclasses.replace(stored, isoValues=text))
    except Exception as exc:
        raise ExecutionFailed(str(exc), cause=exc, reason='store_refused') from exc
    return {'scaffold': str(stored.uuid), 'iso_values': text}


async def quality_fields_write(time: str, fields: list) -> dict:
    """The chosen mesh-quality fields calculated for ``time``."""
    from su2flow_ui.services.results import mesh_quality_fields, result_files
    from su2flow_ui.services.results.results_service import ResultsService
    names = list(dict.fromkeys(str(f) for f in (fields or [])))
    unknown = [n for n in names if n not in mesh_quality_fields.FIELDS]
    if not names or unknown:      # the service's own rule, before the calculation starts
        text = f'choose fields from {mesh_quality_fields.FIELDS} (got {names})'
        raise ValidationFailed(text, errors=[FieldError('fields', 'not_a_choice', text, rule='not_in_choices')],
                               cause=mesh_quality_fields.MeshQualityError(text))
    try:
        result = await mesh_quality_fields.generate(result_files.case_root(), str(time), names)
    except Exception as exc:
        raise ExecutionFailed(str(exc), cause=exc, reason='not_written') from exc
    ResultsService.instance().fields_written([str(time)], mesh_quality_fields.SOURCE)
    return {'time': str(time), 'fields': names,
            'args': list(result.get('args') or ()) if isinstance(result, dict) else []}


async def copy_settings(graphic, targets: list, colours=True, look=True, field=False) -> dict:
    """Copy the graphic's settings onto ``targets`` (each saved + redrawn)."""
    from su2flow_ui.base.graphic import copy_settings as CS
    from .ops import resolve_graphic
    source = resolve_graphic(graphic)
    if not isinstance(targets, (list, tuple)) or not targets:
        raise _bad('targets', 'wrong_type', 'targets must be a non-empty list of graphics')
    live = [resolve_graphic(t, f'targets[{i}]') for i, t in enumerate(targets)]
    for i, t in enumerate(live):
        if t is source:
            raise _bad(f'targets[{i}]', 'not_a_choice', 'a graphic cannot copy onto itself', rule='same_graphic')
        if not CS.compatible(source, t):
            text = 'settings copy needs two graphics of the same kind'     # copyGraphic's own refusal
            raise ValidationFailed(text, errors=[FieldError(f'targets[{i}]', 'not_a_choice', text, rule='wrong_kind')],
                                   cause=ValueError(text))
    parts = [name for name, on in (('colours', colours), ('look', look), ('field', field)) if on]
    done = await CS.copyTo(source, live, parts)
    return {str(k): list(v) for k, v in done.items()}


async def _scales_changed(graphics) -> dict:
    from su2flow_ui.commands.results_graphics.ops import _persist
    for g in graphics:
        _persist(g)
    for g in graphics:                      # redraw once every member is stored
        await g.instanceUpdated.emit(g.uuid)
    return {'graphics': [str(g.uuid) for g in graphics]}


async def colour_scale_share(graphics: list) -> dict:
    """Give ``graphics`` one colour scale (``colour_sharing.share``)."""
    from su2flow_ui.base.graphic import colour_sharing
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from .ops import resolve_graphic
    if not isinstance(graphics, (list, tuple)):
        raise _bad('graphics', 'wrong_type', 'graphics must be a list of graphics')
    live = [resolve_graphic(g, f'graphics[{i}]') for i, g in enumerate(graphics)]
    try:
        changed = colour_sharing.share(live, list(GraphicsDB().getVisualReports().values()))
    except colour_sharing.CannotShare as exc:
        raise ValidationFailed(str(exc), errors=[FieldError('graphics', 'not_a_choice', str(exc))],
                               cause=exc) from exc
    return await _scales_changed(changed)


async def colour_scale_separate(graphic, all: bool = False) -> dict:     # noqa: A002 - the parameter's public name
    """Take ``graphic`` out of its shared colour scale (``colour_sharing.separate``)."""
    from su2flow_ui.base.graphic import colour_sharing
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from .ops import resolve_graphic
    live = resolve_graphic(graphic)
    changed = colour_sharing.separate(live, list(GraphicsDB().getVisualReports().values()), bool(all))
    if not changed:
        raise _bad('graphic', 'not_a_choice', f'{live.name} does not share its colour scale', rule='not_shared')
    return await _scales_changed(changed)


WSS_FIELD = 'wallShearStress'
_OWN_WSS = [0]


class WallShearStressError(RuntimeError):
    """A wallShearStress run that failed or wrote nothing (the oil-flow
    dialog shows it as its OilFlowError)."""


def own_wall_shear_stress_write() -> bool:
    """True while the oil-flow path announces its own wallShearStress write."""
    return _OWN_WSS[0] > 0


def wall_shear_stress_announce(time: str) -> dict:
    """``ResultsService.fields_written([time], 'wallShearStress written')``."""
    from su2flow_ui.services.results.results_service import ResultsService
    _OWN_WSS[0] += 1
    try:
        ResultsService.instance().fields_written([str(time)], 'wallShearStress written')
    finally:
        _OWN_WSS[0] -= 1
    return {'time': str(time)}


def fields_announce(times: list, source: str) -> dict:
    """``ResultsService.instance().fields_written(times, source)``: tell the
    Results views that fields were written at these times (the vortex presets'
    Lambda2 / swirl fields)."""
    from su2flow_ui.services.results.results_service import ResultsService
    if not isinstance(times, (list, tuple)):
        raise _bad('times', 'wrong_type', 'times must be a list of time folders')
    names = list(times)
    ResultsService.instance().fields_written(names, str(source))
    return {'times': [str(t) for t in names], 'source': str(source)}


# Q17 (owner decision 2026-12-02): v13 wallShearStress reads the flow's momentumTransportModel and stops with
# "Unable to find turbulence model" without one (wallShearStress.C:182-208); a solid region has none. Oil flow is
# refused on a case with no fluid region, and only fluid-region walls are listed.
OIL_FLOW_FLUID_REFUSAL = ("Oil flow needs a fluid region: wallShearStress reads the flow's momentum-transport "
                          "model. Accepted on a case or region with a fluid.")


def oil_flow_fluid_regions() -> list:
    """The regions of the open case whose material is a fluid (oil flow runs only there)."""
    from su2flow_ui.coredb import coredb
    from su2flow_ui.coredb.region_db import RegionDB
    return [r for r in coredb.CoreDB().getRegions() if RegionDB.getRegionProperties(r).isFluid()]


def oil_flow_wall_items() -> list:
    """The wall patches the Oil-flow dialog lists: walls of fluid regions only."""
    from su2flow_ui.coredb.boundary_db import BoundaryDB, BoundaryType
    return BoundaryDB.getBoundarySelectorItems(types=[BoundaryType.WALL, BoundaryType.THERMO_COUPLED_WALL],
                                               regions=oil_flow_fluid_regions())


def oil_flow_refusal(patch=None) -> str:
    """Why oil flow cannot run on this case (or on ``patch``, a boundary id); '' when it can."""
    fluids = oil_flow_fluid_regions()
    if not fluids:
        return OIL_FLOW_FLUID_REFUSAL
    if patch is not None and str(patch) not in {str(item.data) for item in oil_flow_wall_items()}:
        from su2flow_ui.coredb.boundary_db import BoundaryDB
        try:
            region = BoundaryDB.getBoundaryRegion(str(patch))
        except (LookupError, ValueError, TypeError):
            return ''                  # an unknown patch: the trace names it
        if region not in fluids:
            return OIL_FLOW_FLUID_REFUSAL
    return ''


def operations() -> list:
    return [
        Operation('results.graphic_edit.surface_iso_set', FAMILY, surface_iso_set,
                  (Param('scaffold', 'any', description='the iso-surface uuid; in-process: the live surface',
                         schema={'type': 'string', 'description': 'the iso-surface uuid',
                                 'x-also-in-process': 'the live surface'}),
                   Param('iso_values', 'string', description='the iso-value text stored on the surface')),
                  result='object', errors=('no_case', 'validation_failed', 'not_found', 'execution_failed'),
                  writes=True, transaction='layer', long_running=True,
                  description='edit: the iso-value of an iso-surface (the vortex graphic\'s Iso-value). '
                              'Result {scaffold, iso_values}',
                  source='services.results.results_objects_service.ResultsObjectsService.update_scaffold'),
        Operation('results.graphic_edit.copy_settings', FAMILY, copy_settings,
                  (Param('graphic', 'any', description='the source graphic uuid; in-process: the live Graphic',
                         schema={'type': 'string', 'description': 'the source graphic uuid',
                                 'x-also-in-process': 'a live Graphic'}),
                   Param('targets', 'array', description='graphic uuids of the same kind (in-process: live '
                                                         'Graphics)', schema={'type': 'array', 'minItems': 1,
                                                                           'x-also-in-process': 'live Graphics'}),  # FF-0524
                   Param('colours', 'boolean', required=False, default=True,
                         description='copy colours and range (the range only for the same field, or with field)'),
                   Param('look', 'boolean', required=False, default=True,
                         description='copy opacity, edges, light and the other display settings'),
                   Param('field', 'boolean', required=False, default=False, description='copy the field too')),
                  result='object', errors=('validation_failed', 'not_found', 'no_case'), writes=True,
                  needs_case=True, transaction='layer', long_running=True,
                  description='edit: copy the settings of a graphic onto other graphics of its kind, each saved and '
                              'redrawn. Result {target uuid: [changed names]}',
                  source='base.graphic.copy_settings.copyTo'),
        Operation('results.graphic_edit.colour_scale_share', FAMILY, colour_scale_share,
                  (Param('graphics', 'array', description='uuids of two or more graphics that show the same quantity; '
                                                          'the first one gives the colours', schema={
                      'type': 'array', 'minItems': 2, 'x-also-in-process': 'live Graphics'}),),
                  result='object', errors=('validation_failed', 'not_found', 'no_case'), writes=True,
                  needs_case=True, transaction='layer', long_running=True,
                  description='edit: give graphics of the same quantity one colour scale and one legend; the range '
                              'covers the ones that are shown. Result {graphics: [every member]}',
                  source='base.graphic.colour_sharing.share'),
        Operation('results.graphic_edit.colour_scale_separate', FAMILY, colour_scale_separate,
                  (Param('graphic', 'any', description='a graphic that shares its colour scale (uuid)',
                         schema={'type': 'string', 'x-also-in-process': 'a live Graphic'}),
                   Param('all', 'boolean', required=False, default=False, description='true: every graphic of that scale')),
                  result='object', errors=('validation_failed', 'not_found', 'no_case'), writes=True,
                  needs_case=True, transaction='layer', long_running=True,
                  description='edit: take a graphic out of a shared colour scale (all: end the sharing); each gets '
                              'its own scale and range back. Result {graphics: [the ones that left]}',
                  source='base.graphic.colour_sharing.separate'),
    ]
