"""Limits of the unmodified SU2 8.6.0 shape driver that otherwise stop or distort a run.

References are to SU2_PY/SU2 and SU2_GEO in the 8.6.0 source. Text checks only.
Nothing here changes the case.
"""
import re

from .design_variables import param_count

# These kinds move the whole mesh, or change no shape at all, so they need no surface in DV_MARKER (CSurfaceMovement.cpp).
UNMARKED = frozenset(('NO_DEFORMATION', 'FFD_SETTING', 'ANGLE_OF_ATTACK', 'SCALE_GRID', 'TRANSLATE_GRID', 'ROTATE_GRID',
                      'DV_EFIELD', 'DV_YOUNG', 'DV_POISSON', 'DV_RHO', 'DV_RHO_DL', 'ELECTRIC_FIELD', 'YOUNG_MODULUS',
                      'POISSON_RATIO', 'STRUCTURAL_DENSITY', 'DEAD_WEIGHT'))
ADJOINTS = ('CONTINUOUS_ADJOINT', 'DISCRETE_ADJOINT')
UNCONSTRAINED = ('CG', 'BFGS', 'POWELL')
_STATION = re.compile(r'STATION(\d+)_(\w+)')
_BODIES = ('AIRFOIL', 'WING', 'FUSELAGE', 'NACELLE')
# SU2_GEO.cpp 623-690. Columns written per station for each 3D body.
_LIFTING = frozenset(('AREA', 'THICKNESS', 'CHORD', 'LE_RADIUS', 'TOC', 'TWIST'))
_FUSELAGE = frozenset(('AREA', 'LENGTH', 'WIDTH', 'WATERLINE_WIDTH', 'HEIGHT'))
# SU2/io/config.py 787-883 and SU2/eval/functions.py 460-494. One entry per point.
POINT_KEYS = (
    ('MULTIPOINT_WEIGHT', None),
    ('MULTIPOINT_MACH_NUMBER', 'MACH_NUMBER'),
    ('MULTIPOINT_AOA', 'AOA'),
    ('MULTIPOINT_SIDESLIP_ANGLE', 'SIDESLIP_ANGLE'),
    ('MULTIPOINT_TARGET_CL', 'TARGET_CL'),
    ('MULTIPOINT_REYNOLDS_NUMBER', 'REYNOLDS_NUMBER'),
    ('MULTIPOINT_FREESTREAM_TEMPERATURE', 'FREESTREAM_TEMPERATURE'),
    ('MULTIPOINT_FREESTREAM_PRESSURE', 'FREESTREAM_PRESSURE'),
    ('MULTIPOINT_OUTLET_VALUE', None),
    ('MULTIPOINT_MESH_FILENAME', 'MESH_FILENAME'),
)


def _list(case, key):
    value = case.get(key).value
    if value is None:
        return ()
    return tuple(value) if isinstance(value, (list, tuple)) else (value,)


def _scale(record):
    return 1.0 if record.scale is None else float(record.scale)


def _names(records):
    return list(dict.fromkeys(record.name for record in records))


def points(case):
    """The operating points the driver would run, or () without a multipoint setup."""
    if not any(case.is_set(key) for key, _ in POINT_KEYS):
        return []
    weights = _list(case, 'MULTIPOINT_WEIGHT') or (1.0,)
    rows = [dict(point=index, weight=float(weight)) for index, weight in enumerate(weights)]
    for key, base in POINT_KEYS[1:]:
        values = _list(case, key) if case.is_set(key) else ()
        for index, row in enumerate(rows):
            if values:
                value = values[index] if index < len(values) else None
            elif base and case.is_set(base):
                value = case.get(base).value
            else:
                continue
            row[key.removeprefix('MULTIPOINT_').lower()] = (
                value if value is None or isinstance(value, str) else float(value))
    return rows


