"""Numbers a user gives or reads for a surface of a scaled run are in the units of the legend.

A saved surface keeps the numbers SU2 stored, as before, so older projects stay right. Only what a person or a
command reads and types is turned here: shown = stored x factor. The editor, the commands and the export use this.
"""
import dataclasses

FORMAT = '.10g'


def of(name, region=None):
    """(factor, unit) of a stored field in the zone on screen. (1.0, '') when nothing is loaded or known."""
    from .desktop_volume import _active
    window = _active()
    if window is None or not name:
        return 1.0, ''
    import su2_results
    from .scaled_results import shown
    found = shown(window, name, region or su2_results.region(window))
    return found.factor, found.unit


def name_of(field):
    """The array name of a saved field object, a field reference of a command or a name."""
    if isinstance(field, str):
        return field
    if isinstance(field, dict):
        if 'codeName' not in field:
            return field.get('name')
        from .desktop_threshold import decode
        try:
            return decode(field).name
        except ValueError:
            return None
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from .q_surface import array_of
    try:
        return array_of(field) or getSolverFieldName(field)
    except Exception:       # no field chosen, or one without a solver name
        return None


def to_shown(value, factor):
    """A stored number, or its text, as shown. Anything else is left for its own check."""
    if factor == 1.0 or isinstance(value, bool):
        return value
    try:
        number = float(value) * factor
    except (TypeError, ValueError):
        return value
    return format(number, FORMAT) if isinstance(value, str) else float(format(number, FORMAT))


def to_stored(value, factor, kept=()):
    """The other way. A value of ``kept`` that shows as ``value`` stays exactly as it was stored."""
    if factor == 1.0 or isinstance(value, bool):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    for old in kept:
        if float(to_shown(float(old), factor)) == number:
            return old
    number /= factor
    return format(number, '.15g') if isinstance(value, str) else number


def expression(text, stored=False, kept=''):
    """The number of a region condition such as ``mag(Velocity) < 200``, turned between stored and shown."""
    from su2flow_ui.volume_ops import scaffold_ops
    found = scaffold_ops._EXPR.match(str(text or ''))
    if found is None:
        return text
    factor, _ = of(found['mag'] or found['f'])
    if factor == 1.0:
        return text
    start, end = found.span('v')
    old = scaffold_ops._EXPR.match(str(kept or ''))
    value = (to_stored(found['v'], factor, (old['v'],) if old else ()) if stored else to_shown(found['v'], factor))
    return text[:start] + value + text[end:]


def record(surface, stored=False, kept=None):
    """A copy of a surface record with its field numbers turned. ``kept``: the saved record, when storing."""
    kind = type(surface).__name__
    turn = ((lambda value, factor, old=(): to_stored(value, factor, old)) if stored
            else (lambda value, factor, old=(): to_shown(value, factor)))
    if kind == 'IsoSurface':
        factor, _ = of(name_of(surface.field))
        if factor == 1.0:
            return surface
        old = str(getattr(kept, 'isoValues', '')).split()
        return dataclasses.replace(surface, isoValues=' '.join(turn(v, factor, old) for v in str(surface.isoValues).split()),
                                   spacing=turn(str(surface.spacing), factor, (str(getattr(kept, 'spacing', 'x')),)
                                                if kept is not None else ()))
    if kind == 'IsoClipScaffold':
        factor, _ = of(name_of(surface.field))
        if factor == 1.0:
            return surface
        return dataclasses.replace(surface, **{
            key: turn(str(getattr(surface, key)), factor, (str(getattr(kept, key)),) if kept is not None else ())
            for key in ('minValue', 'maxValue')})
    if kind == 'RegionScaffold' and surface.method == 'expr':
        return dataclasses.replace(surface, expression=expression(surface.expression, stored,
                                                                  getattr(kept, 'expression', '')))
    if kind == 'DerivedScaffold' and surface.operation == 'surfaceThreshold':
        import json
        params = surface.paramDict()
        factor, _ = of(name_of(params.get('field')))
        if factor == 1.0:
            return surface
        old = kept if kept is not None and getattr(kept, 'operation', '') == surface.operation else None
        for key in ('lo', 'hi'):
            params[key] = turn(params[key], factor, (old.param(key),) if old is not None else ())
        return dataclasses.replace(surface, params=json.dumps(params))
    return surface


def params(kind, given, saved=None, stored=False):
    """The parameters of a command. ``saved``: the record a change applies to; its values fill what is left out."""
    if not isinstance(given, dict):
        return given
    out = dict(given)
    if kind == 'region':
        if isinstance(out.get('expression'), str):
            out['expression'] = expression(out['expression'], stored, getattr(saved, 'expression', ''))
        return out
    keys = {'isoSurface': ('isoValues', 'spacing'), 'isoClip': ('minValue', 'maxValue'),
            'surfaceThreshold': ('lo', 'hi')}.get(kind)
    if not keys:
        return out
    field = out.get('field')
    if field is None and saved is not None:
        field = saved.param('field') if kind == 'surfaceThreshold' else saved.field
    factor, _ = of(name_of(field))
    for key in keys:
        if key not in out:
            continue
        if not stored:
            turn = lambda v: to_shown(v, factor)    # noqa: E731
        else:
            if saved is None:
                old = ()
            elif key == 'isoValues':
                old = [float(v) for v in str(saved.isoValues).split()]
            else:
                old = (float(saved.param(key) if kind == 'surfaceThreshold' else getattr(saved, key)),)
            turn = lambda v: to_stored(v, factor, old)     # noqa: E731
        value = out[key]
        out[key] = type(value)(turn(v) for v in value) if isinstance(value, (list, tuple)) else turn(value)
    return out


