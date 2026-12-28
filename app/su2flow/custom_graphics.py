"""Vortex, oil-flow, zone and mesh-quality graphics by name, without the editor.

The New graphic list makes these kinds in a dialog. These commands make and change
the same graphics through the same code, on a time series and on one steady solution.
"""
import math

KINDS = ('vortex', 'oil', 'zone', 'mqf')
METHODS = ('Q', 'lambda2', 'swirl')
COLOURS = ('', 'helicity', 'normalisedHelicity')
SETTINGS = {'vortex': ('method', 'value', 'smooth', 'colour_by'), 'oil': ('marker', 'zone', 'seeds', 'max_steps'),
            'zone': ('visible',), 'mqf': ('fields',)}
QUALITY = ('nonOrthoAngle', 'skewness', 'aspectRatio', 'cellVolume', 'cellDeterminant', 'faceWeight')
LIMITS = {'seeds': ('oilflow.seeds', 10, 10000), 'max_steps': ('oilflow.maxSteps', 100, 100000)}


def _listed(values, allowed, name):
    if not isinstance(values, list) or not values or any(v not in allowed for v in values):
        raise ValueError(f'{name} needs one or more of: {", ".join(allowed) or "nothing in this result"}.')
    return ','.join(dict.fromkeys(values))


def wall_of(marker, zone, walls):
    """The id of a viscous wall. Zones can use the same marker name, so then the zone must be given."""
    if zone is not None and zone not in [z for z, _ in walls]:
        names = ', '.join(dict.fromkeys(z for z, _ in walls if z))
        raise ValueError(f'{zone!r} is not a zone with viscous walls. '
                         + (f'Use one of: {names}.' if names else 'This mesh has one zone, so leave zone out.'))
    found = {z: uid for (z, name), uid in walls.items() if name == marker and zone in (None, z)}
    if not found:
        rows = [name for z, name in walls if zone in (None, z)]
        raise ValueError(f'marker is a viscous wall of {zone or "the case"}: {", ".join(dict.fromkeys(rows)) or "none"}.')
    if len(found) > 1:
        raise ValueError(f'The marker {marker} is in more than one zone. Give zone as one of: {", ".join(found)}.')
    return next(iter(found.values()))


def options_of(kind, settings, walls=None, zones=()):
    """The stored options for ``settings``, or ValueError. ``walls``: (zone, marker name) to its id."""
    settings = {} if settings is None else settings
    if not isinstance(settings, dict):
        raise ValueError('settings must be an object.')
    unknown = sorted(set(settings) - set(SETTINGS[kind]))
    if unknown:
        raise ValueError(f'{unknown[0]} is not a setting of this graphic. Use {", ".join(SETTINGS[kind])}.')
    from su2flow_ui.base.graphic.props_xml import numberText
    out = {}
    if 'marker' in settings:
        out['oilflow.patch'] = str(wall_of(settings['marker'], settings.get('zone'), walls or {}))
    elif settings.get('zone') is not None:
        raise ValueError('zone belongs to a marker. Give both.')
    for key, value in settings.items():
        if key == 'method':
            if value not in METHODS:
                raise ValueError(f'method is one of {", ".join(METHODS)}.')
            out['custom.vortex.method'] = value
        elif key == 'value':
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError('value is a finite number, or null for the default.')
            out['custom.vortex.value'] = '' if value is None else numberText(value)
        elif key == 'smooth':
            if type(value) is not bool:
                raise ValueError('smooth is true or false.')
            out['custom.vortex.smooth'] = 'true' if value else 'false'
        elif key == 'colour_by':
            if value not in COLOURS:
                raise ValueError('colour_by is helicity, normalisedHelicity or empty for the graphic field.')
            out['custom.vortex.colourBy'] = value
        elif key in LIMITS:
            option, low, high = LIMITS[key]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f'{key} is a whole number from {low} to {high}.')
            out[option] = str(value)
        elif key == 'visible':
            out['zones.visible'] = _listed(value, tuple(zones), 'visible')
        elif key == 'fields':
            out['custom.mqf.fields'] = _listed(value, QUALITY, 'fields')
    return out


def _store_value(options, method):
    """The given Iso-value is in the units of the legend; the graphic keeps the stored number."""
    if options.get('custom.vortex.value'):
        from . import surface_units
        options['custom.vortex.value'] = surface_units.vortex(method, options['custom.vortex.value'], stored=True)


