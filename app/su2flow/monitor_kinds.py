"""Forces, mass flow and heat flux as monitors, and what every monitor prints, writes and plots. No Qt.

SU2 has no monitors of its own. It has lists: the boundaries of the forces and heat fluxes (MARKER_MONITORING), those of
the averages (MARKER_ANALYZE), the columns of the history file (HISTORY_OUTPUT) and those of the screen (SCREEN_OUTPUT).
A monitor here is a view of these lists, so an opened case shows its monitors and nothing is written until one changes.

SU2 8.6.0, SU2_CFD/src/output: COutput.cpp 1132-1210 (an entry of the history list is a group or a field, and a field
name gives the total and the column of each boundary when both have the name), 1420-1450 (the same on the screen),
2207-2212 (the default list, which a list of one's own replaces), 1290, 2049, 2093 and 2134 (a zone of several writes
its file with WRT_ZONE_HIST and prints with WRT_ZONE_CONV only). CConfig.cpp 1623-1631 and 3212-3214 (the lists).
"""
from collections import namedtuple
from functools import cache
import re

from . import boundary_form as form, plot_choice
from .output_choices import FORCE_FIELDS, axes, coupled_heat, family, species_labels, transition, turbulence
from .output_symbols import FLOW

Kind = namedtuple('Kind', 'ident label markers group groups')
# name in the lists of SU2, words with the unit, column of the total, name of the value of each boundary ('' for none)
Value = namedtuple('Value', 'name words column each')

FORCES, AVERAGES = 'MARKER_MONITORING', 'MARKER_ANALYZE'
KINDS = {'force': Kind('AERO_COEFF', 'Forces', FORCES, 'AERO_COEFF', ('AERO_COEFF', 'AERO_COEFF_SURF')),
         'mass_flow': Kind('SURFACE_MASSFLOW', 'Flow through boundaries', AVERAGES, 'FLOW_COEFF', ('FLOW_COEFF', 'FLOW_COEFF_SURF')),
         'heat_flux': Kind('TOTAL_HEATFLUX', 'Heat flux', FORCES, 'HEAT', ('HEAT', 'HEAT_SURF')),
         # Values without boundaries. Their names are written one by one, the groups are only read.
         'structure': Kind('STRUCT_COEFF', 'Structure', '', 'STRUCT_COEFF', ('STRUCT_COEFF', '')),
         'rotor': Kind('ROTATING_FRAME', 'Rotor and propeller', '', 'ROTATING_FRAME', ('ROTATING_FRAME', '')),
         'turbo': Kind('TURBO_PERF', 'Turbomachinery', '', 'TURBO_PERF', ('TURBO_PERF', '')),
         'solver': Kind('SOLVER_VALUES', 'Solver values', '', 'LINSOL', ('LINSOL', 'CFL_NUMBER', 'DEFORM'))}
PLAIN = ('structure', 'rotor', 'turbo', 'solver')
IDS = {kind.ident: name for name, kind in KINDS.items()}
OUTPUTS = ('console', 'file', 'plot')

# CFlowOutput.cpp 1832-1925. In 2D the other components stay zero (CEulerSolver::Pressure_Forces).
FORCE_VALUES = (('DRAG', 'Drag coefficient', 'CD'), ('LIFT', 'Lift coefficient', 'CL'),
                ('SIDEFORCE', 'Side force coefficient', 'CSF'),
                ('MOMENT_X', 'Moment coefficient about X', 'CMx'), ('MOMENT_Y', 'Moment coefficient about Y', 'CMy'),
                ('MOMENT_Z', 'Moment coefficient about Z', 'CMz'), ('FORCE_X', 'Force coefficient in X', 'CFx'),
                ('FORCE_Y', 'Force coefficient in Y', 'CFy'), ('FORCE_Z', 'Force coefficient in Z', 'CFz'),
                ('EFFICIENCY', 'Lift to drag ratio', 'CEff'), ('REFERENCE_FORCE', 'Reference force', 'RefForce'))
ONLY_3D = {'SIDEFORCE', 'MOMENT_X', 'MOMENT_Y', 'FORCE_Z'}
# CFlowOutput.cpp 52-79 and 100-125. One name gives the total and the value of each boundary.
FLOW_VALUES = (('SURFACE_STATIC_PRESSURE', 'Average pressure', 'Avg_Press'),
               ('SURFACE_TOTAL_PRESSURE', 'Average total pressure', 'Avg_TotalPress'),
               ('SURFACE_STATIC_TEMPERATURE', 'Average temperature', 'Avg_Temp'),
               ('SURFACE_TOTAL_TEMPERATURE', 'Average total temperature', 'Avg_TotalTemp'),
               ('SURFACE_MACH', 'Average Mach number', 'Avg_Mach'), ('AVG_DENSITY', 'Average density', 'Avg_Density'),
               ('AVG_ENTHALPY', 'Average enthalpy', 'Avg_Enthalpy'),
               ('AVG_NORMALVEL', 'Average normal velocity', 'Avg_NormalVel'),
               ('SURFACE_UNIFORMITY', 'Normal velocity, root mean square', 'Uniformity'),
               ('SURFACE_SECONDARY', 'Secondary flow strength', 'Secondary_Strength'),
               ('SURFACE_MOM_DISTORTION', 'Momentum distortion', 'Momentum_Distortion'),
               ('SURFACE_SECOND_OVER_UNIFORM', 'Secondary flow over normal velocity', 'Secondary_Over_Uniformity'))
