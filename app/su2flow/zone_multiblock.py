"""SU2 8.6.0 serial multizone ParaView output from a completed local run."""
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree

from .multiblock import _group, check_label, check_markers
from .run_status import successful_status
from .run_su2 import multiblock_inventory
from .series import timeline


def plan(case, files, inputs, ranks, warnings):
    from .staging import portable

    scopes = case.zone_scopes()
    writers = [case.get('OUTPUT_FILES', s).value or () for s in scopes]
    selected = [w.count('PARAVIEW_MULTIBLOCK') for w in writers]
    if not any(selected):
        return None
    if any(n != 1 for n in selected):
        raise ValueError('Use PARAVIEW_MULTIBLOCK once in every zone to write a complete VTM index.')
    names = {portable(case.get('VOLUME_FILENAME', s).value or 'vol_solution') for s in scopes}
    if len(names) != 1:
        raise ValueError('Use the same VOLUME_FILENAME in every zone. Different names split the VTM index.')
    prefix = names.pop()
    for part in PurePosixPath(prefix).parts:
        check_label(part)
    transient = case.get('TIME_DOMAIN').value
    reserved = {'manifest.json', 'run_su2.py', 'console.log', 'cancel.request', 'run-status.json'}
    reserved.update(name.casefold() for name in (*files, *inputs))
    base = prefix.casefold()
    for name in reserved:
        if (base.startswith(name + '/') or re.fullmatch(
                re.escape(base) + r'(?:_\d{5,})?(?:\.vtm)?(?:/.*)?', name)):
            raise ValueError(f'PARAVIEW_MULTIBLOCK needs its own output folder. Review {name}.')
    if (ranks != 1 or len(scopes) < 2 or any(
            case.get('GRID_MOVEMENT', s).value not in ('NONE','RIGID_MOTION')
            or case.get('MESH_FORMAT', s).value != 'SU2' for s in scopes)):
        warnings.append('Automatic multizone VTM loading requires serial meshes with fixed connectivity and supported motion.')
        return None
    if transient and (case.get('RESTART_SOL').value or float(case.get('UNST_CFL_NUMBER').value)
                      or not float(case.get('TIME_STEP').value) > 0):
        warnings.append('Automatic multizone VTM loading requires a fixed time step starting at zero.')
        return None
    backups = [not case.get('WRT_VOLUME_OVERWRITE', s).value for s in scopes]
    spec = dict(prefix=prefix, count=len(scopes), backups=backups,
                step=str(float(case.get('TIME_STEP').value)) if transient else None)
    from .motion_inputs import moves
    if any(case.get('DEFORM_MESH', s).value or case.get('GRID_MOVEMENT', s).value == 'RIGID_MOTION' or moves(case, s)
           for s in scopes):
        spec.update(moving=True, structural_zones=[
            i for i,s in enumerate(scopes) if case.get('SOLVER',s).value == 'ELASTICITY'])
    loads = [list(case.get('MARKER_FLUID_LOAD',s).value or ()) for s in scopes]
    if any(loads):
        spec['fluid_loads'] = loads
    return spec


def check_displacement(base, displayed):
    """A structural VTM stores nodal displacement relative to the input mesh."""
    import numpy as np
    from vtk.util.numpy_support import vtk_to_numpy

    field = displayed.GetPointData().GetArray('Displacement')
    if field is None or field.GetNumberOfComponents() not in (2, 3):
        raise ValueError('Structural VTM output needs the Displacement vector. Include SOLUTION in VOLUME_OUTPUT.')
    delta = vtk_to_numpy(field)
    expected = vtk_to_numpy(base.GetPoints().GetData()).astype(float)
    actual = vtk_to_numpy(displayed.GetPoints().GetData())
    if len(delta) != len(expected) or not np.isfinite(delta).all():
        raise ValueError('Incomplete or invalid structural displacement.')
    expected[:, :delta.shape[1]] += delta
    if not np.allclose(expected, actual, rtol=2e-6, atol=1e-9*np.ptp(expected, axis=0).max()):
        raise ValueError('Displayed structural coordinates do not match the input mesh plus displacement.')


class ZonePaths(dict):
    """Latest zone filenames plus the ordered series and expected volume bytes."""
    def __init__(self, latest, frames, digests, spec):
        super().__init__(latest)
        self.frames = frames
        self.digests = digests
        self.moving = spec.get('moving', False)
        self.structural_zones = tuple(spec.get('structural_zones', ()))


