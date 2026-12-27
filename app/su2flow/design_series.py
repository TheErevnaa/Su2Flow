"""Many design variables of one kind from a few values, or the ones of another configuration file.

Nothing is written here: each function returns the steps of a plan, so that one Undo takes back the whole series.
"""
from itertools import product
import math

from .design_variables import schema, whole

LIMIT = 1000                    # one series
SIDES = {'lower': (0.0,), 'upper': (1.0,), 'both': (0.0, 1.0)}


def varies(name):
    """True for a parameter that takes another value in each variable of a series."""
    return name in ('surface', 'x_loc') or name.endswith('_ind')


def kinds(side='optimizer'):
    """The kinds that have a position or a point number."""
    sides = ('solver', 'optimizer') if side == 'both' else (side,)
    found = [{kind for kind in schema(one)['kinds']
              if any(varies(part['name']) for part in schema(one, kind)['parameters'])} for one in sides]
    return sorted(set.intersection(*found))


def _number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'Enter one finite number for {label}.') from None
    if isinstance(value, bool) or not math.isfinite(number):
        raise ValueError(f'Enter one finite number for {label}.')
    return number


def _whole(value, label):
    number = _number(value, label)
    if not number.is_integer() or number < 0:
        raise ValueError(f'Enter a whole number, 0 or more, for {label}.')
    return int(number)


def _choices(session, side, kind, values, scope):
    """The values that each parameter takes, in the order of the parameters."""
    parts = schema(side, kind)['parameters']
    tag = values.get('ffd_tag')
    limits = parts
    if any(part['name'].endswith('_ind') for part in parts) and tag:
        limits = session.design_variables(side, kind, [tag], scope)['parameters']
    result = []
    for part, limit in zip(parts, limits):
        name, label, given = part['name'], part['label'], values.get(part['name'])
        if 'fill' in part:
            result.append([1.0 if part['fill'] == 'scale' else part['fill']])
        elif name == 'surface':
            if (given or 'both') not in SIDES:
                raise ValueError('Choose the lower side, the upper side or both.')
            result.append(list(SIDES[given or 'both']))
        elif name == 'x_loc':
            given = given if isinstance(given, dict) else {}
            first = _number(given.get('first'), 'the first position')
            last = _number(given.get('last'), 'the last position')
            count = _whole(given.get('number'), 'the number of positions')
            if not 1 <= count <= LIMIT:
                raise ValueError(f'Choose 1 to {LIMIT} positions.')
            if last < first:
                raise ValueError('The last position must not be before the first.')
            step = (last-first)/(count-1) if count > 1 else 0.0
            result.append([round(first+i*step, 10) for i in range(count)])
        elif name.endswith('_ind'):
            given = given if isinstance(given, dict) else {}
            first, last = given.get('first'), given.get('last')
            if first in (None, '') and last in (None, ''):
                if 'high' not in limit:
                    raise ValueError(f'Enter the first and last value of {label}. The points of this box are not known.')
                first, last = 0, limit['high']
            first, last = _whole(first, f'the first {label}'), _whole(last, f'the last {label}')
            if last < first or last-first >= LIMIT:
                raise ValueError(f'The last {label} must be from {first} to {first+LIMIT-1}.')
            if last > limit.get('high', last):
                raise ValueError(f"{label} of the box goes from 0 to {limit['high']}.")
            result.append([float(i) for i in range(first, last+1)])
        elif part['type'] == 'text':
            text = str(given or '').strip()
            if not text or ',' in text or len(text.split()) != 1:
                raise ValueError(f'Enter one name for {label}.')
            result.append([text])
        else:
            result.append([_number(given, label)])
    return parts, result


