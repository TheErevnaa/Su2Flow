"""Bounded, explicitly reviewed conversions for the SU2 8.6 SI Cp polynomial."""
from functools import lru_cache
from pathlib import Path
import json
import numpy as np
from numpy.polynomial import Polynomial
from .material_review import PREFIX, check_polynomial, remember, saved, write_values

LIBRARY=Path(__file__).resolve().parents[1]/'classic/resources/material_library'
# Same units and value as the bundled property library (J / kmol / K).
R=8314.46261815324


@lru_cache(maxsize=1)
def gases():
    index=json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))
    return {r['id']:r for r in index['materials'] if r['category']=='species/gas'
            and r['availability'].get('thermo')=='nasa9'}


def catalogue(query=''):
    query=query.casefold()
    return [dict(id=k,name=r['name'],weight=r.get('molWeight'),source=r['file'])
            for k,r in gases().items() if query in (k+' '+r['name']).casefold()]


def record(material):
    if material not in gases():
        raise ValueError('Choose a NASA-9 gas in the installed material library')
    path=(LIBRARY/gases()[material]['file']).resolve(strict=True)
    if not path.is_relative_to(LIBRARY.resolve()):
        raise ValueError('Invalid material path')
    return json.loads(path.read_text(encoding='utf8'))


def properties(material):
    d=record(material)
    return dict(id=d['id'],name=d['name'],weight=d['constants']['molWeight'],
                intervals=[r['T_range'] for r in d['nasa9']['ranges']],
                source=d['source'].get('url'),license=d['source'].get('licence'))


def convert(material,minimum,maximum):
    info=properties(material)
    data=record(material)
    lo,hi=float(minimum),float(maximum)
    weight=float(info['weight'])
    if not (0<lo<hi<np.inf and 0<weight<np.inf):
        raise ValueError('Expected positive, increasing temperatures in K and a valid molecular weight')
    pieces=[]
    end=lo
    for r in sorted(data['nasa9']['ranges'],key=lambda r:r['T_range'][0]):
        a,b=r['T_range']
        left,right=max(lo,a),min(hi,b)
        if left>=right:
            continue
        if left>end:
            raise ValueError('The source does not cover the requested interval')
        end=max(end,right)
        pieces.append((left,right,r))
    if end<hi or not pieces:
        raise ValueError('No extrapolation beyond the published temperature ranges')
    def evaluate(r,x):
        powers=np.array(r['exponents'],dtype=float)
        coefficients=np.array(r['a'],dtype=float)
        return (x[:,None]**powers@coefficients)*(R/weight)
    def samples(n):
        xs,ys=[],[]
        for a,b,r in pieces:
            t=np.linspace(a,b,n)
            xs.append(t)
            ys.append(evaluate(r,t))
        return np.concatenate(xs),np.concatenate(ys)
    x,y=samples(129)
    if not np.isfinite(y).all() or np.any(y<=0):
        raise ValueError('Invalid source heat capacity')
    model=Polynomial.fit(x,y,4,w=1/y).convert()
    coefficients=np.pad(model.coef,(0,5-len(model.coef)))
    # Verify exactly the coefficient precision that will be written into the config.
    terms=[format(v,'.17g') for v in coefficients]
    text='( '+', '.join(terms)+' )'
    x,reference=samples(1025)
    prediction=np.polynomial.polynomial.polyval(x,[float(v) for v in terms])
    if not np.isfinite([reference,prediction]).all() or min(reference.min(),prediction.min())<=0:
        raise ValueError('Nonpositive or nonfinite heat capacity on the validation grid')
    rel=abs(prediction-reference)/reference
    i=int(rel.argmax())
    return dict(**info,interval=[lo,hi],unit='J/(kg K)',temperature='K',key='CP_POLYCOEFFS',
                config=text,coefficients=[float(t) for t in terms],
                samples=len(x),max_sample_relative_error=float(rel[i]),worst_temperature=float(x[i]),
                rms_relative_error=float(np.sqrt(np.mean(rel**2))),
                curve=dict(temperature=x[::16].tolist(),source=reference[::16].tolist(),
                           fit=prediction[::16].tolist()),
                provenance=dict(method='NASA9_refit', source=data['source'].get('tool'),
                                revision=data['source'].get('repo_file_commit'),
                                source_line=data['source'].get('file_line'),
                                temperature='K',powers=list(range(5)),stored_coefficients_used=False),
                limitation='NASA Glenn Cp/R scaled by the specific gas constant and refitted in K, powers 0 to 4. '
                           'Error is sampled. Enthalpy offsets, transport and reactions are excluded.')