def settings_of(graphic, walls=None):
    """The settings ``options_of`` accepts, read back from a graphic."""
    kind, stored = graphic.renderOptions.get('custom.kind', ''), graphic.renderOptions
    if kind == 'vortex':
        from . import surface_units
        value = surface_units.vortex(stored.get('custom.vortex.method', 'Q'),     # as the legend shows it
                                     stored.get('custom.vortex.value', ''))
        return dict(method=stored.get('custom.vortex.method', 'Q'), value=float(value) if value else None,
                    smooth=stored.get('custom.vortex.smooth') == 'true',
                    colour_by=stored.get('custom.vortex.colourBy', ''))
    if kind == 'oil':
        names = {str(uid): key for key, uid in (walls or {}).items()}
        zone, marker = names.get(stored.get('oilflow.patch'), (None, None))
        return dict(marker=marker, zone=zone or None, seeds=int(stored.get('oilflow.seeds', 200)),
                    max_steps=int(stored.get('oilflow.maxSteps', 2000)))
    if kind == 'zone':
        return dict(visible=[z for z in stored.get('zones.visible', '').split(',') if z])
    return dict(fields=[f for f in (stored.get('custom.mqf.fields') or 'nonOrthoAngle,skewness').split(',') if f])


def _walls(window):
    """The viscous walls oil flow can follow by (zone, marker), or ValueError with the reason.

    A single zone has an empty name."""
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    from .results_ops_oil import _region, refusal, wall_items
    why = refusal(window)
    if why:
        raise ValueError(why)
    return {(_region(window, item.data), BoundaryDB.getBoundaryName(item.data)): item.data
            for item in wall_items(window)}


def _checked(window, kind, settings, creating):
    from su2flow_ui.base.render.zones_core import meshZones
    from . import desktop_volume
    walls = _walls(window) if kind == 'oil' else None
    zones = tuple(meshZones()) if kind == 'zone' else ()
    options = options_of(kind, settings, walls, zones)
    if options.get('custom.vortex.colourBy') and desktop_volume.dimension(window) == 2:
        raise ValueError('Helicity is zero in a 2D flow. Leave colour_by empty.')
    if creating and kind == 'oil':
        options.setdefault('oilflow.patch', str(next(iter(walls.values()))))
        options.setdefault('oilflow.seeds', '200')
        options.setdefault('oilflow.maxSteps', '2000')
        options['oilflow.on'] = 'true'
    if creating and kind == 'zone':
        if not zones:
            raise ValueError('Zone surfaces need a multizone mesh.')
        options.setdefault('zones.visible', ','.join(zones))
    return options


