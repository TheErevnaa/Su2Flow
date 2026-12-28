"""Compute and export Surface Editor drafts on the selected SU2 result frames."""
from dataclasses import replace
from functools import wraps
from pathlib import Path

from .boundary_names import shown
from . import quantity_times, surface_units


def _faces(window, ids):
    from su2flow_ui.coredb.boundary_db import BoundaryDB

    count = 0
    for bcid in ids:
        if bcid is None:
            from .replacement_surfaces import UNAVAILABLE
            raise ValueError(UNAVAILABLE)
        zone = BoundaryDB.getBoundaryRegion(bcid)
        marker = BoundaryDB.getBoundaryName(bcid)
        try:
            actor = window.su2_blocks[zone]['boundary'][marker]
        except KeyError as exc:
            raise ValueError(f'Boundary {zone}:{marker} is unavailable.') from exc
        count += actor.dataSet.GetNumberOfCells()
    return count


def _frames(window, every, times):
    if getattr(window, 'su2_solution', None) is None:
        if every:
            raise ValueError('Load a time series first. This mesh has no recorded time.')
        return [(None, window.su2_blocks)]
    if every and times is not None:
        result = [quantity_times.frames(window, dict(timeMode='time', timeValue=t))[0]
                  for t in times]
        if not result or len({t for t, _ in result}) != len(result):
            raise ValueError('Select distinct imported times.')
        return result
    return quantity_times.frames(window, {}, overTime=every)


def _mesh(blocks, zone, kind, draft):
    import su2_results
    from su2flow_ui.services.results_api import scaffolds
    scaffolds._ensure_vtk_controller()
    if kind == 'boundary':
        return su2_results.Snapshot(blocks).GetOutput()
    from .desktop_wall_surfaces import WALLS, LINKED, region_for, markers
    zone = region_for(blocks, zone, kind, markers(draft, kind))
    if zone not in blocks:
        raise ValueError(f'Zone {zone} is unavailable in this frame.')
    block = blocks[zone]
    patches = block['boundary'] if kind in WALLS + LINKED or (kind == 'curve' and draft.method == 'edge') else {}
    return su2_results.Snapshot({zone:dict(internalMesh=block['internalMesh'],
                                           boundary=patches)}).GetOutput()


def _export_data(data, fmt):
    """Expose invalid probe locations in CSV without renaming the source mask."""
    if fmt != 'csv' or data is None:
        return data
    mask = data.GetPointData().GetArray('vtkValidPointMask')
    if mask is None or mask.GetRange()[0] > 0:
        return data
    key = 'SU2ValidPoint'
    if data.GetPointData().HasArray(key) or data.GetCellData().HasArray(key):
        raise ValueError('A field already uses SU2ValidPoint. Choose VTK to keep both fields.')
    copy = data.NewInstance()
    copy.ShallowCopy(data)
    visible = mask.NewInstance()
    visible.ShallowCopy(mask)
    visible.SetName(key)
    copy.GetPointData().AddArray(visible)
    return copy


def _record(editor):
    from su2flow_ui.base.scaffold.validation import scaffoldErrors
    record = editor._draft()
    problems = scaffoldErrors(replace(record, name='Preview'))
    if problems:
        raise ValueError(' '.join(str(problem) for problem in problems))
    return record


def install(cls, kinds):
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.base.render import surface_export as sx
    from su2flow_ui.base.render.surface_ops import statsText, surfaceStats
    from PySide6.QtWidgets import QFileDialog

    stats, export = cls.computeStatsAsync, cls.exportAsyncLocal
    changed, info = cls._changed, cls._refreshInfo

    def active(editor):
        return editor._kind in kinds and su2_results.active(app.window)

    @wraps(info)
    def refresh(editor):
        info(editor)
        if editor._kind == 'boundary' and active(editor):
            from .replacement_surfaces import UNAVAILABLE
            ids = editor._checkedPatches()
            if None not in ids and editor.errorText() == UNAVAILABLE:
                editor._setError('')
            try:
                text = f'{_faces(app.window, ids):,}' if ids else editor.tr('Not loaded')
            except ValueError as exc:
                text = str(exc)
            editor.edit('faces').setText(text)

    @wraps(changed)
    def invalidate(editor, *args):
        if not editor._loading and active(editor) and hasattr(editor, '_statsLabel'):
            editor._statsCount = getattr(editor, '_statsCount', 0) + 1
            editor._statsLabel.setText(editor.tr('Press Compute to measure it on the loaded results.'))
        return changed(editor, *args)

    @wraps(stats)
    async def compute(editor, mesh=None):
        if not active(editor):
            return await stats(editor, mesh)
        window = app.window
        editor._statsCount = request = getattr(editor, '_statsCount', 0) + 1
        try:
            draft = _record(editor)
            if mesh is None:
                mesh = _mesh(window.su2_blocks, su2_results.region(window), editor._kind, draft)
            data = await draft.getDataSet(mesh)
            if request != editor._statsCount:
                return None
            result = surfaceStats(data)
            editor._statsLabel.setText(statsText(result))
            return result
        except Exception as exc:
            if request == editor._statsCount:
                editor._statsLabel.setText(shown(exc))
            return None

    @wraps(export)
    async def write(editor, path=None, mesh=None, times=None):
        if not active(editor) or mesh is not None:
            return await export(editor, path, mesh=mesh, times=times)
        window = app.window
        written = []
        try:
            draft = _record(editor)
            kind, fmt = editor._kind, editor.exportFormat()
            every = editor._exportAll.isChecked()
            zone = su2_results.region(window)
            frames = _frames(window, every, times)
            if path is None:
                _, pattern, ext = sx.FORMATS[fmt]
                if kind == 'resample' and fmt == 'vtk':
                    ext = '.vti'
                path, _ = QFileDialog.getSaveFileName(editor, editor.tr('Export surface'),
                                                      f'{draft.name}{ext}', editor.tr(pattern))
                if not path:
                    return []
            build = getattr(draft, 'getExportDataSet', None) or draft.getDataSet
            for stamp, blocks in frames:
                target = sx.seriesPath(path, stamp) if every else path
                data = await build(_mesh(blocks, zone, kind, draft))
                data = surface_units.export_data(_export_data(data, fmt), fmt, zone)
                written.extend(sx.writeDataSet(data, target, fmt, stamp))
        except Exception as exc:
            prefix = f'Wrote {len(written)} file(s) before export stopped. ' if written else ''
            editor._exportStatus.setText(shown(prefix + str(exc)))
            return []
        editor._exportStatus.setText(editor.tr('Wrote {0} file(s) to {2}: {1}').format(
            len(written), Path(written[0]).name if written else '', Path(written[0]).parent if written else ''))
        return written

    cls._refreshInfo = refresh
    cls._changed = invalidate
    cls.computeStatsAsync = compute
    cls.exportAsyncLocal = write
