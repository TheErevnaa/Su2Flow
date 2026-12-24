"""Optional FFD identities for raw SU2_DOT rows, independent of mesh availability."""
import math
from pathlib import Path

import numpy as np

from . import design_values, hicks_gradients


class Projection(dict):
    def __init__(self, data, components, system):
        super().__init__(data)
        self.ffd_components = components
        self.coordinate_system = system


def _plain(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return str(value)


def _match(root, name, data):
    root = Path(root).resolve()
    _, config, cfg, _, _, text = hicks_gradients.projection(root, name, snapshot=True)
    if not any(k in design_values._CONTROLS for k in cfg['DV_KIND']):
        return data
    definition, steps = design_values.parse_settings(text)
    # DOT writes perturbations in DV_VALUE. Only the definition is shared
    # with the design, whose DV_VALUE records actual optimizer coordinates.
    saved = config.parent.parent / 'config_DSN.cfg'
    if saved.is_relative_to(root) and (saved.is_symlink() or saved.exists()):
        path = design_values._file(root, saved.relative_to(root))
        if design_values._settings(path)[0] != definition:
            return data
    labels = definition[0]
    ids = data['VARIABLE']
    if not np.array_equal(np.sort(ids), np.arange(len(labels))):
        return data
    if not all(np.isfinite(v).all() and len(v) == len(ids) for v in data.values()):
        return data
    components = []
    for number, step in zip(ids, data['FINDIFF_STEP'], strict=True):
        variable = int(number)
        index, kind, component, axis = labels[variable]
        dv = cfg['DEFINITION_DV'][index-1]
        scale = float(dv.scale)
        if (tuple(dv.markers) != tuple(cfg['DV_MARKER']) or not step or not scale
                or not math.isclose(float(step) * scale, steps[variable], rel_tol=1e-9)):
            return data
        if kind not in design_values._CONTROLS:
            # One value per variable. Its parameters must match the definition.
            params = [_plain(v) for v in dv.params]
            if [_plain(v) for v in cfg['DV_PARAM'][index-1]] != params:
                return data
            components.append(dict(variable=variable, design_variable=index, kind=kind,
                                   component=None, axis=None, box=None, indices=[], direction=[],
                                   parameters=params, scale=scale, label=f'DV {index} · {kind}'))
            continue
        dimension = 2 if kind.endswith('_2D') else 3
        indices = [int(float(v)) for v in dv.params[1:1+dimension]]
        direction = [float(v) for v in dv.params[1+dimension:]]
        if min(indices) < 0:
            return data
        suffix = (axis or f'Component {component}') if component else 'amplitude'
        components.append(dict(variable=variable, design_variable=index, kind=kind,
                               component=component, axis=axis, box=dv.params[0],
                               indices=indices, direction=direction, scale=scale,
                               label=f'DV {index} · {suffix}'))
    return Projection(data, components, definition[-1])


def annotate(root, name, data):
    if (set(data) != {'VARIABLE', 'GRADIENT', 'FINDIFF_STEP'}
            or not Path(name).parent.name.startswith('ADJOINT_')):
        return data
    try:
        return _match(root, name, data)
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError, RuntimeError):
        # An incomplete projection must not prevent inspecting its original CSV.
        return data


def preview_fields(data):
    """Return only the signed projection groups present in a verified table."""
    entries=getattr(data,'ffd_components',None)
    if not entries or data.coordinate_system!='CARTESIAN':
        return ()
    kinds={e['kind'] for e in entries}
    if len(kinds)!=1:
        return ()
    axes='XY' if kinds=={'FFD_CONTROL_POINT_2D'} else 'XYZ'
    available={e['axis'] for e in entries}
    if available=={None}:
        return ('GRADIENT',)
    fields=tuple('GRADIENT_'+a for a in axes)
    return fields+('GRADIENT_AMPLITUDE',) if None in available else fields
