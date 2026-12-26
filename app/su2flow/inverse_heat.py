"""Upstream 8.6.0 accepts the heat inversion flags but has no mismatch reader."""

FLAG='INV_DESIGN_HEATFLUX'
OBJECTIVE='INVERSE_DESIGN_HEATFLUX'
NOTICE=('The solver does not read TargetHeatFlux.dat to compute a heat-flux mismatch. '
        'A zero objective does not indicate a match. TOTAL_HEATFLUX and MAXIMUM_HEATFLUX '
        'measure wall heat transfer without comparing a target.')


def guidance(key):
    return '\n'+NOTICE if key in (FLAG,'OBJECTIVE_FUNCTION') else ''


def audit(case,scope,mode):
    """Retain raw settings and dry inspection. Block only active unavailable goals."""
    if mode=='deformation':
        return [],[]
    direct=OBJECTIVE in (case.get('OBJECTIVE_FUNCTION',scope).value or ())
    goals=[key for key in ('OPT_OBJECTIVE','OPT_CONSTRAINT') if mode=='optimization'
           and any(row.name==OBJECTIVE for row in case.get(key,scope).value or ())]
    if direct and mode=='direct':
        goals.insert(0,'OBJECTIVE_FUNCTION')
    if goals:
        return [', '.join(goals)+' / '+OBJECTIVE+' is unsupported. '+NOTICE],[]
    if direct or case.get(FLAG,scope).value:
        return [],[(OBJECTIVE if direct else FLAG)+' / '+NOTICE]
    return [],[]
