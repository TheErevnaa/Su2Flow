"""Read a saved SU2 project in a worker, then show it in one step on the window thread.

``read`` touches no widget. It works on a detached host, so the window keeps its state until
``commit``. ``replay`` decodes the held solution again after a display setting changed.
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace
import weakref

from core import source_store
from .boundary_names import shown
from . import import_worker, project_store as store
from .field_errors import changes

TITLE = 'Project'


class Host(import_worker.Host):
    """What the readers need of a project that no window shows yet."""

    def __init__(self, window, geometry, blocks, case):
        self.su2_geometry, self.su2_blocks = geometry, blocks
        self.su2_solution = self.su2_handoff = self.su2_transform = self.su2_replacement = None
        self.su2_relative = self.su2_corotating = False
        self.su2_document = SimpleNamespace(session=SimpleNamespace(case=case))
        self.su2_base = (next(iter(blocks.values()))['internalMesh'].dataSet
                         if len(geometry[1].zones) == 1 else None)
        self.messages = {}
        self._window = weakref.ref(window)


# ------------------------------------------------------------------ solutions
def staged_paths(solution):
    """(held copies, solution with a private path in place of each payload)."""
    held = []

    def path(name, data):
        held.append(source_store.put(data, name))     # the file lives while it is referenced
        return held[-1].path

    def zone(j, entries):
        return {name: path(f'{j}_{i}{suffix}', data) for i, (name, suffix, data) in enumerate(entries)}
    if isinstance(solution, store.ZoneSnapshot):
        if solution.frames:
            return held, [(t, zone(j, entries)) for j, (t, entries) in enumerate(solution.frames)]
        return held, zone(0, solution.sources)
    if isinstance(solution, store.Series):
        return held, [(t, path(str(i) + suffix, data)) for i, (t, suffix, data) in enumerate(solution.frames)]
    return held, path('solution' + solution[0], solution[1])


def _keep(host, frames):
    if isinstance(host, import_worker.Host):    # a window lives on by itself
        host.keep(frames)


def decode(host, solution, cancelled=None, say=None):
    """Display data of a saved solution as ``(kind, *values)`` for ``show``. ``host`` is detached."""
    import su2_results as results
    from . import desktop_series, desktop_zone_results as zones
    if not solution:
        return None
    host.su2_held = True
    try:
        return _decode(host, solution, results, desktop_series, zones, cancelled, say)
    finally:
        del host.su2_held


def _decode(host, solution, results, desktop_series, zones, cancelled, say):
    held, files = staged_paths(solution)
    if isinstance(solution, store.ZoneSnapshot):
        if solution.frames:
            rows, key, selected = zones.ordered_timeline(host, files, solution.selected, solution.time, solution.moving)
            frames, found = zones.read_timeline(host, rows, key, selected, solution.moving, None, (), cancelled, say, restore=True)
            _keep(host, frames)
            return 'timeline', frames, found
        names, selected = zones.assignment(host, files, solution.selected, solution.moving)
        blocks, sources = zones.prepare(host, names, files, solution.moving, cancelled=cancelled, say=say)
        return 'zones', blocks, sources, selected, solution.moving
    if isinstance(solution, store.Series):
        ordered, selected = desktop_series.ordered_series(host, files, solution.selected, solution.moving)
        frames, found = desktop_series.read_series(host, ordered, selected, solution.moving, None, cancelled, say)
        _keep(host, frames)
        return 'series', frames, found
    if say:
        say('Reading the saved solution…')
    source_store.check_cancel(cancelled)
    blocks, raw = results.prepare(host, files)
    if not isinstance(raw, bytes):      # keep the content and its private file together
        raw = source_store.HashedBytes(raw, raw.digest, raw)
    return 'single', blocks, (solution[0], raw)


def show(window, data, restore):
    """Publish what ``decode`` returned. Window thread only."""
    from . import desktop_series, desktop_zone_results as zones
    if data is None:
        return
    kind, content, *rest = data
    import_worker.realize(content.resident().values() if kind in ('series', 'timeline') else [content])
    if kind == 'timeline':
        zones.publish_timeline(window, content, *rest, restore)
    elif kind == 'series':
        desktop_series.publish_series(window, content, rest[0].selected, rest[0], restore)
    elif kind == 'zones':
        zones.publish(window, content, *rest, restore)
    else:
        _show_single(window, content, *rest, restore)


def _show_single(window, blocks, solution, restore):
    """The window half of ``su2_results.load_snapshot``."""
    import su2_results as results
    from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
    from su2flow_ui.services.results.results_service import ResultsService
    window.su2_times.clear()
    window.__dict__.pop('su2_frames', None)
    if not restore:
        MeshDatasetProvider().replace(blocks)
        ResultsService.instance().invalidate('Result loaded')
    window.su2_solution = solution
    results.publish(window, blocks)
    data = blocks[results.DEFAULT_REGION_NAME]['internalMesh'].dataSet
    window.appendConsole(f'Loaded solution{solution[0]} · {data.GetPointData().GetNumberOfArrays()} point arrays\n')
    results.fields(window, data)


async def replay(window, **settings):
    """Decode the held solution again with changed display settings such as ``su2_relative=True``.

    True when it is shown, False after Cancel. The current result and settings stay on Cancel or failure."""
    if set(settings) - set(import_worker._SETTINGS) or any(type(v) is not bool for v in settings.values()):
        raise ValueError('Use true or false for a known display setting.')
    solution = window.su2_solution

    def work(host, cancelled, say):
        vars(host).update(settings)
        return decode(host, solution, cancelled, say)
    try:
        data = await import_worker.run(window, 'Result', 'Reading the solution again…', work)
    except source_store.Cancelled:
        import_worker.cancelled(window, 'the changed view')
        return False
    before = {name: getattr(window, name, False) for name in settings}
    vars(window).update(settings)
    try:
        with import_worker.publishing(window):
            show(window, data, False)
    except BaseException:
        vars(window).update(before)
        raise
    return True


# ------------------------------------------------------------------ whole projects
def read(window, source, project, cancelled=None, say=None):
    """Everything ``commit`` needs, or None for a project without SU2 data. Worker thread."""
    import su2_mesh
    from .desktop_config import decode as general
    from .recovery import drafts
    saved = store.read(source, with_cgns=True, cancelled=cancelled, say=say, staged=True)
    if saved is None:
        return None
    case, raw, solution, key, cgns, binding = saved
    metadata = key if isinstance(key, dict) else {}
    found = SimpleNamespace(case=case, drafts=drafts(case, key), general=general(case), raw=raw, key=key,
                            messages=())
    if raw is None:
        return found
    if say:
        say('Checking the saved mesh…')
    mesh, _, _ = su2_mesh.read_source(raw.stored.path, cancelled)
    source_store.check_cancel(cancelled)
    blocks, _ = su2_mesh.build(mesh)
    host = Host(window, (project, mesh, Path('mesh.su2')), blocks, case)
    _provenance(host, raw, metadata)
    host.su2_relative = metadata.get('relative') is True
    host.su2_corotating = metadata.get('corotating') is True
    found.result = decode(host, solution, cancelled, say)
    found.quality = _quality(host, metadata, say)
    source_store.check_cancel(cancelled)
    found.mesh, found.blocks, found.messages = mesh, blocks, host.messages
    found.state = {name: getattr(host, name) for name in (
        'su2_geometry', 'su2_handoff', 'su2_transform', 'su2_replacement', 'su2_relative', 'su2_corotating')}
    found.state.update(su2_cell_sections=binding, su2_cgns_source=cgns)
    return found


def _provenance(host, raw, metadata):
    """Where the mesh came from and the filename SU2 is given."""
    if 'replacement' in metadata:
        from .mesh_replace import filename
        record = metadata['replacement']
        if record['target'] != source_store.digest_of(raw):
            raise ValueError('Replacement mesh checksum mismatch.')
        host.su2_replacement = record
        name = filename(record['name'])
    else:
        from .desktop_handoff import restore as restore_handoff
        restore_handoff(host, raw, metadata.get('handoff_revision'), metadata.get('handoff_transformed', False))
        if host.su2_handoff or host.su2_transform:
            return
        from .zone_meshes import combined
        case = host.su2_document.session.case
        name = 'SU2Flow_zones.su2' if combined(raw) else Path(case.get('MESH_FILENAME').value or 'mesh.su2').name
    host.su2_geometry = (*host.su2_geometry[:2], Path(name))


def _quality(host, metadata, say):
    """(fields, saved count, values) of the generated mesh-quality fields, or None."""
    if not metadata.get('quality'):
        return None
    from .desktop_quality_fields import _reorient, zone_of
    from .quality_fields import prepared_fields
    count = metadata.get('qualityReoriented', 0)
    if type(count) is not int or count < 0:
        raise ValueError('Invalid saved quality orientation count.')
    if say:
        say('Computing mesh quality…')
    return metadata['quality'], count, prepared_fields(zone_of(host), _reorient(host) or count > 0)


_STATE = ('su2_geometry', 'su2_base', 'su2_snapshot', 'su2_blocks', 'su2_solution', 'su2_frames', 'su2_raw_mesh',
          'su2_cgns_source', 'su2_cell_sections', 'su2_handoff', 'su2_transform', 'su2_transform_undo',
          'su2_replacement', 'su2_relative', 'su2_corotating', 'su2_quality_cache', 'su2_quality_reoriented',
          'su2_field', 'su2_cell_field', '_su2_motion_scope', 'su2_hidden_charts')


def commit(window, db, found):
    """Show a project that ``read`` prepared. An error puts the window back as it was."""
    from .desktop_project import state
    doc, attributes = window.su2_document, vars(window)
    before = {name: attributes[name] for name in _STATE if name in attributes}
    session = {name: vars(doc.session)[name] for name in ('case', 'undo_stack', 'redo_stack', 'active')}
    document = doc.loaded, doc.bound, dict(doc.pending)
    try:
        doc.session.replace(found.case)
        doc.pending.clear()
        doc.pending.update(found.drafts)
        doc.loaded, doc.bound = True, found.general
        doc.refresh()
        from .setup_charts import restored as restore_charts
        restore_charts(window, found.key)
        key = found.key
        if found.raw is not None:
            _commit_mesh(window, found)
            key = key.get('point') if isinstance(key, dict) else key
            db.su2_display = key
            window.su2_field = key      # a save before the viewport shows it keeps it
        db.su2_saved = state(window)
    except BaseException:
        _clear_overlay(window)
        for name in _STATE:
            attributes.pop(name, None)
        attributes.update(before)
        vars(doc.session).update(session)
        doc.loaded, doc.bound, pending = document
        doc.pending.clear()
        doc.pending.update(pending)
        for name in ('su2_zone_menu', 'su2_cell_menu', 'su2_fields', 'su2_times'):
            getattr(window, name).clear()
        window.su2_zone_menu.menuAction().setVisible(False)
        doc.refresh()
        raise
    if found.drafts:
        window.appendConsole(f'Restored {changes(found.drafts)}. Review before applying.\n')
    for message in found.messages:
        window.appendConsole(shown(message))
    window.appendConsole('Restored embedded project inputs.\n')


def _clear_overlay(window):
    import su2_results
    try:
        su2_results.show_field(window)
    except Exception as exc:    # noqa: BLE001 - the first error is the one to report
        window.appendConsole(shown(f'Clearing the unfinished view · {exc}\n'))


def _commit_mesh(window, found):
    import su2_mesh
    import_worker.realize([found.blocks])
    su2_mesh.publish(window, 'mesh.su2', found.mesh, found.blocks, found.raw)
    vars(window).update(found.state)
    show(window, found.result, True)
    if found.quality is not None:
        from .desktop_quality_fields import generate
        fields, count, prepared = found.quality
        generate(window, fields, prepared=prepared, notify=False, restored_count=count)
    if isinstance(found.key, dict):
        window.su2_cell_field = found.key.get('cell')


async def load(window, db, source, project):
    """Read ``source`` with progress and Cancel, then commit it. False when the project was left meanwhile."""
    from su2flow_ui.coredb.project import Project
    from .load_progress import loading

    def current():
        return Project.loaded() and Project.fileDB() is db
    window.su2_transform_busy = False       # held by the caller until the dialog takes over
    with loading(window, TITLE, 'Reading the saved project…') as (stop, progress):
        found = await import_worker.in_worker(
            lambda cancelled, say: read(window, source, project, cancelled, say), stop, progress)
    source_store.check_cancel(stop.is_set)
    if not current():
        return False
    if found is not None:
        commit(window, db, found)
    from . import report_fields, shown_view
    window.su2_report_title = report_fields.read(source) if found is not None else {}
    shown_view.restore(window, shown_view.read(source) if found is not None else None)
    return True
