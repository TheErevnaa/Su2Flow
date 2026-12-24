"""One entry for solutions that need a new numbering before the existing readers accept them.

materialize() writes a private serial VTU in project order, so staging, digests, the frame
cache and project storage keep working with one self-contained file per frame and zone.
"""
from contextlib import contextmanager
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

SUFFIXES = ('.pvtu', '.szplt')      # converted before staging
REORDERED = ('.vtu', '.vtk')        # remapped only after the serial reader refuses their order


_SOURCE = re.compile(rb'<!-- SU2Flow converted (\.[a-z]{1,8}) (\d{1,18}) ([0-9a-f]{64}) -->')


def original(raw):
    """(suffix, size, sha256) of the solver file behind a converted copy, or None."""
    found = _SOURCE.search(bytes(raw[:512]))
    return (found[1].decode(), int(found[2]), found[3].decode()) if found else None


def _content(path):
    from hashlib import file_digest
    with open(path, 'rb') as stream:
        found = file_digest(stream, 'sha256').hexdigest()
        return stream.tell(), found


def _sign(target, path, content):
    """Name the solver file in the converted copy, which later has no other link to the run."""
    import shutil
    signed = target.with_suffix('.signed')
    with target.open('rb') as source, signed.open('wb') as out:
        head = source.readline()
        if not head.startswith(b'<?xml'):
            raise ValueError('Cannot write the converted solution.')
        out.write(head+f'<!-- SU2Flow converted {path.suffix.lower()} {content[0]} {content[1]} -->\n'.encode())
        shutil.copyfileobj(source, out, 1024*1024)
    signed.replace(target)


def needs(path):
    return Path(path).suffix.lower() in SUFFIXES


def _topology(source, base):
    a, b = (source.GetNumberOfPoints(), source.GetNumberOfCells()), (base.GetNumberOfPoints(), base.GetNumberOfCells())
    if a != b:
        from .remap_volume import CHANGED
        raise ValueError(CHANGED.format(f'{a[0]} points and {a[1]} cells, mesh {b[0]} and {b[1]}'))


def attached(path, base, dimension, moving=False):
    """Solution on the project mesh for every external layout."""
    from .mesh_scale import read
    return read(base, None, lambda grid, _: _attached(path, grid, dimension, moving), moving=moving)


def _attached(path, base, dimension, moving):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == '.szplt':
        if moving:
            raise ValueError('Moving Tecplot volumes hold no point IDs. Use PARAVIEW output.')
        from .tecplot_binary import attached as read
        return read(path, base, dimension)
    if suffix not in (*REORDERED, '.pvtu'):
        raise ValueError('Expected a VTU, PVTU or SZPLT volume.')
    from . import partitioned_volume
    if suffix in REORDERED:
        from core.result_data import dataset
        _topology(dataset(path), base)
    return partitioned_volume.attached(path, base, moving)


def materialize(path, base, dimension, folder, moving=False):
    """path itself for formats the serial readers open, else a converted copy in folder."""
    path = Path(path)
    if not needs(path):
        return path
    from hashlib import sha256
    from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridWriter
    content = _content(path)
    result = attached(path, base, dimension, moving)
    if _content(path) != content:
        raise ValueError('The file changed while it was read.')
    target = Path(folder) / f'{path.stem}-{sha256(str(path.resolve()).encode()).hexdigest()[:12]}.vtu'
    writer = vtkXMLUnstructuredGridWriter()
    writer.SetFileName(str(target))
    writer.SetInputData(result)
    writer.SetHeaderTypeToUInt64()
    if not writer.Write() or writer.GetErrorCode():
        raise ValueError('Cannot write the converted solution. Check the free disk space.')
    _sign(target, path, content)
    return target


@contextmanager
def prepared(rows, bases, dimensions, moving=False):
    """rows [(time, {region: path})] with converted paths. Stage them before leaving the block.

    bases and dimensions are keyed by region. Files the serial readers open keep their path.
    """
    if not any(needs(path) for _, paths in rows for path in paths.values()):
        yield rows
        return
    with TemporaryDirectory(prefix='su2flow-convert-') as folder:
        result = []
        for time, paths in rows:
            found = {}
            for region, path in paths.items():
                try:
                    check_time(path, time)
                    found[region] = materialize(path, bases[region], dimensions[region], folder, moving)
                except ValueError as exc:
                    raise ValueError(f'{region} · {Path(path).name} · {exc}') from exc
            result.append((time, found))
        yield result


def recorded_time(path):
    """Seconds stored in a multiblock index or a binary Tecplot file, or None."""
    suffix = Path(path).suffix.lower()
    if suffix == '.vtm':
        from .external_multiblock import read
        return read(path).time
    if suffix == '.szplt':
        from .tecplot_binary import recorded_time as read_time
        return read_time(path)
    return None


def suggested_time(path):
    """Text for the editable time cell. Blank when the file records no time."""
    if Path(path).suffix.lower() == '.dat':
        from .tecplot_volume import suggested_time as read_text
        return read_text(path)
    try:
        value = recorded_time(path)
    except (OSError, ValueError):
        return ''
    return '' if value is None else repr(value)


def check_time(path, time):
    """A supplied time must agree with a time stored in the file."""
    if time is None:
        return
    from .series import time_key
    time = time_key(time)
    value = recorded_time(path)
    if value is not None and not math.isclose(value, float(time), rel_tol=6e-6, abs_tol=1e-12):
        raise ValueError(f'records {value:g} s. Check the supplied time.')


def expand(path, mesh):
    """Zone paths and warnings for a .vtm index, checked against the active mesh."""
    from .external_multiblock import check_mesh, read
    index = read(path)
    return index.zones, check_mesh(index, mesh)
