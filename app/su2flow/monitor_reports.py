"""Reports on boundaries and of forces, written as user outputs of SU2 (CUSTOM_OUTPUTS). No Qt.

SU2 has averages and integrals only. A deviation, a uniformity index, a difference or a force in newtons is a formula
of other outputs. The program writes these helpers itself, before the output that reads them, and shows one monitor.
A configuration that is opened again is read back in the same way: a report is recognized only when its records are
exactly those that the program would write. Any other record stays what it is, a formula of the user.

SU2 8.6.0: COutput.cpp 2228-2236 (operations), 798-800 (an output reads an earlier one), CFlowOutput.cpp 905-995 (order
and weights: area, or density times velocity along the normal, so mass flow is positive into the flow region),
COutput.hpp 761-778 (NAME[i] is the value of boundary i of its list), CFlowOutput.cpp 1834-1887 (forces, and the
names of one boundary: those of the X, Y and Z values have a hyphen, which a formula reads as a minus sign).
"""
from collections import namedtuple
import math
import re

from .output_choices import axes, family, nemo_species, species_labels, turbulence

# words, whether it needs a field, whether it compares two groups of boundaries, whether it weighs with mass flow
Type = namedtuple('Type', 'words field second mass')
TYPES = {'AreaAvg': Type('Area-weighted average', True, False, False),
         'MassFlowAvg': Type('Mass-flow-weighted average', True, False, True),
         'AreaInt': Type('Area integral', True, False, False),
         'MassFlowInt': Type('Mass-flow-weighted integral', True, False, True),
         'MassFlow': Type('Mass flow', False, False, True),
         'VolumeFlow': Type('Volume flow', False, False, True),
         'Area': Type('Area', False, False, False),
         'HeatFlow': Type('Heat flow through walls', False, False, False),
         'StandardDeviation': Type('Standard deviation', True, False, False),
         'VariationCoefficient': Type('Coefficient of variation', True, False, False),
         'UniformityArea': Type('Uniformity index, area-weighted', True, False, False),
         'UniformityMass': Type('Uniformity index, mass-flow-weighted', True, False, True),
         'DifferenceArea': Type('Difference of area averages', True, True, False),
         'DifferenceMass': Type('Difference of flow averages', True, True, True)}
PLAIN = ('AreaAvg', 'AreaInt', 'MassFlowAvg', 'MassFlowInt')
ONE_VALUE = {'MassFlow': ('MassFlowInt', '1'), 'VolumeFlow': ('MassFlowInt', '1/DENSITY'), 'Area': ('AreaInt', '1')}
MONITORED = 'MARKER_MONITORING'
HEAT = 'TOTAL_HEATFLUX_ON_SURFACE'

# name of the setting: words, name in the history, name of one boundary ('' where a formula cannot read it)
QUANTITIES = {'drag': ('Drag', 'DRAG', 'DRAG_ON_SURFACE'), 'lift': ('Lift', 'LIFT', 'LIFT_ON_SURFACE'),
              'side_force': ('Side force', 'SIDEFORCE', 'SIDEFORCE_ON_SURFACE'),
              'force_x': ('Force in X', 'FORCE_X', ''), 'force_y': ('Force in Y', 'FORCE_Y', ''),
              'force_z': ('Force in Z', 'FORCE_Z', ''), 'direction': ('Force along a direction', '', ''),
              'moment_x': ('Moment about X', 'MOMENT_X', ''), 'moment_y': ('Moment about Y', 'MOMENT_Y', ''),
              'moment_z': ('Moment about Z', 'MOMENT_Z', '')}
ONLY_3D = {'side_force', 'force_z', 'moment_x', 'moment_y'}
AMOUNTS = {'coefficient': 'Coefficient', 'force': 'Force or moment'}
NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?'

# kind of the monitor, settings, every record name, the names with a value to show, a note when a number is out of date
Report = namedtuple('Report', 'name kind spec members shown note')


