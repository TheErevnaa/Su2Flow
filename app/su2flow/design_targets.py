"""Separate solver options from the installed SU2 8.6.0 shape driver."""
from functools import lru_cache
from pathlib import Path
import json

_NO_DERIVATIVE=('CONTINUOUS_ADJOINT','DISCRETE_ADJOINT','FINDIFF')
_DERIVATIVE_NOTICE=('SU2 8.6.0 provides no gradient for this derivative target. '
                    'Choose NONE to let the optimizer estimate it from function values.')
_STABILITY_NOTICE=('SU2 8.6.0 cannot run this stability constraint. The stability evaluation of its shape driver '
                   'refers to a list that does not exist. Choose another name.')


@lru_cache(maxsize=1)
def _data():
    data=json.loads((Path(__file__).with_name('upstream86')/'design-targets.json').read_text('utf8'))
    if data['version']!='8.6.0':
        raise RuntimeError('Expected SU2 8.6.0 design targets.')
    return data


def names(kind,side='optimizer'):
    data=_data()
    if side!='optimizer' or kind not in ('Objective','Constraint'):
        raise ValueError('Expected an optimizer Objective or Constraint.')
    groups=['coefficients','derivatives']
    groups+=['project_multipoint'] if kind=='Objective' else ['multipoint','geometry']
    return [name for group in groups for name in data[group]]


def unavailable(kind,side='optimizer'):
    """Names SU2 lists but cannot run. The form does not offer them. A saved one stays, with this reason."""
    listed=_data()['stability'] if kind=='Constraint' and side=='optimizer' else ()
    return {name:dict(message=_STABILITY_NOTICE) for name in listed}


def schema(session,kind,side='optimizer',scope='master'):
    if kind=='Objective' and side=='solver':
        choices=session.field('OBJECTIVE_FUNCTION',scope)['options']
        operators=[]
    else:
        choices=names(kind,side)
        operators=([''] if kind=='Objective' else [])+['<','=','>']
    restrictions={name:dict(unavailable_gradients=list(_NO_DERIVATIVE),message=_DERIVATIVE_NOTICE)
                  for name in _data()['derivatives'] if side=='optimizer' and name in choices}
    return dict(version='8.6.0',kind=kind,side=side,names=choices,operators=operators,
                gradient_restrictions=restrictions,unavailable=unavailable(kind,side),
                guidance='Available names depend on the physics, output fields and gradient method.')


def check_driver(case,gradient,errors,warnings,optimizer=None):
    from .inverse_heat import OBJECTIVE,NOTICE
    data=_data()
    for kind,key in [('Objective','OPT_OBJECTIVE'),('Constraint','OPT_CONSTRAINT')]:
        known=names(kind)
        for record in case.get(key).value or ():
            name=record.name
            if name==OBJECTIVE:
                if not any(NOTICE in msg and key in msg for msg in errors):
                    errors.append(f'{key} / {name} is unsupported. {NOTICE}')
            elif name in unavailable(kind):
                pass                             # design_driver.check gives the reason
            elif name not in known:
                if kind=='Objective' and name in data['geometry']+data['stability']:
                    hint='The shape driver has no objective history group for this name. Review it as a constraint.'
                elif kind=='Objective' and name in data['multipoint']:
                    hint='The 8.6.0 shape driver cannot resolve this multipoint history group.'
                else:
                    hint='Choose a supported name in Case Tools.'
                errors.append(f'{key} / {name} is unavailable to SU2 8.6.0 shape optimization. {hint}')
            elif name in data['derivatives'] and gradient in _NO_DERIVATIVE:
                errors.append(f'{key} / {name}. {_DERIVATIVE_NOTICE}')
            if record.scale==0:
                warnings.append(f'{key} / {name} has a zero scale. Review the scaling before optimization.')
    from .design_driver import check
    check(case,gradient,optimizer,data,errors,warnings)


def review(case,errors,warnings):
    """Describe the stock driver's scalar objective and effective constraint signs."""
    from math import isfinite
    data=_data()
    markers=case.get('MARKER_MONITORING').value or ()
    factor=float(case.get('OPT_GRADIENT_FACTOR').value)
    targets=[]
    constraints=[]
    assigned={}
    def weight(record,multiplier):
        value=multiplier*(1.0 if record.scale is None else float(record.scale))
        if not isfinite(value):
            errors.append(f'{record.name} has a non-finite effective scale.')
            return None
        return value

    for index,obj in enumerate(case.get('OPT_OBJECTIVE').value or ()):
        marker=markers[0] if len(markers)==1 else markers[index] if index<len(markers) else None
        surface=data['surface'].get(obj.name)
        if marker and surface:
            assigned[obj.name]=surface+'_'+marker
        penalty=bool(obj.op)
        direction=-1 if obj.name in data['maximize'] else 1
        coefficient=weight(obj,1 if penalty else direction*factor)
        if coefficient is None:
            continue
        if penalty and coefficient<0:
            warnings.append(f'{obj.name} has negative penalty scaling. A larger violation reduces the objective.')
        if coefficient==0 and obj.scale!=0:
            warnings.append(f'{obj.name} contributes zero to the objective after scaling.')
        action=('Inactive' if not coefficient else 'Squared penalty' if penalty else
                'Maximize' if coefficient<0 else 'Minimize')
        targets.append(dict(field=obj.name,marker=marker,surface_column=assigned.get(obj.name),
                            action=action,coefficient=coefficient,op=obj.op,
                            bound=float(obj.value) if obj.value is not None else None))
    for c in case.get('OPT_CONSTRAINT').value or ():
        coefficient=weight(c,factor)
        if coefficient is None:
            continue
        effective=c.op
        if coefficient==0:
            effective=None
            warnings.append(f'{c.name} constraint has zero effective scale. It cannot enforce the bound.')
        elif coefficient<0 and c.op!='=':
            effective={'<':'>','>':'<'}[c.op]
            warnings.append(f'{c.name} negative scaling reverses the constraint from {c.op} to {effective}.')
        constraints.append(dict(field=c.name,op=c.op,effective_op=effective,bound=float(c.value),
                                multiplier=coefficient,surface_column=assigned.get(c.name)))
    from .design_driver import points
    return dict(objectives=targets,constraints=constraints,points=points(case))


def review_lines(report):
    lines=['','Optimization targets']
    for row in report['objectives']:
        target=f" {row['op']} {row['bound']:.12g}" if row['op'] else ''
        marker=row['marker'] or 'unassigned'
        lines.append(f"{row['action']} · {row['field']}{target} · boundary {marker} · coefficient {row['coefficient']:.12g}")
    for row in report['constraints']:
        test=f"{row['effective_op']} {row['bound']:.12g}" if row['effective_op'] else 'inactive'
        lines.append(f"Constraint · {row['field']} {test} · multiplier {row['multiplier']:.12g}")
    for row in report.get('points',()):
        values=' · '.join(f'{key} {value:g}' if isinstance(value,float) else f"{key} {value or 'missing'}"
                          for key,value in row.items() if key!='point')
        lines.append(f"Operating point {row['point']+1} · {values}")
    if any(row['surface_column'] for row in report['objectives']):
        lines.append('SU2 uses a matching surface column when available and otherwise reads the overall value.')
    return lines