def _recovery_issue(case,scope,fit,initial):
    """Replay CIncIdealGasPolynomial::SetTDState_h at the reviewed temperatures.

    SU2 8.6.0 starts at 300 in *solver* units. Calculate in kelvin so the
    common enthalpy reference and Cp scaling cancel from each Newton step.
    Cp is the derivative from the last step, before its temperature update.
    """
    mode=case.get('INC_NONDIM',scope).value
    scale={'DIMENSIONAL':1.,'INITIAL_VALUES':initial,
           'REFERENCE_VALUES':case.get('INC_TEMPERATURE_REF',scope).value}.get(mode)
    if scale is None or not 0<float(scale)<np.inf:
        return 'Set a positive finite temperature reference before importing heat capacity.'
    scale=float(scale)
    lo,hi=fit['interval']
    parts=[np.linspace(max(a,lo),min(b,hi),1025) for a,b in fit['intervals']
           if max(a,lo)<min(b,hi)]
    target=np.concatenate(([initial],*parts))
    cp=Polynomial(fit['coefficients'])
    enthalpy=cp.integ()
    # SetCpModel uses the lower limit directly in solver units.
    low=float(case.get('TEMPERATURE_LIMITS',scope).value[0])*scale
    with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
        state=np.full_like(target,300.*scale)
        slope=np.zeros_like(target)
        active=np.ones(len(target),dtype=bool)
        for _ in range(20):
            slope[active]=cp(state[active])
            correction=(enthalpy(target[active])-enthalpy(state[active]))/slope[active]
            state[active]+=correction
            if not np.isfinite(state).all() or (state<low).any():
                break
            active[active]=np.abs(correction)>1e-5*scale
            if not active.any():
                break
        if (not active.any() and np.isfinite(slope).all() and (slope>0).all()
                and np.allclose(state,target,rtol=1e-6,atol=0)
                and np.allclose(slope,cp(target),rtol=1e-6,atol=0)):
            return ''
    remedy=('Try INC_NONDIM = DIMENSIONAL and review again.' if mode!='DIMENSIONAL'
            else 'Review TEMPERATURE_LIMITS and try a narrower interval.')
    return (f'The solver cannot reliably recover temperature and Cp from enthalpy '
            f'for this fit with {mode}. Its initial guess is {300*scale:g} K. {remedy}')


def check_transfer(session,scope,fit):
    """One applicability check for the original dialog and HTTP apply."""
    case=session.case
    if (case.get('SYSTEM_MEASUREMENTS',scope).value!='SI' or
            case.get('SOLVER',scope).value not in ('INC_NAVIER_STOKES','INC_RANS') or
            case.get('FLUID_MODEL',scope).value!='INC_IDEAL_GAS_POLY' or
            not {'CP_POLYCOEFFS','MOLECULAR_WEIGHT'}<=session.active[scope]):
        raise ValueError('Select an incompressible viscous SI case with INC_IDEAL_GAS_POLY.')
    if case.get('INC_DENSITY_MODEL',scope).value!='VARIABLE':
        raise ValueError('Select INC_DENSITY_MODEL = VARIABLE. The solver ignores this gas fit with constant or Boussinesq density.')
    weights=case.get('MOLECULAR_WEIGHT',scope)
    if isinstance(weights.value,(list,tuple)) and len(weights.value)>1:
        origin=f' inherited from {weights.inherited_from}' if weights.inherited_from else ''
        raise ValueError(f'MOLECULAR_WEIGHT has {len(weights.value)} entries{origin}. '
                         'This transfer supplies one gas. Keep the list or set one weight in this scope before applying.')
    initial=case.get('INC_TEMPERATURE_INIT',scope).value
    lo,hi=fit['interval']
    if initial is None or not lo<=float(initial)<=hi:
        raise ValueError('The initial temperature is outside the reviewed range')
    issue=_recovery_issue(case,scope,fit,float(initial))
    if issue:
        raise ValueError(issue)


