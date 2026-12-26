"""The force coefficients that SU2Flow adds to the history of a run when boundaries are monitored.

The change is made in the configuration of the run only. The project keeps the list the user entered. The run log,
the manifest (``added_outputs``) and the help of the history list say so.
SU2 8.6.0 writes one column for each entry that matches (COutput.cpp 1140-1165), so an entry such as DRAG gives way
to its group. Its column stays.
"""
GROUPS = ('AERO_COEFF', 'AERO_COEFF_SURF')
NOTE = 'When boundaries are monitored, SU2Flow also writes their force coefficients to the history of every run.'


def missing(case):
    """The entries to add to the history list of this case, or ()."""
    from .output_choices import family
    if (case.zone_scopes() or case.get('MATH_PROBLEM').value != 'DIRECT' or not case.get('MARKER_MONITORING').value
            or family(case, 'master') not in ('compressible', 'incompressible', 'nemo', 'dg')):
        return ()
    held = names(case)
    if held is None:
        return ()
    wanted = list(GROUPS)
    if case.get('TIME_DOMAIN').value:       # the report needs the time of each step
        wanted += [name for name, group in (('CUR_TIME', 'TIME_DOMAIN'), ('TIME_ITER', 'ITER')) if group not in held]
    return tuple(name for name in wanted if name not in held)


def _single(name):
    """Whether an entry is a part of one of the two groups."""
    from .output_choices import FORCE_FIELDS
    return name in FORCE_FIELDS or name.endswith('_ON_SURFACE') and 'HEATFLUX' not in name


def names(case):
    """The history list of the case, or the one SU2 uses without it. None when it cannot be read."""
    from .page_hints import defaults
    if not case.is_set('HISTORY_OUTPUT'):
        return defaults(case, 'master', 'HISTORY_OUTPUT') or None
    value = case.get('HISTORY_OUTPUT').value
    return tuple(str(v) for v in value) if isinstance(value, (tuple, list)) else None


def add(session, configs, report):
    """Complete the staged configuration of a direct run."""
    more = missing(session.case) if report['mode'] == 'direct' else ()
    if not more:
        return
    from copy import deepcopy
    from .model import Session
    case = session.case
    copy = Session()
    copy.replace(deepcopy(case, {id(case.table): case.table}))
    wanted = ', '.join((*(name for name in names(case) if not _single(name)), *more))
    try:
        copy.apply_fields([dict(key='HISTORY_OUTPUT', value=f'( {wanted} )', raw=True)])
    except ValueError as exc:       # the text of the configuration cannot be changed safely
        report['warnings'].append(f'The force coefficients are not written to the history of this run. {exc}')
        return
    configs['case.cfg'] = copy.case.to_bytes('master')
    report['added_outputs'] = list(more)