DROP = 'SURFACE_PRESSURE_DROP'
# name, words, column. CElasticityOutput.cpp 130-190. The first three are for information only: they never settle.
STRUCTURE_VALUES = (('VMS', 'Highest von Mises stress', 'VonMises'), ('LOAD_INCREMENT', 'Load applied (%)', 'Load[%]'),
                    ('LOAD_RAMP', 'Load ramp factor', 'Load_Ramp'),
                    ('REFERENCE_NODE', 'Displacement of the reference node, distance to target', 'RefNode'),
                    ('REFERENCE_GEOMETRY', 'Distance to the reference geometry', 'RefGeom'),
                    ('TOPOL_COMPLIANCE', 'Structural compliance', 'TopComp'), ('STRESS_PENALTY', 'Stress penalty', 'StressPen'),
                    ('VOLUME_FRACTION', 'Solid fraction', 'VolFrac'), ('TOPOL_DISCRETENESS', 'Discreteness of the layout', 'TopDisc'))
ROTOR_VALUES = (('THRUST', 'Thrust coefficient', 'CT'), ('TORQUE', 'Torque coefficient', 'CQ'),      # CFlowOutput.cpp 1972-1987
                ('FIGURE_OF_MERIT', 'Figure of merit', 'CMerit'))
# CFlowCompOutput.cpp 591-660, once for the machine and once for each blade row (name_1, name_2, ...).
MACHINE = (('TotalTotalEfficiency', 'Total-to-total efficiency', 'TotTotEff'), ('TotalStaticEfficiency', 'Total-to-static efficiency', 'TotStaticEff'),
           ('PressureRatioTT', 'Pressure ratio, total to total', 'PRTT'), ('PressureRatioTS', 'Pressure ratio, total to static', 'PRTS'),
           ('EulerianWork', 'Work', 'EulerianWork'), ('EntropyGeneration', 'Entropy generation', 'EntropyGen'),
           ('KineticEnergyLoss_Stage', 'Kinetic energy loss', 'KELC_all'), ('TotPressureLoss_Stage', 'Total pressure loss', 'TPLC_all'))
BLADE = (('KineticEnergyLoss', 'Kinetic energy loss', 'KELC'), ('TotPressureLoss', 'Total pressure loss', 'TPLC'),
         *((name+side, f'{words} {place}', column+side) for name, words, column in (
             ('MassFlow', 'Mass flow', 'MassFlow'), ('Pressure', 'Pressure', 'Pressure'),
             ('TotalPressure', 'Total pressure', 'TotPressure'), ('Temperature', 'Temperature', 'Temperature'),
             ('TotalTemperature', 'Total temperature', 'TotTemperature'), ('Density', 'Density', 'Density'),
             ('Entropy', 'Entropy', 'Entropy'), ('Mach', 'Mach number', 'Mach'),
             ('NormalVelocity', 'Meridional velocity', 'NormalVelocity'), ('TangentialVelocity', 'Tangential velocity', 'TangentialVelocity'),
             ('AbsFlowAngle', 'Absolute flow angle', 'AbsFlowAngle'), ('RelFlowAngle', 'Relative flow angle', 'RelFlowAngle'))
             for side, place in (('In', 'at the inlet'), ('Out', 'at the outlet'))),
         ('TotalEntahalpyIn', 'Total enthalpy at the inlet', 'TotalEntahalpyIn'),       # the spelling of SU2
         ('TotalEnthalpyOut', 'Total enthalpy at the outlet', 'TotalEnthalpyOut'))
CFL = ('MIN_CFL', 'MAX_CFL', 'AVG_CFL', 'MIN_DELTA_TIME', 'MAX_DELTA_TIME')
LINEAR = ('', '_TURB', '_TRANS', '_SPECIES', '_HEAT')
SOLVER_NAMES = (*CFL, 'CFL_NUMBER', 'NONPHYSICAL_POINTS', 'DEFORM_ITER', 'DEFORM_RESIDUAL', *(
    n+p for p in LINEAR for n in ('LINSOL_ITER', 'LINSOL_RESIDUAL')))
EMPTY_HISTORY = 'The list of history fields is empty now, so the solver writes its own fields again.'
FILE_LOCKED = 'The program writes the forces to the history file of every run, because the force report reads them there.'
ONE_FORCE = ('The solver has one force total in a zone, over one list of boundaries. Separate values show the share of each '
             'boundary.')
SHARED = {FORCES: 'Forces and heat flux use the same boundaries.'}


def group_of(name):
    """The SU2 group that also writes a value without boundaries."""
    if name in CFL:
        return 'CFL_NUMBER'
    if name.startswith('LINSOL_'):
        return 'LINSOL'
    if name.startswith('DEFORM_'):
        return 'DEFORM'
    if name in {n for n, *_ in ROTOR_VALUES}:
        return 'ROTATING_FRAME'
    if name in {n for n, *_ in STRUCTURE_VALUES[3:]}:
        return 'STRUCT_COEFF'
    return 'TURBO_PERF' if name in every('turbo') else ''


def settles(kind, name):
    """Whether SU2 can stop on this value and average it over the time (HistoryFieldType COEFFICIENT)."""
    if kind in ('turbo', 'solver') or name in ('VMS', 'LOAD_INCREMENT', 'LOAD_RAMP'):
        return False
    return name != 'REFERENCE_FORCE'


def flow(case, scope):
    return case.get('SOLVER', scope).value in FLOW


def own(case, scope, key):
    """The entries of a list that this configuration sets itself. SU2 passes these two lists to no zone."""
    held = case.get(key, scope)
    return [str(k) for k in held.value] if key in case.keys(scope) and isinstance(held.value, (tuple, list)) else []


def marked(case, scope, key):
    return [str(m) for m in case.get(key, scope).value or () if str(m).upper() != 'NONE']