def _check_points(case, objectives, constraints, gradient, data, errors, warnings):
    multi = set(data['multipoint'])
    aims = [name for name in objectives if name in multi]
    limits = [name for name in constraints if name in multi]
    if not aims and not limits:
        if case.is_set('MULTIPOINT_WEIGHT') and len(_list(case, 'MULTIPOINT_WEIGHT')) > 1:
            warnings.append('MULTIPOINT_WEIGHT is unused. Choose a MULTIPOINT objective or constraint '
                            'to run every operating point.')
        return
    count = len(_list(case, 'MULTIPOINT_WEIGHT')) or 1
    for key, _ in POINT_KEYS[1:]:
        have = len(_list(case, key)) if case.is_set(key) else 0
        if have and have != count:
            text = (f'{key} has {have} entries but MULTIPOINT_WEIGHT has {count}. '
                    'Enter one value per operating point.')
            # A longer list is cut silently, a shorter one raises an index error.
            (errors if have < count else warnings).append(text)
    if limits and not aims and count > 1:
        # SU2/io/tools.py 1110-1148 expands solution names for multipoint objectives only.
        errors.append(f"OPT_CONSTRAINT / {', '.join(limits)} needs a MULTIPOINT objective as well. "
                      'SU2 8.6.0 names the solution of each point only for multipoint objectives.')
    if 'MULTIPOINT_LIFT' in aims:
        # SU2/io/tools.py 424-445. Only LIFT itself is reversed.
        warnings.append('SU2 8.6.0 minimizes MULTIPOINT_LIFT. Use a negative scale to maximize lift.')
    if gradient == 'CONTINUOUS_ADJOINT':
        warnings.append('Multipoint gradients always use the discrete adjoint in SU2 8.6.0, '
                        'also when CONTINUOUS_ADJOINT is selected.')
    outlets = _list(case, 'MARKER_OUTLET')
    if len(outlets) > 1:
        warnings.append('Multipoint runs keep only the first MARKER_OUTLET boundary in SU2 8.6.0. '
                        f'{len(outlets) - 1} other outlet(s) lose their condition.')


def _check_geometry(case, constraints, gradient, data, errors):
    """SU2/eval/functions.py looks up the exact column that SU2_GEO writes."""
    names = [name for name in constraints if name in data['geometry']]
    if not names:
        return
    planar = [name for name in names if name.startswith('AIRFOIL_')]
    solid = [name for name in names if not name.startswith('AIRFOIL_')]
    if planar and solid:
        errors.append(f'OPT_CONSTRAINT / {planar[0]} exists for 2D meshes and {solid[0]} for 3D meshes. '
                      'SU2_GEO never writes both.')
    body = case.get('GEO_DESCRIPTION').value or 'WING'
    stations = len(_list(case, 'GEO_LOCATION_STATIONS'))
    for name in solid:
        match = _STATION.fullmatch(name)
        if match is None:
            owner = name.split('_', 1)[0]
            if owner in _BODIES and owner != body:
                errors.append(f'OPT_CONSTRAINT / {name} needs GEO_DESCRIPTION= {owner}. It is {body}.')
            continue
        number, quantity = int(match[1]), match[2]
        if quantity not in (_FUSELAGE if body == 'FUSELAGE' else _LIFTING):
            errors.append(f'OPT_CONSTRAINT / {name} is not written by SU2_GEO for GEO_DESCRIPTION= {body}.')
        if number < 1:
            errors.append(f'OPT_CONSTRAINT / {name} does not exist. SU2_GEO numbers stations from 1.')
        elif number > stations:
            errors.append(f'OPT_CONSTRAINT / {name} needs at least {number} GEO_LOCATION_STATIONS. '
                          f'{stations} set.')


