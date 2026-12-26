"""Operating state and source-term checks for SU2 8.6.0 finite-volume flow."""
import math

FLOW={'EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS'}
VARIABLE=('INC_IDEAL_GAS','INC_IDEAL_GAS_POLY','FLUID_MIXTURE','FLUID_FLAMELET','FLUID_CANTERA')
INC=('INC_EULER','INC_NAVIER_STOKES','INC_RANS')
TABULATED='The solver reads density from the flamelet table and ignores INIT_OPTION_INC.'


def unavailable(case,scope,key):
    """Runtime restrictions in CConfig beyond the generator's option predicates."""
    if key not in ('INC_DENSITY_MODEL','FLUID_MODEL','INIT_OPTION_INC'):
        from .setting_support import unavailable as unsupported
        return unsupported(case,scope,key)
    solver=case.get('SOLVER',scope).value
    if solver not in INC:
        return {}
    density=case.get('INC_DENSITY_MODEL',scope).value
    if key=='INC_DENSITY_MODEL' and solver=='INC_EULER':
        return {v:'INC_EULER requires constant density.' for v in ('BOUSSINESQ','VARIABLE','FLAMELET')}
    if key=='FLUID_MODEL' and density=='VARIABLE':
        return {'CONSTANT_DENSITY':'Variable density requires a compatible variable-density fluid.'}
    if key=='INIT_OPTION_INC' and density in ('CONSTANT','BOUSSINESQ'):
        return {'OPERATING_PRESSURE':'Constant and Boussinesq models require DENSITY_INIT.'}
    return {}


def restrict(case,active):
    """Keep shared master inputs if any inheriting zone uses them."""
    fields={'INC_DENSITY_INIT','THERMODYNAMIC_PRESSURE','INIT_OPTION_INC'}
    selected={}
    for scope,keys in active.items():
        selected[scope]=fields.intersection(keys)
        if case.get('SOLVER',scope).value not in INC:
            continue
        density=case.get('INC_DENSITY_MODEL',scope).value
        if density in ('CONSTANT','BOUSSINESQ'):
            selected[scope].discard('THERMODYNAMIC_PRESSURE')
        elif density=='FLAMELET':
            selected[scope].difference_update(('INIT_OPTION_INC','INC_DENSITY_INIT'))
        elif density=='VARIABLE' and initialization(case,scope)=='OPERATING_PRESSURE':
            selected[scope].discard('INC_DENSITY_INIT')
    for zone in case.zone_scopes():
        selected['master'].update(selected[zone].difference(case.keys(zone)))
    for scope,keys in active.items():
        keys.difference_update(fields-selected[scope])


def energy(case,scope='master'):
    """Return effective energy and the reason for a fixed setting, if any."""
    def get(key):
        return case.get(key,scope).value
    solver=get('SOLVER')
    if solver not in FLOW:
        if solver=='MULTIPHYSICS':
            return None,'Each zone has its own energy setting. Choose the zone under More settings on the Models page.'
        if solver=='HEAT_EQUATION':
            return None,'Heat conduction always solves for the temperature.'
        if solver in (None,'NONE'):
            return None,'Choose the Flow Type on the General page first.'
        return None,'Choose a flow solver on the General page to set the energy equation.'
    if not solver.startswith('INC_'):
        return True,'Compressible flow always includes the energy equation.'
    if solver=='INC_EULER':
        return False,'Incompressible Euler requires constant density and no energy equation.'
    density=get('INC_DENSITY_MODEL')
    scalar=get('KIND_SCALAR_MODEL')
    if density=='BOUSSINESQ':
        return True,'Boussinesq requires the energy equation.'
    if scalar=='FLAMELET':
        return False,'The flamelet model obtains temperature from its lookup table.'
    if density!='CONSTANT' and scalar=='NONE':
        return True,'The solver enables energy for this density model.'
    return bool(get('INC_ENERGY_EQUATION')),''


def initialization(case,scope='master'):
    # CConfig resolves this default after deciding the effective fluid model.
    if case.is_set('INIT_OPTION_INC',scope):
        return case.get('INIT_OPTION_INC',scope).value
    fluid=case.get('FLUID_MODEL',scope).value
    if (case.get('INC_DENSITY_MODEL',scope).value not in ('CONSTANT','BOUSSINESQ')
            and fluid in ('FLUID_MIXTURE','FLUID_FLAMELET')):
        return 'OPERATING_PRESSURE'
    return 'DENSITY_INIT'