def refusal(case, scope, kind):
    """Why SU2 calculates no such value for this configuration, in words, or ''."""
    model = family(case, scope)
    if model.startswith('adjoint'):
        return 'An adjoint run writes gradients and residuals, not these values. Add the monitor to the direct run.'
    if kind == 'force':
        return '' if model in ('compressible', 'incompressible', 'nemo', 'dg') else 'Forces need a flow solver.'
    if kind == 'structure':
        return '' if model == 'structure' else 'These values need a structure solver.'
    if kind == 'rotor':
        return '' if model in ('compressible', 'incompressible', 'nemo') else 'Thrust and torque need a flow solver.'
    if kind == 'turbo':
        if model != 'compressible':
            return 'Turbomachinery values need a compressible flow solver.'
        return '' if case.get('MARKER_TURBOMACHINERY', scope).value or case.get('MARKER_TURBOMACHINERY').value else \
            'Define the inlet and outlet of the blade rows first (Turbomachinery in Cell Zone Conditions).'
    if kind == 'solver':
        return '' if model else 'Choose a solver first.'
    if kind == 'mass_flow':
        if model == 'dg':
            return 'The high-order solver does not calculate averages on boundaries.'
        return '' if model in ('compressible', 'incompressible', 'nemo') else 'Mass flow needs a flow solver.'
    if model in ('heat',) or model == 'structure' and coupled_heat(case, scope):
        return ''
    if model == 'structure':
        return 'This structure case has no temperature, so there is no heat flux.'
    if model == 'dg':
        return 'The high-order solver does not write a heat flux.'
    if not model:
        return 'Choose a flow, heat or structure solver first.'
    if str(case.get('SOLVER', scope).value).endswith('EULER') and not coupled_heat(case, scope):
        return 'A flow without viscosity has no heat flux at the walls.'
    if model == 'incompressible':
        from .operating import energy
        if not energy(case, scope)[0] and not coupled_heat(case, scope):
            return 'Turn on the energy equation first. Without it this flow has no heat flux.'
    return ''


def us(case, scope):
    return case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'


def flat(case, scope):
    """A plane case: SU2 takes one metre of depth. An axisymmetric mass flow goes all the way round."""
    return case.mesh_dimension(scope) == 2


def offered(case, scope, kind):
    """The values that SU2 fills for this configuration, each with its unit in the words."""
    if refusal(case, scope, kind) and (kind in PLAIN or not family(case, scope).startswith('adjoint')):
        return ()
    if kind in PLAIN:
        return plain_values(case, scope, kind)
    if kind == 'force':
        plane = 'Z' not in axes(case, scope)
        return tuple(Value(name, words, column, re.sub(r'^(MOMENT|FORCE)_(.)$', r'\1-\2', name)+'_ON_SURFACE'
                           if name != 'REFERENCE_FORCE' else '')
                     for name, words, column in FORCE_VALUES if not (plane and name in ONLY_3D))
    depth = ' per metre of depth' if flat(case, scope) else ''
    if kind == 'mass_flow':
        round_ = bool(case.get('AXISYMMETRIC', scope).value)
        unit = ('lbm/s per foot of depth' if flat(case, scope) and not round_ else 'lbm/s') if us(case, scope) else \
            'kg/s'+('' if round_ else depth)
        rows = [Value('SURFACE_MASSFLOW', f'Mass flow ({unit})', 'Avg_Massflow', 'SURFACE_MASSFLOW')]
        rows += [Value(name, words, column, name) for name, words, column in FLOW_VALUES]
        rows.append(Value(DROP, 'Pressure drop, second boundary minus first', 'Pressure_Drop', ''))
        labels = species_labels(case, scope) if family(case, scope).endswith('compressible') else ()    # CFlowOutput.cpp 83-131
        rows += [Value(SPECIES+n, f'Average mass fraction of species {n}', 'Avg_Species_'+n, SPECIES+n) for n in labels]
        if labels:
            rows.append(Value(SPECIES+'VARIANCE', 'Variance of the species (quality of mixing)', 'Species_Variance', SPECIES+'VARIANCE'))
        return tuple(rows)
    model, unit = family(case, scope), '' if us(case, scope) else f' (W{depth})'
    if model.endswith(('heat', 'structure')):           # CHeatOutput.cpp 110-111
        return (Value('TOTAL_HEATFLUX', 'Heat flow into the solid'+unit, 'HF', ''),
                Value('AVG_TEMPERATURE', 'Average temperature', 'AvgTemp', ''))
    rows = []
    if not str(case.get('SOLVER', scope).value).endswith('EULER'):
        area = '' if us(case, scope) else ' (W/m²)'
        rows = [Value('TOTAL_HEATFLUX', 'Heat flow from the fluid into the wall'+unit, 'HF', 'TOTAL_HEATFLUX_ON_SURFACE'),
                Value('MAXIMUM_HEATFLUX', 'Highest heat flux'+area, 'maxHF', 'MAXIMUM_HEATFLUX_ON_SURFACE')]
    if model.endswith('incompressible'):                # CFlowIncOutput.cpp 209-212
        rows.append(Value('AVG_TEMPERATURE', 'Average temperature', 'Temp', ''))
    return tuple(rows)


SPECIES = 'SURFACE_SPECIES_'


