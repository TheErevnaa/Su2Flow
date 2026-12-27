"""Temperatures and heat fluxes of boundaries that do nothing, because the energy equation is off.

Without it an incompressible flow keeps INC_TEMPERATURE_INIT everywhere (CConfig.cpp 5495-5497 tells when SU2 turns the
equation on or off by itself). A weakly coupled heat equation reads the same walls, and a flamelet case takes its
temperature from the table, so both are left alone.
"""
from .operating import INC,energy

WALLS={'MARKER_ISOTHERMAL':'temperature','MARKER_HEATFLUX':'heat flux','MARKER_HEATTRANSFER':'heat transfer'}
KINDS={'isothermal_wall':'The temperature of this wall','heatflux_wall':'The heat flux of this wall',
       'heattransfer_wall':'The heat transfer of this wall','inlet':'The temperature of this inlet'}
SAY='The energy equation is off, so {} not act.'


def applies(case,scope='master',on=None):
    """True where the energy equation is off and nothing else uses the temperature. ``on`` is a choice not yet saved."""
    if case.get('SOLVER',scope).value not in INC:
        return False
    if case.get('KIND_SCALAR_MODEL',scope).value=='FLAMELET' or case.get('WEAKLY_COUPLED_HEAT_EQUATION',scope).value is True:
        return False
    return not (energy(case,scope)[0] if on is None else on)


def _numbers(row):
    for value in row.values:
        try:
            yield float(value)
        except (TypeError,ValueError):
            return


def boundaries(case,scope='master'):
    """{marker list: the boundaries in it with a value that needs the energy equation}."""
    found={}
    for key in (*WALLS,'MARKER_INLET'):
        value=case.get(key,scope)
        if not value.is_set or value.read_only:
            continue
        for row in value.value or ():
            first=next(_numbers(row),None) if hasattr(row,'values') else None
            if first is None or key in ('MARKER_HEATFLUX','MARKER_HEATTRANSFER') and first==0:      # an insulated wall
                continue
            if key=='MARKER_INLET' and (first==0 or first==case.get('INC_TEMPERATURE_INIT',scope).value):
                continue                                    # the temperature that the whole flow has already
            found.setdefault(key,[]).append(str(row.marker))
    return found


def texts(case,scope='master',on=None):
    """[(marker list, sentence)] for the Energy window and the run check."""
    if not applies(case,scope,on):
        return []
    result=[]
    for key,names in boundaries(case,scope).items():
        what=WALLS.get(key,'temperature')
        result.append((key,SAY.format(f'the {what} of {", ".join(names)} does')))
    return result


def note(case,scope,kind,marker):
    """The sentence of the boundary window, or None. An insulated wall and an inlet at the start temperature lose nothing."""
    if kind not in KINDS or not applies(case,scope):
        return None
    key={'heatflux_wall':'MARKER_HEATFLUX','inlet':'MARKER_INLET'}.get(kind)
    if key and marker not in boundaries(case,scope).get(key,()):
        return None
    text=KINDS[kind]
    return f'The energy equation is off. {text} does not act. Turn it on under Models, Energy.'