# ------------------------------------------------------------------- fields
Field = namedtuple('Field', 'words component expression unit')


def _speed(dimension):
    return '('+'+'.join(f'pow(VELOCITY_{a},2)' for a in 'XYZ'[:dimension])+')'


def pressure_coefficient(case, scope, dimension):
    """(PRESSURE-reference)/dynamic pressure with the numbers of this case, or ''."""
    if scope != 'master' or case.zone_scopes():
        return ''
    from .plot_reference import reference
    try:
        found = reference(case, dimension)
    except (ValueError, TypeError, OverflowError, ZeroDivisionError):
        return ''
    return f'(PRESSURE-({found.pressure!r}))/({found.dynamic!r})'


COEFFICIENT = re.compile(rf'\(PRESSURE-\(({NUMBER})\)\)/\(({NUMBER})\)')


def fields(case, scope, dimension=None):
    """The quantities that a report or a point can take in this case, in the order of the list."""
    model, solver = family(case, scope), str(case.get('SOLVER', scope).value or '')
    if model not in ('compressible', 'incompressible', 'nemo'):
        return ()
    dimension = dimension or len(axes(case, scope))
    square, nemo, inc = _speed(dimension), model == 'nemo', model == 'incompressible'
    viscous = not solver.endswith('EULER')
    ideal = model == 'compressible' and case.get('FLUID_MODEL', scope).value in ('IDEAL_GAS', 'STANDARD_AIR')
    found = [Field('Pressure', '', 'PRESSURE', 'Pa')]
    gamma = '(pow(SOUND_SPEED,2)*DENSITY/PRESSURE)'     # of the gas itself, so no number goes out of date
    mach = f'{square}/pow(SOUND_SPEED,2)'
    if ideal:
        found.append(Field('Total pressure', '', f'PRESSURE*pow(1+0.5*({gamma}-1)*{mach},{gamma}/({gamma}-1))', 'Pa'))
    elif inc:
        found.append(Field('Total pressure', '', f'PRESSURE+0.5*DENSITY*{square}', 'Pa'))
    found.append(Field('Dynamic pressure', '', f'0.5*DENSITY*{square}', 'Pa'))
    if not nemo and (text := pressure_coefficient(case, scope, dimension)):
        found.append(Field('Pressure coefficient', '', text, '-'))
    found += [Field('Density', '', 'DENSITY', 'kg/m³'), Field('Temperature', '', 'TEMPERATURE', 'K')]
    if ideal:
        found.append(Field('Total temperature', '', f'TEMPERATURE*(1+0.5*({gamma}-1)*{mach})', 'K'))
    elif inc:
        found.append(Field('Total temperature', '', f'TEMPERATURE+0.5*{square}/CP_TOTAL', 'K'))
    if nemo:
        found.append(Field('Vibrational temperature', '', 'TEMPERATURE_VE', 'K'))
    found.append(Field('Enthalpy', '', 'ENTHALPY', 'J/kg'))
    found += [Field('Velocity', 'Magnitude', f'sqrt{square}', 'm/s')]
    found += [Field('Velocity', a, f'VELOCITY_{a}', 'm/s') for a in 'XYZ'[:dimension]]
    if not inc:                                         # there the name stands for another variable
        found += [Field('Mach number', '', f'sqrt({square})/SOUND_SPEED', '-'),
                  Field('Speed of sound', '', 'SOUND_SPEED', 'm/s')]
    if viscous:
        found.append(Field('Laminar viscosity', '', 'LAMINAR_VISCOSITY', 'Pa·s'))
        if solver.endswith('RANS'):
            found += [Field('Turbulent viscosity', '', 'EDDY_VISCOSITY', 'Pa·s'),
                      Field('Turbulent to laminar viscosity', '', 'EDDY_VISCOSITY/LAMINAR_VISCOSITY', '-')]
    if not nemo:
        if viscous:
            found.append(Field('Thermal conductivity', '', 'THERMAL_CONDUCTIVITY', 'W/(m·K)'))
        found.append(Field('Specific heat', '', 'CP_TOTAL', 'J/(kg·K)'))
    names = {'NU_TILDE': ('Turbulence variable of Spalart-Allmaras', 'm²/s'), 'TKE': ('Turbulent kinetic energy', 'm²/s²'),
             'DISSIPATION': ('Specific dissipation rate', '1/s')}
    found += [Field(names[n][0], '', f'TURB[{i}]', names[n][1]) for i, n in enumerate(turbulence(case, scope))]
    found += [Field(f'Mass fraction of species {n}', '', f'SPECIES[{i}]', '-')
              for i, n in enumerate(species_labels(case, scope))]
    found += [Field(f'Density of species {n}', '', f'DENSITY_{n}', 'kg/m³') for n in (nemo_species(case, scope) if nemo else ())]
    if inc and case.get('RADIATION_MODEL', scope).value == 'P1':
        found.append(Field('Radiation energy', '', 'RAD[0]', ''))
    return tuple(found)