def plain_values(case, scope, kind):
    """The values without boundaries that this configuration has."""
    model, three = family(case, scope), 'Z' in axes(case, scope)
    if kind == 'structure':
        shape, layout = case.get('REFERENCE_GEOMETRY', scope).value, case.get('TOPOLOGY_OPTIMIZATION', scope).value
        rows = [r for r in STRUCTURE_VALUES if (shape or r[0] != 'REFERENCE_GEOMETRY') and
                (layout or r[0] not in ('VOLUME_FRACTION', 'TOPOL_DISCRETENESS'))]
    elif kind == 'rotor':                   # along -Z and about -Z in 3D, along -X in 2D
        where = {'THRUST': ' along negative Z' if three else ' along negative X', 'TORQUE': ' about negative Z'}
        rows = [(name, words+where.get(name, ''), column) for name, words, column in ROTOR_VALUES]
    elif kind == 'turbo':
        count = max(1, len(case.zone_scopes()))
        rows = [*MACHINE, *((f'{name}_{i}', words+(f', blade row {i}' if count > 1 else ''), f'{column}_{i}')
                            for i in range(1, count+1) for name, words, column in BLADE)]
    else:
        rows = _solver_values(case, scope, model)
    return tuple(Value(name, words, column, '') for name, words, column in rows)


def _solver_values(case, scope, model):
    """CFlowCompOutput.cpp 162-171, CFlowIncOutput.cpp 132-171, CFlowOutput.cpp 1224-1236, CHeatOutput.cpp 115-133."""
    flows = model in ('compressible', 'incompressible', 'nemo')
    rows = []
    if flows:
        rows += [('AVG_CFL', 'Average CFL number', 'Avg CFL'), ('MIN_CFL', 'Lowest CFL number', 'Min CFL'),
                 ('MAX_CFL', 'Highest CFL number', 'Max CFL')]
        if model != 'nemo':
            rows += [('MIN_DELTA_TIME', 'Smallest local time step', 'Min DT'), ('MAX_DELTA_TIME', 'Largest local time step', 'Max DT')]
        rows.append(('NONPHYSICAL_POINTS', 'Points with impossible values', 'Nonphysical_Points'))
    elif model in ('heat', 'dg'):
        rows.append(('CFL_NUMBER', 'CFL number', 'CFL number'))
    if model != 'dg':
        first = 'Linear_Solver_Iterations' if model in ('compressible', 'nemo') else 'LinSolIter'
        rows += [('LINSOL_ITER', 'Iterations of the linear solver', first),
                 ('LINSOL_RESIDUAL', 'Residual of the linear solver', 'LinSolRes')]
    parts = []
    if flows and turbulence(case, scope):
        parts.append(('_TURB', 'turbulence', 'Turb'))
    if flows and transition(case, scope):
        parts.append(('_TRANS', 'transition', 'Trans'))
    if flows and model != 'nemo' and species_labels(case, scope):
        parts.append(('_SPECIES', 'species', 'Species'))
    if model == 'incompressible' and coupled_heat(case, scope):
        parts.append(('_HEAT', 'heat', 'Heat'))
    for end, words, column in parts:
        rows += [('LINSOL_ITER'+end, f'Iterations of the linear solver, {words}', 'LinSolIter'+column),
                 ('LINSOL_RESIDUAL'+end, f'Residual of the linear solver, {words}', 'LinSolRes'+column)]
    if model in ('compressible', 'incompressible') and case.get('DEFORM_MESH', scope).value:
        rows += [('DEFORM_ITER', 'Iterations of the mesh deformation', 'DeformIter'),
                 ('DEFORM_RESIDUAL', 'Residual of the mesh deformation', 'DeformRes')]
    return rows


@cache
def every(kind):
    """All names of SU2 that belong to a kind."""
    if kind == 'structure':
        return frozenset(n for n, *_ in STRUCTURE_VALUES)
    if kind == 'rotor':
        return frozenset(n for n, *_ in ROTOR_VALUES)
    if kind == 'turbo':
        return frozenset([*(n for n, *_ in MACHINE), *(f'{n}_{i}' for n, *_ in BLADE for i in range(1, 21))])
    if kind == 'solver':
        return frozenset(SOLVER_NAMES)
    if kind == 'force':
        names = {n for n in FORCE_FIELDS}
        return names | {re.sub(r'^(MOMENT|FORCE)_(.)$', r'\1-\2', n)+'_ON_SURFACE' for n in names}
    if kind == 'mass_flow':
        return {n for n, *_ in FLOW_VALUES} | {'SURFACE_MASSFLOW', DROP, 'SPECIES_COEFF', 'SPECIES_COEFF_SURF', SPECIES+'VARIANCE'}
    return {'TOTAL_HEATFLUX', 'MAXIMUM_HEATFLUX', 'AVG_TEMPERATURE', 'TOTAL_HEATFLUX_ON_SURFACE',
            'MAXIMUM_HEATFLUX_ON_SURFACE'}


def tokens(kind, entries):
    """The entries of a list that belong to a kind."""
    mine = (every(kind) | set(KINDS[kind].groups))-{''}
    return [k for k in entries if k in mine or kind == 'mass_flow' and k.startswith(SPECIES)]


def reading(values, kind, entries):
    """(names of the values, whether each boundary has its own) that a list asks for."""
    held = set(tokens(kind, entries))
    if kind in PLAIN:
        return {v.name for v in values if v.name in held or group_of(v.name) in held}, False
    total, single = KINDS[kind].groups
    names = {v.name for v in values if total in held or v.name in held}
    if kind == 'mass_flow':
        species = {'SPECIES_COEFF', 'SPECIES_COEFF_SURF'} & held
        flows = {v.name for v in values if not v.name.startswith(SPECIES) and (total in held or v.each and single in held)}
        return ({v.name for v in values if v.name in held or species and v.name.startswith(SPECIES)} | flows), bool(held)
    apart = {v.name for v in values if v.each and (single in held or v.each in held)}
    return names | apart, bool(apart)


