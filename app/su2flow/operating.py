"""Operating state and source-term checks for SU2 8.6.0 finite-volume flow."""
import math

FLOW={'EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS'}
VARIABLE=('INC_IDEAL_GAS','INC_IDEAL_GAS_POLY','FLUID_MIXTURE','FLUID_FLAMELET','FLUID_CANTERA')
INC=('INC_EULER','INC_NAVIER_STOKES','INC_RANS')
TABULATED='SU2 reads density from the flamelet table and ignores INIT_OPTION_INC.'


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
            return None,'Each zone has its own energy setting. Choose the zone under SU2 settings on the Models page.'
        if solver=='HEAT_EQUATION':
            return None,'Heat conduction always solves for the temperature.'
        return None,'Choose a flow solver on the General page to set the energy equation.'
    if not solver.startswith('INC_'):
        return True,'Compressible flow includes the energy equation.'
    if solver=='INC_EULER':
        return False,'Incompressible Euler requires constant density and no energy equation.'
    density=get('INC_DENSITY_MODEL')
    scalar=get('KIND_SCALAR_MODEL')
    if density=='BOUSSINESQ':
        return True,'Boussinesq requires the energy equation.'
    if scalar=='FLAMELET':
        return False,'The flamelet model obtains temperature from its lookup table.'
    if density!='CONSTANT' and scalar=='NONE':
        return True,'SU2 enables energy for this density model.'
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
            warnings.append('SU2 overrides INC_ENERGY_EQUATION. '+reason)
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
                                  'SU2 divides by the auxiliary density before rescaling to INC_DENSITY_INIT.')
                elif pressure is not None and pressure<0:
                    warnings.append('Use a positive THERMODYNAMIC_PRESSURE for the initial fluid state.')
                elif case.is_set('THERMODYNAMIC_PRESSURE',scope):
                    warnings.append('SU2 rescales THERMODYNAMIC_PRESSURE to match INC_DENSITY_INIT.')
            elif case.is_set('THERMODYNAMIC_PRESSURE',scope):
                warnings.append('THERMODYNAMIC_PRESSURE is not the selected initialization input. '
                                'Review INC_DENSITY_MODEL and INIT_OPTION_INC.')
    else:
        if solver=='EULER' or get('INIT_OPTION')=='TD_CONDITIONS' or get('FREESTREAM_OPTION')=='DENSITY_FS':
            positive('FREESTREAM_PRESSURE')
        if solver!='EULER' and get('INIT_OPTION')=='REYNOLDS' and case.is_set('FREESTREAM_PRESSURE',scope):
            warnings.append('SU2 recalculates FREESTREAM_PRESSURE for viscous Reynolds initialization.')
    if body and not case.is_set('BODY_FORCE_VECTOR',scope):
        warnings.append('BODY_FORCE uses a zero vector by default. Enter the three acceleration components.')
    # CDriver::InitializeNumerics uses one first-source slot. Never imply
    # that separate residual paths supply independent additive sources.
    sources=[key for key,on in (('BODY_FORCE',body),('GRAVITY_FORCE',gravity and not inc),
             ('BOUSSINESQ',density=='BOUSSINESQ'),('AXISYMMETRIC',get('AXISYMMETRIC')),
             ('ROTATING_FRAME',get('GRID_MOVEMENT')=='ROTATING_FRAME'),
             ('KIND_STREAMWISE_PERIODIC',inc and get('KIND_STREAMWISE_PERIODIC') not in (None,'NONE'))) if on]
    if len(sources)>1 and (body or gravity or density=='BOUSSINESQ'):
        warnings.append('These settings share the first flow source term in SU2 8.6.0. '
                        'Review their interaction before running. ' + ', '.join(sources))
    return errors,warnings

