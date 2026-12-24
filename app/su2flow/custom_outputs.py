"""Ordered custom output components shared by the settings group and field API."""
import math
import re
from core.su2model.codecs import encode,decode
from core.su2model.codecs.raw_expression import MARKER_TYPES
from .expressions import audit,NUMBER,TYPES


def columns(session,scope,row):
    result=[('Name','text',()),('Operation','enum',TYPES),('Expression','text',())]
    operation=row[1] if len(row)>1 else 'Probe'
    if operation=='Probe':
        unit='ft' if session.case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else 'm'
        result.extend((f'{axis} ({unit})','float',()) for axis in list('XYZ'[:max(2,len(row)-3)])+[f'Extra {i+1}' for i in range(len(row)-6)])
    elif operation in MARKER_TYPES:
        result.extend((f'Boundary {n+1}','text',()) for n in range(max(1,len(row)-3)))
    return result


def read(spec,raw):
    return tuple((r.name,r.type,r.expression,
                  *(getattr(x,'text',str(x)) for x in r.coordinates or r.markers))
                 for r in decode(spec,raw))


def preview(spec,rows,dimension=None,markers=None,profiles=()):
    if not rows:
        return None, []
    records=[]
    for i,row in enumerate(rows,1):
        prefix=f'Output {i}'
        if len(row)<3:
            raise ValueError(f'{prefix} needs a name, operation and expression.')
        name,op,expr,*targets=(v.strip() for v in row)
        if op not in TYPES:
            raise ValueError(f'{prefix} needs a valid operation.')
        record=dict(name=name,type=op,expression=expr)
        if op=='Probe':
            if len(targets) not in ((dimension,) if dimension else (2,3)):
                raise ValueError(f'{prefix} needs one coordinate per mesh dimension.')
            for axis,v in zip('XYZ',targets):
                if not re.fullmatch(NUMBER,v) or not math.isfinite(float(v)):
                    raise ValueError(f'{prefix} needs a finite number for {axis}.')
            record['coordinates']=tuple(map(float,targets))
        elif op in MARKER_TYPES:
            if not targets or not all(targets):
                raise ValueError(f'{prefix} needs a name in each boundary box.')
            record['markers']=targets
        elif targets:
            raise ValueError(f'{prefix} cannot take coordinates or boundaries.')
        records.append(record)
    raw=encode(spec,records)
    report=audit(spec.name,raw,dimension=dimension,markers=markers)
    if report['errors']:
        raise ValueError(' '.join(report['errors']))
    from .output_symbols import check
    return raw,report['warnings']+check(rows,profiles)