def field(case, scope, expression, dimension=None):
    """The quantity of the list with this expression, or None for a formula of the user."""
    text = str(expression).strip()
    for one in fields(case, scope, dimension):
        if one.expression == text or one.words == 'Pressure coefficient' and COEFFICIENT.fullmatch(text):
            return one
    return None


def field_words(case, scope, expression, dimension=None):
    one = field(case, scope, expression, dimension)
    return str(expression) if one is None else one.words+(f' {one.component}' if one.component not in ('', 'Magnitude') else '')


def _coefficient_note(case, scope, expression):
    held = COEFFICIENT.fullmatch(str(expression).strip())
    if held is None:
        return ''
    now = COEFFICIENT.fullmatch(pressure_coefficient(case, scope, len(axes(case, scope))))
    if now and all(math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12) for a, b in zip(held.groups(), now.groups())):
        return ''
    return ('The reference pressure of this pressure coefficient is not that of the case any more. '
            'Open the monitor, choose Pressure coefficient again and press OK.')


# ------------------------------------------------------------------ building
def monitored(case, scope):
    return [str(m) for m in case.get(MONITORED, scope).value or () if str(m).upper() != 'NONE']


def _sum(name, marks, listed):
    return '+'.join(f'{name}[{listed.index(m)}]' for m in marks)


def _numbered(name, count):
    return [f'{name}_{i+1}' for i in range(count)]


def _average(name, op, expr, marks, net=False):
    """The records whose last one is the average of a field over the boundaries.

    The solver weighs MassFlowAvg with the signed flow (CFlowOutput.cpp 976-990), so an inlet and an outlet together
    cancel in the weight. Over more than one boundary each one therefore counts with the amount of its flow. net keeps
    the average of the solver, as it stands in an opened case."""
    if op != 'MassFlowAvg' or len(marks) == 1 or net:
        return [[name, op, expr, *marks]]
    rows, parts, amounts = [], [], []
    for i, mark in enumerate(marks, 1):
        rows += [[f'{name}_i{i}', 'MassFlowInt', expr, mark], [f'{name}_f{i}', 'MassFlowInt', '1', mark]]
        parts.append(f'{name}_i{i}*{name}_f{i}/fmax(fabs({name}_f{i}),1E-30)')
        amounts.append(f'fabs({name}_f{i})')
    return [*rows, [name, 'Function', f'({"+".join(parts)})/fmax({"+".join(amounts)},1E-30)']]


def _averaged(name, by):
    """(operation, field, boundaries) of the records that _average wrote, or None."""
    row = by.get(name)
    if row is None or row[1] in ('AreaAvg', 'MassFlowAvg'):
        return None if row is None else (row[1], str(row[2]).strip(), [str(t) for t in row[3:]])
    marks = []
    while (one := by.get(f'{name}_i{len(marks)+1}')) and one[1] == 'MassFlowInt' and len(one) == 4:
        marks.append(str(one[3]))
    return ('MassFlowAvg', str(by[name+'_i1'][2]).strip(), marks) if len(marks) > 1 else None