def audit(case,scope='master'):
    def get(key):
        return case.get(key,scope).value
    errors,warnings=[],[]
    solver=get('SOLVER')
    if solver not in FLOW:
        return errors,warnings
    inc=solver.startswith('INC_')
    gravity=get('GRAVITY_FORCE')
    body=get('BODY_FORCE')
    density=get('INC_DENSITY_MODEL') if inc else None
    def positive(key):
        value=get(key)
        if value is not None and (not math.isfinite(float(value)) or float(value)<=0):
            errors.append(f'{key} must be positive for the selected initialization.')
    if inc:
        init=initialization(case,scope)
        if gravity:
            warnings.append('GRAVITY_FORCE does not supply the incompressible gravity source. '
                            'Review BODY_FORCE or the Boussinesq density model.')
        enabled,reason=energy(case,scope)
        if solver=='INC_EULER' and (get('INC_ENERGY_EQUATION') or density!='CONSTANT'):
            errors.append('INC_EULER requires INC_ENERGY_EQUATION= NO and INC_DENSITY_MODEL= CONSTANT.')
        elif reason and case.is_set('INC_ENERGY_EQUATION',scope) and enabled!=get('INC_ENERGY_EQUATION'):
            warnings.append('The solver overrides INC_ENERGY_EQUATION. '+reason)
        if density=='VARIABLE' and init=='OPERATING_PRESSURE':
            positive('THERMODYNAMIC_PRESSURE')
        elif density=='FLAMELET':
            if case.is_set('INIT_OPTION_INC',scope):
                warnings.append(TABULATED)
        else:
            positive('INC_DENSITY_INIT')
            if density=='VARIABLE' and get('FLUID_MODEL') in (
                    'INC_IDEAL_GAS','INC_IDEAL_GAS_POLY','FLUID_MIXTURE','FLUID_FLAMELET'):
                pressure=get('THERMODYNAMIC_PRESSURE')
                if pressure==0:
                    errors.append('Set THERMODYNAMIC_PRESSURE above zero or unset it. '
                                  'The solver divides by the auxiliary density before rescaling to INC_DENSITY_INIT.')
                elif pressure is not None and pressure<0:
                    warnings.append('Use a positive THERMODYNAMIC_PRESSURE for the initial fluid state.')
                elif case.is_set('THERMODYNAMIC_PRESSURE',scope):
                    warnings.append('The solver rescales THERMODYNAMIC_PRESSURE to match INC_DENSITY_INIT.')
            elif case.is_set('THERMODYNAMIC_PRESSURE',scope):
                warnings.append('THERMODYNAMIC_PRESSURE is not the selected initialization input. '
                                'Review INC_DENSITY_MODEL and INIT_OPTION_INC.')
    else:
        if solver=='EULER' or get('INIT_OPTION')=='TD_CONDITIONS' or get('FREESTREAM_OPTION')=='DENSITY_FS':
            positive('FREESTREAM_PRESSURE')
        if solver!='EULER' and get('INIT_OPTION')=='REYNOLDS' and case.is_set('FREESTREAM_PRESSURE',scope):
            warnings.append('The solver recalculates FREESTREAM_PRESSURE for viscous Reynolds initialization.')
    if body and not case.is_set('BODY_FORCE_VECTOR',scope):
        warnings.append('BODY_FORCE uses a zero vector by default. Enter the three acceleration components.')
    # CDriver::InitializeNumerics uses one first-source slot. Never imply
    # that separate residual paths supply independent additive sources.
    sources=[key for key,on in (('BODY_FORCE',body),('GRAVITY_FORCE',gravity and not inc),
             ('BOUSSINESQ',density=='BOUSSINESQ'),('AXISYMMETRIC',get('AXISYMMETRIC')),
             ('ROTATING_FRAME',get('GRID_MOVEMENT')=='ROTATING_FRAME'),
             ('KIND_STREAMWISE_PERIODIC',inc and get('KIND_STREAMWISE_PERIODIC') not in (None,'NONE'))) if on]
    if len(sources)>1 and (body or gravity or density=='BOUSSINESQ'):
        warnings.append('These settings share the first flow source term in the solver. '
                        'Review their interaction before running. ' + ', '.join(sources))
    return errors,warnings



def flow_type(case):
    """True for the compressible flow solvers of General, False for the incompressible ones, None for the others."""
    solver=case.get('SOLVER').value
    return None if solver not in FLOW else solver not in INC


START={'FLUID_MODEL':'CONSTANT_DENSITY','VISCOSITY_MODEL':'CONSTANT_VISCOSITY'}


