"""Compare SU2's recorded design inputs without reading project pickle files."""
import csv
import math
from pathlib import Path
import re
from types import SimpleNamespace

from core.su2model.codecs._dv import DV_PARAM_COUNT, dv_value_count
from core.su2model.codecs.python_grammar import PythonGrammarCodec
from core.su2model.objects._design_tables import cpp_kind
from .design_variables import movement


_CONTROLS = {'FFD_CONTROL_POINT_2D', 'FFD_CONTROL_POINT'}


def _components(kinds, settings, system):
    """Index flattened SU2 optimizer values by variable, then by component."""
    units = settings['DEFINITION_DV'].split(';')
    if len(units) != len(kinds):
        raise ValueError('Unexpected number of design definitions.')
    definitions = PythonGrammarCodec().decode(
        settings['DEFINITION_DV'], SimpleNamespace(name='DEFINITION_DV'))
    groups = settings['DV_PARAM'].split(';')
    labels = []
    for i, (kind, definition, group) in enumerate(zip(kinds, definitions, groups, strict=True), 1):
        if kind not in (definition.kind, cpp_kind(definition.kind)):
            raise ValueError('Inconsistent design variable kind.')
        width = 1
        if kind in _CONTROLS:
            unit = re.fullmatch(r'\s*\(([^()]*)\)\s*', units[i-1])
            parts = unit[1].split('|') if unit else []
            if (len(parts) != 3 or len(parts[0].split(',')) != 2
                    or not all(marker.strip() for marker in parts[1].split(','))):
                raise ValueError('Malformed control point definition.')
            match = re.fullmatch(r'\s*\(([^()]*)\)\s*', group)
            if not match or not math.isfinite(float(definition.scale)):
                raise ValueError('Invalid control point definition.')
            items = [s.strip() for s in match[1].split(',')]
            params = (items[0], *(_number(s) for s in items[1:]))
            if (not items[0] or len(params) != DV_PARAM_COUNT[kind] or params != definition.params
                    or not all(v.is_integer() for v in params[1:1 + len(params) // 2])):
                raise ValueError('Inconsistent control point parameters.')
            width = dv_value_count(kind, params)
        for component in range(1, width + 1):
            axis = movement(kind, system)[component-1] if width > 1 else None
            labels.append((i, kind, component if width > 1 else None, axis))
    return tuple(labels)


def _number(text):
    if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',text.strip()):
        raise ValueError('Expected one numeric design value.')
    value=float(text)
    if not math.isfinite(value):
        raise ValueError('Expected a finite design value.')
    return value


def _file(base, relative):
    path=base/relative
    if path.resolve(strict=True)!=path or not path.is_file() or path.is_symlink():
        raise ValueError('Unsafe design path.')
    return path


def _settings(path):
    with path.open('rb') as stream:
        payload=stream.read(1024*1024+1)
    if len(payload)>1024*1024:
        raise ValueError('Oversized design config.')
    return parse_settings(payload.decode('utf-8-sig'))


def parse_settings(text):
    settings={}
    for line in text.splitlines():
        key,sep,value=line.partition('%')[0].partition('=')
        key=key.strip()
        if sep and key in ('DEFINITION_DV','DV_KIND','DV_PARAM','DV_MARKER','DV_VALUE','DV_VALUE_NEW','FFD_COORD_SYSTEM'):
            if key in settings or not value.strip():
                raise ValueError('Duplicate or empty design setting.')
            settings[key]=value.strip()
    values=tuple(_number(x) for x in settings['DV_VALUE_NEW'].split(','))
    if values!=tuple(_number(x) for x in settings['DV_VALUE'].split(',')):
        raise ValueError('Inconsistent design values.')
    kinds=tuple(x.strip() for x in settings['DV_KIND'].split(','))
    system=settings.get('FFD_COORD_SYSTEM','CARTESIAN')
    if system not in ('CARTESIAN','POLAR','CYLINDRICAL','SPHERICAL'):
        raise ValueError('Unknown control point coordinate system.')
    labels=_components(kinds,settings,system)
    if len(values)!=len(labels):
        raise ValueError('Unexpected number of design components.')
    return (labels,settings['DEFINITION_DV'],settings['DV_PARAM'],settings['DV_MARKER'],system),values


def _last_record(path):
    # Bound work for a selection change, including on network drives.
    with path.open('rb') as stream:
        header=stream.readline(65537)
        size=stream.seek(0,2)
        if len(header)>65536 or size<=len(header):
            raise ValueError('Incomplete design history.')
        stream.seek(max(len(header),size-65536))
        lines=stream.read(65536).splitlines()
        if size-len(header)>65536:
            lines=lines[1:]
        tail=next(line for line in reversed(lines) if line.strip())
    def parse(line):
        return [x.strip() for x in next(csv.reader([line.decode('utf-8-sig')],skipinitialspace=True))]
    names=parse(header)
    if len(set(names))!=len(names):
        raise ValueError('Ambiguous design history.')
    return dict(zip(names,parse(tail),strict=True))


def _sample(root,number,values):
    folder=Path('DESIGNS')/f'DSN_{number:03d}'
    design=_settings(_file(root,folder/'config_DSN.cfg'))
    if design!=_settings(_file(root,folder/'DIRECT/config_CFD.cfg')):
        raise ValueError('Design and flow configurations differ.')
    last=_last_record(_file(root,folder/'DIRECT/history_direct.csv'))
    aliases={
        'Time_Iter':'Time_Iter','Outer_Iter':'Outer_Iter','Inner_Iter':'Inner_Iter',
        'DRAG':'CD','LIFT':'CL','SIDEFORCE':'CSF','EFFICIENCY':'CEff','RefForce':'RefForce',
        'MOMENT_X':'CMx','MOMENT_Y':'CMy','MOMENT_Z':'CMz',
        'FORCE_X':'CFx','FORCE_Y':'CFy','FORCE_Z':'CFz',
        'RMS_DENSITY':'rms[Rho]','RMS_ENERGY':'rms[RhoE]',
        'RMS_MOMENTUM-X':'rms[RhoU]','RMS_MOMENTUM-Y':'rms[RhoV]','RMS_MOMENTUM-Z':'rms[RhoW]',
    }
    common=values.keys() & aliases.keys()
    if 'Inner_Iter' not in common or not common.intersection(('DRAG','LIFT','RMS_DENSITY')):
        raise ValueError('Insufficient direct history evidence.')
    for key in common:
        if values[key] is None or _number(last[aliases[key]])!=values[key]:
            raise ValueError('Project and direct histories differ.')
    return design


def comparison(root, report):
    try:
        base=Path(root).resolve(strict=True)
        def selected(role):
            return _sample(base,report[role],{r['field']:r[role] for r in report['rows']})
        definition,before=selected('baseline')
        other,after=selected('target')
        if definition!=other:
            return dict(rows=[],message='Design variable definitions differ between evaluations.')
    except (OSError,RuntimeError,KeyError,ValueError,OverflowError,StopIteration,csv.Error):
        return dict(rows=[],message='No matching design inputs and direct histories for this pair.')
    rows=[]
    for (index,kind,component,axis),a,b in zip(definition[0],before,after,strict=True):
        delta=b-a
        percent=delta/abs(a)*100 if a else None
        label=f'DV {index} · {kind}'
        details={}
        if component is not None:
            name=axis or f'Component {component}'
            label=f'DV {index} · {name} · {kind}'
            details=dict(variable=index,kind=kind,component=component,axis=axis)
        rows.append(dict(field=label,baseline=a,target=b,**details,
                         change=delta if math.isfinite(delta) else None,
                         percent=percent if percent is not None and math.isfinite(percent) else None))
    return dict(rows=rows,message='Recorded DV_VALUE_NEW values follow the history rows.')