def surface(name, spec, listed, net=False):
    """The records of a report on boundaries. listed is the order of MARKER_MONITORING."""
    kind, expr, marks = spec['report_type'], (spec.get('field') or '').strip(), list(spec['surface'])
    if kind in PLAIN:
        rows = _average(name, kind, expr, marks, net)
    elif kind in ONE_VALUE:
        rows = [[name, *ONE_VALUE[kind], *marks]]
    elif kind == 'HeatFlow':
        rows = [[name, 'Function', _sum(HEAT, marks, listed)]]
    elif TYPES[kind].second:
        mean = 'MassFlowAvg' if TYPES[kind].mass else 'AreaAvg'
        rows = [*_average(name+'_first', mean, expr, marks, net), *_average(name+'_second', mean, expr, spec['second_surface'], net),
                [name, 'Function', f'{name}_first-{name}_second']]
        return rows
    else:
        mean = 'MassFlowAvg' if TYPES[kind].mass else 'AreaAvg'
        away = f'({expr})-{name}_mean'
        rows = [*_average(name+'_mean', mean, expr, marks, net),
                *_average(name+'_dev', mean, f'pow({away},2)' if 'Uniformity' not in kind else f'fabs({away})', marks, net),
                [name, 'Function', {'StandardDeviation': f'sqrt({name}_dev)',
                                    'VariationCoefficient': f'sqrt({name}_dev)/fmax(fabs({name}_mean),1E-12)'}.get(
                                        kind, f'1-{name}_dev/(2*fmax(fabs({name}_mean),1E-12))')]]
    if spec.get('each_boundary') and len(marks) > 1:
        for one, mark in zip(_numbered(name, len(marks)), marks):
            rows += surface(one, dict(spec, surface=[mark], each_boundary=False), listed)
    return rows


def force(name, spec, listed, length):
    """The record of a force report, and one for each boundary when asked."""
    what, marks = spec['quantity'], spec.get('boundaries')
    _, total, single = QUANTITIES[what]
    if what == 'direction':
        way = [repr(float(v)) for v in spec['direction']]
        text = ('('+'+'.join(f'({v})*FORCE_{a}' for v, a in zip(way, 'XYZ'))+')/sqrt('
                + '+'.join(f'pow({v},2)' for v in way)+')')
    elif marks is None or len(marks) == len(listed):
        text = total
    else:
        text = _sum(single, marks, listed)
    if spec.get('amount') == 'force':
        text = f'({text})*REFERENCE_FORCE'+(f'*({length!r})' if what.startswith('moment') else '')
    rows = [[name, 'Function', text]]
    marks = list(listed if marks is None else marks)
    if spec.get('each_boundary') and single and len(marks) > 1:
        factor = '*REFERENCE_FORCE' if spec.get('amount') == 'force' else ''
        rows += [[one, 'Function', f'{single}[{listed.index(mark)}]{factor}']
                 for one, mark in zip(_numbered(name, len(marks)), marks)]
    return rows


def length(case, scope):
    """The reference length that the solver uses: it reads inches in US units and divides by 12 (CConfig.cpp 5368)."""
    try:
        return float(case.get('REF_LENGTH', scope).value)/(12. if case.get('SYSTEM_MEASUREMENTS', scope).value == 'US' else 1.)
    except (TypeError, ValueError):
        return 1.


def build(kind, name, spec, case, scope, listed=None):
    listed = monitored(case, scope) if listed is None else listed
    return surface(name, spec, listed) if kind == 'surface' else force(name, spec, listed, length(case, scope))


