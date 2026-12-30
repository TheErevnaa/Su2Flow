"""Commands for the first mesh, markers, checks and monitors.

Only mesh.import.run and the two monitor removals change the project. Each is confirmed first. The import has no
dialog, so everything a dialog would ask is refused instead. No command names or guesses a boundary condition.
"""
import asyncio
from copy import copy
from pathlib import Path
import re
from threading import Event

from .boundary_choices import label as choice_label
from . import boundary_form as form
from .output_choices import FORCE_FIELDS, JOINT
from .setup_ops import (CONFIRM, SCOPE, TEXT, check_marker, check_scope, confirmed, contract, markers, result,
                        session_of)

FORMATS = {'su2': ('.su2',), 'cgns': ('.cgns',), 'foammesh': ('.foammesh', '.foamesh')}
NOTES = {'su2': 'One zone or several in one file. MESH_FILENAME stays as it is.',
         'cgns': 'CGNS in HDF5 or ADF form, converted to SU2. MESH_FORMAT and MESH_FILENAME are set.',
         'foammesh': 'A saved FoamMesh project with an SU2 export. Its carried settings are written.'}
OTHER = ('SU2 8.6.0 reads SU2 and CGNS meshes. Convert other formats first with mesh.from_su2b, mesh.from_frame '
         'or FoamMesh.')
# These two hold the monitors themselves and are read record by record.
FREE_TEXT = {'CUSTOM_OUTPUTS', 'HISTORY_OUTPUT'}
# Reads that need no configuration, so desktop_api answers them while an edit is pending.
DIRECT = frozenset('''mesh.import.formats mesh.import.check mesh.has_mesh mesh.info.get results.context.markers
case.has_existing_files monitoring.failure.get'''.split())


# ------------------------------------------------------------------- state
def loaded(window):
    import su2_results
    return bool(su2_results.active(window))


def geometry(window):
    if not loaded(window):
        raise ValueError('Load an SU2 mesh in this project first.')
    return window.su2_geometry[1].zones


def region_name(zones, zone):
    """The name the mesh loader gives a zone: empty for one zone, else zone<ID>."""
    return '' if len(zones) == 1 else f'zone{zone.zone_id}'


def patches(window, region=''):
    zones = geometry(window)
    names = [region_name(zones, z) for z in zones]
    if not isinstance(region, str) or region and region not in names:
        raise ValueError(f'{region!r} is not a zone of this mesh. '
                         + ('It has one zone, so leave region empty.' if len(zones) == 1
                            else 'Its zones are ' + ', '.join(names) + '.'))
    return [dict(region=name, name=m.name, faces=len(m.cells))
            for name, z in zip(names, zones) if not region or name == region for m in z.markers]


def mesh_info(window):
    if not loaded(window):
        return dict(has_mesh=False, name=None, regions=[])
    zones = geometry(window)
    return dict(has_mesh=True, name=Path(window.su2_geometry[2]).name, regions=[
        dict(region=region_name(zones, z), dimension=z.ndime, points=z.npoints, cells=z.nelements,
             markers=len(z.markers), boundary_faces=sum(len(m.cells) for m in z.markers)) for z in zones])


# ------------------------------------------------------------- first import
def mesh_file(window, format, path):
    from .format_ops import project_file
    if format not in FORMATS:
        raise ValueError(f'Choose {", ".join(FORMATS)}. ' + OTHER)
    return project_file(window, path, FORMATS[format])


def su2_summary(mesh, reports):
    return [dict(zone=r['zone'], dimension=z.ndime, points=r['points'], cells=r['cells'],
                 markers=[dict(name=m.name, faces=len(m.cells)) for m in z.markers],
                 unused_points=r['unused_points'], coincident_points=r['coincident_points'])
            for z, r in zip(mesh.zones, reports)]


