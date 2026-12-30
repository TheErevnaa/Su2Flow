"""What the pages say about SU2 8.6.0: defaults, signs, values in lists. Reads the case, never changes it."""

FLOW = ('EULER', 'NAVIER_STOKES', 'RANS', 'NEMO_EULER', 'NEMO_NAVIER_STOKES')
INC = ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
MARKER_BOXES = ('Boundary', 'Partner boundary')
ARROW = 'The arrow in each box lists the names for this case.'


# ---------------------------------------------------------------- boundaries
#: CIncNSSolver.cpp 567, CNSSolver.cpp 510 and 546, CHeatSolver.cpp 446: the flux is subtracted from the residual, so
#: a positive value adds heat to the zone.
HEAT = '0 is an insulated wall. A positive value heats this zone, a negative value cools it.'
#: CFEASolver.cpp 1988-1999 and 2038: load * multiplier along the direction, whose length does not matter.
#: CFEASolver.cpp 1993 and 2037 read nDim components.
VECTOR = 'The solver uses the direction only. Its length does not matter, but it cannot be 0.'
FLAT = 'Not used in 2D. The solver reads X and Y only.'
#: CEulerSolver.cpp 5351-5365 and 5436 multiply the speed by these numbers, CEulerSolver.cpp 6529 takes their ratio.
UNIT = 'The solver multiplies the speed by these numbers, so the squares of all parts must add up to 1.'
RATIO = 'The solver uses the tangential part divided by the normal part. The normal part cannot be 0.'
INTO = '1 is straight into the domain. '


def box_hint(key, label, dimension=None):
    """Tooltip of one value of a boundary condition, or ''."""
    if key == 'MARKER_HEATFLUX':
        return HEAT
    if key in ('MARKER_LOAD', 'MARKER_DISPLACEMENT'):
        if label == 'Multiplier':
            return 'The solver multiplies the value beside it by this number. 1 keeps the value.'
        if label == 'Direction Z' and dimension == 2:
            return FLAT
        if label.startswith('Direction '):
            return VECTOR
        return 'Per area of the undeformed surface, along the direction below.' if key == 'MARKER_LOAD' else \
            'Along the direction below.'
    if key in ('MARKER_RIEMANN', 'MARKER_GILES'):
        rule = UNIT if key == 'MARKER_RIEMANN' else RATIO
        if label.startswith('Normal part'):
            return INTO + rule
        if label.startswith('Angle towards the span'):          # CEulerSolver.cpp 6533 and 6565
            return 'Angle between the flow and the normal direction towards the span, in radians. 0 is no flow along the span.'
        return rule if 'part of the flow' in label or label.startswith('Flow direction ') else ''
    if key == 'MARKER_PRESSURE':
        return 'A positive value pushes against the surface.'
    if key == 'MARKER_INLET_TURBULENT' and label == 'Turbulence intensity':
        return 'A share: 0.05 stands for 5 %.'
    if key == 'MARKER_INLET_TURBULENT' and label == 'Turbulent to laminar viscosity ratio':
        return 'SU2 name NuFactor: the Spalart-Allmaras variable nu_tilde divided by the laminar viscosity nu.'
    return ''


#: CEulerSolver.cpp 7751-7760, CFlowOutput.cpp 2056, CIntegration.cpp 93-160 (no case for these two), CFVMFlowSolverBase.inl 1504.
WITHOUT = dict(
    supersonic_outlet='The solver takes all values from the flow inside. The flow must leave faster than sound.',
    nearfield='The flow passes through it. The solver reads the pressure there.',
    internal='The solver applies nothing at this boundary.',
    custom='The solver applies the exact solution of a verification case. It needs that solution to be chosen.')


def no_values(kind):
    """What the window says for a condition without a box."""
    if kind == 'farfield':
        return 'This boundary uses the free stream of the case.'
    return ' '.join(filter(None, ('This condition needs no values.', WITHOUT.get(kind))))