def shown(name, spec, count):
    """The outputs whose values the user sees: the report, then each boundary."""
    each = spec.get('each_boundary') and count > 1 and not TYPES.get(spec.get('report_type'), PLAIN_TYPE).second
    return [name, *(_numbered(name, count) if each else ())]


PLAIN_TYPE = Type('', False, False, False)


# --------------------------------------------------------------- recognizing
def _marks(text, name, listed):
    """The boundaries of a sum such as DRAG_ON_SURFACE[0]+DRAG_ON_SURFACE[2], or None."""
    if not re.fullmatch(rf'{name}\[\d+\](?:\+{name}\[\d+\])*', text):
        return None
    index = [int(i) for i in re.findall(r'\[(\d+)\]', text)]
    return [listed[i] for i in index] if len(set(index)) == len(index) and max(index) < len(listed) else None


def _surface_spec(name, row, by, listed):
    """The settings that would give this record, without a proof."""
    op, text, targets = row[1], str(row[2]).strip(), [str(t) for t in row[3:]]
    if op in PLAIN:
        kind = next((k for k, held in ONE_VALUE.items() if held == (op, text)), op)
        return dict(report_type=kind, field='' if kind in ONE_VALUE else text, surface=targets)
    if op != 'Function':
        return None
    if marks := _marks(text, HEAT, listed):
        return dict(report_type='HeatFlow', field='', surface=marks)
    if text == f'{name}_first-{name}_second':
        first, second = _averaged(name+'_first', by), _averaged(name+'_second', by)
        if first and second:
            return dict(report_type='DifferenceMass' if first[0] == 'MassFlowAvg' else 'DifferenceArea',
                        field=first[1], surface=first[2], second_surface=second[2])
    if own := _averaged(name, by):
        return dict(report_type=own[0], field=own[1], surface=own[2])
    mean = _averaged(name+'_mean', by)
    if mean and by.get(name+'_dev'):
        kind = ('StandardDeviation' if text == f'sqrt({name}_dev)' else 'VariationCoefficient' if text.startswith('sqrt(')
                else 'UniformityMass' if mean[0] == 'MassFlowAvg' else 'UniformityArea')
        return dict(report_type=kind, field=mean[1], surface=mean[2])
    return None


def _force_spec(row, listed):
    """(settings, reference length in the formula or None) of a force report, or None."""
    if row[1] != 'Function':
        return None
    text, spec, size = str(row[2]).strip(), dict(amount='coefficient'), None
    if held := re.fullmatch(rf'\((.*)\)\*REFERENCE_FORCE(?:\*\(({NUMBER})\))?', text):
        text, spec['amount'], size = held[1], 'force', None if held[2] is None else float(held[2])
    for what, (_, total, single) in QUANTITIES.items():
        if total and text == total:
            return dict(spec, quantity=what, boundaries=None), size
        if single and (marks := _marks(text, single, listed)):
            return dict(spec, quantity=what, boundaries=marks), size
    if way := re.fullmatch(rf'\(((?:\+?\(?{NUMBER}\)\*FORCE_[XYZ])+)\)/sqrt\(.*\)', text):
        return dict(spec, quantity='direction', boundaries=None,
                    direction=[float(v) for v in re.findall(rf'\(({NUMBER})\)\*FORCE_', way[1])]), size
    return None


NET = ('The solver weighs this average with the net flow. Where one boundary lets flow in and another lets it out, the value '
       'is no average. Open the monitor and press OK to weigh with the amount of flow.')