def written(values, kind, names, each, group=True):
    """The entries for these values. The whole set is the group of SU2, which the force report needs too."""
    if kind in PLAIN:
        return [v.name for v in values if v.name in names]
    total, single = KINDS[kind].groups
    whole = group and kind != 'mass_flow' and names >= {v.name for v in values}
    if whole:
        return [total]+([single] if each and any(v.each for v in values) else [])
    found = [v.name for v in values if v.name in names]
    if each and kind != 'mass_flow':
        found += [v.each for v in values if v.name in names and v.each]
    return found


def replaced(kind, entries, new, drop):
    """New entries at the place of the first old one, or at the end. Names that are not offered stay."""
    drop = set(drop) | set(new)
    if KINDS[kind].group in new and kind not in ('mass_flow', *PLAIN):        # the group writes these columns: once is enough
        drop |= {n for n in every(kind) if not n.endswith('_ON_SURFACE')}
    if kind not in PLAIN and KINDS[kind].groups[1] in new:
        drop |= {n for n in every(kind) if n.endswith('_ON_SURFACE')}
    at = next((i for i, k in enumerate(entries) if k in drop), len(entries))
    before = [k for k in entries[:at] if k not in drop]
    return [*before, *new, *(k for k in entries[at:] if k not in drop)]


def always(case, scope):
    """Whether the program adds all forces to the history of the run itself (force_output.missing)."""
    return (scope == 'master' and not case.zone_scopes() and not case.get('MULTIZONE').value and bool(marked(case, scope, FORCES))
            and family(case, scope) in ('compressible', 'incompressible', 'nemo', 'dg'))


def zoned(case, scope):
    from .original_commands_more import several_zones
    return several_zones(case)


def prints(case, scope):
    return not zoned(case, scope) or bool(case.get('WRT_ZONE_CONV', scope).value)


def writes(case, scope):
    return not zoned(case, scope) or bool(case.get('WRT_ZONE_HIST', scope).value)


def state(case, scope, kind):
    """What the lists say about one of the three kinds, or None when they say nothing."""
    own_file, own_screen = own(case, scope, 'HISTORY_OUTPUT'), own(case, scope, 'SCREEN_OUTPUT')
    file, screen = tokens(kind, own_file), tokens(kind, own_screen)
    held = marked(case, scope, KINDS[kind].markers) if KINDS[kind].markers else []
    values = offered(case, scope, kind)
    off = None if file or screen else plot_choice.switched_off(case, scope, KINDS[kind].ident)
    if off:
        file, screen = [k for _, k in off['history']], [k for _, k in off['screen']]
    if kind in PLAIN and not reading(values, kind, file or screen)[0]:
        return None
    if not file and not screen:
        model = family(case, scope)
        if not held or not values:
            return None
        if kind == 'heat_flux' and not model.endswith(('heat', 'structure')):
            return None                     # the list belongs to the forces
        if kind == 'force' and off is None and (any(tokens('heat_flux', k) for k in (own_file, own_screen)) or
                                                plot_choice.switched_off(case, scope, KINDS['heat_flux'].ident)):
            return None                     # the list belongs to the heat flux
        if kind == 'force' and off is None:
            from .monitor_reports import of, reads_forces
            if any(reads_forces(r) for r in of(case, scope).values()):
                return None                 # the list belongs to a report of a force or a heat flow
    names, each = reading(values, kind, file or screen)
    if not file and not screen:
        names = {v.name for v in values} if kind == 'force' else {values[0].name}
        each = kind == 'mass_flow'
    in_file = bool(file) and writes(case, scope) or kind == 'force' and always(case, scope)
    from . import monitor_options as options
    shown = [v.name for v in values if v.name in names]
    return dict(options.state(case, scope, KINDS[kind].ident, options.names(kind, shown), off), boundaries=held, values=[v.name for v in values if v.name in names], each_boundary=each,
                console=bool(screen) and prints(case, scope), file=in_file,
                plot=plotted(case, scope, KINDS[kind].ident, kind, in_file), listed=bool(file) and not off,
                printed=bool(screen) and not off, enabled=off is None)


def plotted(case, scope, ident, kind, file, expression=None):
    choice = plot_choice.chosen(case, scope, ident)
    if choice is None:
        choice = kind == 'force' or kind == 'point' and expression == 'PRESSURE'       # what a run draws by itself
    return bool(choice and file)


def rows(session):
    """The monitors of the page: the three kinds, then the outputs with a name."""
    from .original_commands_more import monitor_rows
    from .original_results import SPEC, described_row
    case, found = session.case, []
    custom = [described_row(session, row) for row in monitor_rows(session) if row['kind'] == 'custom']
    for scope in case.scopes():
        if not (scope == 'master' and case.zone_scopes()):
            found += [row(session, scope, kind) for kind in KINDS if state(case, scope, kind)]
        found += [r for r in custom if r['scope'] == scope and r['type'] in SPEC]
    return found


def row(session, scope, kind):
    """One of the three kinds in the form of monitors.get, without its etag."""
    from .original_commands_more import NO_FILE, ZONE_FILE
    from .original_results import ORIGIN, tagged
    case = session.case
    held = state(case, scope, kind)
    if held is None:
        raise ValueError(f'{KINDS[kind].ident!r} is not a monitor set in {scope}. Read monitors.list.')
    note = ''
    if held.pop('listed') and not held['file']:
        note = NO_FILE if scope == 'master' and case.zone_scopes() else ZONE_FILE
    held.pop('printed')
    held['columns'] = [v.column for v in offered(case, scope, kind) if v.name in held['values']]
    out = dict(id=KINDS[kind].ident, kind='history', type=kind, scope=scope, operation=None, expression=None, targets=[],
               in_history=held['file'] and held['enabled'], history_note=note, **held)
    if kind == 'force':
        origin = [case.get(k, scope) for k in ORIGIN]
        out['center_of_rotation'] = ([[float(v) for v in o.value] for o in origin]
                                     if all(o.is_set and o.value for o in origin) else None)
    return tagged(out)