def blank(key, label, dimension=None):
    """Text of a box in a new record. Only for a value that SU2 does not read."""
    return '0' if key in ('MARKER_LOAD', 'MARKER_DISPLACEMENT') and label == 'Direction Z' and dimension == 2 else ''


def far_field(case, scope, kind):
    """What the group Free stream of far_field.py does not say. CIncEulerSolver.cpp 295 and 2447: the pressure is 0."""
    if kind != 'farfield':
        return []
    if case.get('SOLVER', scope).value in INC:
        return ['The gauge pressure at this boundary is 0.']
    if case.get('FIXED_CL_MODE', scope).value and case.get('SOLVER', scope).value in FLOW:
        return ['The run has a fixed lift coefficient, so the solver changes the angle of attack.']
    return []


def _tidy(text):
    head, dot, tail = str(text).partition('.')
    return head if dot and tail and not tail.strip('0') else str(text)


def values_of(session, scope, marker):
    """((label, text), ...) of the condition of one marker, in SU2 order."""
    from . import boundary_form as form
    owner, held = form.condition(session, scope, marker)
    spec = form.KIND_BY_NAME.get((held or {}).get('kind'))
    if spec is None:
        return ()
    index, row = form.row(session, owner, spec.key, marker)
    if not row:
        return ()
    texts = row[2 if spec.partner else 1:]
    return tuple((cell[0], str(text)) for cell, text in zip(form.boxes(session, owner, spec.key, index, row), texts)
                 if not form.not_used(cell[0]))


def short_values(values):
    """At most two numbers with a unit. A direction or a coefficient would only fill the line."""
    shown = []
    for label, text in values:
        name, found, unit = label.rpartition(' (')
        if found and unit.endswith(')') and not name.startswith(('Direction', 'Flow direction', 'Angle', 'Rotation', 'Translation')):
            shown.append(f'{_tidy(text)} {unit[:-1]}')
        elif label == 'Multiplier' and shown and _tidy(text) != '1':
            shown[-1] += f' × {_tidy(text)}'        # SU2 uses the product, so the value alone would mislead
    return ', '.join(shown[:2])


def line_values(values):
    """All numbers of a condition: '300 K', '10 m/s', 'direction 1 0 0'. A name stands before a number that needs it."""
    from .boundary_layout import rows
    held, parts = [], None
    for name, places in rows([label for label, _ in values]):
        texts = [_tidy(values[at][1]) for at in places]
        try:
            zero = not any(float(text) for text in texts)
        except ValueError:
            continue                            # a type, see kind_name
        base, found, unit = name.rpartition(' (')
        base, unit = (base, unit[:-1]) if found and unit.endswith(')') else (name, '')
        if base.endswith(' part of the flow direction'):         # one value for each box, one direction in the line
            if parts is None:
                held.append(parts := ['', 'direction', ''])
            parts[1] += ' ' + texts[0]
            continue
        base = base[:1].lower() + base[1:]
        if name == 'Multiplier':
            if held and texts[0] != '1':
                held[-1][1] += f' × {texts[0]}'      # SU2 uses the product, so the value alone would mislead
        elif len(places) == 1:
            held.append([base, ' '.join(filter(None, (texts[0], unit))), unit])
        elif not zero:
            held.append(['', ' '.join(filter(None, ('direction' if 'direction' in base.lower() else base, *texts, unit))), ''])
    units = [unit for _, _, unit in held if unit]
    return [f'{base} {text}' if base and (not unit or units.count(unit) > 1) else text for base, text, unit in held]


def kind_name(session, scope, marker, name):
    """'Velocity inlet' for an inlet of that type."""
    from . import boundary_form as form
    from .plain_names import of
    owner, held = form.condition(session, scope, marker)
    found = form.ALIGNED_KINDS.get((held or {}).get('kind'))
    text = of(found[1]).get(held.get(found[0]), '') if found else ''
    if not text:
        return name
    return text if name.lower() in text.lower() else f'{name}, {text[0].lower()}{text[1:]}'


