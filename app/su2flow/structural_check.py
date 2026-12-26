"""Notes on missing boundary conditions and on structural cases. SU2 8.6.0 only.

CConfig::GetMarker_CfgFile_TagBound (CConfig.cpp 8569) stops at a mesh marker without a definition.
LINEAR_SOLVER_ITER is 10 unless it is set (CConfig.cpp 2009).
"""
HOLDS=('MARKER_CLAMPED','MARKER_DISPLACEMENT','MARKER_NORMAL_DISPL','MARKER_SYM')
FEW=100


def structural(case):
    return [s for s in (case.zone_scopes() or ('master',)) if case.get('SOLVER',s).value=='ELASTICITY']


def missing_text(case,missing):
    text='No condition set on: '+', '.join(missing)+'. The solver stops at a boundary without one.'
    if structural(case):
        text+=' For a free surface of a solid choose Pressure load with 0.'
    return text


def missing(session,window):
    """Markers of the loaded mesh without a condition. None without a mesh."""
    from .boundary_form import caption
    from .setup_ops import markers
    found=[]
    for scope in session.case.zone_scopes() or ('master',):
        try:
            names=markers(window,scope)
        except (ValueError,KeyError,AttributeError):
            return None
        found+=[n for n in names if caption(session,scope,n)=='No condition set' and n not in found]
    return found


def _rows(case,key,scope):
    try:
        return case.get(key,scope).value or ()
    except (KeyError,ValueError):
        return ()


def problems(session,window=None):
    case=session.case
    found=[]
    absent=missing(session,window) if window is not None else None
    if absent:
        found.append(missing_text(case,absent))
    several=len(case.scopes())>1
    for scope in structural(case):
        where=f'{scope} · ' if several else ''
        if not any(_rows(case,key,scope) for key in HOLDS):
            found.append(where+'Nothing holds the solid. Set Clamped on at least one boundary under Boundary Conditions.')
        steps=case.get('LINEAR_SOLVER_ITER',scope)
        count=int(steps.value) if steps.is_set and steps.value is not None else 10
        if count<FEW:
            found.append(where+f'The linear solver stops after {count} iterations'+('' if steps.is_set else ', the default')+
                         '. A structural case often needs several hundred. '
                         'Set the number under Numerical Conditions, Linear Solvers.')
    return found
