"""Commands for solution files outside a SU2Flow run, their indexes and the meshes they carry.

Files are named relative to the project folder. Nothing is overwritten.
"""
import asyncio
import os
from pathlib import Path, PureWindowsPath
import re

from .desktop_classic_api import RESERVED

INDEXES = ('.vtm', '.pvd', '.series')
VOLUMES = ('.vtu', '.vtk', '.pvtu', '.szplt', '.dat', '.cgns')
LIMIT = 2 << 30
UNIT_NOTE = 'Check that the times of the .pvd or .series file are seconds. Supply step if they are iterations.'


def project_file(window, value, suffixes, new=False):
    """A path inside the project folder, without links, drives or parent folders."""
    if not isinstance(value, str) or not value or len(value) > 400 or not value.isprintable():
        raise ValueError('Supply a file path relative to the project folder.')
    parts = value.replace('\\', '/').split('/')
    if (PureWindowsPath(value).drive or any(
            p in ('', '.', '..') or p != p.strip() or p.endswith('.') or RESERVED.fullmatch(p)
            or re.search(r'[<>:"|?*]', p) for p in parts)):
        raise ValueError('Supply a file path relative to the project folder, without "..", a drive or a reserved name.')
    if PureWindowsPath(parts[-1]).suffix.lower() not in suffixes:
        raise ValueError(f'Use one of these file types: {", ".join(suffixes)}.')
    root = path = Path(window._project.path).resolve(strict=True)
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('Links are not followed.')
    if os.path.normcase(path.resolve()) != os.path.normcase(path) or not path.is_relative_to(root):
        raise ValueError('The file is outside the project folder.')
    if new:
        if parts[0].casefold() == 'su2runs':
            raise ValueError('Run folders are not changed. Choose another folder.')
        if not path.parent.is_dir():
            raise ValueError('That folder does not exist in the project.')
        if path.exists():
            raise ValueError('That file exists. Choose another name.')
    elif not path.is_file():
        raise ValueError(f'No file {value} in the project folder.')
    elif path.stat().st_size > LIMIT:
        raise ValueError(f'{value} is larger than 2 GB. Load it from the File menu.')
    return path


def publish(raw, target):
    """Create target. An existing file is never replaced and a failed one does not stay."""
    with target.open('xb') as stream:
        try:
            stream.write(raw)
        except OSError:
            stream.close()
            target.unlink()
            raise


def _mesh(window):
    geometry = getattr(window, 'su2_geometry', None)
    if geometry is None:
        raise ValueError('Load an SU2 mesh first.')
    return geometry[1]


async def _read(window, fn, *args):
    """fn(*args) off the window thread. Its files belong to the project and mesh that were open at the start."""
    before = window._project, getattr(window, 'su2_document', None), window.su2_geometry
    result = await asyncio.to_thread(fn, *args)
    after = window._project, getattr(window, 'su2_document', None), getattr(window, 'su2_geometry', None)
    if any(a is not b for a, b in zip(before, after)):
        raise ValueError('The project or mesh changed while the files were read. Nothing was loaded.')
    return result


def _attach(path, base, zone, moving):
    from .mesh_scale import read
    return read(base, zone, lambda grid, part: _on(path, grid, part, moving), moving=moving)


def _on(path, base, zone, moving):
    suffix = path.suffix.lower()
    if suffix == '.cgns':
        from .cgns_volume import attached
        if moving:
            raise ValueError('CGNS volumes are read on a fixed mesh only.')
        return attached(path.read_bytes(), base, zone)
    if suffix in ('.pvtu', '.szplt'):
        from .external_volume import attached
        return attached(path, base, zone.ndime, moving)
    from .volume_solution import attached
    return attached(path, base, moving)


def describe(files, mesh, moving=False):
    """One row per volume: size, recorded time, and the zone it fits or the reason it does not."""
    from core.mesh_tools import grid
    from core.result_data import dataset
    from .external_multiblock import read
    from .external_volume import recorded_time
    from .restart_series import iteration
    bases = [grid(mesh, zone.zone_id) for zone in mesh.zones]
    rows = []
    for name, path in files:
        try:
            iterate = iteration(path)
        except ValueError:
            iterate = None
        try:
            volumes = read(path).zones.items() if path.suffix.lower() == '.vtm' else [(None, path)]
            time = recorded_time(path)
        except (OSError, ValueError) as exc:
            rows.append(dict(file=name, zone=None, fits=None, reason=str(exc)))
            continue
        for zone, volume in volumes:
            row = dict(file=name, zone=zone, time=time, iteration=iterate, points=None, cells=None, fits=None, reason='')
            rows.append(row)
            if volume.suffix.lower() in ('.vtu', '.vtk'):
                try:
                    source = dataset(volume)
                    row.update(points=source.GetNumberOfPoints(), cells=source.GetNumberOfCells())
                except ValueError as exc:
                    row['reason'] = str(exc)
                    continue
            # The index names its zone. A single file is tried on every zone.
            wanted = range(len(bases)) if zone is None else [int(zone[4:])] if int(zone[4:]) < len(bases) else []
            reasons = []
            for i in wanted:
                try:
                    _attach(volume, bases[i], mesh.zones[i], moving)
                    row['fits'] = f'zone{i}'
                    reasons = []
                    break
                except (OSError, ValueError) as exc:
                    reasons.append(f'zone{i} · {exc}')
            row['reason'] = '\n'.join(reasons) if wanted else 'The project mesh has no such zone.'
    return rows


def meshes_differ(rows):
    """Distinct (points, cells) per zone. More than one means that the topology changes."""
    sizes = {}
    for row in rows:
        if row.get('points') is not None:
            sizes.setdefault(row['zone'], set()).add((row['points'], row['cells']))
    return any(len(s) > 1 for s in sizes.values())