def read(rows, listed, size=1.):
    """{name: Report} of the records that are reports of the program, in the order of the records."""
    by, taken, found = {str(r[0]): [str(v).strip() for v in r] for r in rows}, set(), {}
    macros = {n for n, r in by.items() if r[1] == 'Macro'}

    def same(made):
        return all(by.get(r[0]) == [str(v) for v in r] for r in made)

    # First the reports with a value for each boundary, so that those values are not taken for reports of their own. The
    # output that reads the others comes last, so the list is looked at from its end.
    order = list(reversed(by.items()))
    for name, row in ([o for o in order if o[0]+'_1' in by]+[o for o in order if o[0]+'_1' not in by]):
        if name in taken or name in macros:
            continue
        kind, note = 'surface', ''
        spec = _surface_spec(name, row, by, listed)
        make = lambda s: surface(name, s, listed)  # noqa: E731
        if spec is None and (held := _force_spec(row, listed)):
            kind, (spec, used) = 'force_report', held
            make = lambda s, used=used: force(name, s, listed, size if used is None else used)  # noqa: E731
            if used is not None and not math.isclose(used, size, rel_tol=1e-12):
                note = ('This moment uses another reference length than the case. Open it and press OK, so that it uses the '
                        'length of the case.')
        if spec is None:
            continue
        marks = spec.get('surface') or spec.get('boundaries') or (listed if kind == 'force_report' else [])
        spec['each_boundary'] = False
        options = [dict(spec, each_boundary=True)] if len(marks) > 1 and name+'_1' in by else []
        nets = (False, True) if kind == 'surface' and TYPES[spec['report_type']].mass and (
            len(marks) > 1 or len(spec.get('second_surface') or ()) > 1) else (False,)
        for trial, net in ((t, n) for n in nets for t in (*options, spec)):
            made = surface(name, trial, listed, True) if net else make(trial)
            if same(made) and not taken & {r[0] for r in made}:
                names = [r[0] for r in made]
                found[name] = Report(name, kind, trial, names, shown(name, trial, len(marks)), NET if net and made != make(trial) else note)
                taken |= set(names)
                break
    return {n: found[n] for n in by if n in found}


def of(case, scope, rows=None):
    """The reports of one configuration."""
    if rows is None:
        from .original_commands_more import _records
        rows = _records(case, scope)
    listed = monitored(case, scope)
    found = read(rows, listed, length(case, scope))
    return {n: r if r.note or r.kind != 'surface' else r._replace(note=_coefficient_note(case, scope, r.spec['field']))
            for n, r in found.items()}


def members(case, scope, name):
    """(every record, the names with a value to show) of one output. Its own name for any other output."""
    held = of(case, scope).get(name)
    return (held.members, held.shown) if held else ([name], [name])


# --------------------------------------------------------------------- words
def places(names):
    names = [str(n) for n in names]
    return ('no boundary' if not names else names[0] if len(names) == 1 else
            f'{len(names)} boundaries including {names[0]}')


def words(case, scope, report):
    """One line for the list."""
    spec = report.spec
    if report.kind == 'surface':
        kind = TYPES[spec['report_type']]
        text = kind.words+(' of '+field_words(case, scope, spec['field']) if kind.field else '')
        if kind.second:
            return f"{text}: {places(spec['surface'])} minus {places(spec['second_surface'])}"
        return f"{text} on {places(spec['surface'])}"
    title = QUANTITIES[spec['quantity']][0]
    if spec['quantity'] == 'direction':
        title += ' ('+', '.join(f'{v:g}' for v in spec['direction'])+')'
    where = 'all boundaries of the forces' if spec['boundaries'] is None else places(spec['boundaries'])
    return f"{title}{' coefficient' if spec['amount'] == 'coefficient' else ''} on {where}"


def plain_units(case, scope):
    """Whether the solver calculates with metres, kilograms and seconds here."""
    solver = str(case.get('SOLVER', scope).value or '')
    key = 'INC_NONDIM' if solver.startswith('INC_') else 'REF_DIMENSIONALIZATION'
    return case.get('SYSTEM_MEASUREMENTS', scope).value != 'US' and str(case.get(key, scope).value or '') == 'DIMENSIONAL'