def inspect(format, file):
    """Worker thread. Read and verify one mesh file. Nothing is written."""
    out = dict(format=format, name=file.name, zones=[], notes=[])
    if format == 'su2':
        import su2_mesh
        mesh, _, reports = su2_mesh.read_source(file)
        out['zones'] = su2_summary(mesh, reports)
        from .su2_reading import differences, renamed
        with file.open('rb') as stream:
            faults, names = differences(stream)
        out['notes'] = [*(['SU2 would read another mesh from this file, so it cannot be loaded.'] if faults else ()),
                        *faults, *renamed(names)]
    elif format == 'cgns':
        from .cgns_zones import names
        out['zones'] = [dict(zone=n) for n in names(file.read_bytes())]
        out['notes'] = ['Only the zone names were read. Elements and markers are checked by the conversion.']
    else:
        from .mesh_handoff import grade, read
        found = read(file)
        manifest = found['manifest']
        counts = manifest['regions'][0]['counts']
        out['zones'] = [dict(zone=0, points=counts['points'], cells=counts['cells'],
                             markers=[dict(name=p['name'], faces=p['nFaces']) for p in manifest['patches']])]
        out['notes'] = [f"Holds {found['filename']}, revision {manifest['mesh']['revision']}. The file is authentic "
                        'and FoamMesh validation passed.',
                        *(['FoamMesh on this mesh: '+(rated['text'] or rated['level'])] if (rated := grade(manifest)) else []),
                        *map(str, manifest['validation'].get('warnings') or [])]
    return out


def ready_for_mesh(window):
    from .run_control import idle
    session_of(window)
    idle(window)
    from su2flow_ui.coredb.coredb import CoreDB
    if CoreDB().hasMesh():
        raise ValueError('This project has a mesh. Use mesh.replace.preview and mesh.replace.apply for another one, '
                         'or mesh.delete first.')


async def import_mesh(window, format, file):
    from .import_cancel import running
    with running(window, file.name, Event()) as record:
        return await _import_mesh(window, format, file, record.stop)


async def _import_mesh(window, format, file, token):
    if format == 'su2':
        import su2_mesh
        done = await su2_mesh.load(window, file)
    elif format == 'cgns':
        from . import desktop_cgns
        from .mesh_replace import filename
        try:
            name = filename(file.stem + '.su2')
        except ValueError:
            name = 'converted.su2'
        try:
            done = await desktop_cgns.load(window, name, file, token, lambda: None)
        except ValueError:
            if not token.is_set():
                raise
            done = None
    else:
        from . import desktop_handoff
        done = await desktop_handoff.load(window, file)
    if done is None:
        raise ValueError('The import was cancelled. The project is unchanged.')
    if format == 'su2':
        # As File > Load mesh: the settings of a loaded case are not touched, only the file is marked changed.
        from su2flow_ui.coredb.project import Project
        Project.fileDB()._modifiedAfterSaved = True
    notes = [text for row in done if format == 'su2' for text in row.get('reading', ())]
    case = window.su2_document.session.case
    name = Path(window.su2_geometry[2]).name
    if not case.zone_scopes() and case.is_set('MESH_FILENAME'):
        held = Path(str(case.get('MESH_FILENAME').value)).name
        if held != name:
            notes.append(f'MESH_FILENAME is {held} and the loaded mesh is {name}. A run is refused until they match.')
    elif not case.zone_scopes():
        notes.append('MESH_FILENAME is not set. The run uses the loaded mesh.')
    return dict(mesh_info(window), format=format, notes=notes)


# --------------------------------------------------------------- boundaries
def boundary_scope(window, zones, zone):
    """The configuration that describes a mesh zone. Unlinked zones share Master."""
    case = window.su2_document.session.case
    if len(zones) > 1 and len(case.zone_scopes()) != len(zones):
        return 'master'
    return form.scope_for(case, [z.zone_id for z in zones], region_name(zones, zone))