def results(value):
    """Every surface record in the answer of a command, with its numbers as shown."""
    if isinstance(value, list):
        return [results(item) for item in value]
    if not isinstance(value, dict):
        return value
    if isinstance(value.get('params'), dict) and 'kind' in value:
        return dict(value, params=params(value['kind'], value['params']))
    return {key: results(item) if isinstance(item, (list, dict)) else item for key, item in value.items()}


def export_data(data, fmt, region=None):
    """A surface to write, with its fields in the units of the legend. A CSV column then names its unit."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    if data is None:
        return data
    copy = None
    for get in ('GetPointData', 'GetCellData'):
        source = getattr(data, get)()
        for index in range(source.GetNumberOfArrays()):
            array = source.GetArray(index)
            if array is None or not array.GetName():
                continue
            name = array.GetName()
            factor, unit = of(name, region)
            if factor == 1.0:
                continue
            if copy is None:
                copy = data.NewInstance()
                copy.ShallowCopy(data)
            values = vtk_to_numpy(array)
            turned = numpy_to_vtk((values * factor).astype(values.dtype, copy=False), deep=True)
            label = f'{name} [{unit}]' if fmt == 'csv' else name
            turned.SetName(label)
            target = getattr(copy, get)()
            scalars = target.GetScalars() is not None and target.GetScalars().GetName() == name
            vectors = target.GetVectors() is not None and target.GetVectors().GetName() == name
            if label != name:
                target.RemoveArray(name)
            target.AddArray(turned)
            if scalars:
                target.SetActiveScalars(label)
            if vectors:
                target.SetActiveVectors(label)
    return data if copy is None else copy


def with_unit(expression):
    """A region expression and the unit of its number."""
    from su2flow_ui.volume_ops import scaffold_ops
    match = scaffold_ops._EXPR.match(expression)
    unit = of(match['mag'] or match['f'])[1] if match else ''
    return f'{expression} {unit}' if unit else expression


VORTEX = {'Q': 'Q', 'lambda2': 'Lambda2', 'swirl': 'swirlingStrength'}


def vortex(method, text, stored=False, kept=''):
    """The Iso-value of a vortex graphic. An empty box is the default and stays empty."""
    text = str(text).strip()
    factor = of(VORTEX.get(method, method))[0]
    if factor == 1.0 or not text:
        return text
    try:
        return to_stored(text, factor, (kept,) if kept else ()) if stored else to_shown(text, factor)
    except ValueError:      # not a number: the form says so
        return text


def unit_text(unit):
    return f' Values are in {unit}.' if unit else ''


def of_editor(editor):
    """(factor, unit) of the field the Surface Editor has chosen."""
    combo = editor._edits.get('field')
    field = combo.currentData() if combo is not None else None
    return of(name_of(field)) if field is not None else (1.0, '')


def install(cls):
    """The Surface Editor shows the legend's numbers and keeps the stored ones."""
    from .desktop_volume import _active

    fill, draft, info = cls._fill, cls._draft, cls._refreshInfo
    field_range, fingerprint = cls.fieldRangeAsync, None

    def fill_shown(editor, surface):
        # The plain start values of a new surface are a pattern, not numbers of this result.
        return fill(editor, surface if editor._isNew else record(surface))

    def draft_stored(editor):
        made = draft(editor)
        return record(made, stored=True, kept=editor._scaffold)

    def info_units(editor):
        info(editor)
        hint = editor._edits.get('hint')
        if editor._kind != 'region' or hint is None or _active() is None:
            return
        base = editor.__dict__.setdefault('_su2_hint', hint.text())
        from su2flow_ui.volume_ops import scaffold_ops
        match = scaffold_ops._EXPR.match(editor._edits['expr'].text())
        hint.setText(base + (unit_text(of(match['mag'] or match['f'])[1]) if match else ''))

    async def range_shown(editor, mesh=None):
        found = await field_range(editor, mesh)
        if found is None:
            return None
        factor = of_editor(editor)[0]
        return found[0] * factor, found[1] * factor

    cls._fill, cls._draft, cls._refreshInfo, cls.fieldRangeAsync = fill_shown, draft_stored, info_units, range_shown

    # Saved inputs hold typed numbers. They are only put back while the numbers mean the same.
    from su2flow_ui.view.results.workspace import surface_editor as se
    fingerprint = se.fingerprint

    def marked(surface):
        shown = record(surface)
        return fingerprint(surface) + ('' if shown is surface else '*' + fingerprint(shown))
    se.fingerprint = marked