def unit(case, scope, report):
    """The unit of the values, or '' where the solver writes scaled numbers."""
    if not plain_units(case, scope):
        return ''
    spec, flat = report.spec, len(axes(case, scope)) == 2 and not case.get('AXISYMMETRIC', scope).value
    if report.kind == 'force_report':
        if spec['amount'] == 'coefficient':
            return ''
        return ('N·m' if spec['quantity'].startswith('moment') else 'N')+('/m' if flat else '')
    kind = spec['report_type']
    fixed = {'MassFlow': 'kg/s', 'VolumeFlow': 'm³/s', 'Area': 'm²', 'HeatFlow': 'W'}
    if kind in fixed:
        return {'kg/s': 'kg/(s·m)', 'm³/s': 'm²/s', 'm²': 'm', 'W': 'W/m'}[fixed[kind]] if flat else fixed[kind]
    if kind in ('VariationCoefficient', 'UniformityArea', 'UniformityMass', 'AreaInt', 'MassFlowInt'):
        return ''
    one = field(case, scope, spec['field'])
    return '' if one is None or one.unit == '-' else one.unit


# ------------------------------------------------------------------ settings
KINDS = ('surface', 'force_report')
SETTINGS = {'surface': ('report_type', 'field', 'surface', 'second_surface', 'each_boundary'),
            'force_report': ('quantity', 'amount', 'boundaries', 'direction', 'each_boundary')}


def reads_forces(report):
    """Whether a report reads values over MARKER_MONITORING."""
    return report.kind == 'force_report' or report.spec['report_type'] == 'HeatFlow'


def visible(rows, found):
    """The outputs with a value to show: no macros and no helpers of a report."""
    hidden = {n for r in found.values() for n in r.members if n not in r.shown}
    return [str(r[0]) for r in rows if r[1] != 'Macro' and str(r[0]) not in hidden]


def closed(case, scope):
    """The boundaries that no flow goes through."""
    from .boundary_support import names
    found = set()
    for key in ('MARKER_HEATFLUX', 'MARKER_ISOTHERMAL', 'MARKER_HEATTRANSFER', 'MARKER_EULER', 'MARKER_SYM',
                'MARKER_CHT_INTERFACE', 'MARKER_SMOLUCHOWSKI_MAXWELL'):
        if case.is_set(key, scope):
            found |= set(names(case.get(key, scope).value))
    return found-{'NONE'}


def _boundaries(value, known, what):
    value = [value] if isinstance(value, str) else value
    if not isinstance(value, list) or not value or len(set(map(str, value))) != len(value):
        raise ValueError(f'{what} is a marker name or a list of different marker names.')
    for name in value:
        if name not in known:
            raise ValueError(f'{name!r} is not a marker of this mesh zone. Its markers are '+', '.join(known)+'.')
    return list(value)


def refusal(case, scope, kind):
    """Why the case has no reports of this kind, in words, or ''."""
    model = family(case, scope)
    if model in ('compressible', 'incompressible', 'nemo'):
        return ''
    if model.startswith('adjoint'):
        return 'An adjoint run writes gradients and residuals, not these values. Add the monitor to the direct run.'
    if model == 'dg':
        return 'The high-order solver calculates no field values on boundaries. Use Formula.'
    return ('Forces need a flow solver.' if kind == 'force_report' else
            'The solver calculates no field values on boundaries or at points with this solver. Use Formula.')


def heat_refusal(case, scope):
    from .monitor_kinds import refusal as why
    return why(case, scope, 'heat_flux')


