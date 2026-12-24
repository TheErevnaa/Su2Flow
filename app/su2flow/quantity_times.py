"""Read-only frame selection shared by SU2Flow quantity calculations."""
from decimal import Decimal

from .series import time_key, timeline


def region(window, options):
    blocks = getattr(window, 'su2_blocks', {})
    if not blocks:
        raise ValueError('Load an SU2 solution first.')
    selected = options.get('region')
    if not selected:
        solution = getattr(window, 'su2_solution', None)
        if hasattr(solution, 'time'):  # A ZoneSnapshot selects its zone separately.
            selected = solution.selected
        elif len(blocks) == 1:
            selected = next(iter(blocks))
    if not isinstance(selected, str) or selected not in blocks:
        raise ValueError('Choose a zone in the loaded SU2 solution.')
    return selected


def _current(window):
    solution = getattr(window, 'su2_solution', None)
    if solution is None or not getattr(window, 'su2_blocks', None):
        raise ValueError('Load an SU2 solution first.')
    stamp = getattr(solution, 'time', getattr(solution, 'selected', None))
    return None if stamp is None else time_key(stamp)


def seconds(window):
    """Return real imported timestamps only. A steady snapshot has no time key."""
    if not getattr(window, 'su2_blocks', None) or getattr(window, 'su2_solution', None) is None:
        return []
    if _current(window) is None:
        return []
    values = getattr(window, 'su2_frames', {})
    return [stamp for stamp, _ in timeline(values.items())] if values else []


def frames(window, options, *, overTime=False):
    """Return (time key or None, blocks) pairs, with no viewport or reader changes."""
    current = _current(window)
    mode = options.get('timeMode') or 'current'
    if mode not in ('current', 'latest', 'time', 'range'):
        raise ValueError('Choose the current frame, latest frame, one time or a time range.')
    if current is None:
        if overTime or mode in ('time', 'range'):
            raise ValueError('Load a time series first. This SU2 snapshot has no recorded time.')
        return [(None, window.su2_blocks)]
    values = getattr(window, 'su2_frames', None)
    if not values:
        raise ValueError('The selected SU2 timeline is unavailable.')
    ordered = timeline(values.items())
    if mode == 'time':
        wanted = Decimal(time_key(options.get('timeValue')))
        result = [(t, b) for t, b in ordered if Decimal(t) == wanted]
    elif mode == 'range':
        low, high = (Decimal(time_key(options.get(key))) for key in ('timeFrom', 'timeTo'))
        if high < low:
            raise ValueError('The end of the time range precedes its start.')
        result = [(t, b) for t, b in ordered if low <= Decimal(t) <= high]
    elif overTime:
        result = ordered
    elif mode == 'latest':
        result = ordered[-1:]
    else:
        result = [(t, b) for t, b in ordered if Decimal(t) == Decimal(current)]
    if not result:
        raise ValueError('No imported SU2 frame matches this time selection.')
    return result