def boundary_rows(window, filter=''):
    if not isinstance(filter, str):
        raise ValueError('filter is a part of a marker name.')
    session, zones, rows = session_of(window), geometry(window), []
    for zone in zones:
        scope = boundary_scope(window, zones, zone)
        for marker in zone.markers:
            if filter.casefold() not in marker.name.casefold():
                continue
            owner, values = form.condition(session, scope, marker.name)
            kind = values['kind'] if values else None
            known = form.KIND_BY_NAME.get(kind)
            rows.append(dict(marker=marker.name, region=region_name(zones, zone), faces=len(marker.cells),
                             scope=scope, condition=kind, key=known.key if known else None,
                             label=form.caption(session, scope, marker.name),
                             condition_scope=owner if kind else None,
                             partner=(values.get('partner') or None) if values else None,
                             outputs=list(values['roles']) if values else []))
    return rows


def offered(session, scope, marker=None):
    current = form.condition(session, scope, marker)[1] if marker else None
    current = current['kind'] if current else None
    return current, [dict(condition=k.name, label=choice_label(session, scope, k.name), key=k.key, partner=bool(k.partner))
                     for k in form.kinds(session, scope, current)]


# -------------------------------------------------------------------- edits
def try_fields(window, fields):
    """Apply edits to a copy of the document. The document, its undo steps and the widgets stay as they are."""
    from .desktop_outputs import apply_outputs
    session = session_of(window)
    draft = copy(session)
    draft.undo_stack, draft.redo_stack, draft.events = [], [], []
    draft.active = {k: set(v) for k, v in session.active.items()}
    before = {repr(sorted(i.items(), key=str)) for i in session.validate_case()}
    try:
        apply_outputs(window, draft, fields)
        issues = draft.validate_case()
    except (ValueError, KeyError, TypeError) as exc:
        return dict(valid=False, error=str(exc) or type(exc).__name__, key=getattr(exc, 'key', None),
                    scope=getattr(exc, 'scope', None), new_issues=[])
    fresh = [i for i in issues if repr(sorted(i.items(), key=str)) not in before]
    return dict(valid=not any(i['severity'] == 'error' for i in fresh), error=None, key=None, scope=None,
                new_issues=fresh)


# ----------------------------------------------------------------- monitors
def _records(case, scope):
    from .custom_outputs import read
    held = case.get('CUSTOM_OUTPUTS', scope)
    return [list(r) for r in read(case.table.get('CUSTOM_OUTPUTS'), held.raw)] if held.is_set and held.value else []


def _history(case, scope):
    held = case.get('HISTORY_OUTPUT', scope)
    return [str(k) for k in held.value] if held.is_set and isinstance(held.value, (tuple, list)) else []


GROUPS = {'RMS_RES': 'RMS_', 'MAX_RES': 'MAX_', 'AERO_COEFF': FORCE_FIELDS}
ZONE_FILE = ('SU2 writes this value to no file while WRT_ZONE_HIST is NO. To get it, set WRT_ZONE_HIST to YES '
             'in Monitors, More settings.')
NO_FILE = ('SU2 writes this value to no file. The Master history of several zones takes only names with a zone number, '
           'such as DRAG[0]. Add the monitor in a zone.')


def several_zones(case):
    from .applicability import forced
    return bool(case.zone_scopes() or case.get('MULTIZONE').value or forced(case, 'master', 'MULTIZONE'))


