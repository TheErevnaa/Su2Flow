"""Input dependencies of SU2 8.6.0 CFlowOutput::SetCpInverseDesign."""
OBJECTIVE = 'INVERSE_DESIGN_PRESSURE'


def audit(case, scope, mode, require, errors, warnings, extras):
    def get(key):
        return case.get(key, scope).value

    optimizing = mode == 'optimization'
    goal = optimizing and any(row.name == OBJECTIVE for key in ('OPT_OBJECTIVE', 'OPT_CONSTRAINT')
                              for row in case.get(key).value or ())
    outputs = set(get('HISTORY_OUTPUT') or ()) | set(get('SCREEN_OUTPUT') or ())
    explicit = get('INV_DESIGN_CP') or OBJECTIVE in (get('OBJECTIVE_FUNCTION') or ()) or goal
    if not explicit and not outputs.intersection((OBJECTIVE, 'CP_DIFF')):
        return

    prefix = scope + ' / INV_DESIGN_CP / '
    if get('SOLVER') not in ('EULER','NAVIER_STOKES','RANS','NEMO_EULER','NEMO_NAVIER_STOKES'):
        warnings.append(prefix + 'The SU2 8.6.0 Cp target reader is in the compressible flow and NEMO outputs. '
                        'Check this solver before interpreting Cp_Diff.')
        return
    if optimizing and not get('INV_DESIGN_CP'):
        (errors if goal else warnings).append(prefix + 'Set INV_DESIGN_CP=YES for the Python driver to carry '
                                               'TargetCp.dat into design evaluations.')
    warnings.append(prefix + 'A missing target can produce a zero Cp_Diff. Check global point IDs, coordinates, '
                    'pressure and Cp against the monitored wall before using the result.')
    reason = scope + ' inverse pressure target'
    if not case.get('TIME_DOMAIN').value:
        require('TargetCp.dat', reason)
        return
    if optimizing:
        errors.append(prefix + 'The SU2 8.6.0 shape driver registers TargetCp.dat only. '
                      'It cannot supply numbered time-step targets automatically.')
        return
    start = int(case.get('RESTART_ITER').value or 0) if case.get('RESTART_SOL').value else 0
    end = int(case.get('TIME_ITER').value or 0)
    if start < 0 or end <= start:
        errors.append(prefix + 'Check TIME_ITER and RESTART_ITER for a nonempty time interval.')
        return
    if end - start > 10000:
        # Avoid allocating an unbounded manifest from a single imported integer.
        supplied = set(extras or ())
        if end - start > len(supplied) or any(f'TargetCp_{i:05d}.dat' not in supplied for i in range(start, end)):
            errors.append(prefix + f'Add all {end-start} numbered TargetCp files explicitly for this large series '
                          f'from TargetCp_{start:05d}.dat to TargetCp_{end-1:05d}.dat.')
            return
    for index in range(start, end):
        require(f'TargetCp_{index:05d}.dat', reason)