# ------------------------------------------------------------ who else needs a boundary
def readers(case, scope, key):
    """The configurations that read the same list as this one."""
    where = 'master' if form.inherited(case, scope, key) else scope
    return where, [s for s in case.scopes() if s == where or where == 'master' and form.inherited(case, s, key)
                   and not (s == 'master' and case.zone_scopes())]


def needs(case, scope, key, marker, leaving, going=()):
    """Why a boundary stays in a shared list although the monitor ``leaving`` gives it up, in words, or ''.

    ``going`` are the user outputs that go with the same change."""
    from .aligned_lists import SHARED as ALIGNED
    from .motion_inputs import AEROELASTIC
    from .original_commands_more import _records
    where, scopes = readers(case, scope, key)
    names = {n for kind in KINDS if KINDS[kind].markers == key for n in every(kind)}
    word = re.compile(r'(?<![A-Za-z0-9_])('+'|'.join(map(re.escape, sorted(names, key=len, reverse=True)))+r')(?![A-Za-z0-9_])')
    for s in scopes:
        front = '' if len(case.scopes()) == 1 else f' in {"the whole case" if s == "master" else case.zone_filename(s)}'
        for kind, about in KINDS.items():
            if about.markers != key or s == scope and kind == leaving or s == 'master' and case.zone_scopes():
                continue
            listed = any(tokens(kind, own(case, s, k)) for k in ('HISTORY_OUTPUT', 'SCREEN_OUTPUT')) or \
                plot_choice.switched_off(case, s, about.ident) is not None
            if listed or s != scope and state(case, s, kind):
                return f'the monitor {about.label}{front} uses it'
        for k, what in (('OBJECTIVE_FUNCTION', 'the objective'), ('OPT_OBJECTIVE', 'the objective of the optimization'),
                        ('OPT_CONSTRAINT', 'a constraint of the optimization')):
            if case.is_set(k, s) and word.search(str(case.get(k, s).raw or '')):
                return f'{what}{front} uses it'
        if key == FORCES and case.get('FIXED_CL_MODE', s).value:
            return f'the run with a fixed lift coefficient{front} uses it'
        if case.is_set('CONV_FIELD', s) and word.search(str(case.get('CONV_FIELD', s).raw or '')):
            return f'the convergence check{front} uses its values'
        for name, _, expression, *_ in _records(case, s):
            if word.search(str(expression)) and not (s == scope and name in going):
                return f'the monitor {name}{front} uses its values'
        if key == FORCES and set(case.get('SURFACE_MOVEMENT', s).value or ()) & set(AEROELASTIC) \
                and marker in map(str, case.get('MARKER_MOVING', s).value or ()):
            return f'the aeroelastic motion{front} uses its forces'
    held = marked(case, where, key)
    for partner in ALIGNED.get(key, ()):
        if len(held) > 1 and case.is_set(partner, where) and len(case.get(partner, where).value or ()) == len(held):
            return 'another list has one value for each of these boundaries, such as the moment origins'
    return ''


def written_order(case, where, key, now, names, kept=()):
    from .boundary_form import outlet_first
    after = [m for m in now if m in names or m in kept] + [m for m in names if m not in now]
    return list(outlet_first(case, where, now, after)) if key == AVERAGES else after


def drop_words(case, scope, names):
    """Which boundary the solver subtracts from which (CFlowOutput.cpp 521-528)."""
    where = readers(case, scope, AVERAGES)[0]
    after = written_order(case, where, AVERAGES, marked(case, where, AVERAGES), names)
    return f'Pressure drop = {after[1]} minus {after[0]}.' if len(after) > 1 else 'A pressure drop needs two boundaries.'


def boundaries(case, scope, kind, names, going=(), leaving=None):
    """(edits, notes, reasons) for a new choice. The order of a list stays, because it decides signs and partners."""
    key = KINDS[kind].markers
    where = readers(case, scope, key)[0]
    now, notes, kept = marked(case, where, key), [], {}
    for marker in now:
        if marker not in names and (why := needs(case, scope, key, marker, leaving or kind, going)):
            kept[marker] = why
    after = written_order(case, where, key, now, names, kept)
    for marker, why in kept.items():
        notes.append(f'{marker} stays in the list, because {why}.')
    if after == now:
        return [], notes, bool(kept)
    if where != scope:
        notes.append('This zone uses the list of the whole case. The change holds for every zone that uses it.')
    edit = dict(scope=where, key=key)
    return [dict(edit, value='( '+', '.join(after)+' )', raw=True) if after else dict(edit, unset=True)], notes, bool(kept)


# ------------------------------------------------------------------- the two lists
def screen_list(case, scope):
    """The columns of the screen that are in force. SU2's own when the list is not set."""
    from .page_hints import defaults
    held = own(case, scope, 'SCREEN_OUTPUT') or [str(k) for k in defaults(case, scope, 'SCREEN_OUTPUT')]
    if not held:
        raise ValueError('The columns printed by default are not known for this solver. '
                         'Fill in Values Shown in the Console under More settings first.')
    return held


def edit(scope, key, entries):
    return dict(scope=scope, key=key, value='( '+', '.join(entries)+' )', raw=True) if entries else \
        dict(scope=scope, key=key, unset=True)