def recorded(case, scope, name=None, group=None):
    """(whether SU2 writes this output to a history file, why a listed one is not written).

    Without a name: a monitor that is about to be added to the list of this configuration.
    COutput.cpp 1290 and 2134: with several zones a zone writes its own file with WRT_ZONE_HIST only. The joint file
    follows the Master HISTORY_OUTPUT and names each value NAME[zone] (CMultizoneOutput.cpp 104-131). A zone inherits
    CUSTOM_OUTPUTS, but not HISTORY_OUTPUT (CConfig.cpp 3477).
    """
    wanted, listed = {name, group} - {None}, set(_history(case, scope))
    if not several_zones(case):
        return not name or bool(wanted & listed), ''
    zones, joint = case.zone_scopes(), _history(case, 'master')
    if scope != 'master' or not zones:
        writers = [scope]
    elif group == 'CUSTOM':
        writers = [z for z in zones if 'CUSTOM_OUTPUTS' not in case.keys(z)]
    else:
        writers = []
    if scope == 'master' and name in listed and (name in JOINT or '[' in name):
        return True, ''
    for zone in writers if name else ():
        number = zones.index(zone) if zones else r'\d+'
        if any(re.fullmatch(rf'{re.escape(w)}\[{number}\]', k) for w in wanted for k in joint):
            return True, ''
    writers = [z for z in writers if not name or wanted & set(_history(case, z))]
    if any(case.get('WRT_ZONE_HIST', z).value for z in writers):
        return True, ''
    return False, ZONE_FILE if writers else NO_FILE if not name or wanted & listed else ''


def monitor_rows(session):
    """CUSTOM_OUTPUTS records and history fields that each configuration sets itself."""
    from . import monitor_reports
    case, rows = session.case, []
    for scope in case.scopes():
        own = case.keys(scope)
        listed = _history(case, scope)
        custom = _records(case, scope) if 'CUSTOM_OUTPUTS' in own else []
        inner = {n for r in monitor_reports.of(case, scope, custom).values() for n in r.members if n != r.name}
        listed = [k for k in listed if k not in inner and not (k.startswith('TAVG_') and k[5:] in {
            *inner, *(r[0] for r in custom)})]
        for name, operation, expression, *targets in custom:
            if name in inner:               # a helper or a separate value of a monitor
                continue
            written, note = recorded(case, scope, name, 'CUSTOM') if operation != 'Macro' else (False, '')
            rows.append(dict(id=name, kind='custom', scope=scope, operation=operation, expression=expression,
                             targets=targets, in_history=written, history_note=note))
        if 'HISTORY_OUTPUT' in own:
            names = {r[0] for r in custom}
            for k in listed:
                if k not in names:
                    written, note = recorded(case, scope, k, next(
                        (g for g, fields in GROUPS.items() if k.startswith(fields)), None))
                    rows.append(dict(id=k, kind='history', scope=scope, operation=None, expression=None, targets=[],
                                     in_history=written, history_note=note))
    return rows


def _uses(case, scope, name):
    """Where a custom output is read by name, in the configurations that can see it."""
    word = re.compile(rf'(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])')
    seen = case.scopes() if scope == 'master' else [scope]
    found = [f'{s} / {key}' for s in seen for key in case.keys(s)
             if key not in FREE_TEXT and word.search(str(case.get(key, s).raw or ''))]
    found += [f'custom output {r[0]}' for r in _records(case, scope) if r[0] != name and word.search(r[2])]
    if scope == 'master':
        found += [f'{s} / HISTORY_OUTPUT' for s in case.zone_scopes()
                  if 'HISTORY_OUTPUT' in case.keys(s) and name in _history(case, s)]
    return found


