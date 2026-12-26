"""Switch a monitor off without deleting it.

SU2 has no such switch. Off means that the names of the monitor leave the lists of the history file and the screen. The
definition (CUSTOM_OUTPUTS) and the boundaries stay in the configuration, and the project keeps the names with their
places, so switching it on again gives the same lists back.
"""
from . import monitor_kinds as kinds, plot_choice

LISTS = (('history', 'HISTORY_OUTPUT'), ('screen', 'SCREEN_OUTPUT'))


def _taken(case, scope, ident):
    """({list: [[place, name], ...]}, {list: what is left}) of a monitor that is on."""
    from . import monitor_reports as reports
    from .original_commands_more import _records
    gone, left, rows = {}, {}, _records(case, scope)
    found = reports.of(case, scope, rows)
    shown = found[ident].shown if ident in found else [ident]
    for name, key in LISTS:
        entries = kinds.own(case, scope, key)
        if ident in kinds.IDS:
            kind = kinds.IDS[ident]
            mine = {k for k in entries if kinds.tokens(kind, [k.removeprefix('TAVG_')])}
            gone[name] = [[i, k] for i, k in enumerate(entries) if k in mine]
            left[name] = [k for k in entries if k not in mine]
        else:
            mine = {*shown, *('TAVG_'+n for n in shown)}
            left[name] = [k for k in kinds.named(entries, reports.visible(rows, found), shown, [], False) if k not in mine]
            gone[name] = [[i, k] for i, k in enumerate(entries) if k in mine or k == 'CUSTOM']
    return gone, left


def put(window, ident, on, scope):
    """True when the state changed, False when not, None when ``ident`` is no monitor of the page."""
    from . import monitor_reports as reports
    from .original_commands_more import _records
    from .original_results import SPEC, find, store
    session = window.su2_document.session
    case = session.case
    try:
        row = find(session, ident, scope)
    except ValueError:
        return None
    if row['type'] not in SPEC:
        return None
    if row['enabled'] == on:
        return False
    edits, entries = [], None
    if on:
        held = plot_choice.switched_off(case, scope, ident)
        if held is None:                            # the configuration defines it and lists it nowhere
            held = {'history': [[None, n] for n in ([ident] if ident in kinds.IDS else row['columns'])], 'screen': []}
        for name, key in LISTS:
            if not held[name]:
                continue
            now = list(kinds.own(case, scope, key))
            if not now and (name == 'history' or held[name][0][0] is None):
                now = _in_force(case, scope, key)
            for at, entry in held[name]:
                if entry == 'CUSTOM':               # the group stood for every output of this kind
                    rows = _records(case, scope)
                    others = [n for n in reports.visible(rows, reports.of(case, scope, rows)) if n not in row['columns']]
                    if now[at:at+len(others)] == others:
                        now[at:at+len(others)] = ['CUSTOM']
                        continue
                    now += [n for n in row['columns'] if n not in now]
                    continue
                if entry not in now:
                    now.insert(len(now) if at is None else min(at, len(now)), entry)
            edits.append(kinds.edit(scope, key, now))
    else:
        entries, left = _taken(case, scope, ident)
        if entries['history'] and not left['history']:
            raise ValueError('The history list would be empty and the solver would write its default. Add another output first.')
        edits = [kinds.edit(scope, key, left[name]) for name, key in LISTS if entries[name]]
    before = session.case
    if edits:
        store(window, edits)
    if session.case is before:
        session.edit(f'switch {ident} {"on" if on else "off"}', lambda draft: plot_choice.put_off(draft, scope, ident, entries))
    else:
        plot_choice.put_off(session.case, scope, ident, entries)
    return True


def _in_force(case, scope, key):
    from .original_results import history_list
    return list(history_list(case, scope) if key == 'HISTORY_OUTPUT' else kinds.screen_list(case, scope))


def changed_while_off(window, kind, scope, spec, name, ident, write):
    """Change a monitor that is off, and leave it off. One step for Undo."""
    from .original_results import find
    session = window.su2_document.session
    held = session.case, list(session.undo_stack), list(session.redo_stack)
    try:
        put(window, ident, True, scope)
        done = write(window, kind, scope, spec, name, ident)
        put(window, done['id'], False, scope)
    except Exception:
        session.case, session.undo_stack[:], session.redo_stack[:] = held
        session.changed('undo')
        raise
    session.undo_stack[:] = (held[1]+[held[0]])[-session.history_limit:]
    return dict(find(session, done['id'], scope), warnings=done['warnings'])