def checked(kind, spec, case, scope, known):
    """The complete settings of a report with their values proved."""
    spec = {k: v for k, v in spec.items() if v is not None or k == 'boundaries'}
    each = spec.get('each_boundary', False)
    if type(each) is not bool:
        raise ValueError('each_boundary is true or false.')
    if kind == 'force_report':
        return _checked_force(spec, case, scope, known, each)
    what = spec.get('report_type')
    if what not in TYPES:
        raise ValueError('report_type is '+', '.join(TYPES)+'.')
    about, text = TYPES[what], spec.get('field')
    if about.field:
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Supply field, an SU2 expression such as PRESSURE.')
        if set(text) & set('{};'):
            raise ValueError('field is one SU2 expression without braces or semicolons.')
    if what == 'HeatFlow' and (why := heat_refusal(case, scope)):
        raise ValueError(why)
    if spec.get('surface') is None:
        raise ValueError('Supply surface, the boundaries of the report.')
    marks = _boundaries(spec['surface'], known, 'surface')
    out = dict(report_type=what, field=text.strip() if about.field else '', surface=marks,
               each_boundary=each and len(marks) > 1 and not about.second)
    groups = [marks]
    if about.second:
        if spec.get('second_surface') is None:
            raise ValueError('Supply second_surface, the boundaries whose average is subtracted.')
        out['second_surface'] = _boundaries(spec['second_surface'], known, 'second_surface')
        if set(out['second_surface']) == set(marks):
            raise ValueError('Both sides of the difference are the same boundaries. Choose others for one side.')
        groups.append(out['second_surface'])
    if about.mass and about.field and what != 'MassFlowInt':
        shut = closed(case, scope)
        if out['each_boundary']:
            groups += [[m] for m in marks]
        if any(set(g) <= shut for g in groups):
            raise ValueError('No flow goes through '+', '.join(sorted(set(marks+out.get('second_surface', [])) & shut))
                             + ', so an average weighted with mass flow has no value there. Use the area-weighted type.')
    return out


def _checked_force(spec, case, scope, known, each):
    what, amount = spec.get('quantity'), spec.get('amount', 'coefficient')
    flat = len(axes(case, scope)) == 2
    if what not in QUANTITIES:
        raise ValueError('quantity is '+', '.join(QUANTITIES)+'.')
    if amount not in AMOUNTS:
        raise ValueError('amount is coefficient or force.')
    if flat and what in ONLY_3D:
        raise ValueError(f'{QUANTITIES[what][0]} is zero in a plane case.')
    listed, marks = monitored(case, scope), spec.get('boundaries')
    if marks is not None:
        marks = _boundaries(marks, list(dict.fromkeys([*known, *listed])), 'boundaries')
        if listed and set(marks) == set(listed):
            marks = None                    # all of them: the total of the solver
    if marks is None and not listed:
        raise ValueError('Supply boundaries, the markers whose forces are summed.')
    if marks is not None and not QUANTITIES[what][2] and listed:
        raise ValueError(f'The solver gives {QUANTITIES[what][0]} only for all boundaries of the forces together. '
                         'Choose drag, lift or side force for boundaries of their own.')
    count = len(listed) if marks is None else len(marks)
    out = dict(quantity=what, amount=amount, boundaries=marks,
               each_boundary=each and bool(QUANTITIES[what][2]) and count > 1)
    if what == 'direction':
        way = spec.get('direction')
        if not isinstance(way, list) or len(way) != (2 if flat else 3) or any(
                type(v) not in (int, float) or not math.isfinite(v) for v in way) or not any(way):
            raise ValueError(f'direction is a list of {2 if flat else 3} numbers that are not all zero.')
        out['direction'] = [float(v) for v in way]
    return out


def more_boundaries(case, scope, kind, spec):
    """(edits, notes, the list afterwards) for a report that reads values over MARKER_MONITORING."""
    from .monitor_kinds import boundaries
    listed = monitored(case, scope)
    wanted = spec.get('boundaries') or [] if kind == 'force_report' else \
        spec['surface'] if spec['report_type'] == 'HeatFlow' else []
    new = [m for m in wanted if m not in listed]
    if not new:
        return [], [], listed
    after = [*listed, *new]
    fields, notes, _ = boundaries(case, scope, 'force', after)
    if listed:
        notes.append(f'{", ".join(new)} {"is" if len(new) == 1 else "are"} part of the force total now. '
                     'The solver has one list of boundaries for all forces and heat flows.')
    return fields, notes, after
