"""Finite-volume wall-function records shared with the boundary editor."""
import math

KEY='MARKER_WALL_FUNCTIONS'
STANDARD='STANDARD_WALL_FUNCTION'
OFF='NO_WALL_FUNCTION'
EQ='EQUILIBRIUM_WALL_MODEL'
LOG='LOGARITHMIC_WALL_MODEL'
FEM=(EQ,LOG)
MIXED='Mixed wall treatments. The solver uses a global wall-function switch in SA and SST. Review near-wall turbulence on the remaining walls.'


def choices(session,scope,held=()):
    """Use the pinned solver predicates without offering another row's saved method."""
    from core.su2model.navigation import offered_values
    values=offered_values(session.schema.get(KEY),session.case,scope,current=held,
                          definitions=session.nav.definitions)
    if STANDARD in values and STANDARD not in held and session.case.get('WALL_ROUGHNESS',scope).value:
        values.remove(STANDARD)
    return values


def reason(case,scope,method):
    if method==STANDARD:
        if case.get('WALL_ROUGHNESS',scope).value:
            return 'STANDARD_WALL_FUNCTION cannot be combined with WALL_ROUGHNESS in the solver.'
        return 'STANDARD_WALL_FUNCTION requires RANS or INC_RANS.'
    if method in FEM:
        return method+' requires FEM_LES or FEM_NAVIER_STOKES.'
    return method+' is unavailable in the solver.'


def check_methods(session,scope,methods):
    # A standalone syntax draft can precede solver selection.
    if session.case.get('SOLVER',scope).value in (None,'NONE'):
        return
    allowed=choices(session,scope)
    for index,method in enumerate(methods,1):
        if method and method not in allowed:
            error=ValueError(f'{KEY} row {index} / '+reason(session.case,scope,method))
            error.key,error.scope=KEY,scope
            raise error


class WallInputError(ValueError):
    def __init__(self,index,message):
        super().__init__(message)
        self.index=index


def fem_values(values,kind=None):
    # The logarithmic law reads the distance only (wall_model.cpp 324-331).
    if len(values)!=3:
        raise ValueError('Supply exchange distance, stretching factor and point count.')
    numbers=[]
    for index,label in enumerate(('Exchange distance','Stretching factor')):
        raw=values[index]
        try:
            if isinstance(raw,str) and ('_' in raw or not raw.isascii()):
                raise ValueError
            value=float(raw)
        except (TypeError,ValueError,OverflowError):
            raise WallInputError(index,label+' requires one number.') from None
        if not math.isfinite(value) or value<=0 and not (index and kind==LOG):
            raise WallInputError(index,label+' must be positive and finite.')
        numbers.append(value)
    distance,ratio=numbers
    count=values[2]
    text=str(int(count)) if isinstance(count,int) else str(count).strip()
    if not text.isascii() or not text.isdecimal() or len(text)>5:
        raise WallInputError(2,'Enter one whole number from 2 to 65534 for grid points.')
    n=int(text)
    if kind==LOG:
        if n>65535:
            raise WallInputError(2,'Use at most 65535 grid points.')
        return distance,ratio,n
    if not 2<=n<=65534:
        raise WallInputError(2,'Use 2 to 65534 grid points for the wall model.')
    if abs(math.log(ratio))*(n-1)>700:
        raise WallInputError(1,'Stretching and point count exceed the numerical range.')
    return distance,ratio,n


FIELDS={'WALLMODEL_KAPPA':'Von Kármán constant','WALLMODEL_B':'Additive constant B',
        'WALLMODEL_MINYPLUS':'Minimum y+','WALLMODEL_MAXITER':'Maximum iterations',
        'WALLMODEL_RELFAC':'Relaxation factor'}


def markers(case,scope='master'):
    names={}
    for key in ('MARKER_HEATFLUX','MARKER_ISOTHERMAL','MARKER_HEATTRANSFER'):
        for row in case.get(key,scope).value or ():
            names[row.marker]=key
    return names


def parse(key,value):
    label=FIELDS[key]
    if key=='WALLMODEL_MAXITER':
        text=str(int(value)) if isinstance(value,int) else str(value).strip()
        if not text.isascii() or not text.isdecimal() or len(text)>5 or int(text)>65535:
            raise ValueError('Maximum iterations must be an integer from 0 to 65535.')
        return int(text)
    try:
        v=float(value)
    except (TypeError,ValueError):
        raise ValueError(label+' needs one number.') from None
    if not math.isfinite(v):
        raise ValueError(label+' must be finite.')
    return v                                      # value_ranges holds the limits of these constants


def audit(case,scope='master'):
    rows=case.get(KEY,scope).value or ()
    errors,notes=[],[]
    names=set()
    standard=set()
    solver=case.get('SOLVER',scope).value
    for row in rows:
        if row.kind in FEM:
            if solver not in ('FEM_LES','FEM_NAVIER_STOKES'):
                errors.append(f'{row.marker} / {row.kind} requires a viscous FEM solver. Use Standard for RANS.')
            if markers(case,scope).get(row.marker) not in ('MARKER_HEATFLUX','MARKER_ISOTHERMAL'):
                errors.append(f'{row.marker} / FEM wall models require a heat-flux or isothermal wall.')
            try:
                fem_values(row.values,row.kind)
            except ValueError as exc:
                errors.append(f'{row.marker} / {exc}')
            if row.kind==EQ:
                notes.append('Equilibrium wall modeling requires a direct SU2 build with LAPACK or MKL.')
            else:
                notes.append('The logarithmic wall law uses only exchange distance. The solver requires all three inputs.')
        if row.marker in names:
            errors.append('Duplicate wall treatment for '+row.marker+'. Review '+KEY+'.')
        names.add(row.marker)
        if row.kind==STANDARD:
            standard.add(row.marker)
    if standard:
        for key in FIELDS:
            try:
                parse(key,case.get(key,scope).value)
            except ValueError as exc:
                errors.append(key+' / '+str(exc))
        walls=set(markers(case,scope))
        if walls-standard:
            notes.append(MIXED)
        if standard-walls:
            notes.append('Check the viscous boundary assignment for '+', '.join(sorted(standard-walls))+'.')
    return errors,notes