def marker_line(session, scope, marker, caption):
    """The line below a marker in the boundary list: 'Velocity inlet, 300 K, 10 m/s, direction 1 0 0 · surface output'."""
    from . import boundary_choices, boundary_form as form, boundary_uses, inlet_profile
    name, master, _ = caption.partition(' · Whole case')
    try:
        held = form.condition(session, scope, marker)[1] or {}
        kind, partner = held.get('kind'), held.get('partner')
        file = inlet_profile.from_file(session.case, scope, kind)
        fixed = boundary_choices.choice_of(session, scope, marker, held) in boundary_choices.FIXED     # its name says the value
        parts = [kind_name(session, scope, marker, name) + (f' with {partner}' if partner else ''),
                 *([f'from file {file}'] if file else [] if fixed else line_values(values_of(session, scope, marker)))]
    except (ValueError, IndexError, KeyError, TypeError):
        parts = [name]                          # an unfinished record keeps its name only
    uses = boundary_uses.words(session.case, scope, marker)
    return ', '.join(parts) + master + (f' · {uses}' if uses else '')


def marker_tip(session, scope, marker, caption):
    from .boundary_uses import words
    used = words(session.case, scope, marker)
    used = [f'Used for: {used}'] if used else []
    try:
        return '\n'.join([caption, *(f'{label}: {text}' for label, text in values_of(session, scope, marker)), *used])
    except (ValueError, IndexError, KeyError, TypeError):
        return '\n'.join([caption, *used])


def region_title(case, zones, region):
    """'Zone 2 · solid.cfg' for the group of one mesh zone. The mesh name alone while no configuration is linked."""
    scopes = list(case.zone_scopes())
    names = [f'zone{z.zone_id}' for z in zones]
    if region not in names or len(scopes) != len(names):
        return region
    at=names.index(region)
    return f'Zone {at+1} · {case.zone_filename(scopes[at])}'


def mesh_markers(session, scope):
    """Markers of the loaded mesh that one configuration may name. [] without a mesh or while zones are not linked."""
    from su2flow_ui.app import app
    from .setup_ops import markers
    window = app.window
    document = getattr(window, 'su2_document', None)
    if document is None or document.session is not session:
        return []
    try:
        return markers(window, scope)
    except ValueError:
        return []


# --------------------------------------------------------------------- zones
def _count(n, word, many=''):
    return f'{n:,} {word if n == 1 else many or word + "s"}'


def zone_size(zone):
    """'Zone 2 · 1,521 cells · 4 boundaries' of one zone of the loaded mesh."""
    return f'Zone {zone.zone_id+1} · {_count(len(zone.elements), "cell")} · {_count(len(zone.markers), "boundary", "boundaries")}'


def zone_lines(zones, linked):
    """One line for each linked configuration, in the order of the mesh, and a sentence when the numbers differ.
    SU2 gives zone i of the mesh to file i of CONFIG_LIST (CDriver.cpp, one configuration for each zone)."""
    lines = [zone_size(z) for z in zones[:linked]]
    lines += ['not in the loaded mesh'] * (linked - len(lines)) if zones else [''] * linked
    note = ''
    if zones and linked and len(zones) != linked:
        note = f'The loaded mesh has {_count(len(zones), "zone")}, but {linked} ' + \
               ('configuration is' if linked == 1 else 'configurations are') + ' linked.'
    return lines, note


