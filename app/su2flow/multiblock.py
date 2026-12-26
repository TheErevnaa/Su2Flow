"""Validate a single-zone SU2 8.6.0 VTM before using the internal VTU."""
import math
import re
from xml.etree import ElementTree

from .run_su2 import multiblock_inventory


def check_label(value):
    if (not isinstance(value,str) or not value or not value.isprintable()
            or any(c in value for c in '<>&"/\\:*?|') or value.endswith((' ','.'))
            or re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]',value.split('.')[0],re.I)):
        raise ValueError(f'PARAVIEW_MULTIBLOCK requires portable filenames and XML labels. Review {value!r}.')


def check_markers(markers):
    if not markers:
        raise ValueError('Check the mesh boundaries before writing PARAVIEW_MULTIBLOCK.')
    used={'internal'}
    for marker in markers:
        check_label(marker)
        if marker.casefold() in used:
            raise ValueError(f'PARAVIEW_MULTIBLOCK boundary {marker!r} conflicts with another dataset. Internal is reserved.')
        used.add(marker.casefold())


def _group(block, prefix, names, zone_id=0, fluid_loads=()):
    if (block.tag!='Block' or not re.fullmatch(rf'Zone {zone_id}(?: \([^()]+\))?',block.get('name',''))
            or len(block)!=2):
        return False
    for section,role,expected in zip(block,('Internal','Boundary'),({'Internal'},names)):
        if section.tag!='Block' or section.get('name')!=role:
            return False
        found=set()
        repeatable=set(fluid_loads) & names if role=='Boundary' else set()
        for node in section:
            name=node.get('name')
            if (node.tag!='DataSet' or len(node) or name not in expected
                    or node.get('file')!=f'{prefix}/zone_{zone_id}/{name}.vtu'):
                return False
            if name in found:
                if name not in repeatable:
                    return False
                repeatable.remove(name)
            found.add(name)
        if found!=expected:
            return False
    return True


def _volume(folder, report, index, time, saved):
    from .job_files import is_output
    if (not isinstance(saved,dict) or not re.fullmatch('[0-9a-f]{64}',saved.get('internal_sha256',''))
            or multiblock_inventory(index,hash_volume=False)!={k:v for k,v in saved.items() if k!='internal_sha256'}):
        return None
    raw=index.read_bytes()
    if b'<!' in raw or b'\x00' in raw:
        return None
    tree=ElementTree.fromstring(raw)
    if (tree.tag!='VTKFile' or tree.get('type')!='vtkMultiBlockDataSet' or len(tree)!=2
            or tree[0].tag!='vtkMultiBlockDataSet' or tree[1].tag!='FieldData' or len(tree[1])!=1):
        return None
    stamp=tree[1][0]
    if (stamp.tag!='DataArray' or stamp.get('Name')!='TimeValue' or len(stamp)
            or not math.isclose(float(stamp.text),float(time or 0),rel_tol=6e-6)):
        return None
    markers=report.get('boundary_check',{}).get('markers')
    if not isinstance(markers,list) or not markers or not all(isinstance(m,str) for m in markers):
        return None
    names=set(markers)
    if (len({m.casefold() for m in [*markers,'Internal']})!=len(markers)+1
            or set(saved['files'])!={m+'.vtu' for m in names|{'Internal'}}):
        return None
    prefix=index.relative_to(folder).with_suffix('').as_posix()
    groups=tree[0]
    backups=report.get('fixed_volumes',{}).get('iteration_copies',False)
    if len(groups)!=(2 if backups else 1) or not _group(groups[0],prefix,names):
        return None
    if backups:
        # With overwrite disabled SU2 duplicates Zone 0 in the final index.
        # Validate the second reference but never merge or open its grid.
        ref=groups[1].find("./Block[@name='Internal']/DataSet")
        match=ref is not None and re.fullmatch(re.escape(prefix)+r'(_[0-9]{6,})/zone_0/Internal\.vtu',ref.get('file',''))
        if time is not None or not match or not _group(groups[1],prefix+match[1],names):
            return None
    path=index.with_suffix('')/'zone_0'/'Internal.vtu'
    return path if is_output(folder,report,path) else None


def volume(folder, report, index, time, saved):
    try:
        return _volume(folder,report,index,time,saved)
    except (OSError,ElementTree.ParseError,TypeError,ValueError,OverflowError,KeyError,AttributeError):
        return None


def checks(folder, report, paths):
    """Read the run receipt once. Hash loaded bytes before publishing the scene."""
    import json
    if not report.get('multiblock'):
        return {}
    selected=[p for p in paths if p.name=='Internal.vtu' and p.parent.name=='zone_0']
    if not selected:
        return {}
    from .output_names import output_path
    status=json.loads(output_path(folder,'run-status.json').read_text(encoding='utf8'))
    key='motion_volumes' if 'motion_series' in report else 'fixed_volumes'
    try:
        return {p:status[key][p.parent.parent.name+'.vtm']['internal_sha256'] for p in selected}
    except (KeyError,TypeError) as exc:
        raise ValueError('The record of the result files is missing. Run the case again.') from exc


def verify(path, expected, raw=None):
    if path in expected:
        from hashlib import sha256
        from .run_su2 import checksum
        actual=(checksum(path) if raw is None else
                getattr(raw,'digest',None) or sha256(raw).hexdigest())   # staged copies carry their digest
        if actual!=expected[path]:
            raise ValueError('The multiblock volume changed. Review the run folder.')