def series(session, side, kind, values, markers=(), scale=1.0, value=None, scope='master'):
    """The steps that add every variable of the series: the side first, the first point number fastest."""
    if side not in ('solver', 'optimizer', 'both'):
        raise ValueError('Choose solver, optimizer or both.')
    if kind not in kinds(side):
        raise ValueError('Choose a kind with a position or with point numbers.')
    values = dict(values or {})
    one = 'solver' if side == 'both' else side
    parts, choices = _choices(session, one, kind, values, scope)
    total = math.prod(map(len, choices))
    if total > LIMIT:
        raise ValueError(f'This gives {total} design variables. One series takes up to {LIMIT}.')
    # product() turns the last list fastest; SU2 files count the side slowest and i fastest.
    order = sorted(range(len(parts)), key=lambda i: (parts[i]['name'] != 'surface', -i))
    rows = []
    for chosen in product(*(choices[i] for i in order)):
        row = [None]*len(parts)
        for i, number in zip(order, chosen):
            row[i] = number
        rows.append(row)
    scale = _number(scale, 'the scale')
    steps = []
    for now in (('solver', 'optimizer') if side == 'both' else (side,)):
        for row in rows:
            fields = dict(side=now, kind=kind, markers=list(markers or ()), params=row)
            if now == 'optimizer':
                fields['scale'] = scale
                fields['params'] = [scale if part.get('fill') == 'scale' else v for part, v in zip(parts, row)]
            elif value not in (None, ''):
                count = schema('solver', kind, row).get('value_count') or 1
                fields['value'] = [_number(value, 'the value')]*count
            steps.append(dict(do='add', type='DesignVariable', scope=scope, fields=fields))
    said = [f'{len(rows)} design variable{"s" if len(rows) != 1 else ""}']
    if side == 'both':
        said.append('each for the solver and for the optimizer')
    return dict(count=len(steps), message=', '.join(said)+' will be added.', steps=steps)


def copies(records, scope='master'):
    """The steps that add these records (as objects.list gives them) once more."""
    steps = [dict(do='add', type='DesignVariable', scope=scope,
                  fields={key: record['fields'][key] for key in ('side', 'kind', 'markers', 'params', 'value', 'scale')
                          if record['fields'].get(key) is not None})
             for record in records]
    return dict(count=len(steps), steps=steps)


def _readable(case):
    """Say which of the design lists of a file cannot be read, in which group and why."""
    from core.su2model.case import Case, CfgDocument, MASTER
    problems = {}
    for found in case.validate():
        problems.setdefault(found.key, found.message)
    for key in ('DEFINITION_DV', 'DV_KIND', 'DV_PARAM', 'DV_VALUE'):
        item = case.get(key)
        if not item.is_set or item.value is not None or str(item.raw).strip().upper() in ('', 'NONE'):
            continue
        reason, raw = problems.get(key, 'its form is not known'), str(item.raw).strip()
        if key == 'DEFINITION_DV':
            for number, group in enumerate(raw.split(';'), 1):
                one = Case(CfgDocument.parse(f'{key}= {group}\n', scope=MASTER), table=case.table, generated=True)
                if one.get(key).value is None:
                    said = next((d.message for d in one.validate() if d.key == key), reason)
                    raise ValueError(f'DEFINITION_DV of the file cannot be read, group {number}: {said}')
        raise ValueError(f'{key} of the file cannot be read: {reason}')
    kinds, params = case.get('DV_KIND').value, case.get('DV_PARAM').value
    if kinds and len(params or ()) != len(kinds):
        raise ValueError(f'DV_KIND of the file lists {len(kinds)} kinds and DV_PARAM {len(params or ())} groups. '
                         'Each kind needs one group of DV_PARAM.')
    if params and not kinds:
        raise ValueError('The file has DV_PARAM and no DV_KIND before it.')


def from_text(text, scope='master'):
    """The steps that add the design variables written in the text of a configuration file."""
    from core.su2model.case import Case, CfgDocument, MASTER
    from .model import Session
    other = Session()
    other.case = Case(CfgDocument.parse(str(text), scope=MASTER), table=other.case.table, generated=True)
    _readable(other.case)
    found = other.objects('DesignVariable')
    if not found:
        raise ValueError('The file holds no design variable (DEFINITION_DV or DV_KIND).')
    return copies(found, scope)