def apply(session,material,minimum,maximum,tolerance,scope='master',confirm=False,accept=False):
    if confirm is not True:
        raise ValueError('Review the fitted curve and confirm applying Cp and molecular weight')
    if not 0<=tolerance<1:
        raise ValueError('Use a relative tolerance between 0 and 1')
    result=convert(material,minimum,maximum)
    check_transfer(session,scope,result)
    if accept:
        tolerance=max(tolerance,min(float(np.nextafter(result['max_sample_relative_error'],np.inf)),.999))
    if result['max_sample_relative_error']>tolerance:
        raise ValueError('The approximation exceeds the selected error tolerance')
    write_values(session,scope,[dict(key=k,value=v,raw=True,scope=scope) for k,v in (
        ('CP_POLYCOEFFS',result['config']),('MOLECULAR_WEIGHT',str(result['weight'])))],
        PREFIX,lambda case: remember(case,scope,result,tolerance))
    return {k:v for k,v in result.items() if k!='curve'}


def audit(case,scope='master'):
    """Recheck effective settings at packaging, including after save and reopen.

    Staging calls this once per scope, so the newer transfer and objective checks join here.
    """
    from . import fluid_models,mixture_properties,objective_context,solution_properties,user_materials_transfer
    errors,notes=_audit_heat_capacity(case,scope)
    if case.zone_scopes() and scope=='master':
        return errors,notes
    modules=[fluid_models,mixture_properties,solution_properties,user_materials_transfer]
    # A direct run without OBJECTIVE_FUNCTION carries SU2's default DRAG. Nobody chose it, so do not comment on it.
    if case.get('OBJECTIVE_FUNCTION',scope).is_set or case.get('MATH_PROBLEM',scope).value!='DIRECT':
        modules.append(objective_context)
    for module in modules:
        failures,advice=module.audit(case,scope)
        errors.extend(failures)
        notes.extend(advice)
    return errors,notes


def _solution_review(case,scope):
    from . import solution_properties,user_materials_transfer
    return any(m.covers(case,scope,'CP_POLYCOEFFS') for m in (solution_properties,user_materials_transfer))


def _audit_heat_capacity(case,scope):
    errors,notes=[],[]
    def get(key):
        return case.get(key,scope).value
    if not case.get('CP_POLYCOEFFS',scope).is_set:
        return errors,notes
    review,note=saved(case,scope)
    if note:
        notes.append(note)
    if (get('SOLVER') not in ('INC_NAVIER_STOKES','INC_RANS') or
            get('FLUID_MODEL')!='INC_IDEAL_GAS_POLY'):
        if review:
            notes.append('Stored NASA-9 heat capacity is inactive for the current solver or fluid model.')
        return errors,notes
    if get('INC_DENSITY_MODEL')!='VARIABLE':
        (errors if review else notes).append(
            'The solver ignores CP_POLYCOEFFS with this density model. Select INC_DENSITY_MODEL = VARIABLE or change the fluid model.')
        return errors,notes
    try:
        initial=float(get('INC_TEMPERATURE_INIT'))
        coeffs=list(map(float,get('CP_POLYCOEFFS')))
        if len(coeffs)!=5 or not np.isfinite(coeffs).all() or not 0<initial<np.inf:
            raise ValueError
        fit=dict(coefficients=coeffs,interval=[initial,initial],intervals=[])
        if review:
            check_polynomial(case,scope,'CP_POLYCOEFFS',review,errors,notes)
            if errors:
                return errors,notes
            lo,hi=review['minimum'],review['maximum']
            if not lo<=initial<=hi:
                errors.append(f"INC_TEMPERATURE_INIT is outside the reviewed {review['material']} range "
                              f"of {lo:g}–{hi:g} K. Review the fit in Materials.")
                return errors,notes
            fit.update(interval=[lo,hi],intervals=review['intervals'])
        elif not note and not _solution_review(case,scope):
            notes.append('CP_POLYCOEFFS has no saved review range. Checked enthalpy recovery only at INC_TEMPERATURE_INIT.')
        issue=_recovery_issue(case,scope,fit,initial)
        if issue:
            errors.append('CP_POLYCOEFFS · '+issue)
    except (ValueError,TypeError,ArithmeticError,IndexError):
        errors.append('Check CP_POLYCOEFFS and the incompressible temperature settings.')
    return errors,notes