def commands(window):
    from .desktop_tree import _page
    from .results_ops import _described, _s

    def shown():
        """The active graphic. Oil-flow and zone graphics have no surface of their own."""
        from su2flow_ui.services.results_api.graphics import _live
        graphic = getattr(_page(window)._viewport.currentView(), '_graphic', None)
        if graphic is None or _live(graphic.uuid) is not graphic or graphic.renderOptions.get('custom.kind') not in KINDS:
            raise ValueError('Open a saved vortex, oil-flow, zone or mesh-quality graphic first.')
        return graphic

    def state(graphic):
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        from su2flow_ui.services.results_api import results
        from .result_fields import SOURCE
        from .snapshot_graphics import snapshots
        kind, name = graphic.renderOptions['custom.kind'], getSolverFieldName(graphic.field)
        return dict(graphic_id=str(graphic.uuid), name=graphic.name, kind=kind,
                    etag=results().graphics.get(str(graphic.uuid)).etag,
                    settings=settings_of(graphic, _walls(window) if kind == 'oil' else None),
                    field=SOURCE.get(name, name), surfaces=[str(uid) for uid in graphic.displayItems],
                    time=None if snapshots.tagged(graphic) else float(graphic.time))

    async def draw(page, graphic, kind):
        """Build the kind in the view that shows the graphic. A refusal is a ValueError."""
        from su2flow_ui.services.results.vortex_fields import Lambda2Error
        from su2flow_ui.view.results.graphics.oil_flow_dialog import OilFlowError
        from su2flow_ui.view.results.workspace import graphic_custom as custom
        view = page._viewport.currentView()
        try:
            await custom.applyCustomKind(graphic, view._sceneManager, page,
                                         lookupTable=getattr(view, '_lookupTable', None))
            if kind == 'mqf' and await custom.colourByQuality(graphic, settings_of(graphic)['fields']):
                await graphic.updatePolyMesh()
        except (Lambda2Error, OilFlowError, custom.CustomKindError) as exc:
            raise ValueError(str(exc)) from exc
        custom.noteCustomApplied(graphic)

    async def create(kind, name=None, settings=None):
        from su2flow_ui.services.results_api.graphics import _graphic_names
        from su2flow_ui.view.results.workspace import graphic_custom as custom
        page = _page(window)
        if kind not in KINDS:
            raise ValueError(f'kind is one of {", ".join(KINDS)}.')
        options = _checked(window, kind, settings, True)
        _store_value(options, options.get('custom.vortex.method', 'Q'))
        if name is not None and (not isinstance(name, str) or not name.strip() or name != name.strip()):
            raise ValueError('Give a name without surrounding spaces, or null for the next free one.')
        if name is not None and name.casefold() in {n.casefold() for n in _graphic_names()}:
            raise ValueError('Choose a new graphic name.')
        graphic, _times = custom.newCustomGraphic(page, kind)
        if graphic is None:
            raise ValueError('Load recorded results first.')
        graphic.name = name or graphic.name
        graphic.renderOptions.update(options)
        before, made = custom._viewState(page), False
        try:
            if kind == 'mqf':
                await custom._surfaceForQuality(page, graphic)
            await graphic.updatePolyMesh()
            if not page._viewport.showGraphic(graphic):
                raise ValueError('The new graphic could not be shown.')
            await draw(page, graphic, kind)
            await page._commitGraphicCreated(graphic, 'custom', itemsReady=True)
            made = True
        finally:
            if not made:
                custom._restoreView(page, before)
        return state(graphic)

    async def change(graphic_id, settings, if_match=None):
        from su2flow_ui.commands.results_graphics import client
        from su2flow_ui.view.results.workspace import graphic_custom as custom
        from .desktop_graphic_api import opened
        page = _page(window)
        await opened(window, graphic_id, controls=False)
        graphic = shown()
        if if_match is not None and if_match != state(graphic)['etag']:
            raise ValueError('The graphic changed. Read its current settings.')
        kind = graphic.renderOptions['custom.kind']
        options = _checked(window, kind, settings, False)
        if not options:
            raise ValueError('Supply at least one setting.')
        if options.get('custom.vortex.method', settings_of(graphic).get('method')) != settings_of(graphic).get('method'):
            options.setdefault('custom.vortex.value', '')       # a value of another measure means nothing here
        _store_value(options, options.get('custom.vortex.method', settings_of(graphic).get('method')))
        old = dict(graphic.renderOptions)
        with custom.applying(graphic):
            try:
                graphic.renderOptions.update(options)
                await draw(page, graphic, kind)
            except ValueError:
                graphic.renderOptions.clear()
                graphic.renderOptions.update(old)
                raise
        await client.apply(graphic)
        return state(graphic)

    result = dict(type='object', description='Id, name, kind, etag, settings, field, surfaces and time. '
                                             'Time is null for one steady solution.')
    text = ('vortex: method (Q, lambda2, swirl), value (number or null), smooth, colour_by (helicity, '
            'normalisedHelicity or empty, 3D only). oil: marker, zone (such as zone0, needed '
            'when more than one zone has that marker), seeds, max_steps. zone: visible, a list of zones. '
            'mqf: fields, a list from ' + ', '.join(QUALITY) + '.')
    return {
        'results.graphics.custom.get': _described(lambda: state(shown()), result),
        'results.graphics.custom.create': _described(
            create, result, kind=_s('string', 'vortex, oil (oil-flow lines), zone or mqf (mesh quality).',
                                    choices=list(KINDS)),
            name=dict(_s('string', 'Name of the new graphic. Null takes the next free one.'), nullable=True),
            settings=dict(_s('object', text), nullable=True)),
        'results.graphics.custom.set': _described(
            change, result, graphic_id=_s('string', 'Id of the graphic to change. It is opened first when another one is shown.'),
            settings=_s('object', text + ' Only the given ones change. A zone goes with its marker.'),
            if_match=dict(_s('string', 'Etag from the last read. Null skips the check.'), nullable=True)),
    }
