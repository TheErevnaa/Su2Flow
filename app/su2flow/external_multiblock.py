"""Zone volumes named by a PARAVIEW_MULTIBLOCK index (.vtm) outside a SU2Flow run.

The index has no run receipt, so only its structure, paths and time are checked here.
The volume reader still compares every zone with the project mesh.
"""
import math
from pathlib import Path
import re
from typing import NamedTuple

from .partitioned_volume import index_xml, member


class Index(NamedTuple):
    zones: dict      # zone name -> .vtu or .pvtu path
    boundaries: dict  # zone name -> marker names
    time: object     # seconds, or None
    warnings: tuple


def _time(root):
    found = [a for a in root.iter('DataArray') if a.get('Name') in ('TimeValue', 'TIME')]
    if not found:
        return None
    try:
        value, = map(float, (found[0].text or '').split())
    except ValueError:
        raise ValueError('The multiblock index holds an invalid TimeValue.') from None
    if len(found) != 1 or not math.isfinite(value) or found[0].get('format', 'ascii') != 'ascii':
        raise ValueError('The multiblock index holds an invalid TimeValue.')
    return value


def _volume(index, name):
    """Path of a zone volume.

    SU2 names its files from the run folder. With VOLUME_FILENAME= out/flow the index
    out/flow.vtm names out/flow/zone_0/Internal.vtu, so the shared folders are dropped.
    """
    try:
        return member(index, name, ('.vtu', '.pvtu'))
    except ValueError:
        parts = (name or '').replace('\\', '/').split('/')
        folders = Path(index).resolve().parent.parts
        for n in range(len(parts) - 1, 0, -1):
            if '..' not in parts and list(folders[-n:]) == parts[:n]:
                try:
                    return member(index, '/'.join(parts[n:]), ('.vtu', '.pvtu'))
                except ValueError:
                    pass
        raise


def read(path):
    root = index_xml(path, 'vtkMultiBlockDataSet')
    top = root.find('vtkMultiBlockDataSet')
    if top is None:
        raise ValueError('The multiblock index is empty.')
    zones, boundaries, warnings = {}, {}, []
    for block in top:
        match = re.fullmatch(r'Zone (\d+)(?: \([^()]+\))?', block.get('name') or '')
        if block.tag != 'Block' or not match:
            raise ValueError('Expected SU2 zone blocks named Zone 0, Zone 1 and so on.')
        name = f'zone{int(match[1])}'
        parts = {}
        for part in block:
            if part.tag != 'Block' or part.get('name') not in ('Internal', 'Boundary') or part.get('name') in parts:
                raise ValueError(f'Expected one Internal and one Boundary group in {name}.')
            parts[part.get('name')] = part
        sets = [] if 'Internal' not in parts else parts['Internal'].findall('DataSet')
        if len(sets) != 1:
            raise ValueError(f'Expected one internal volume in {name}.')
        volume = _volume(path, sets[0].get('file'))
        if name in zones:
            # WRT_VOLUME_OVERWRITE= NO writes each zone twice (COutput.cpp 586-606): into the folder of
            # the newest state, and into a folder with the iteration that has the name of its index.
            own = [v.parent.parent.name == Path(path).stem for v in (zones[name], volume)]
            if own == [False, True]:
                zones[name] = volume
            elif own != [True, False]:
                warnings.append(f'{name} appears again. The first volume was used.')
            continue
        zones[name] = volume
        boundaries[name] = tuple(dict.fromkeys(
            d.get('name') for d in (parts.get('Boundary') if 'Boundary' in parts else ()) if d.get('name')))
    if sorted(zones, key=lambda z: int(z[4:])) != [f'zone{i}' for i in range(len(zones))] or not zones:
        raise ValueError('The multiblock index must hold consecutive zones from Zone 0.')
    if len(set(zones.values())) != len(zones):
        raise ValueError('Two zones name the same volume.')
    return Index({f'zone{i}': zones[f'zone{i}'] for i in range(len(zones))}, boundaries, _time(root), tuple(warnings))


def check_mesh(index, mesh):
    """Zone count and marker names against the active mesh. Returns warnings."""
    if len(index.zones) != len(mesh.zones):
        raise ValueError(f'The multiblock index has {len(index.zones)} zones and the mesh has {len(mesh.zones)}.')
    warnings = list(index.warnings)
    for zone in mesh.zones:
        name = f'zone{zone.zone_id}'
        extra = set(index.boundaries.get(name, ())) - set(zone.marker_names())
        if extra:
            warnings.append(f'{name} · boundaries not in the mesh: {", ".join(sorted(extra))}')
    return warnings
