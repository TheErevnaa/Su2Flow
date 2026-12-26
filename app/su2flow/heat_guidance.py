"""Help for coupled heat transfer and heat conduction. SU2 8.6.0 only.

CInterpolator::CheckZonesInterface (CInterpolator.cpp) and CDriver::InitializeInterface (CDriver.cpp 2428)
look for common surfaces in MARKER_ZONE_INTERFACE only. CHeatSolver.cpp 86-100 starts from FREESTREAM_TEMPERATURE.
"""
NAMES={'MARKER_CHT_INTERFACE':'Coupled Wall (conjugate heat transfer)','MARKER_FLUID_INTERFACE':'Fluid Interface'}


def guidance(case,scope,key):
    if key=='MARKER_ZONE_INTERFACE':
        return '\nThe solver connects two zones only at the pairs in this list. List every heat transfer, fluid or structural pair here too.'
    if key in NAMES:
        return '\nThis list sets the condition on both boundaries. List the same pair under Zone Interface, or the solver transfers nothing.'
    if key=='FREESTREAM_TEMPERATURE' and case.get('SOLVER',scope).value=='HEAT_EQUATION':
        return '\nTemperature of the whole solid at the start of the run.'
    return ''


def titled(case,scope,key,label):
    """A solid has no freestream. CHeatSolver.cpp 86-100 starts the whole solid from this temperature."""
    if key=='FREESTREAM_TEMPERATURE' and case.get('SOLVER',scope).value=='HEAT_EQUATION':
        return 'Start Temperature'
    if key=='OUTPUT_WRT_FREQ' and case.get('TIME_DOMAIN',scope).value is True:     # SU2 counts time steps then
        return 'Write files every N time steps'
    return label


# SU2 declares these as lists for the species of a mixture (CFluidScalar.cpp). Other fluids read one value.
PER_SPECIES=('MU_CONSTANT','MU_REF','MU_T_REF','SUTHERLAND_CONSTANT','THERMAL_CONDUCTIVITY_CONSTANT',
             'PRANDTL_LAM','PRANDTL_TURB','SPECIFIC_HEAT_CP','MOLECULAR_WEIGHT')
FLOWS=('EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS')


def single(case,scope,key):
    """Why a list takes one entry only, or ''. CHeatSolver.cpp 106-107 reads the first entry of each list."""
    if key in ('MATERIAL_DENSITY','SPECIFIC_HEAT_CP','THERMAL_CONDUCTIVITY_CONSTANT') and (
            case.get('SOLVER',scope).value=='HEAT_EQUATION'):
        return 'Heat conduction uses one solid per zone and reads the first value only.'
    if key in PER_SPECIES and case.get('FLUID_MODEL',scope).value!='FLUID_MIXTURE' and (
            case.get('SOLVER',scope).value in FLOWS):
        return 'The solver reads one value here. Only a fluid mixture takes one for each species.'
    return ''


def _pairs(case,key):
    found={}
    for scope in case.scopes():
        for row in case.get(key,scope).value or ():
            ends=tuple(map(str,tuple(row)[:2])) if isinstance(row,(tuple,list)) else ()
            if len(ends)==2:
                found.setdefault(frozenset(ends),ends)
    return found


def open_end(case,marker,kind,partner=None,adds=False):
    """What the boundary window says when an interface is chosen for a marker that joins no zones yet."""
    if kind not in ('cht_interface','fluid_interface') or not case.zone_scopes():
        return []
    linked=_pairs(case,'MARKER_ZONE_INTERFACE')
    if adds and partner:                # the boundary window adds the pair by itself, see boundary_form.link
        return [] if frozenset((marker,partner)) in linked else [
            f'OK also adds {marker} and {partner} to Multizone Coupling, Zone Interface. The solver couples only the pairs of that list.']
    if any(marker in pair for pair in linked):
        return []
    return ['List this pair under Multizone Coupling, Zone Interface too. Without it the solver transfers nothing between the zones.']


def unlinked(case):
    """Coupled pairs that MARKER_ZONE_INTERFACE does not list."""
    if not case.zone_scopes():
        return []
    linked=_pairs(case,'MARKER_ZONE_INTERFACE')
    return [f'{key} / {a} and {b} are missing in MARKER_ZONE_INTERFACE, so the solver transfers nothing between them. '
            'Add the pair under Multizone Coupling, Zone Interface.'
            for key in NAMES for pair,(a,b) in _pairs(case,key).items() if pair not in linked]