def _check_variables(case, constraints, gradient, optimizer, data, errors, warnings):
    from core.su2model.codecs._dv import dv_value_count
    from core.su2model.objects._design_tables import CPP_KINDS
    markers = set(_list(case, 'DV_MARKER'))
    geometry = any(name in data['geometry'] for name in constraints)
    wide, subset = [], []
    rows = _list(case, 'DEFINITION_DV')
    if rows and not markers and (not case.is_set('DV_MARKER') or any(dv.kind not in UNMARKED for dv in rows)):
        # CConfig.cpp 6625-6631 moves DV_MARKER surfaces only. SU2/run/deform.py 108 stops without the line.
        errors.append('DV_MARKER / No surface is set. SU2 8.6.0 moves only the surfaces of DV_MARKER and does not use the '
                      'boundaries of DEFINITION_DV. Enter the surfaces to move in DV_MARKER.')
    unlisted = dict.fromkeys(name for dv in rows for name in dv.markers or () if markers and name not in markers)
    if unlisted:
        warnings.append(f"DEFINITION_DV names {', '.join(unlisted)}, but DV_MARKER does not. SU2 8.6.0 moves only "
                        'the surfaces of DV_MARKER. Add what should move.')
    for index, dv in enumerate(rows, 1):
        need = max(1, param_count(dv.kind))
        if len(dv.params or ()) > need and index < len(rows):
            # The driver writes these as DV_PARAM. COptionDVParam accepts extra values after the last variable only.
            errors.append(f'DEFINITION_DV row {index} has {len(dv.params)} parameters. {dv.kind} takes {need}, '
                          'so SU2_DEF stops.')
        if dv.kind not in CPP_KINDS:
            # SU2/io/tools.py 613-617 against Param_Map in option_structure.hpp.
            errors.append(f'DEFINITION_DV row {index}. The driver writes DV_KIND= {dv.kind}, '
                          'which SU2_DEF 8.6.0 does not recognize.')
        elif dv_value_count(dv.kind, dv.params or ()) > 1:
            wide.append(index)
        if dv.markers and markers and markers - set(dv.markers):
            subset.append(index)
        if optimizer in UNCONSTRAINED and dv.scale is not None and float(dv.scale) == 0:
            errors.append(f'DEFINITION_DV row {index} has zero scale. {optimizer} divides the initial '
                          'value by this scale.')
    if subset:
        # SU2/run/deform.py passes DV_MARKER. The marker list of each variable is not forwarded.
        warnings.append(f"DEFINITION_DV row {', '.join(map(str, subset))} names only some DV_MARKER surfaces. "
                        'SU2 8.6.0 applies every variable to all DV_MARKER surfaces.')
    if wide:
        rows = ', '.join(map(str, wide))
        hint = 'Enter a direction and use one variable per direction.'
        if geometry:
            # SU2/run/geometry.py 86-97 counts rows, unpack_dvs counts components.
            errors.append(f'DEFINITION_DV row {rows} has several components (zero direction). Geometry '
                          f'constraints accept one value per variable in SU2 8.6.0. {hint}')
        if optimizer in UNCONSTRAINED:
            # SU2/opt/scipy_tools.py 190, 282 and 361.
            errors.append(f'DEFINITION_DV row {rows} has several components (zero direction). '
                          f'{optimizer} accepts one value per variable in SU2 8.6.0. {hint}')


# SU2/io/config.py 410-423. The first DV_KIND decides whether the script removes the box name of each DV_PARAM record.
_NAMED = {'FFD_SETTING', 'FFD_ANGLE_OF_ATTACK', 'FFD_CONTROL_POINT', 'FFD_NACELLE', 'FFD_GULL', 'FFD_TWIST', 'FFD_ROTATION',
          'FFD_CAMBER', 'FFD_THICKNESS', 'FFD_CONTROL_POINT_2D', 'FFD_CAMBER_2D', 'FFD_THICKNESS_2D'}


def _check_solver_variables(case, errors):
    """The script also reads DV_KIND and DV_PARAM, although DEFINITION_DV holds the variables of the optimizer."""
    kinds = [str(kind) for kind in _list(case, 'DV_KIND')]
    if not kinds or kinds[0] in _NAMED or kinds[0] == 'NO_DEFORMATION':
        return
    names = [value for record in _list(case, 'DV_PARAM')
             for value in (record if isinstance(record, (tuple, list)) else [record])[:1] if isinstance(value, str)]
    if names:
        errors.append(f'DV_KIND= {kinds[0]} stops shape_optimization.py. The script of SU2 8.6.0 reads the box name '
                      f'{names[0]} in DV_PARAM as a number. Remove this solver design variable or choose another kind. '
                      'The optimizer uses DEFINITION_DV only.')


