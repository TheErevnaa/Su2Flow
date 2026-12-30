"""Which settings have their box in the column of a page, and which ones are in "More settings". No Qt."""
from .native_pages import PAGES

COMPRESSIBLE = ('EULER', 'NAVIER_STOKES', 'RANS')
NEMO = ('NEMO_EULER', 'NEMO_NAVIER_STOKES')
DG = ('FEM_EULER', 'FEM_NAVIER_STOKES', 'FEM_RANS', 'FEM_LES')
INCOMPRESSIBLE = ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
INVISCID = ('EULER', 'NEMO_EULER', 'FEM_EULER')

# These pages are in every Outline, so a setting of another page can have its box there.
HOMES = ('run_conditions', 'reference_values', 'numerical_conditions', 'initialization', 'zone_conditions', 'dynamic_mesh')
HOME = {key: page for page in HOMES for _, keys in PAGES[page] for key in keys}


def calculated(case, scope):
    """Free-stream and reference values that SU2 8.6.0 calculates itself or never reads in this case."""
    def get(key):
        return case.get(key, scope).value
    solver, found = get('SOLVER'), {'FREESTREAM_VELOCITY'}      # from Mach number and angles, or the initial velocity
    if solver in COMPRESSIBLE+DG+NEMO:
        by_density = get('FREESTREAM_OPTION') == 'DENSITY_FS' and solver not in NEMO
        found.add('FREESTREAM_TEMPERATURE' if by_density else 'FREESTREAM_DENSITY')
        if solver not in INVISCID+NEMO and get('INIT_OPTION') == 'REYNOLDS':
            found.add('FREESTREAM_PRESSURE')
    if get('INC_NONDIM') != 'REFERENCE_VALUES':
        found.update(('INC_DENSITY_REF', 'INC_VELOCITY_REF', 'INC_TEMPERATURE_REF'))
    if solver in ('RANS', 'INC_RANS', 'FEM_RANS') and get('KIND_TURB_MODEL') == 'SA':   # starts from the viscosity ratio alone
        found.add('FREESTREAM_TURB2LAMVISCRATIO')
        if get('KIND_TRANS_MODEL') == 'NONE' and 'BCM' not in (get('SA_OPTIONS') or ()):
            found.add('FREESTREAM_TURBULENCEINTENSITY')         # both transition models of SA read it
    return found


def in_column(document, scope, places, page=None):
    """The settings with a box in the column of ``page``, or of one of the pages of HOMES."""
    from .desktop_native import sections
    from .far_field import elsewhere
    found = set(elsewhere(document, scope))         # a line with a link stands there
    for ident in {*HOMES, *([page] if page in PAGES else ())}:
        found.update(key for _, rows in sections(document, places, scope, PAGES[ident]) for key, _ in rows)
    return found
