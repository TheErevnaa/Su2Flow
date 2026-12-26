"""Per-side projected gradients with the literal SU2 8.6 Hicks–Henne xk parameter."""
from pathlib import Path
import math
import numpy as np

from core.result_data import columns
from core.su2model.case import Case

PREFIX = 'Hicks–Henne · '
# Scalar aerodynamic objectives, SU2_PY/SU2/io/tools.py get_adjointSuffix.
SUFFIX = dict(DRAG='cd', LIFT='cl', SIDEFORCE='csf', MOMENT_X='cmx', MOMENT_Y='cmy',
              MOMENT_Z='cmz', FORCE_X='cfx', FORCE_Y='cfy', FORCE_Z='cfz', EFFICIENCY='eff',
              INVERSE_DESIGN_PRESSURE='invpress', EQUIVALENT_AREA='ea', NEARFIELD_PRESSURE='nfp')
METHODS = {'config_DOT.cfg':'CONTINUOUS_ADJOINT', 'config_DOT_AD.cfg':'DISCRETE_ADJOINT'}


class Profile(dict):
    def __init__(self, metadata, rows):
        self.metadata = metadata
        label = f"{metadata['objective']}_{metadata['side'].upper()}_GRADIENT"
        self.metadata['y'] = label
        keys = ['BUMP_XK', label, 'VARIABLE', 'FINDIFF_STEP', 'DV_SCALE']
        super().__init__((k, np.asarray(v, dtype=float)) for k, v in zip(keys, zip(*sorted(rows)), strict=True))


def _settings(lines):
    # Parse only literal records from the projection job. Never follow paths in a config.
    keys = {'DV_KIND','DV_MARKER','DV_PARAM','DV_VALUE','DEFINITION_DV','OBJECTIVE_FUNCTION',
            'GRAD_OBJFUNC_FILENAME','MATH_PROBLEM','GRADIENT_METHOD'}
    case = Case.new()
    seen = set()
    for line in lines:
        name, sep, raw = line.partition('%')[0].partition('=')
        key = name.strip().upper()
        if sep and key in keys:
            if key in seen:
                raise ValueError(f'Repeated {key}.')
            case.set_raw(key, raw.strip())
            seen.add(key)
    if seen != keys:
        raise ValueError('Missing projection settings.')
    return {key:case.get(key).value for key in keys}


def projection(root, relative, *, snapshot=False):
    path = root / relative
    if not path.is_relative_to(root) or path.resolve()!=path or not path.is_file():
        raise ValueError('Expected a local projection table.')
    configs = [path.parent/name for name in METHODS if (path.parent/name).exists()]
    if len(configs)!=1 or not configs[0].is_file() or configs[0].is_symlink():
        raise ValueError('Expected one local gradient projection configuration.')
    config = configs[0]
    text = None
    if snapshot:
        with config.open('rb') as stream:
            payload = stream.read(1024 * 1024 + 1)
        if len(payload) > 1024 * 1024:
            raise ValueError('Oversized projection configuration.')
        text = payload.decode('utf-8-sig')
        settings = _settings(text.splitlines())
    else:
        with config.open(encoding='utf-8-sig') as stream:
            settings = _settings(stream)
    method = METHODS[config.name]
    if method!=settings['MATH_PROBLEM'] or method!=settings['GRADIENT_METHOD']:
        raise ValueError('Inconsistent adjoint method.')
    objective, = settings['OBJECTIVE_FUNCTION']
    source = Path(settings['GRAD_OBJFUNC_FILENAME'])
    if (source.name!=str(source) or path.name!=f'{source.stem}_{SUFFIX[objective]}.csv'
            or path.parent.name!='ADJOINT_'+objective):
        raise ValueError('Inconsistent objective or projection filename.')
    return path, config, settings, method, objective, text


def _profiles(root, relative):
    path, config, settings, method, objective, _ = projection(root, relative)
    marker, = settings['DV_MARKER']
    data = columns(path)
    if set(data)!={'VARIABLE','GRADIENT','FINDIFF_STEP'} or not all(np.isfinite(v).all() for v in data.values()):
        raise ValueError('Expected finite gradient projection rows.')
    ids = data['VARIABLE']
    defs = settings['DEFINITION_DV']
    if not defs or not np.array_equal(np.sort(ids), np.arange(len(defs))):
        raise ValueError('Expected exactly one row per zero-based design variable.')
    sides = {'Lower':[], 'Upper':[]}
    positions = set()
    by_id = np.argsort(ids)
    for i,(kind,params,dv,delta) in enumerate(zip(settings['DV_KIND'],settings['DV_PARAM'],defs,
                                                settings['DV_VALUE'],strict=True)):
        if kind!='HICKS_HENNE' or dv.kind!=kind or tuple(dv.markers)!=(marker,):
            raise ValueError('Expected scalar Hicks–Henne variables on one boundary.')
        side,xk = map(float, params)
        if (side not in (0,1) or not 0<xk<1 or tuple(map(float,dv.params))!=(side,xk)
                or (side,xk) in positions):
            raise ValueError('Ambiguous or inconsistent bump coordinates.')
        positions.add((side,xk))
        idx = by_id[i]
        step = float(data['FINDIFF_STEP'][idx])
        scale = float(dv.scale)
        if (not math.isfinite(scale) or not math.isfinite(float(delta)) or not step*scale
                or not math.isclose(step*scale,float(delta),rel_tol=1e-9)):
            raise ValueError('The projection step conflicts with the design variable scale.')
        sides['Upper' if side else 'Lower'].append((xk,data['GRADIENT'][idx],i,step,scale))
    result = {}
    for side, rows in sides.items():
        if rows:
            title = f'{PREFIX}{relative} · {side}'
            metadata = dict(source=relative, config=config.relative_to(root).as_posix(),
                            marker=marker, objective=objective, method=method, side=side,
                            x='BUMP_XK', x_parameter='DV_PARAM[1]', variable_base=0,
                            gradient='Raw gradient projection, before optimizer scaling')
            result[title] = Profile(metadata,rows)
    return result


def views(root, names):
    folder = Path(root).resolve()
    result = {}
    for name in names:
        if not Path(name).parent.name.startswith('ADJOINT_'):
            continue
        if not any(name.endswith('_'+suffix+'.csv') for suffix in SUFFIX.values()):
            continue
        try:
            result.update(_profiles(folder,name))
        except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError):
            # Unmatched, incomplete and mixed projections remain accessible as raw CSVs.
            continue
    return result


def read(root, title):
    relative, _, side = title[len(PREFIX):].rpartition(' · ')
    candidate = Path(relative)
    if (side in ('Lower','Upper') and relative.endswith('.csv') and not candidate.anchor
            and '..' not in candidate.parts and candidate.as_posix()==relative):
        data = views(root,[relative]).get(title)
        if data is not None:
            return data
    raise ValueError('The Hicks–Henne profile no longer matches the projection records. Refresh the run tables.')