def _check_gradient(case, objectives, constraints, gradient, data, errors, warnings):
    if gradient == 'NONE':
        return
    records = list(case.get('OPT_OBJECTIVE').value or ())
    factor = float(case.get('OPT_GRADIENT_FACTOR').value)
    combined = str(case.get('OPT_COMBINE_OBJECTIVE').value).upper() in ('YES', 'TRUE')
    if gradient == 'FINDIFF':
        # SU2/eval/gradients.py 822-836 differentiates COEFFICIENT fields only.
        other = set(data['geometry']) | set(data['multipoint'])  # derivatives are reported by check_driver
        for name in dict.fromkeys(objectives + constraints):
            if name in other:
                errors.append(f'{name} has no FINDIFF gradient in SU2 8.6.0. Choose DISCRETE_ADJOINT or NONE.')
        if not case.is_set('TABULAR_FORMAT'):
            errors.append('Set TABULAR_FORMAT for FINDIFF. The driver stops when the line is absent.')
        if len(case.zone_scopes()) > 1:
            errors.append('FINDIFF cannot look up multizone gradients in SU2 8.6.0. '
                          'Choose DISCRETE_ADJOINT or NONE.')
    # SU2/eval/design.py. The value of a penalty omits the factor that its gradient includes.
    if factor != 1 and any(record.op for record in records):
        warnings.append(f'OPT_GRADIENT_FACTOR {factor:g} scales the gradient of a penalty objective but not '
                        'its value in SU2 8.6.0. Use 1 with penalty objectives.')
    # SU2/eval/design.py con_dceq and con_dcieq omit the constraint scale that con_ceq and con_cieq apply.
    scaled = [record.name for record in case.get('OPT_CONSTRAINT').value or ()
              if _scale(record) not in (0.0, 1.0)]
    if scaled:
        warnings.append(f"OPT_CONSTRAINT / {', '.join(scaled)}. SU2 8.6.0 applies the scale to the constraint "
                        'value but not to its gradient. Use a scale of 1.')
    if len(objectives) < 2:
        return
    if combined:
        names = [name for name in objectives if name in data['multipoint']]
        if names and gradient in ADJOINTS:
            errors.append(f"OPT_COMBINE_OBJECTIVE cannot include {', '.join(names)}. "
                          'SU2_CFD has no such objective function.')
    elif len(set(_list(case, 'MARKER_MONITORING'))) > 1:
        # SU2/eval/design.py 377-383 leaves the last objective marker selected.
        if gradient == 'FINDIFF':
            errors.append('FINDIFF reuses the first surface for every objective in SU2 8.6.0. '
                          'Choose DISCRETE_ADJOINT or NONE for objectives on different surfaces.')
        elif constraints:
            warnings.append('After separate objective gradients, SU2 8.6.0 computes constraint gradients on the '
                            'last monitored surface only. Review OPT_COMBINE_OBJECTIVE= YES.')


def _check_run(case, objectives, constraints, data, errors):
    if case.get('TIME_DOMAIN').value is True:
        # SU2/io/config.py 101-126 looks every name up in the solver history map.
        absent = set(data['geometry']) | set(data['stability']) | set(data['multipoint'])
        names = [name for name in dict.fromkeys(objectives + constraints) if name in absent]
        if names:
            errors.append(f"{', '.join(names)} cannot be used with TIME_DOMAIN= YES. "
                          'The driver finds no history field for it.')
    # SU2/io/tools.py 953-981.
    special = [key for key in ('EQUIV_AREA', 'INV_DESIGN_CP', 'INV_DESIGN_HEATFLUX')
               if case.get(key).value is True]
    if case.get('TIME_MARCHING').value not in (None, 'NO'):
        special.append('TIME_MARCHING')
    if len(special) > 1:
        errors.append(f"The shape driver cannot combine {' and '.join(special)}.")


