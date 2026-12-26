"""Plain names of the design targets and variables of the Optimization section.

The history names come from the output classes of SU2 8.6.0, the geometry names from SU2_GEO.cpp and SU2_PY/SU2/io/tools.py.
The saved record, the API and the configuration keep the SU2 name.
"""
import re

from . import plain_names

HISTORY = {
    'ADJOINT_SOLEXTRA': 'Adjoint of the extra solution', 'AVG_DENSITY': 'Average density', 'AVG_ENTHALPY': 'Average enthalpy',
    'AVG_NORMALVEL': 'Average normal velocity', 'COMBO': 'Combined objective', 'DELTA_CL': 'Difference from the target lift',
    'SENS_AOA': 'Sensitivity to the angle of attack', 'SENS_GEO': 'Geometric sensitivity', 'SENS_MACH': 'Sensitivity to the Mach number',
    'SENS_PRESS': 'Sensitivity to the far-field pressure', 'SENS_PRESS_OUT': 'Sensitivity to the outlet pressure',
    'SENS_TEMP': 'Sensitivity to the far-field temperature', 'SENS_VEL_IN': 'Sensitivity to the inlet velocity',
    'SURFACE_TOTAL_TEMPERATURE': 'Average total temperature',
}
# SU2_PY writes these for the options that SU2_CFD and SU2_DEF call ELECTRIC_FIELD and so on.
OPTIMIZER_KINDS = {'DV_EFIELD': 'ELECTRIC_FIELD', 'DV_YOUNG': 'YOUNG_MODULUS', 'DV_POISSON': 'POISSON_RATIO',
                   'DV_RHO': 'STRUCTURAL_DENSITY', 'DV_RHO_DL': 'DEAD_WEIGHT'}
MEASURES = {
    'AREA': 'area', 'VOLUME': 'volume', 'WETTED_AREA': 'wetted area', 'THICKNESS': 'thickness', 'CHORD': 'chord',
    'LE_RADIUS': 'leading edge radius', 'TOC': 'thickness to chord', 'ALPHA': 'angle of attack', 'TWIST': 'twist',
    'CURVATURE': 'curvature', 'DIHEDRAL': 'dihedral', 'LENGTH': 'length', 'WIDTH': 'width', 'HEIGHT': 'height',
    'WATERLINE_WIDTH': 'waterline width', 'OBJFUN_MIN_TOC': 'minimum thickness to chord, distance from 0.07',
}
_PART = re.compile(r'(AIRFOIL|FUSELAGE|WING|NACELLE|STATION)(\d*)_(MIN_|MAX_)?(\w+)')


def _lower(text):
    return text[:1].lower()+text[1:]


def target(name):
    """The plain name of an objective or a constraint, or the SU2 name itself."""
    known = plain_names.NAMES['OBJECTIVE_FUNCTION'].get(name) or HISTORY.get(name)
    if known:
        return known
    if name.startswith('MULTIPOINT_'):
        inner = target(name[11:])
        return 'Multipoint, '+_lower(inner) if inner != name[11:] else name
    if name.startswith('D_'):
        inner, _, alpha = name[2:].partition('_D_')
        text = target(inner)
        if text == inner or alpha not in ('', 'ALPHA'):
            return name
        return 'Derivative of '+_lower(text)+(' with the angle of attack' if alpha else '')
    found = _PART.fullmatch(name)
    if found and found[4] in MEASURES:
        size = {'MIN_': 'minimum ', 'MAX_': 'maximum '}.get(found[3], '')
        return f'{found[1].capitalize()}{" "+found[2] if found[2] else ""}, {size}{MEASURES[found[4]]}'
    return name


def of(kind, options):
    """SU2 name -> plain name for these options of a record of the Optimization section."""
    if kind == 'DesignVariable':
        known = plain_names.NAMES['DV_KIND']
        rows = {o: known.get(OPTIMIZER_KINDS.get(o, o)) for o in options}
    else:
        rows = {o: target(o) for o in options}
    return {o: text for o, text in rows.items() if text and text != o}


def shown(kind, option):
    return of(kind, (option,)).get(option, option)
