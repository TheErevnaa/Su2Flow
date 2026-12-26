"""Shared SU2 8.6 design record guidance for the desktop and API."""
import math
from core.su2model.objects._design_tables import (
    CPP_KINDS, PY_KINDS, cpp_kind, param_parts)
from core.su2model.codecs._dv import dv_value_count


def movement(kind,system):
    """What the numbers of an FFD control point move, in SU2 order (CFreeFormDefBox.cpp 335-339, 455-460).
    Polar uses the spherical change, and a planar polar point takes its slots 0 and 2 (CSurfaceMovement.cpp 264, 1770-1784)."""
    angle='angle (rad)','angle from X (rad)'
    names={'CYLINDRICAL':('radius (mesh units)',angle[0],'X (mesh units)')}.get(system,('radius (mesh units)',*angle))
    if system in (None,'CARTESIAN'):
        names='X','Y','Z'
    elif system=='POLAR' and kind=='FFD_CONTROL_POINT_2D':
        names=names[0],angle[0]
    return names[:2] if kind=='FFD_CONTROL_POINT_2D' else names


def rename(kind,parts,system):
    """Labels of the control point index and direction in the coordinate system of the FFD boxes."""
    if kind not in ('FFD_CONTROL_POINT','FFD_CONTROL_POINT_2D') or system in (None,'CARTESIAN'):
        return parts
    names=movement(kind,system)
    for part,name in zip(parts[-len(names):],names):
        part.update(label='Displacement '+name,unit=None)
    if system=='POLAR' and kind=='FFD_CONTROL_POINT_2D':
        parts[2]['label']='Control point index k'
    return parts


SHARED='The solver has one boundary list, DV_MARKER. It applies to all solver design variables.'


def clearer(exc):
    """The advice of the generator, with the names that a user finds in SU2Flow."""
    code,text=getattr(exc,'code',None),str(exc)
    if code=='value_required' and 'DV_VALUE is not set for the other design' in text:
        return ('DV_VALUE is not set for the other design variables. Enter the values of all solver design variables '
                'under DV_VALUE in Optimization > Design Variables, in the order of the records (API fields.set). '
                'After that you can change each record on its own.')
    if code=='weight_required' and '(case.set)' in text:
        return ('OBJECTIVE_WEIGHT does not have one weight for each objective. Enter the weights of all objectives '
                'under OBJECTIVE_WEIGHT in Optimization > Objectives, in the order of the records (API fields.set). '
                'After that you can change each record on its own.')
    return text


def param_count(kind):
    """How many parameters SU2 reads for this kind, in either spelling."""
    return len(param_parts(kind))


def schema(side, kind=None, params=None):
    if side not in ('solver','optimizer'):
        raise ValueError('Choose solver or optimizer.')
    kinds=sorted(CPP_KINDS if side=='solver' else PY_KINDS)
    result=dict(side=side,kinds=kinds)
    if kind is None:
        return result
    if kind not in kinds:
        raise ValueError(f'Unknown {side} design variable {kind}.')
    parts=param_parts(kind)
    if side=='optimizer' and kind=='FFD_CONTROL_SURFACE':
        parts[0].update(label='First parameter (numeric)',type='number')
        result['warning']='The optimizer requires a number in the first position. Named box tags are unsupported here.'
    if not parts:
        # The reader requires a nonempty group even for zero-arity kinds.
        parts=[dict(name='p1',label='Placeholder (write 0)',unit=None)]
    for part in parts:
        part.setdefault('type','text' if part['name']=='ffd_tag' else 'number')
        # SU2 needs a number here and never reads it (CSurfaceMovement.cpp SetAngleOfAttack uses DV_VALUE only),
        # so a form writes it without asking.
        if kind in ('ANGLE_OF_ATTACK','FFD_ANGLE_OF_ATTACK') and part['name']=='scale':
            part['fill']='scale'
        elif part['label'].endswith('(write 0)'):
            part['fill']=0.0
    if params is not None and not isinstance(params,(list,tuple)):
        raise ValueError('Provide an ordered parameter list.')
    result.update(kind=kind,parameters=parts)
    if side=='solver':
        result['warning']=SHARED
        result['value_count']=dv_value_count(kind,params or ())
    if kind in ('FFD_CONTROL_POINT','FFD_CONTROL_POINT_2D'):
        width=3 if kind=='FFD_CONTROL_POINT' else 2
        result['zero_direction_count']=width
        if side=='optimizer' and params and len(params)==len(parts):
            try:
                direction=[float(x) for x in params[-width:] if not isinstance(x,bool)]
            except (TypeError,ValueError,OverflowError):
                direction=[]
            if len(direction)==width and all(map(math.isfinite,direction)):
                result['value_count']=dv_value_count(kind,params)
    return result


WHOLE=frozenset(('i_ind','j_ind','k_ind','rho_ind','theta_ind','phi_ind','surface','kulfan_index','n_kulfan',
                 'digit_1','digit_2','digits_3_4'))
_SHORT={'x_loc':'x','i_ind':'i','j_ind':'j','k_ind':'k'}


def whole(name,value):
    """A point number or a count without the decimal point that the reader of the configuration adds."""
    return int(value) if name in WHOLE and isinstance(value,float) and value.is_integer() else value


def summary(fields):
    """The parameters of a record as one short text, for example 'Upper, x = 0.05'."""
    values=fields.get('params') or ()
    try:
        parts=schema(fields.get('side') or 'optimizer',fields.get('kind'))['parameters']
    except ValueError:
        parts=[]
    said=[]
    for i,value in enumerate(values):
        part=parts[i] if i<len(parts) else dict(name='',label='')
        name=part['name']
        value=whole(name,value)
        text=f'{value:.6g}' if isinstance(value,float) else str(value)
        if 'fill' in part:
            continue
        if name=='surface' and value in (0,1):
            said.append('Upper' if value else 'Lower')
        elif name and name!='ffd_tag':
            label=_SHORT.get(name) or part['label'][:1].lower()+part['label'][1:]
            said.append(f'{label} = {text}')
        else:
            said.append(text)
    return ', '.join(said)


def limited(case, side, kind=None, params=None, scope='master'):
    """The schema with the point numbers of the FFD boxes this case uses."""
    from . import ffd_boxes
    from .value_ranges import design_problem
    result=schema(side,kind,params)
    rename(kind,result.get('parameters'),case.get('FFD_COORD_SYSTEM',scope).value)
    if not kind or not kind.startswith('FFD_') or kind=='FFD_SETTING':
        return result
    design=side=='optimizer'
    found=ffd_boxes.sources(case,scope,design)
    if not found:
        result['boxes_notice']=ffd_boxes.notice(case,scope,design)
        return result
    result['boxes']=list(dict.fromkeys(tag for boxes in found for tag in boxes.tags))
    tag=params[0] if params and isinstance(params[0],str) and params[0] else None
    if tag is None and len(result['boxes'])==1:
        tag=result['boxes'][0]
    polar=ffd_boxes.polar(case,scope)
    for place,part in enumerate(result['parameters']):
        limits=[ffd_boxes.index_limit(boxes,kind,tag,place,polar) for boxes in found]
        limits=[limit for limit in limits if limit is not None]
        if limits:
            part.update(low=0,high=min(limits),all_points=ffd_boxes.every(kind,place,polar))
    if params and len(params)==len(result['parameters']):
        problem=design_problem(case,scope,kind,tuple(params),design)
        if problem:
            result['problem']=dict(kind=problem[0],message=problem[1],parameter=problem[2])
    return result