def commands(window):
    def _files(files, suffixes):
        if not isinstance(files, list) or not 1 <= len(files) <= 10000 or len(set(map(str, files))) != len(files):
            raise ValueError('Supply a list of different files.')
        return [project_file(window, f, suffixes) for f in files]

    def _flag(moving):
        if type(moving) is not bool:
            raise ValueError('Use true or false for moving geometry.')

    async def inspect(files, moving=False):
        _flag(moving)
        paths = _files(files, ('.vtm', '.vtu', '.vtk', '.pvtu', '.szplt', '.cgns'))
        rows = await asyncio.to_thread(describe, list(zip(files, paths)), _mesh(window), moving)
        changed = meshes_differ(rows)
        return dict(files=rows, mesh_changes=changed, note=(
            'The files hold different meshes. One series uses one mesh. Open the other frames in their own '
            'case with mesh.from_frame.') if changed else '')

    async def _load(rows, moving):
        blank = sum(1 for time, _ in rows if not time)
        if blank:
            raise ValueError(f'{blank} files record no time. Supply the time step of the run.')
        if len(_mesh(window).zones) == 1:
            from .desktop_series import import_series
            result = await import_series(window, [(t, paths[0]) for t, paths in rows], moving=moving)
        else:
            from .desktop_zone_results import import_timeline
            result = await import_timeline(window, [(t, {f'zone{i}': p for i, p in paths.items()})
                                                    for t, paths in rows], moving=moving)
        if result is None:
            raise ValueError('The import was cancelled. The current result is unchanged.')
        return dict(times=[t for t, _ in rows])

    async def load(files, step=None, moving=False):
        from .series_index import rows
        _flag(moving)
        paths = _files(files, (*INDEXES, *VOLUMES))
        count = len(_mesh(window).zones)
        result = await _load(await _read(window, rows, paths, count, step), moving)
        if step in (None, '') and any(p.suffix.lower() in ('.pvd', '.series') for p in paths):
            result['note'] = UNIT_NOTE
        return result

    async def join(runs, moving=False):
        from .restart_series import join_zones
        _flag(moving)
        if not isinstance(runs, list) or not 1 <= len(runs) <= 100:
            raise ValueError('Supply a list of runs.')
        segments = []
        for run in runs:
            if not isinstance(run, dict) or not {'files', 'step'} <= set(run) <= {'files', 'step', 'first'}:
                raise ValueError('Each run needs files and step, and can have first.')
            first = run.get('first')
            if first is not None and (type(first) is not int or first < 0):
                raise ValueError('Use a whole number for the restart iteration.')
            segments.append(dict(files=_files(run['files'], ('.vtm', *VOLUMES)), step=run['step'], first=first))
        count = len(_mesh(window).zones)
        root = Path(window._project.path).resolve()
        joined = await _read(window, join_zones, segments, count)
        result = await _load(joined.rows, moving)
        return dict(result, notes=list(joined.notes),
                    replaced=[Path(p).relative_to(root).as_posix() for p in joined.replaced])

    async def _convert(file, output, suffix, read):
        from .cgns import parse
        from .mesh_text import text
        source, target = project_file(window, file, (suffix,)), project_file(window, output, ('.su2',), new=True)

        def work():
            zones, notes = read(source)
            raw = text(zones)
            mesh, _ = parse(raw)
            publish(raw, target)
            return dict(file=output, notes=notes, zones=[dict(
                points=len(z.points), cells=len(z.elements), markers=z.marker_names()) for z in mesh.zones])
        return await asyncio.to_thread(work)

    async def from_binary(file, output):
        from .mesh_binary import zones
        return await _convert(file, output, '.su2b', lambda path: (zones(path.read_bytes()), []))

    async def from_frame(file, output):
        from .volume_mesh import zones
        return await _convert(file, output, '.vtm', zones)

    files = dict(type='array', description='Files relative to the project folder. .vtm indexes, or SU2 volumes.')
    moving = dict(type='boolean', description='Use the point coordinates of the files. VTU and VTK only.')
    output = dict(type='string', description='New .su2 file relative to the project folder. Its folder must exist.')
    contract = {
        inspect: (dict(files=files, moving=moving),
                  'Points, cells, recorded time, fitting mesh zone or the reason, and whether the mesh changes.'),
        load: (dict(files=dict(type='array', description='.vtm, .pvd or .series indexes, or volumes with the SU2 time '
                                                         'iteration in their names. Relative to the project folder.'),
                    step=dict(type='number', nullable=True, description='Time step in seconds. Needed when the files '
                              'record no time. Numbers in .pvd and .series files are then read as iterations.'),
                    moving=moving), 'Loaded times in seconds. note is added when a .pvd or .series file gave the times.'),
        join: (dict(runs=dict(type='array', description='Runs in the order they were made. Each has files, step (time '
                              'step in seconds) and optionally first (RESTART_ITER).'), moving=moving),
               'Loaded times in seconds, notes, and files that a later run replaces.'),
        from_binary: (dict(file=dict(type='string', description='.su2b mesh relative to the project folder.'),
                           output=output), 'New mesh file with points, cells and markers per zone.'),
        from_frame: (dict(file=dict(type='string', description='.vtm index relative to the project folder.'),
                          output=output), 'New mesh file with points, cells and markers per zone, and notes.')}
    for fn, (values, note) in contract.items():
        fn._su2_contract, fn._su2_result = values, dict(type='object', description=note)
    return {'results.files.inspect': inspect, 'results.files.load': load, 'results.files.join': join,
            'mesh.from_su2b': from_binary, 'mesh.from_frame': from_frame}