def zone_switches(case, scope, console, file):
    """In a zone of several, SU2 prints and writes only with two switches of that zone."""
    fields, notes = [], []
    if zoned(case, scope):
        if file and not writes(case, scope):
            fields.append(dict(scope=scope, key='WRT_ZONE_HIST', value='YES', raw=True))
            notes.append('This zone writes a history file of its own now.')
        if console and not prints(case, scope):
            fields.append(dict(scope=scope, key='WRT_ZONE_CONV', value='YES', raw=True))
            notes.append('This zone prints its own table to the console now.')
    return fields, notes


def named(entries, visible, old, new, on):
    """A list with or without the values of one user monitor. The group CUSTOM stands for all of them.

    ``visible`` are all outputs with a value to show, ``old`` and ``new`` the names of this monitor before and after,
    ``on`` is None to keep what the list does."""
    mine = {*old, *new}
    if 'CUSTOM' in entries:
        if on is not False:
            return entries
        at = entries.index('CUSTOM')
        entries = [*entries[:at], *(n for n in visible if n not in entries), *entries[at+1:]]
    at = next((i for i, k in enumerate(entries) if k in mine), None)
    on = at is not None if on is None else on
    left = [k for k in entries if k not in mine]
    if not on:
        return left
    at = len(left) if at is None else at
    return [*left[:at], *new, *left[at:]]


def switches(spec):
    """console, file and plot of the settings: True, False, or None to keep them."""
    given = {k: spec.get(k) for k in OUTPUTS}
    for name, value in given.items():
        if value is not None and type(value) is not bool:
            raise ValueError(f'{name} is true or false.')
    if given['plot'] and given['file'] is False:
        raise ValueError('A plot reads the history file. Turn on Write to file too.')
    if given['plot']:
        given['file'] = True
    return given


def plan(window, kind, scope, spec, create):
    """(edits, notes) for a new or changed monitor of the three kinds. Nothing is written."""
    from .original_results import center, history_list
    from .setup_ops import markers
    case, about = window.su2_document.session.case, KINDS[kind]
    values, held = offered(case, scope, kind), state(case, scope, kind)
    why = refusal(case, scope, kind)
    adjoint = family(case, scope).startswith('adjoint')
    given = switches(spec)
    if why and (not adjoint or create or any(given.values())):
        raise ValueError(why)
    if create and held and (about.ident if kind != 'heat_flux' else about.group) in own(case, scope, 'HISTORY_OUTPUT'):
        raise ValueError(f'The {about.label.lower()} monitor exists. The solver has one for each zone. Its id is {about.ident}. '
                         f'Use {"monitors.force.edit" if kind == "force" else "results.monitors.set"}.')
    if create and held and kind in PLAIN:
        raise ValueError(f'The monitor {about.label} exists. The program has one for each zone. Its id is {about.ident}. '
                         'Use results.monitors.set.')
    names, fields, notes = spec.get('boundaries'), [], []
    now = marked(case, scope, about.markers) if about.markers else []
    kept = False
    if kind in PLAIN:
        pass
    elif names is not None:
        known = markers(window, scope)
        if not isinstance(names, list) or not names or any(n not in known and n not in now for n in names) \
                or len(set(names)) != len(names):
            raise ValueError('boundaries is a list of different markers of this mesh zone: '+', '.join(known)+'.')
        if create and kind == 'force' and set(now)-set(names):
            raise ValueError(f'MARKER_MONITORING already names {", ".join(now)}, and SU2 has one list. '
                             'Omit boundaries, or change them with monitors.force.edit.')
        fields, notes, kept = boundaries(case, scope, kind, names)
    elif not now:
        raise ValueError('Supply boundaries, the markers whose '+('forces' if kind == 'force' else 'values')+' are summed.')
    if kind == 'force':
        fields += center(case, scope, spec.get('center_of_rotation'))
    count = len(names or now)
    if adjoint:
        return finish(fields, notes, kept, spec)
    old = set(held['values']) if held else set()
    wanted = spec.get('values')
    if wanted is None:
        whole = {v.name for v in values} if kind == 'force' else {values[0].name}
        wanted = whole if create and kind == 'force' else old or whole
    else:
        known = {v.name for v in values} | old | ({DROP} if kind == 'mass_flow' else set())
        if not isinstance(wanted, list) or not wanted or any(n not in known for n in wanted):
            raise ValueError('values is a list of names from monitors.choices: '+', '.join(sorted(known))+'.')
        wanted = set(wanted)
    from . import monitor_options as options
    before, after = ([v.name for v in values if v.name in chosen] for chosen in (old, wanted))
    before, after = options.names(kind, before), options.names(kind, after)
    more = options.check(case, scope, kind, after, spec)
    if DROP in wanted and count < 2:
        raise ValueError('A pressure drop needs two boundaries.')
    if DROP in wanted and DROP not in {v.name for v in values}:
        values = (*values, Value(DROP, '', 'Pressure_Drop', ''))
    each = spec.get('each_boundary')
    if each is not None and type(each) is not bool:
        raise ValueError('each_boundary is true or false.')
    if kind == 'mass_flow':
        if each is False:
            raise ValueError('The solver always writes the value of each boundary beside the total of an average.')
        each = True
    was = bool(held and held['each_boundary'])
    each = was if each is None else each
    if each and not any(v.each for v in values):
        raise ValueError('The solver has only the total here, no value for each boundary.')
    changed = wanted != old or each != was
    listed, printed = bool(held and held['listed']), bool(held and held['printed'])
    file = given['file']
    if file is False and kind == 'force' and always_after(case, scope):
        raise ValueError(FILE_LOCKED)
    # Without the parameter the group is written, as the force commands always did.
    listed_after = listed or create or kind == 'force' if file is None else file
    covered = file and held and held['file'] and not listed and not create and not changed      # the program adds them itself
    history = own(case, scope, 'HISTORY_OUTPUT')
    if listed_after and not covered and (not listed or changed):
        base = history_list(case, scope)
        single = [k for k in base if k in FORCE_FIELDS] if kind == 'force' else []
        new = written(values, kind, wanted, each)
        fields.append(edit(scope, 'HISTORY_OUTPUT', replaced(kind, base, new, owned(values, kind))))
        if single and about.group in new:
            notes.append(f'{about.group} writes {", ".join(single)} too. HISTORY_OUTPUT now names the group only, so each '
                         'column is written once.')
    elif listed and not listed_after:
        rest = replaced(kind, history, [], {*every(kind), *about.groups})
        fields.append(edit(scope, 'HISTORY_OUTPUT', rest))
        if not rest:
            notes.append(EMPTY_HISTORY)
    # A heat flux beside forces that no list names: name them, so that their monitor stays in the list.
    if kind == 'heat_flux' and create and always(case, scope) and state(case, scope, 'force') and \
            not any(tokens('force', own(case, scope, k)) for k in ('HISTORY_OUTPUT', 'SCREEN_OUTPUT')):
        last = fields[-1] if fields and fields[-1]['key'] == 'HISTORY_OUTPUT' else None
        if last:
            last['value'] = last['value'][:-2]+', AERO_COEFF )'
        else:
            fields.append(edit(scope, 'HISTORY_OUTPUT', [*history_list(case, scope), 'AERO_COEFF']))
    console = given['console']
    printed_after = printed if console is None else console
    if printed_after and not (printed and not changed):
        base = screen_list(case, scope)
        if printed:
            shown, apart = reading(values, kind, base)
            shown, apart = (shown-(old-wanted)) | (wanted-old), each if each != was else apart
        else:
            shown, apart = wanted, each
        if shown:
            fields.append(edit(scope, 'SCREEN_OUTPUT', replaced(
                kind, base, written(values, kind, shown, apart, group=False), owned(values, kind))))
    elif printed and not printed_after:
        fields.append(edit(scope, 'SCREEN_OUTPUT', replaced(
            kind, own(case, scope, 'SCREEN_OUTPUT'), [], {*every(kind), *about.groups})))
    if not listed_after and not printed_after and (create or listed or printed):
        raise ValueError('Choose Print to console or Write to file, or delete the monitor.')
    if more['time_average'] and not listed_after and not covered:
        raise ValueError('The time average is a column of the history file. Turn on Write to file too.')
    last = next((f for f in fields if f['key'] == 'HISTORY_OUTPUT'), None)
    base = history if last is None else [] if last.get('unset') else [k.strip() for k in last['value'][2:-2].split(',')]
    if more['time_average'] and not base:
        base = history_list(case, scope)
    if (new := options.averages(base, before, after, more['time_average'] if listed_after or covered else False)) != base:
        if last is not None:
            fields.remove(last)
        if new != history:
            fields.append(edit(scope, 'HISTORY_OUTPUT', new))
    fields += options.stop_fields(case, scope, before, after, more['stop'])
    if {'console', 'file'} & {k for k in spec if spec[k] is not None} or given['plot']:
        more, said = zone_switches(case, scope, given['console'], given['file'])
        fields, notes = fields+more, notes+said
    return finish(fields, notes, kept, spec)