def start_edits(case,solver):
    """The rows that go into the same edit as a change of the solver of a case that was never saved.

    SU2 stops with its own default viscosity model at constant density (CConfig.cpp 5531-5533) and turns the fluid
    model into CONSTANT_DENSITY itself (5490-5493). An opened case and a value that is there already stay as they are."""
    if case.path is not None:
        return []
    if solver in INC:
        if solver=='INC_EULER' and 'VISCOSITY_MODEL' in getattr(case,'su2flow_incompressible',()) \
                and case.is_set('VISCOSITY_MODEL') and not case.is_set('MU_CONSTANT'):
            return [dict(key='VISCOSITY_MODEL',unset=True)]     # written here for viscous flow, unused now
        if case.get('INC_DENSITY_MODEL').value not in ('CONSTANT','BOUSSINESQ'):
            return []
        return [dict(key=k,value=v,raw=True) for k,v in START.items()
                if not case.is_set(k) and not (k=='VISCOSITY_MODEL' and solver=='INC_EULER')]
    held=getattr(case,'su2flow_incompressible',())          # what this function wrote before
    if case.is_set('MU_CONSTANT'):                          # the user has used the constant viscosity
        held=[k for k in held if k!='VISCOSITY_MODEL']
    return [dict(key=k,unset=True) for k in held if case.is_set(k) and case.get(k).value==START[k]]


def note_start(case,rows):
    """Mark the start values on the case, so that a change to compressible flow can take them back."""
    held=set(getattr(case,'su2flow_incompressible',()))
    for row in rows:
        (held.discard if row.get('unset') else held.add)(row['key'])
    case.su2flow_incompressible=tuple(sorted(held))


# SU2 checks these together with the setting it names, for every solver (CConfig.cpp 5480-5486 and 5509-5513).
PARTNERS={'variable_density_fluid':('INC_DENSITY_MODEL',),'inc_euler_density':('INC_DENSITY_MODEL','INC_ENERGY_EQUATION')}


def _problems(case):
    """{(scope, key): codes} of the settings that SU2 refuses. A value that is only missing is none of them."""
    from .model import Session
    from .still_case import still
    found={}
    session=Session()
    session.replace(still(case))
    case=session.case
    for row in session.check_case():
        scope=row['scope'] if row['scope'] in case.scopes() else 'master'      # some rules name none, such as cross_key
        key=row['key']
        if row['severity']=='error' and key and session.schema.has(key) and \
                (case.is_set(key,scope) or row['code'] not in ('explicit_value_missing','value_range') and
                 not row['code'].endswith('_missing')):
            found.setdefault((scope,key),set()).add(row['code'])
    for scope in case.scopes():
        for key in case.keys(scope):
            if session.schema.has(key) and session.schema.get(key).type=='enum' and \
                    key in session.active[scope] and session.field(key,scope)['selection']['kind']=='retained':
                found.setdefault((scope,key),set()).add('retained')
    return found


def refused(before,after):
    """What the new solver refuses and the old one did not: (rows that settle it, settings to choose by hand).

    The rows are (scope, key, value, new value or '' for the SU2 default). Nothing is written here. Surfaces and
    schemes have no default that SU2 accepts, so they stay for the user."""
    from .model import Session
    old,held=_problems(before),_problems(after)
    new=[place for place,codes in held.items() if codes-old.get(place,set())]
    reset=[(scope,key) for scope,key in new if not key.startswith('MARKER_') and key not in ('SOLVER','CONV_NUM_METHOD_FLOW')]
    left,rows,tried=held,[],0
    for _ in range(2):
        for place,codes in left.items():
            reset+=[(place[0],key) for code in codes for key in PARTNERS.get(code,()) if place in new
                    and (place[0],key) not in reset and after.is_set(key,place[0])]
        if len(reset)==tried:                   # nothing more to try
            break
        tried=len(reset)
        rows=[]
        for scope,key in reset:
            # Written out, because SU2 takes no other fluid here and refuses its own default viscosity model.
            new_value=START.get(key,'') if after.get('SOLVER',scope).value in INC and \
                (key=='VISCOSITY_MODEL' or after.get('INC_DENSITY_MODEL',scope).value in ('CONSTANT','BOUSSINESQ')) else ''
            if new_value or after.is_set(key,scope):
                rows.append((scope,key,after.get(key,scope).raw if after.is_set(key,scope) else
                             str(after.get(key,scope).value),new_value))
        if rows:
            view=Session()
            view.replace(after)
            view.apply_fields(default_edits(rows))
            left=_problems(view.case)
    rows=[row for row in rows if row[:2] not in left]
    return rows,[(scope,key,after.get(key,scope).raw or '') for scope,key in new if (scope,key) in left]


def default_edits(rows):
    return [dict(scope=scope,key=key,value=value,raw=True) if value else dict(scope=scope,key=key,unset=True)
            for scope,key,_,value in rows]