def remove_monitor(session, ident, scope):
    from . import monitor_kinds, monitor_options, monitor_reports, plot_choice
    case = session.case
    if ident in monitor_kinds.IDS and scope in case.scopes() and monitor_kinds.state(case, scope, monitor_kinds.IDS[ident]):
        return monitor_kinds.remove(session, scope, monitor_kinds.IDS[ident])
    own = case.keys(scope)
    rows = _records(case, scope) if 'CUSTOM_OUTPUTS' in own else []
    listed = _history(case, scope) if 'HISTORY_OUTPUT' in own else []
    is_custom = any(r[0] == ident for r in rows)
    if not isinstance(ident, str) or not (is_custom or ident in listed):
        raise ValueError(f'{ident!r} is not a monitor set in {scope}. Read monitors.list.')
    fields, unset, notes = [], [], []
    held = monitor_reports.of(case, scope, rows).get(ident) if is_custom else None
    gone, shown = (set(held.members), list(held.shown)) if held else ({ident}, [ident])
    if is_custom:
        from .original_results import used_by
        if used := used_by(case, scope, sorted(gone), gone):
            raise ValueError(f'{ident} is used by {", ".join(dict.fromkeys(used))}. Change that first.')
        printed = monitor_kinds.own(case, scope, 'SCREEN_OUTPUT')
        if gone & set(printed):
            fields.append(monitor_kinds.edit(scope, 'SCREEN_OUTPUT', [k for k in printed if k not in gone]))
            if fields[-1].get('unset'):
                unset.append(fields.pop()['key'])
        if len(rows) == len(gone):
            unset.append('CUSTOM_OUTPUTS')
        else:
            from .component_api import inspect as components
            raw = components(session, 'CUSTOM_OUTPUTS', scope, [r for r in rows if r[0] not in gone],
                             syntax_only=True)['preview']
            fields.append(dict(scope=scope, key='CUSTOM_OUTPUTS', value=raw, raw=True))
        for row in monitor_options.stop_fields(case, scope, shown, [], []):
            unset.append(row['key']) if row.get('unset') else fields.append(row)
        if held and monitor_reports.reads_forces(held):
            more, notes, _ = monitor_kinds.boundaries(case, scope, 'force', [], going=gone, leaving='report')
            fields += [r for r in more if not r.get('unset')]
            unset += [(r['key'], r['scope']) for r in more if r.get('unset')]
            notes = []                      # a boundary that stays was there before, or something else reads it
    away = gone | {'TAVG_'+n for n in gone}
    if away & set(listed):
        rest = [k for k in listed if k not in away]
        if not rest:
            unset.append('HISTORY_OUTPUT')
        else:
            fields.append(dict(scope=scope, key='HISTORY_OUTPUT', value='( ' + ', '.join(rest) + ' )', raw=True))

    def change(draft):
        for row in fields:
            session.write_field(draft, **row)
        for key in unset:
            draft.unset(*(key if isinstance(key, tuple) else (key, scope)))
        plot_choice.forget(draft, scope, ident)
    session.edit('remove monitor ' + ident, change)
    return dict(id=ident, scope=scope, kind='custom' if is_custom else 'history', default_restored=[k for k in unset if isinstance(k, str)],
                warnings=notes)


# --------------------------------------------------------------------- runs
def existing_files():
    from .run_control import runs_folder
    base = runs_folder()
    return base.is_dir() and any(p.is_dir() and not p.is_symlink() for p in base.iterdir())


def failure(folder, lines):
    """Worker thread. Why a finished run failed, from its record and the solver's own words."""
    from .monitoring_su2 import divergence
    from .run_control import read_record
    out = dict(run=folder.name if folder else None, failed=False, finished=False, exit_code=None, cancelled=None,
               kind=None, message=None, signs=[], excerpt=[])
    if folder is None:
        return out
    record = read_record(folder / 'run-status.json') or {}
    found = divergence(folder)
    code = record.get('exit_code')
    note = record.get('diagnostic')
    out.update(finished=type(code) is int, exit_code=code, cancelled=record.get('cancelled'), signs=found['signs'])
    out['failed'] = bool(found['diverged'] or found['signs'] or type(code) is int and code != 0
                         and not record.get('cancelled'))
    if out['failed']:
        kinds = [s['kind'] for s in found['signs']]
        out['kind'] = ('diverged' if found['diverged'] else 'error_exit' if 'error_exit' in kinds else
                       note.get('code') if isinstance(note, dict) and note.get('code') else 'exit_code')
        out['message'] = note.get('message') if isinstance(note, dict) else None
        out['excerpt'] = tail(folder / 'console.log', lines)
    return out


def tail(path, lines):
    from .run_status import ordinary_run_file
    info = ordinary_run_file(path)
    if info is None:
        return []
    with path.open('rb') as stream:
        stream.seek(max(0, info.st_size - 256 * 1024))
        text = stream.read(256 * 1024).decode('utf8', 'replace').splitlines()
    return [line[:400] for line in text[-lines:]]