def always_after(case, scope):
    return (scope == 'master' and not zoned(case, scope)
            and family(case, scope) in ('compressible', 'incompressible', 'nemo', 'dg'))


def owned(values, kind):
    """The entries that the window decides on. A held name without an offer, such as Buffet, stays."""
    return {*KINDS[kind].groups, *(v.name for v in values), *(v.each for v in values if v.each)}


def finish(fields, notes, kept, spec):
    if not fields and kept:
        raise ValueError(' '.join(notes))
    if not fields and spec.get('plot') is None and spec.get('average_over') is None:
        raise ValueError('Nothing to change.')
    return fields, notes


def remove(session, scope, kind):
    """Delete a monitor of the three kinds: its entries of both lists, and the boundaries that nothing else needs."""
    case, about = session.case, KINDS[kind]
    held = state(case, scope, kind)
    if held is None:
        raise ValueError(f'{about.ident!r} is not a monitor set in {scope}. Read monitors.list.')
    fields = []
    for key in ('HISTORY_OUTPUT', 'SCREEN_OUTPUT'):
        entries = own(case, scope, key)
        if tokens(kind, entries):
            mine = set(tokens(kind, entries))
            fields.append(edit(scope, key, [k for k in entries if k not in mine and not (
                k.startswith('TAVG_') and tokens(kind, [k[5:]]))]))
    from . import monitor_options as options
    more, notes = [], []
    if about.markers:
        more, notes, _ = boundaries(case, scope, kind, [])
    fields += more
    if fields:
        fields += options.stop_fields(case, scope, options.names(kind, held['values']), [], [])
    if not fields:
        raise ValueError(' '.join(notes))
    unset = [f['key'] for f in fields if f.get('unset')]

    def change(draft):
        for f in fields:
            if f.get('unset'):
                draft.unset(f['key'], f['scope'])
            else:
                session.write_field(draft, **f)
        plot_choice.forget(draft, scope, about.ident)
    session.edit('remove monitor '+about.label, change)
    if state(session.case, scope, kind):
        notes.append(f'{about.label} stays on this page as long as its boundaries are needed.')
    return dict(id=about.ident, scope=scope, kind='history', default_restored=[k for k in unset if k.endswith('_OUTPUT')],
                warnings=notes)


def console_columns(case, scope, kind, names, each, count):
    """How many columns a monitor adds to the console."""
    values = [v for v in offered(case, scope, kind) if v.name in names]
    return len(values)+(count*sum(bool(v.each) for v in values) if each else 0)