def _frame(folder, report, index, stamp, records, spec):
    from .job_files import is_output
    zones = report['boundary_check']['zones']
    if (not isinstance(records, list) or len(records) != len(zones)
            or len(spec['backups']) != len(zones) or not is_output(folder, report, index)
            or index.resolve() != index or index.stat().st_size > 8*1024*1024):
        raise ValueError('The record of the zone files is incomplete. Run the case again.')
    raw = index.read_bytes()
    if b'<!' in raw or b'\x00' in raw:
        raise ValueError('Invalid VTM index.')
    root = ElementTree.fromstring(raw)
    if (root.tag != 'VTKFile' or root.get('type') != 'vtkMultiBlockDataSet' or len(root) != 2
            or root[0].tag != 'vtkMultiBlockDataSet' or len(root[0]) != len(zones) + sum(spec['backups'])
            or root[1].tag != 'FieldData' or len(root[1]) != 1):
        raise ValueError('Invalid multizone structure.')
    time = root[1][0]
    if (time.tag != 'DataArray' or time.get('Name') != 'TimeValue' or len(time)
            or not math.isclose(float(time.text), float(stamp), rel_tol=6e-6)):
        raise ValueError('Unexpected VTM time.')
    prefix = index.relative_to(folder).with_suffix('').as_posix()
    groups = iter(root[0])
    paths, digests = {}, {}
    for i, saved in enumerate(records):
        markers = zones[f'zone:{i}']['markers']
        loads = spec['fluid_loads'][i] if 'fluid_loads' in spec else ()
        check_markers(markers)
        current = multiblock_inventory(index, hash_volume=False, zone_id=i)
        if (not current or saved.get('index_sha256') != sha256(raw).hexdigest()
                or current != {k:v for k,v in saved.items() if k!='internal_sha256'}
                or not re.fullmatch('[0-9a-f]{64}', saved['internal_sha256'])
                or set(current['files']) != {n+'.vtu' for n in [*markers, 'Internal']}
                or not _group(next(groups), prefix, set(markers), i, loads)):
            raise ValueError(f'Invalid VTM zone {i}.')
        if spec['backups'][i]:
            copy = next(groups)
            ref = copy.find("./Block[@name='Internal']/DataSet")
            match = ref is not None and re.fullmatch(
                re.escape(prefix) + rf'(_[0-9]{{6,}})/zone_{i}/Internal\.vtu', ref.get('file',''))
            if not match or not _group(copy, prefix + match[1], set(markers), i, loads):
                raise ValueError('Invalid VTM backup reference.')
        path = index.with_suffix('') / f'zone_{i}' / 'Internal.vtu'
        if not is_output(folder, report, path):
            raise ValueError('Expected a local VTM volume.')
        paths[f'zone{i}'] = path
        digests[path] = saved['internal_sha256']
    return paths, digests


def discover(folder, report):
    """Validate complete index sets. The desktop checks actual VTU bytes before publication."""
    from .staging import portable
    from .output_names import output_path
    try:
        spec = report['zone_multiblock']
        if (type(spec.get('moving', False)) is not bool or
                any(type(i) is not int or not 0 <= i < spec['count'] for i in spec.get('structural_zones', ()))
                or ('fluid_loads' in spec and len(spec['fluid_loads']) != spec['count'])):
            return None
        base = folder / portable(spec['prefix'])
        if base.parent.resolve() != base.parent or spec['count'] != len(report['boundary_check']['zones']):
            return None
        status = json.loads(output_path(folder, 'run-status.json').read_text(encoding='utf8'))
        if not successful_status(folder, status):
            return None
        records = status['zone_multiblock']
        transient = spec['step'] is not None
        suffix = r'_([0-9]{5,})' if transient else ''
        pattern = re.compile(re.escape(base.name) + suffix + r'\.vtm')
        indexes = {p.name:p for p in base.parent.iterdir() if pattern.fullmatch(p.name)}
        if not indexes or not isinstance(records, dict) or records.keys() != indexes.keys():
            return None
        rows, hashes = [], {}
        for name, index in indexes.items():
            stamp = 0
            if transient:
                token = pattern.fullmatch(name)[1]
                step = Decimal(spec['step'])
                if token != f'{int(token):05d}' or not step.is_finite() or step <= 0:
                    return None
                stamp = step * int(token)
            paths, expected = _frame(folder, report, index, stamp, records[name], spec)
            rows.append((stamp, paths))
            hashes.update(expected)
        ordered = timeline(rows)
        return ZonePaths(ordered[-1][1], ordered if transient else [], hashes, spec)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError,
            ElementTree.ParseError, StopIteration):
        return None
