"""What the project keeps for each monitor beside the configuration: whether it is drawn, and what it had when it was
switched off.

Both sit on the case, so Undo and Redo restore them with the settings, and setup_charts puts them into the display
record of the project. Without a choice a run draws what it always drew: forces, moments and pressure probes.
monitor_display makes the charts.
"""
NAME = 'su2flow_plots'
RECORD = 'monitor_plots'
OFF = 'su2flow_off'             # {(place, id): {'history': [[index, name]], 'screen': [[index, name]]}}
OFF_RECORD = 'monitors_off'
AVERAGE = 'su2flow_averages'    # {(place, id): number of iterations of the average that the chart draws}
AVERAGE_RECORD = 'monitor_averages'


def held(case):
    return getattr(case, NAME, None) or {}


def state(case):
    """For the comparison of two cases."""
    return [sorted(held(case).items()), sorted(everything_off(case).items()), sorted(averages(case).items())]


def carry(old, new):
    """The saved or rebuilt form of the same case keeps the choices."""
    setattr(new, NAME, dict(held(old)))
    setattr(new, OFF, dict(everything_off(old)))
    setattr(new, AVERAGE, dict(averages(old)))
    return new


def place(case, scope):
    return 'master' if scope == 'master' else case.zone_filename(scope)


def chosen(case, scope, ident):
    """True, False, or None when nobody chose."""
    return held(case).get((place(case, scope), ident))


def put(case, scope, ident, on):
    """Store one choice, or forget it with None."""
    found = dict(held(case))
    if on is None:
        found.pop((place(case, scope), ident), None)
    else:
        found[place(case, scope), ident] = bool(on)
    setattr(case, NAME, found)


def everything_off(case):
    return getattr(case, OFF, None) or {}


def switched_off(case, scope, ident):
    """The entries that a monitor had in the two lists before it was switched off, or None."""
    return everything_off(case).get((place(case, scope), ident))


def put_off(case, scope, ident, entries):
    found = dict(everything_off(case))
    if entries is None:
        found.pop((place(case, scope), ident), None)
    else:
        found[place(case, scope), ident] = entries
    setattr(case, OFF, found)


def averages(case):
    return getattr(case, AVERAGE, None) or {}


def average(case, scope, ident):
    """Over how many iterations the chart averages this monitor, 0 for none."""
    return averages(case).get((place(case, scope), ident), 0)


def put_average(case, scope, ident, count):
    found = dict(averages(case))
    found.pop((place(case, scope), ident), None)
    if count:
        found[place(case, scope), ident] = int(count)
    setattr(case, AVERAGE, found)


def forget(case, scope, ident):
    put(case, scope, ident, None)
    put_average(case, scope, ident, 0)
    put_off(case, scope, ident, None)


def rename(case, scope, old, new):
    if old != new and (count := average(case, scope, old)):
        put_average(case, scope, old, 0)
        put_average(case, scope, new, count)
    entries = switched_off(case, scope, old)
    if entries is not None and old != new:
        put_off(case, scope, old, None)
        put_off(case, scope, new, {k: [[at, new if name == old else name] for at, name in v] for k, v in entries.items()})
    value = chosen(case, scope, old)
    if value is not None and old != new:
        put(case, scope, old, None)
        put(case, scope, new, value)


def record(case):
    """The rows for the project file."""
    return [[where, ident, on] for (where, ident), on in sorted(held(case).items())]


def read(rows):
    if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 3 and isinstance(r[0], str)
                                             and isinstance(r[1], str) and type(r[2]) is bool for r in rows):
        raise ValueError('Invalid saved choice of monitor plots.')
    return {(where, ident): on for where, ident, on in rows}


def record_off(case):
    return [[where, ident, entries] for (where, ident), entries in sorted(everything_off(case).items())]


def read_off(rows):
    def entries(value):
        return isinstance(value, dict) and set(value) == {'history', 'screen'} and all(
            isinstance(v, list) and all(isinstance(r, list) and len(r) == 2 and (r[0] is None or type(r[0]) is int)
                                        and isinstance(r[1], str) for r in v) for v in value.values())
    if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 3 and isinstance(r[0], str)
                                             and isinstance(r[1], str) and entries(r[2]) for r in rows):
        raise ValueError('Invalid saved list of monitors that are switched off.')
    return {(where, ident): value for where, ident, value in rows}


def record_averages(case):
    return [[where, ident, count] for (where, ident), count in sorted(averages(case).items())]


def read_averages(rows):
    if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 3 and isinstance(r[0], str)
                                             and isinstance(r[1], str) and type(r[2]) is int and r[2] > 1 for r in rows):
        raise ValueError('Invalid saved averages of monitors.')
    return {(where, ident): count for where, ident, count in rows}
