"""SU2 8.6.0 P1 model checks shared by the desktop and package preflight."""
import math
from .boundary_names import label
from .operating import energy

SOLVERS=('INC_EULER','INC_NAVIER_STOKES','INC_RANS')
COEFFS=('ABSORPTION_COEFF','SCATTERING_COEFF','CFL_NUMBER_RAD')
EMISSION='MARKER_EMISSIVITY'


def markers(case,plain=False):
    """{boundary: type}. The API keeps the short names, the window takes the names of its boundary list."""
    names={}
    for key in ('ISOTHERMAL','HEATFLUX','FAR','INLET','OUTLET','EULER','FLUID_INTERFACE'):
        for entry in case.get('MARKER_'+key).value or ():
            name=getattr(entry,'marker',entry)
            names[str(name)]=label('MARKER_'+key) if plain else key.replace('_',' ').title()
    return names


def check_number(key,value):
    try:
        v=float(value)
    except (TypeError,ValueError):
        raise ValueError(f'{key} requires one number.') from None
    if not math.isfinite(v):
        raise ValueError(f'{key} requires a finite number.')
    # SU2 replaces a negative absorption with its floor (CRadSolver.cpp 42). value_ranges holds the other limits.
    if key=='ABSORPTION_COEFF' and v<0:
        raise ValueError(f'{key} requires a finite nonnegative number.')
    return v


def audit(case,scope='master'):
    def get(k):
        return case.get(k,scope).value
    from .heat_source import audit as heat_audit
    errors,notes=heat_audit(case,scope)
    if get('RADIATION_MODEL')!='P1':
        return errors,notes
    if get('SOLVER') not in SOLVERS:
        errors.append('RADIATION_MODEL P1 requires an incompressible flow solver.')
    elif not energy(case,scope)[0]:
        notes.append('Energy is off. Enable energy for temperature coupling to P1.')
    for key in COEFFS:
        try:
            v=check_number(key,get(key))
            if key=='ABSORPTION_COEFF' and v<.01:
                notes.append('The solver floors absorption at 0.01 in CRadSolver and 0.001 in radiation numerics.')
        except ValueError as exc:
            errors.append(str(exc))
    seen=set()
    for row in get(EMISSION) or ():
        if row.marker in seen:
            errors.append(f'Duplicate emissivity for {row.marker}. The solver uses the first entry.')
        seen.add(row.marker)
        try:
            check_number(EMISSION,row.values[0])
        except ValueError as exc:
            errors.append(f'{row.marker} / {exc}')
    return errors,notes