# ---------------------------------------------------------------- contracts
FLAG, COUNT, NOTE = dict(type='boolean'), dict(type='integer'), dict(type=['string', 'null'])
OBJECTS, NAMES = dict(type='array', items=dict(type='object')), dict(type='array', items=TEXT)
FORMAT = dict(type='string', nullable=False, choices=list(FORMATS), description='Format of the mesh file.')
PATH = dict(type='string', nullable=False,
            description='Mesh file inside the project folder, as a relative path. The file is not changed.')


def listing(description):
    return dict(type='array', items=dict(type='object'), description=description)


def commands(window):
    def formats():
        return dict(formats=[dict(format=k, suffixes=list(v), note=NOTES[k]) for k, v in FORMATS.items()], other=OTHER)

    async def check(format, path):
        return await asyncio.to_thread(inspect, format, mesh_file(window, format, path))

    async def run(format, path, confirm=False):
        confirmed(confirm)
        file = mesh_file(window, format, path)
        ready_for_mesh(window)
        return await import_mesh(window, format, file)

    def has_mesh():
        return loaded(window)

    def info():
        return mesh_info(window)

    def patch_list(region=''):
        return patches(window, region)

    def boundary_list(filter=''):
        return dict(boundaries=boundary_rows(window, filter))

    def type_offered(marker, scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        check_marker(window, scope, marker)
        current, rows = offered(session, scope, marker)
        for row in rows:
            row['also_removes'] = form.consequences(session, scope, marker, row['condition'])
        return dict(marker=marker, scope=scope, current=current, offered=rows)

    def offered_now(scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        return [row['condition'] for row in offered(session, scope)[1]]

    def validate(fields):
        return try_fields(window, fields)

    def files_list():
        case = session_of(window).case
        return dict(files=[dict(entry=s, name='case.cfg' if s == 'master' else case.zone_filename(s))
                           for s in case.scopes()])

    def files_read(entry):
        session = session_of(window)
        check_scope(session, entry)
        return dict(entry=entry, text=session.preview(entry))

    def has_files():
        return existing_files()

    def monitors(grouped=False):
        if type(grouped) is not bool:
            raise ValueError('grouped is true or false.')
        if grouped:
            from .monitor_kinds import rows
            return rows(session_of(window))
        return monitor_rows(session_of(window))

    def remove(id, scope='master', confirm=False):
        session = session_of(window)
        check_scope(session, scope)
        confirmed(confirm)
        return remove_monitor(session, id, scope)

    async def failure_get(run=None, tail_lines=40):
        from .monitoring_su2 import chosen
        if type(tail_lines) is not int or not 0 < tail_lines <= 1000:
            raise ValueError('tail_lines must be a whole number from 1 to 1000.')
        return await asyncio.to_thread(failure, chosen(window, run), tail_lines)

    marker = dict(type='string', nullable=False, description='Exact SU2 marker name.')
    listed = listing('Custom outputs and history fields that a configuration sets: id, kind, scope, operation, '
                     'expression, targets, in_history (SU2 writes it to a history file) and history_note, which says '
                     'why a listed output is in no file.')
    gone = result('The monitor taken out. default_restored names keys that are now unset.', id=TEXT, scope=TEXT,
                  kind=TEXT, default_restored=NAMES,
                  warnings=dict(NAMES, description='Boundaries that stay in a list because something else needs them.'))
    whole = dict(type='boolean', nullable=False, description='True lists the monitors as the Monitors page shows them: '
                 'forces, mass flow and heat flux as one monitor each, with boundaries, values, console, file and plot.')
    ident = dict(id=dict(type='string', nullable=False, description='id from monitors.list.'),
                 scope=SCOPE, confirm=CONFIRM)
    regions = dict(type='array', description='One row for each zone: region, dimension, points, cells, markers and '
                   'boundary_faces.', items=dict(type='object'))
    return {
        'mesh.import.formats': contract(formats, result('Mesh formats that mesh.import.run reads.', formats=OBJECTS,
                                                        other=TEXT)),
        'mesh.import.check': contract(check, result('Zones and markers of the file. Nothing is imported.', format=TEXT,
                                                    name=TEXT, zones=OBJECTS, notes=NAMES), format=FORMAT, path=PATH),
        'mesh.import.run': contract(run, result('The mesh now in the project.', has_mesh=FLAG, name=NOTE,
                                                regions=regions, format=TEXT, notes=NAMES),
                                    format=FORMAT, path=PATH, confirm={**CONFIRM, 'description': (
                                        'Set true to load the mesh into the open project, which must have none.')}),
        'mesh.has_mesh': contract(has_mesh, dict(type='boolean', description='An SU2 mesh is loaded.')),
        'mesh.info.get': contract(info, result('Counts of the loaded mesh. has_mesh is false without one.',
                                               has_mesh=FLAG, name=NOTE, regions=regions)),
        'results.context.markers': contract(patch_list, listing('Markers of the mesh: region, name and faces.'),
                                            region=dict(type='string', nullable=False, description=(
                                                'Zone such as zone0. Empty for every zone.'))),
        'boundary.list': contract(boundary_list, result(
            'Every marker with its SU2 condition. condition is null when none is set.', boundaries=OBJECTS),
            filter=dict(type='string', nullable=False, description='Part of a marker name. Empty for all.')),
        'boundary.type.offered': contract(type_offered, result(
            'Conditions that act with the current solver, and what choosing one also removes.', marker=TEXT,
            scope=TEXT, current=NOTE, offered=OBJECTS), marker=marker, scope=SCOPE),
        'setup.rules.offered_boundary_types_now': contract(offered_now, dict(
            type='array', items=TEXT, description='Conditions that act with the current solver of a configuration.'),
            scope=SCOPE),
        'fields.validate': contract(validate, result(
            'Whether the edits would be accepted, and the case problems they would add. Nothing is written.',
            valid=FLAG, error=NOTE, key=NOTE, scope=NOTE, new_issues=OBJECTS),
            fields=dict(type='array', nullable=False, description='Edits in the form of fields.apply.',
                        schema=dict(type='array', minItems=1, items=dict(type='object')))),
        'case_tools.files.list': contract(files_list, result('Configuration files of the case.', files=OBJECTS)),
        'case_tools.files.read': contract(files_read, result('Text as the next run writes it.', entry=TEXT, text=TEXT),
                                          entry=dict(type='string', nullable=False,
                                                     description='entry from case_tools.files.list.')),
        'case.has_existing_files': contract(has_files, dict(
            type='boolean', description='The project holds at least one SU2 run folder.')),
        'monitors.list': contract(monitors, listed, grouped=whole),
        'results.monitors.list': contract(lambda grouped=False: monitors(grouped), listed, grouped=whole),
        'monitors.remove': contract(remove, gone, **ident),
        'results.monitors.remove': contract(lambda id, scope='master', confirm=False: remove(id, scope, confirm),
                                            gone, **ident),
        'monitoring.failure.get': contract(failure_get, result(
            'Why a run failed, from its status record and console. kind is diverged, error_exit, exit_code or a '
            'launcher code. No cause is guessed.', run=NOTE, failed=FLAG, finished=FLAG,
            exit_code=dict(type=['integer', 'null']), cancelled=dict(type=['boolean', 'null']), kind=NOTE,
            message=NOTE, signs=OBJECTS, excerpt=NAMES),
            run=dict(type='string', nullable=True, description='Run folder name. Omit it for the last run.'),
            tail_lines=dict(type='integer', nullable=False, schema=dict(minimum=1, maximum=1000),
                            description='Last console lines to return.')),
    }
