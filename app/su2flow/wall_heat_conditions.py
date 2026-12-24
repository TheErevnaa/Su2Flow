"""Consumer checks for the SU2 8.6.0 Maxwell wall and extra heat-zone output."""

WALL = 'MARKER_SMOLUCHOWSKI_MAXWELL'
ISOTHERMAL = 'MARKER_ISOTHERMAL'
EXTRA = 'EXTRA_HEAT_ZONE_OUTPUT'
NEMO = 'NEMO_NAVIER_STOKES'
FIELDS = frozenset((WALL,))
HEAT_NOTE = ('SU2 8.6.0 accepts this setting, but no additional screen output was observed. '
             'Use SCREEN_OUTPUT for zone variables or WRT_ZONE_HIST for zone histories.')


def guidance(key):
    if key == WALL:
        return ('\nUse non-ionized NEMO_NAVIER_STOKES. SU2 8.6.0 uses a single temperature for '
                'all Maxwell walls. MARKER_ISOTHERMAL shares the same temperature storage.')
    if key == EXTRA:
        return '\n' + HEAT_NOTE
    return ''


def restrict(case, active):
    for scope, keys in active.items():
        if case.get('SOLVER', scope).value == NEMO:
            continue
        if scope == 'master' and any(case.get('SOLVER', zone).value == NEMO and WALL not in case.keys(zone)
                                     for zone in case.zone_scopes()):
            continue
        keys.discard(WALL)


def audit(case, scope, mode):
    if mode == 'deformation':
        return [], []
    errors, notes = [], []
    if EXTRA in case.keys(scope) and case.get(EXTRA, scope).value not in (None, -1):
        notes.append(EXTRA + ' / ' + HEAT_NOTE)
    if scope == 'master' and case.zone_scopes():
        return errors, notes
    wall = case.get(WALL, scope)
    if not wall.value or wall.read_only:
        return errors, notes
    solver = case.get('SOLVER', scope).value
    issue = ''
    if solver != NEMO:
        issue = 'Only NEMO_NAVIER_STOKES implements this wall. Choose a supported wall for the current solver.'
    elif case.get('IONIZATION', scope).value:
        issue = 'The SU2 8.6.0 Maxwell wall rejects ionization. Choose a compatible wall or physical model.'
    else:
        # Both options register Isothermal_Temperature. GetIsothermal_Temperature
        # searches only the isothermal marker names, then falls back to slot 0.
        temps = {float(row.values[0]) for row in wall.value}
        other = case.get(ISOTHERMAL, scope)
        if len(temps) > 1:
            issue = ('SU2 8.6.0 uses one temperature for all Maxwell walls. '
                     'Use equal temperatures or change the wall model.')
        elif other.value and not other.read_only:
            if float(other.value[0].values[0]) not in temps:
                issue = ('Maxwell walls and the first MARKER_ISOTHERMAL share the same temperature '
                         'in SU2 8.6.0. Different settings can overwrite each other. Review both wall models.')
            else:
                notes.append(WALL + ' / Review mixed walls. MARKER_ISOTHERMAL and Maxwell share '
                             'temperature storage in SU2 8.6.0. Verify the individual wall temperatures.')
    if issue:
        # A shared master marker can belong to a different physical zone. Its
        # presence in an unrelated zone's mesh cannot be inferred from a CFG.
        inherited_elsewhere = (solver != NEMO and wall.inherited_from and
                               any(case.get('SOLVER', z).value == NEMO and WALL not in case.keys(z)
                                   for z in case.zone_scopes()))
        target = notes if mode == 'check' or inherited_elsewhere else errors
        target.append(WALL + ' / ' + issue)
    return errors, notes