# ----------------------------------------------------------- default outputs
def _screen(case, scope, kind, zones):
    """The requestedScreenFields of the output classes in SU2_CFD/src/output."""
    unsteady = ('TIME_ITER',) if case.get('TIME_DOMAIN', scope).value else ()
    outer = ('OUTER_ITER',) if zones else ()
    head = (*unsteady, *outer, 'INNER_ITER')
    if kind in ('compressible', 'dg'):                      # CFlowCompOutput.cpp 43, CFlowCompFEMOutput.cpp 44
        return (*head, 'RMS_DENSITY', 'RMS_MOMENTUM-X', 'RMS_MOMENTUM-Y', 'RMS_ENERGY')
    if kind == 'incompressible':                            # CFlowIncOutput.cpp 55: no TIME_ITER
        return (*outer, 'INNER_ITER', 'RMS_PRESSURE', 'RMS_VELOCITY-X', 'RMS_VELOCITY-Y')
    if kind == 'heat':                                      # CHeatOutput.cpp 41
        return 'OUTER_ITER', 'INNER_ITER', 'RMS_TEMPERATURE'
    if kind == 'structure':                                 # CElasticityOutput.cpp 47-65, Z also for 2D
        large = case.get('GEOMETRIC_CONDITIONS', scope).value == 'LARGE_DEFORMATIONS'
        rms = ('RMS_UTOL', 'RMS_RTOL', 'RMS_ETOL') if large else ('RMS_DISP_X', 'RMS_DISP_Y', 'RMS_DISP_Z')
        heat = ('RMS_TEMPERATURE',) if case.get('WEAKLY_COUPLED_HEAT_EQUATION', scope).value else ()
        return (*head, *rms, *heat, 'VMS')
    if kind == 'nemo':                                      # CNEMOCompOutput.cpp 44
        from .output_choices import nemo_species
        return (*head, *('RMS_DENSITY_' + i for i in nemo_species(case, scope)), 'RMS_MOMENTUM-X', 'RMS_MOMENTUM-Y',
                'RMS_ENERGY')
    if kind == 'adjoint compressible' and case.get('MATH_PROBLEM', scope).value == 'DISCRETE_ADJOINT':
        return (*head, 'RMS_ADJ_DENSITY', 'RMS_ADJ_MOMENTUM-X', 'SENS_GEO', 'SENS_AOA')     # CAdjFlowCompOutput.cpp 44
    if kind == 'adjoint incompressible':                    # CAdjFlowIncOutput.cpp 50
        return (*head, 'RMS_ADJ_PRESSURE', 'RMS_ADJ_VELOCITY-X', 'SENS_GEO', 'SENS_AOA')
    if kind == 'adjoint heat':                              # CAdjHeatOutput.cpp 44: no TIME_ITER
        return (*outer, 'INNER_ITER', 'RMS_ADJ_TEMPERATURE', 'SENS_GEO')
    return ()


def _history(case, scope, kind):
    """COutput.cpp 2207, and SENSITIVITY in the adjoint classes."""
    if kind == 'adjoint structure':                         # CAdjElasticityOutput.cpp 45
        return 'ITER', 'RESIDUALS', 'SENSITIVITY'
    time = ('CUR_TIME',) if case.get('TIME_DOMAIN', scope).value else ()
    return ('ITER', *time, 'RMS_RES', *(('SENSITIVITY',) if kind.startswith('adjoint') else ()))


def _volume(case, scope, kind):
    if kind.startswith('adjoint'):
        return 'COORDINATES', 'SOLUTION', 'SENSITIVITY'
    if kind == 'heat':                                      # CHeatOutput.cpp 47
        return 'COORDINATES', 'SOLUTION'
    if kind == 'structure':                                 # CElasticityOutput.cpp 67
        more = ('TOPOLOGY',) if case.get('TOPOLOGY_OPTIMIZATION', scope).value else ()
        heat = ('PRIMITIVE',) if case.get('WEAKLY_COUPLED_HEAT_EQUATION', scope).value else ()
        return ('COORDINATES', 'SOLUTION', 'STRESS', *more, *heat)
    return ('COORDINATES', 'SOLUTION', 'PRIMITIVE', *(('AUXILIARY',) if kind == 'nemo' else ()))


