"""Help for coupled heat transfer and heat conduction. SU2 8.6.0 only.

CInterpolator::CheckZonesInterface (CInterpolator.cpp) and CDriver::InitializeInterface (CDriver.cpp 2428)
look for common surfaces in MARKER_ZONE_INTERFACE only. CHeatSolver.cpp 86-100 starts from FREESTREAM_TEMPERATURE.
"""
NAMES={'MARKER_CHT_INTERFACE':'CHT Interface','MARKER_FLUID_INTERFACE':'Fluid Interface'}


def guidance(case,scope,key):
    if key=='MARKER_ZONE_INTERFACE':
        return '\nSU2 connects two zones only at the pairs in this list. List every CHT, fluid or structural pair here too.'
    if key in NAMES:
        return '\nThis list sets the condition on both boundaries. List the same pair under Zone Interface, or SU2 transfers nothing.'
    if key=='FREESTREAM_TEMPERATURE' and case.get('SOLVER',scope).value=='HEAT_EQUATION':
        return '\nTemperature of the whole solid at the start of the run.'
    return ''


def titled(case,scope,key,label):
    """A solid has no freestream. CHeatSolver.cpp 86-100 starts the whole solid from this temperature."""
    if key=='FREESTREAM_TEMPERATURE' and case.get('SOLVER',scope).value=='HEAT_EQUATION':
        return 'Start Temperature'
    return label


def single(case,scope,key):
    """Why a list takes one entry only, or ''. CHeatSolver.cpp 106-107 reads the first entry of each list."""
    if key in ('MATERIAL_DENSITY','SPECIFIC_HEAT_CP','THERMAL_CONDUCTIVITY_CONSTANT') and (
            case.get('SOLVER',scope).value=='HEAT_EQUATION'):
        return 'SU2 heat conduction uses one solid per zone and reads the first value only.'
    return ''


def _pairs(case,key):
    found={}
    for scope in case.scopes():
        for row in case.get(key,scope).value or ():
            ends=tuple(map(str,tuple(row)[:2])) if isinstance(row,(tuple,list)) else ()
            if len(ends)==2:
                found.setdefault(frozenset(ends),ends)
    return found


def open_end(case,marker,kind):
    """What the boundary window says when an interface is chosen for a marker that joins no zones yet."""
    if kind not in ('cht_interface','fluid_interface') or not case.zone_scopes():
        return []
    if any(marker in pair for pair in _pairs(case,'MARKER_ZONE_INTERFACE')):
        return []
    return ['List this pair under Multizone Coupling, Zone Interface too. Without it SU2 transfers nothing between the zones.']


def unlinked(case):
    """Coupled pairs that MARKER_ZONE_INTERFACE does not list."""
    if not case.zone_scopes():
        return []
    linked=_pairs(case,'MARKER_ZONE_INTERFACE')
    return [f'{key} / {a} and {b} are missing in MARKER_ZONE_INTERFACE, so SU2 transfers nothing between them. '
            'Add the pair under Multizone Coupling, Zone Interface.'
            for key in NAMES for pair,(a,b) in _pairs(case,key).items() if pair not in linked]
