"""Plan explicit SU2 pressure history edits without changing flow physics."""
import math
import re
from .expressions import audit
from .output_choices import reserved as names


def plan(case, dimension, probes, stride=1):
    def field(key):
        return case.get(key, 'master')

    if dimension not in (2, 3) or len(case.scopes()) != 1:
        raise ValueError('Choose one 2D or 3D zone for pressure probes.')
    if not field('TIME_DOMAIN').value:
        raise ValueError('Select transient flow in General before recording pressure histories.')
    if field('SOLVER').raw not in ('EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS'):
        raise ValueError('Select a supported flow solver before adding pressure probes.')
    if type(stride) is not int or stride < 1:
        raise ValueError('Use a positive integer time-step interval.')
    if not isinstance(probes, list) or not probes:
        raise ValueError('Add at least one pressure probe.')
    old = (field('CUSTOM_OUTPUTS').raw or '').strip()
    if old[:1] in ("'", '"') and old[-1:] == old[:1]:
        old = old[1:-1].strip()
    old = '' if old == 'NONE' else old.removesuffix(';').strip()
    expressions = [old] if old else []
    history = field('HISTORY_OUTPUT')
    if case.is_set('HISTORY_OUTPUT','master') and not isinstance(history.value, (tuple,list)):
        raise ValueError('Resolve the existing HISTORY_OUTPUT selection first.')
    keys = list(history.value or ('ITER','CUR_TIME','RMS_RES'))
    if 'CUR_TIME' not in keys:
        keys.append('CUR_TIME')
    reserved = {k.casefold() for k in keys} | names(case,'master')
    reserved.update(x.casefold() for x in re.findall(r'(?:^|;)\s*(\w+)\s*:',old))
    for probe in probes:
        if not isinstance(probe, dict) or set(probe) != {'name','coordinates'}:
            raise ValueError('Each probe requires a name and coordinates.')
        name = probe['name']
        if not isinstance(name,str) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',name):
            raise ValueError('Use a variable name without spaces or punctuation.')
        if name.casefold() in reserved:
            raise ValueError(f'{name} already exists or conflicts with a history field.')
        reserved.add(name.casefold())
        point = probe['coordinates']
        if not isinstance(point,list) or len(point)!=dimension or not all(
                type(x) in (int,float) and math.isfinite(x) for x in point):
            raise ValueError(f'{name} needs {dimension} finite mesh coordinates.')
        expressions.append(name+' : Probe{PRESSURE}['+', '.join(str(x) for x in point)+']')
        if 'CUSTOM' not in keys:       # the group writes every custom output
            keys.append(name)
    outputs = "'" + '; '.join(expressions) + "'"
    report = audit('CUSTOM_OUTPUTS',outputs,dimension=dimension)
    if report['errors']:
        raise ValueError(' '.join(report['errors']))
    target = dict(CUSTOM_OUTPUTS=outputs, HISTORY_OUTPUT='( '+', '.join(keys)+' )',
                  HISTORY_WRT_FREQ_TIME=str(stride), HISTORY_WRT_FREQ_INNER='0', TABULAR_FORMAT='CSV')
    return dict(changes={k:v for k,v in target.items() if field(k).raw != v},
                previous={k:field(k).raw for k,v in target.items() if field(k).raw != v},
                warnings=report['warnings'])


def configure(session, dimension, probes, stride=1, apply=False):
    if type(apply) is not bool:
        raise ValueError('Apply must be a boolean.')
    result = plan(session.case,dimension,probes,stride)
    if apply:
        session.apply_fields([dict(key=k,value=v,raw=True) for k,v in result['changes'].items()])
    return result