def defaults(case, scope, key):
    """The entries SU2 uses while a list is not set. () when they are not known for this case."""
    if key == 'OUTPUT_FILES':
        return 'RESTART', 'PARAVIEW', 'SURFACE_PARAVIEW'    # CConfig.cpp 3736-3742
    if key not in ('HISTORY_OUTPUT', 'SCREEN_OUTPUT', 'VOLUME_OUTPUT'):
        return ()
    zones = len(case.zone_scopes())
    if scope == 'master' and zones:                         # CMultizoneOutput.cpp 46-63
        unsteady = bool(case.get('TIME_DOMAIN').value)
        if key == 'HISTORY_OUTPUT':
            return ('ITER', *(('CUR_TIME',) if unsteady else ()),
                    *(name for i in range(zones) for name in (f'BGS_RES[{i}]', f'AVG_RES[{i}]')))
        if key == 'SCREEN_OUTPUT':
            return (*(('TIME_ITER',) if unsteady else ()), 'OUTER_ITER', *(f'AVG_BGS_RES[{i}]' for i in range(zones)))
        return ()
    from .output_choices import family
    kind = family(case, scope)
    if not kind or kind.startswith('adjoint') and case.get('MATH_PROBLEM', scope).value != 'DISCRETE_ADJOINT':
        return ()
    if key == 'HISTORY_OUTPUT':
        return _history(case, scope, kind)
    return _screen(case, scope, kind, zones) if key == 'SCREEN_OUTPUT' else _volume(case, scope, kind)


def default_text(case, scope, key):
    if scope != 'master' and key in ('OUTPUT_FILES', 'VOLUME_OUTPUT') and case.is_set(key, 'master'):
        return 'While this list is empty, the list for the whole case applies.'       # CConfig.cpp 3475-3488
    names = defaults(case, scope, key)
    if not names:
        return ''
    verb = 'shows' if key == 'SCREEN_OUTPUT' else 'writes'
    if key == 'OUTPUT_FILES':
        from .plain_names import name
        return f'While this list is empty, the solver {verb} ' + ', '.join(name(key, n) for n in names) + '.'
    return f'While this list is empty, the solver {verb} its default fields.\nSU2 names: ' + ', '.join(names)


def helped(case, scope, key, text):
    """The help of one row with the way that this window offers, instead of a command line."""
    text = text.replace('; SU2_CFD -d lists the available fields.', '. ' + ARROW)
    more = default_text(case, scope, key)
    if key == 'HISTORY_OUTPUT':
        from .force_output import NOTE
        more = f'{NOTE}\n{more}' if more else NOTE
    return text + ('\n' + more if more else '')


def short_first(options):
    """A name before the longer names that start with it: typing RESTART then finds RESTART, not RESTART_ASCII."""
    result = []
    for name in options:
        at = next((i for i, other in enumerate(result) if other.startswith(name + '_')), len(result))
        result.insert(at, name)
    return result


# ------------------------------------------------------------------ Run page
def iterations(case):
    """What limits a run (CConfig.cpp 4649-4668, CSinglezoneDriver.cpp 277, CMultizoneDriver.cpp 651)."""
    def number(key):
        return int(case.get(key).value or 0)
    coupled = bool(case.zone_scopes()) or bool(case.get('MULTIZONE').value)
    steps = _count(number('TIME_ITER'), 'time step') if case.get('TIME_DOMAIN').value else ''
    if coupled:
        text = _count(number('OUTER_ITER'), 'outer iteration')
    elif steps:
        text = _count(number('INNER_ITER'), 'inner iteration')
    else:
        text = _count(number('INNER_ITER' if case.is_set('INNER_ITER') else 'ITER'), 'iteration')
    return f'Up to {steps}, {text} each' if steps else 'Up to ' + text


def run_summary(session, window=None):
    """'4 zones · Validate: 1 error, 2 notes'. ``Validate`` shows them in words."""
    from .setup_check import blockers
    zones = len(session.case.zone_scopes()) or 1
    rows = blockers(session, window)
    errors = sum(row['severity'] == 'error' for row in rows)
    found = [_count(errors, 'error')] * (errors > 0) + [_count(len(rows)-errors, 'note')] * (len(rows) > errors)
    return f'{_count(zones, "zone")} · Validate: ' + (', '.join(found) or 'no notes')