def check_deformation(case, errors):
    """What SU2_DEF needs besides DV_KIND and DV_PARAM."""
    kinds = [str(kind) for kind in _list(case, 'DV_KIND')]
    if not kinds or kinds[0] == 'NO_DEFORMATION':
        return
    # CConfig.cpp 7175-7230 and CVolumetricMovement.cpp 1021-1106 read the value through a null pointer.
    free = ('NO_DEFORMATION', 'FFD_SETTING', 'SURFACE_FILE')
    whole = ('SCALE_GRID', 'TRANSLATE_GRID', 'ROTATE_GRID')
    needs = [kind for index, kind in enumerate(kinds) if kind not in free and (index == 0 or kind not in whole)]
    if needs and not case.is_set('DV_VALUE'):
        errors.append(f'DV_VALUE / No value is set for {needs[0]}. SU2_DEF 8.6.0 crashes without it. '
                      'Enter the amount of each design variable.')
    if kinds[0] not in UNMARKED and not _list(case, 'DV_MARKER'):
        errors.append(f'DV_MARKER / No surface is set for {kinds[0]}. SU2_DEF moves only the surfaces of DV_MARKER.')


def check(case, gradient, optimizer, data, errors, warnings):
    """Append the reasons the 8.6.0 driver would stop, and results it would distort."""
    objectives = _names(case.get('OPT_OBJECTIVE').value or ())
    records = case.get('OPT_CONSTRAINT').value or ()
    constraints = _names(records)
    for name in constraints:
        if sum(record.name == name for record in records) > 1:
            errors.append(f'OPT_CONSTRAINT / {name} appears more than once. SU2 8.6.0 keeps only the last '
                          'bound. Move the other bound to a penalty objective.')
        if name in data['stability']:
            # functions.py 436 and gradients.py 380 use optnames_aero, which io/tools.py 219 no longer defines.
            errors.append(f'OPT_CONSTRAINT / {name} cannot run. The stability evaluation of the '
                          'SU2 8.6.0 shape driver refers to a list that does not exist.')
    _check_points(case, objectives, constraints, gradient, data, errors, warnings)
    _check_geometry(case, constraints, gradient, data, errors)
    _check_variables(case, constraints, gradient, optimizer, data, errors, warnings)
    _check_solver_variables(case, errors)
    _check_gradient(case, objectives, constraints, gradient, data, errors, warnings)
    _check_run(case, objectives, constraints, data, errors)
    check_ffd(case, errors, warnings)


def check_ffd(case, errors, warnings):
    """Continuity and blending settings (CSurfaceMovement.cpp 1409-1520).

    config_rules_files reviews the boxes of the mesh. FFD_DEGREE describes the boxes only while
    DV_KIND= FFD_SETTING creates them.
    """
    from . import ffd_boxes
    order = _list(case, 'FFD_BSPLINE_ORDER')
    spline = case.get('FFD_BLENDING').value == 'BSPLINE_UNIFORM'
    if spline and any(float(value) < 1 or float(value) != int(value) for value in order):
        errors.append('FFD_BSPLINE_ORDER needs whole numbers of 1 or more.')
    if ffd_boxes.creates(case):
        for boxes in ffd_boxes.sources(case):
            if spline:
                warnings.extend(text for _, text in ffd_boxes.orders(
                    boxes, ffd_boxes.polar(case), [float(value) for value in order]))
            if case.get('FFD_CONTINUITY').value == '2ND_DERIVATIVE':
                warnings.extend(ffd_boxes.continuity(boxes))
    variables = [dv.kind for dv in _list(case, 'DEFINITION_DV')] + [str(k) for k in _list(case, 'DV_KIND')]
    if not any(kind.startswith('FFD_') and kind not in ('FFD_SETTING', 'FFD_ANGLE_OF_ATTACK')
               for kind in variables):
        return
    mode = case.get('FFD_CONTINUITY').value
    planes = {axis: _list(case, 'FFD_FIX_' + axis) for axis in 'IJK'}
    if mode == 'USER_INPUT':
        if not any(planes.values()):
            warnings.append('FFD_CONTINUITY= USER_INPUT without FFD_FIX_I, FFD_FIX_J or FFD_FIX_K fixes no plane.')
    elif any(planes.values()):
        used = ', '.join('FFD_FIX_' + axis for axis, value in planes.items() if value)
        warnings.append(f'{used} has no effect. SU2 reads it only with FFD_CONTINUITY= USER_INPUT.')
