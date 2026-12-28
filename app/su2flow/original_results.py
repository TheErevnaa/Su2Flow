"""Monitor, result, plot, report and workflow commands that SU2Flow covered only in part.

A monitor is a CUSTOM_OUTPUTS record listed in HISTORY_OUTPUT, or the AERO_COEFF group for forces. Each edit is
planned, tried on a copy of the case and written as one undo step. References are to the SU2 8.6.0 source.
"""
import asyncio
from hashlib import sha256
from inspect import iscoroutine
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

from .original_commands_more import (COUNT, FLAG, NAMES, NOTE, OBJECTS, _history, _records, _uses,
                                     existing_files, listing, loaded, mesh_info, monitor_rows, patches, region_name,
                                     try_fields)
from .monitor_options import OPTIONS
from .monitor_reports import SETTINGS, TYPES
from .output_symbols import FLOW
from .setup_ops import CONFIRM, SCOPE, TEXT, check_scope, confirmed, contract, markers, result, session_of

# COutput.cpp 2228-2236. Macro is no monitor and Function reads other outputs.
OPERATIONS = {'point': ('Probe',), 'surface': ('AreaAvg', 'AreaInt', 'MassFlowAvg', 'MassFlowInt'), 'function': ('Function',)}
OUTPUTS = ('console', 'file', 'plot')          # what every monitor can do with its values
REST = (*OUTPUTS, *OPTIONS)
SPEC = {'point': ('field', 'coordinate', *REST), 'surface': (*SETTINGS['surface'], *REST),
        'function': ('field', *REST), 'force_report': (*SETTINGS['force_report'], *REST),
        'force': ('boundaries', 'center_of_rotation', 'values', 'each_boundary', *REST),
        'mass_flow': ('boundaries', 'values', *REST), 'heat_flux': ('boundaries', 'values', 'each_boundary', *REST),
        **{k: ('values', *REST) for k in ('structure', 'rotor', 'turbo', 'solver')}}
LABELS = {'point': 'Point', 'surface': 'Surface report', 'function': 'Formula', 'force_report': 'Force report',
          'force': 'Forces', 'mass_flow': 'Flow through boundaries', 'heat_flux': 'Heat flux', 'structure': 'Structure',
          'rotor': 'Rotor and propeller', 'turbo': 'Turbomachinery', 'solver': 'Solver values'}
# CFlowOutput.cpp 1834-1854: history columns of the AERO_COEFF group, one total over MARKER_MONITORING.
FORCE = 'AERO_COEFF'
FORCE_COLUMNS = ('RefForce', 'CD', 'CL', 'CSF', 'CMx', 'CMy', 'CMz', 'CFx', 'CFy', 'CFz', 'CEff')
ORIGIN = tuple('REF_ORIGIN_MOMENT_' + axis for axis in 'XYZ')
RESIDUAL = re.compile(r'^(rms|max|bgs)\[', re.I)
GROUPS = {'RMS_RES': 'rms[', 'MAX_RES': 'max[', 'BGS_RES': 'bgs['}
SOLID = {'ELASTICITY', 'HEAT_EQUATION'}
IMAGE, TABLE, VIDEO = ('.png', '.svg', '.pdf'), ('.csv', '.txt', '.md'), ('.mp4', '.gif', '.png')
SNAPSHOT = dict(scale=(1, 8), quality=(1, 100), dpi=(0, None), samples=(0, None), transparent=None, white_paper=None,
                include_legend=None, include_annotations=None)
# Reads that need no configuration, so desktop_api answers them while an edit is pending.
DIRECT = frozenset('''monitoring.residuals.get results.context.fields results.context.times
results.context.resolve_time results.media.validate_screenshot results.reports.case_report_output_path
results.graphic_view.video_record'''.split())


# ----------------------------------------------------------- monitor records
def kind_of(row):
    if row['kind'] == 'history':
        return 'force' if row['id'] == FORCE else 'history'
    return next((k for k, ops in OPERATIONS.items() if row['operation'] in ops), 'macro')


def listed_in(case, row):
    held = _history(case, row['scope'])
    return 'CUSTOM' in held or row['id'] in held


def described_row(session, row):
    from . import monitor_options, monitor_reports, plot_choice
    out = dict(row, type=kind_of(row))
    shown = [row['id']]
    if out['type'] in ('surface', 'function'):
        held = monitor_reports.of(session.case, row['scope']).get(row['id'])
        if held is not None:
            shown = list(held.shown)
            out.update(held.spec, type=held.kind, members=list(held.members), history_note=' '.join(
                filter(None, (row['history_note'], held.note))))
    if out['type'] == 'force':
        case, scope = session.case, row['scope']
        out['boundaries'] = [str(m) for m in case.get('MARKER_MONITORING', scope).value or ()]
        origin = [case.get(k, scope) for k in ORIGIN]
        out['center_of_rotation'] = ([[float(v) for v in o.value] for o in origin]
                                     if all(o.is_set and o.value for o in origin) else None)
    elif out['type'] in SPEC:
        from .monitor_kinds import own, plotted, prints
        screen = own(session.case, row['scope'], 'SCREEN_OUTPUT')
        out['console'] = ('CUSTOM' in screen or row['id'] in screen) and prints(session.case, row['scope'])
        out['file'] = row['in_history']
        out['enabled'] = out['console'] or 'CUSTOM' in screen or row['id'] in screen or listed_in(session.case, row)
        out.setdefault('members', [row['id']])
        off = None if out['enabled'] else plot_choice.switched_off(session.case, row['scope'], row['id'])
        if off:                             # what it does again when it is switched on
            out['console'], out['file'] = bool(off['screen']), bool(off['history'])
        out['plot'] = plotted(session.case, row['scope'], row['id'], out['type'], out['file'], row['expression'])
        out['columns'] = shown
        out.update(monitor_options.state(session.case, row['scope'], row['id'], shown, off))
    return tagged(out)


def tagged(out):
    out['etag'] = sha256(json.dumps(out, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return out


def find(session, ident, scope):
    from . import monitor_kinds as known
    if ident in known.IDS and scope in session.case.scopes() and known.state(session.case, scope, known.IDS[ident]):
        return known.row(session, scope, known.IDS[ident])
    row = next((r for r in monitor_rows(session) if r['id'] == ident and r['scope'] == scope), None)
    if row is None:
        raise ValueError(f'{ident!r} is not a monitor set in {scope}. Read monitors.list.')
    return described_row(session, row)


def check_etag(row, if_match):
    if if_match is not None and if_match != row['etag']:
        raise ValueError('The monitor changed since it was read. Read monitors.get again.')


def history_list(case, scope):
    """The history columns in force. SU2's own default when the key is not set."""
    held = _history(case, scope)
    if held:
        return held
    if case.get('SOLVER', scope).value not in FLOW or case.get('MATH_PROBLEM', scope).value != 'DIRECT':
        from .page_hints import defaults
        if found := defaults(case, scope, 'HISTORY_OUTPUT'):
            return list(found)
        raise ValueError('Set HISTORY_OUTPUT first. Its default depends on this solver and is not repeated here.')
    # COutput.cpp 2207-2212
    return ['ITER', *(['CUR_TIME'] if case.get('TIME_DOMAIN', scope).value else []), 'RMS_RES']


def history_field(scope, keys):
    return dict(scope=scope, key='HISTORY_OUTPUT', value='( ' + ', '.join(keys) + ' )', raw=True)


def new_name(case, scope, rows, keys, name, stem, keep=None):
    from .output_choices import reserved
    taken = {r[0].casefold() for r in rows if r[0] != keep} | {k.casefold() for k in keys if k != keep}
    taken |= reserved(case, scope)
    if name is None:
        count = 1
        while f'{stem}_{count}' in taken:
            count += 1
        return f'{stem}_{count}'
    if not isinstance(name, str) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*', name):
        raise ValueError('Use a variable name without spaces or punctuation.')
    if name.casefold() in taken:
        raise ValueError(f'{name} already exists or conflicts with a history field.')
    return name


def number(value, name):
    if type(value) not in (int, float) or value != value or abs(value) == float('inf'):
        raise ValueError(f'{name} needs finite numbers.')
    return repr(value)


def record(window, kind, scope, spec, held=None):
    """[operation, expression, *targets] of a point or a formula, over the held record when one is edited."""
    if kind != 'function' and window.su2_document.session.case.get('SOLVER', scope).value not in FLOW:
        raise ValueError("This solver takes 'Function' custom outputs only (COutput.cpp 2342-2345).")
    operation, expression, targets = held or (OPERATIONS[kind][0], None, [])
    if spec.get('field') is not None:
        expression = spec['field']
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError('Supply field, an SU2 expression such as PRESSURE.')
    if '{' in expression or '}' in expression or ';' in expression:
        raise ValueError('field is one SU2 expression without braces or semicolons.')
    if kind == 'point' and spec.get('coordinate') is not None:
        point = spec['coordinate']
        if not isinstance(point, list) or len(point) not in (2, 3):
            raise ValueError('coordinate is a list with one number for each mesh dimension.')
        targets = [number(v, 'coordinate') for v in point]
    if kind != 'function' and not targets:
        raise ValueError('Supply coordinate.')
    return [operation, expression.strip(), *targets]


def used_by(case, scope, names, own=()):
    """Where outputs are read by name, beside the lists that the monitor changes itself."""
    mine = {f'custom output {n}' for n in own} | {f'{scope} / {k}' for k in ('SCREEN_OUTPUT', 'CONV_FIELD', 'CONV_WINDOW_FIELD')}
    return [u for n in names for u in _uses(case, scope, n) if u not in mine]


def custom_plan(window, kind, scope, spec, name=None, ident=None):
    """The edits of one monitor of CUSTOM_OUTPUTS, with its helper outputs. Nothing is written."""
    from .custom_outputs import preview
    from .desktop_outputs import mesh_context
    from .output_symbols import contexts
    from . import monitor_kinds, monitor_options as options, monitor_reports as reports
    session = session_of(window)
    check_scope(session, scope)
    case = session.case
    rows, keys = _records(case, scope), history_list(case, scope)
    found, on = reports.of(case, scope, rows), monitor_kinds.switches(spec)
    seen, held = reports.visible(rows, found), None
    screen = monitor_kinds.own(case, scope, 'SCREEN_OUTPUT')
    old, before, at = [], [], len(rows)
    if ident is None:
        name = new_name(case, scope, rows, keys, name, kind)
    else:
        row = find(session, ident, scope)
        if row['type'] != kind and not (kind == 'function' and row['operation'] == 'Function'):
            raise ValueError(f'{ident} is a {row["type"]} monitor, not a {kind} monitor.')
        held = found.get(ident)
        old, before = (list(held.members), list(held.shown)) if held else ([ident], [ident])
        if name is not None and name != ident:
            if used := used_by(case, scope, old, old):
                raise ValueError(f'{ident} is used by {", ".join(dict.fromkeys(used))}. Change that first.')
            name = new_name(case, scope, rows, keys, name, kind, keep=ident)
        name = name or ident
        at = min(i for i, r in enumerate(rows) if r[0] in old)
    given = {k: v for k, v in spec.items() if k not in REST}
    fields, notes, listed = [], [], reports.monitored(case, scope)
    if kind in reports.KINDS:
        if why := reports.refusal(case, scope, kind):
            raise ValueError(why)
        whole = reports.checked(kind, {**(held.spec if held else {}), **given}, case, scope, markers(window, scope))
        fields, notes, listed = reports.more_boundaries(case, scope, kind, whole)
        if kind == 'force_report' and whole['boundaries'] is not None and set(whole['boundaries']) == set(listed):
            whole['boundaries'] = None
        made = reports.build(kind, name, whole, case, scope, listed)
        after = reports.shown(name, whole, len(whole.get('surface') or whole.get('boundaries') or listed))
    else:
        row = next((r for r in rows if r[0] == ident), None)
        made, after = [[name, *record(window, kind, scope, given, row and (row[1], row[2], row[3:]))]], [name]
    names = [r[0] for r in made]
    if gone := [n for n in old if n not in names]:
        if used := used_by(case, scope, gone, old):
            raise ValueError(f'{gone[0]} is used by {", ".join(dict.fromkeys(used))}. Change that first.')
    others = [r for r in rows if r[0] not in old]
    if clash := {r[0].casefold() for r in others} & {n.casefold() for n in names}:
        raise ValueError(f'{sorted(clash)[0]} already exists. Choose another name for this monitor.')
    changed = [r for r in rows if r[0] in old] != made
    rows = [*others[:at], *made, *others[at:]] if changed else rows
    more = options.check(case, scope, kind, after, spec)
    listed_before = 'CUSTOM' in keys or any(n in keys for n in before)
    keys = monitor_kinds.named(keys, seen, before, after, on['file'] if ident or on['file'] is False else True)
    file = 'CUSTOM' in keys or any(n in keys for n in after)
    if more['time_average'] and not file:
        raise ValueError('The time average is a column of the history file. Turn on Write to file too.')
    keys = options.averages(keys, before, after, more['time_average'] if file else False)
    if on['console'] and not screen:
        screen = monitor_kinds.screen_list(case, scope)
    if screen:
        screen = monitor_kinds.named(screen, seen, before, after, on['console'])
    if on['file'] is False and not ('CUSTOM' in screen or any(n in screen for n in after)):
        raise ValueError('Choose Print to console or Write to file, or delete the monitor.')
    # A force monitor that no list names: name it, so that it stays on the page beside this report.
    if ident is None and kind in reports.KINDS and reports.reads_forces(reports.Report(name, kind, whole, [], [], '')) and \
            monitor_kinds.always(case, scope) and monitor_kinds.state(case, scope, 'force') and \
            plot_off(case, scope) and not any(monitor_kinds.tokens('force', k) for k in (
                monitor_kinds.own(case, scope, 'HISTORY_OUTPUT'), screen)):
        keys = [*keys, FORCE]
    context = mesh_context(window, scope)
    warnings = list(notes)
    if changed:
        trial = context_with(contexts, case, scope, context, listed)
        raw, said = preview(case.table.get('CUSTOM_OUTPUTS'), rows, profiles=trial, **context)
        warnings += said
        fields.append(dict(scope=scope, key='CUSTOM_OUTPUTS', value=raw, raw=True))
    if keys != history_list(case, scope) and (file or listed_before or keys != monitor_kinds.own(case, scope, 'HISTORY_OUTPUT')):
        fields.append(monitor_kinds.edit(scope, 'HISTORY_OUTPUT', keys))
        if not keys:
            warnings = [*warnings, monitor_kinds.EMPTY_HISTORY]
    if screen != monitor_kinds.own(case, scope, 'SCREEN_OUTPUT'):
        fields.append(monitor_kinds.edit(scope, 'SCREEN_OUTPUT', screen))
    fields += options.stop_fields(case, scope, before, after, more['stop'], dict(zip(before, after)))
    extra, said = monitor_kinds.zone_switches(case, scope, on['console'], on['file'])
    return fields+extra, name, [*warnings, *said]


def plot_off(case, scope):
    from . import plot_choice
    return plot_choice.switched_off(case, scope, FORCE) is None


def context_with(contexts, case, scope, context, listed):
    """The names that a formula can read once MARKER_MONITORING is ``listed``."""
    from .monitor_reports import MONITORED, monitored
    if listed != monitored(case, scope):
        from copy import deepcopy
        from .model import Session
        case = deepcopy(case)
        Session.write_field(case, MONITORED, '( '+', '.join(listed)+' )', scope, raw=True)
    return contexts(case, scope, context.get('dimension'))


def center(case, scope, origin):
    """The edits for another moment centre."""
    if origin is None:
        return []
    if not isinstance(origin, list) or len(origin) != 3:
        raise ValueError('center_of_rotation is a list of three numbers.')
    fields = [dict(scope=scope, key=k, value='( ' + number(v, 'center_of_rotation') + ' )', raw=True)
              for k, v in zip(ORIGIN, origin)]
    held = [case.get(k, scope) for k in ORIGIN]
    return [] if all(o.is_set and [float(x) for x in o.value or ()] == [float(v)] for o, v in zip(held, origin)) else fields


def planned(window, kind, scope, spec, name=None, ident=None):
    if kind not in SPEC:
        raise ValueError('kind is ' + ', '.join(SPEC) + '.')
    if ident is None and scope == 'master' and session_of(window).case.zone_scopes():
        raise ValueError('Choose a zone. SU2 writes no monitor of the Master when the case has several zones '
                         '(COutput.cpp 1307-1352).')
    if not isinstance(spec, dict):
        raise ValueError('The settings are an object.')
    if extra := sorted(set(map(str, spec)) - set(SPEC[kind])):
        raise ValueError(f'{extra[0]} is not a setting of a {kind} monitor in SU2. Use {", ".join(SPEC[kind])}.')
    from . import monitor_kinds
    if kind in monitor_kinds.KINDS:
        own = monitor_kinds.KINDS[kind].ident
        if name not in (None, own):
            raise ValueError(f'SU2 names this group {own}. It cannot be renamed (CFlowOutput.cpp 1832-1854).')
        if ident not in (None, own):
            raise ValueError(f'{ident} is not the {kind} monitor. Its id is {own}.')
        session = session_of(window)
        check_scope(session, scope)
        if ident:
            find(session, ident, scope)
        fields, notes = monitor_kinds.plan(window, kind, scope, spec, create=ident is None)
        return fields, own, notes
    return custom_plan(window, kind, scope, spec, name, ident)


def tried(window, fields):
    found = try_fields(window, fields)
    errors = [found['error']] if found['error'] else [i['message'] for i in found['new_issues']
                                                      if i['severity'] == 'error']
    return found, errors


def store(window, fields):
    """One validated transaction and one undo step."""
    from .desktop_outputs import apply_outputs
    if errors := tried(window, fields)[1]:
        raise ValueError(' '.join(errors))
    apply_outputs(window, session_of(window), fields)


def write(window, kind, scope, spec, name=None, ident=None):
    from . import monitor_switch, plot_choice
    session = session_of(window)
    if ident and scope in session.case.scopes() and plot_choice.switched_off(session.case, scope, ident) is not None \
            and not find(session, ident, scope)['enabled']:
        return monitor_switch.changed_while_off(window, kind, scope, spec, name, ident, write)
    fields, name, warnings = planned(window, kind, scope, spec, name, ident)
    session, plot, count = session_of(window), spec.get('plot'), spec.get('average_over')
    before = session.case
    if plot is None and spec.get('file') is False and plot_choice.chosen(before, scope, ident or name):
        plot = False                        # a plot reads the history file
    if fields:
        store(window, fields)

    def choose(case):
        if ident:
            plot_choice.rename(case, scope, ident, name)
        if plot is not None:
            plot_choice.put(case, scope, name, plot)
        if count is not None:
            plot_choice.put_average(case, scope, name, count)
    if session.case is before:
        session.edit('plot of ' + name, choose)
    else:
        choose(session.case)                # part of the step that stored the settings
    row = find(session, name, scope)
    return dict(row, warnings=[*warnings, *filter(None, [row['history_note']])])


def dry(window, kind, scope, spec, name=None, ident=None):
    out = dict(valid=False, error=None, id=ident, changes=[], warnings=[], new_issues=[])
    try:
        fields, name, warnings = planned(window, kind, scope, spec, name, ident)
    except ValueError as exc:
        return dict(out, error=str(exc))
    found, errors = tried(window, fields)
    case = window.su2_document.session.case
    return dict(out, valid=not errors, error=' '.join(errors) or None, id=name, warnings=warnings,
                new_issues=found['new_issues'],
                changes=[dict(key=f['key'], scope=scope, after=f['value'], before=(
                    case.get(f['key'], scope).raw if case.get(f['key'], scope).is_set else None)) for f in fields])


def enable(window, ident, enabled, scope):
    session = session_of(window)
    check_scope(session, scope)
    if type(enabled) is not bool:
        raise ValueError('enabled is true or false.')
    case = session.case
    rows, keys = _records(case, scope), history_list(case, scope)
    row = next((r for r in rows if r[0] == ident), None)
    if row and row[1] == 'Macro':
        raise ValueError(f'{ident} is a macro. SU2 does not write it (COutput.cpp 2288-2300).')
    from .monitor_kinds import IDS
    if not row and ident not in keys and ident not in IDS:
        from .output_choices import suggestions
        if not enabled or ident not in {*suggestions(case, scope, 'HISTORY_OUTPUT'), FORCE}:
            raise ValueError(f'{ident!r} is not a monitor of {scope}. Read monitors.list.')
    from . import monitor_switch
    if (done := monitor_switch.put(window, ident, enabled, scope)) is not None:
        return dict(id=ident, scope=scope, enabled=enabled, changed=done)
    shown = ident in keys or bool(row and 'CUSTOM' in keys)
    if shown != enabled:
        if enabled:
            keys = [*keys, ident]
        else:
            if row and 'CUSTOM' in keys:        # the group writes every output: name the others instead
                at = keys.index('CUSTOM')
                keys[at:at + 1] = [r[0] for r in rows if r[1] != 'Macro' and r[0] not in keys]
            keys = [k for k in keys if k != ident]
            if not keys:
                raise ValueError('HISTORY_OUTPUT would be empty and SU2 would write its default. Enable another first.')
        store(window, [history_field(scope, keys)])
    return dict(id=ident, scope=scope, enabled=enabled, changed=shown != enabled)


def kinds():
    from .monitor_reports import QUANTITIES
    types = {'surface': [dict(value=k, label=t.words, field=bool(t.field), second_surface=bool(t.second)) for k, t in TYPES.items()],
             'force_report': [dict(value=k, label=words) for k, (words, *_) in QUANTITIES.items()]}
    return [dict(kind=k, label=LABELS[k], options=list(v), offered=True, reason=None,
                 report_types=types.get(k) or [dict(value=o, label=o) for o in OPERATIONS.get(k, ())])
            for k, v in SPEC.items()]


def choices(window, kind, scope):
    from .desktop_outputs import mesh_context
    from .output_symbols import contexts
    row = next((r for r in kinds() if r['kind'] == kind), None)
    if row is None:
        raise ValueError('kind is ' + ', '.join(r['kind'] for r in kinds()) + '.')
    session = session_of(window)
    check_scope(session, scope)
    context = mesh_context(window, scope) if loaded(window) else {}
    from .monitor_kinds import KINDS, offered, refusal
    values = []
    if kind in KINDS:
        why = refusal(session.case, scope, kind)
        row = dict(row, offered=not why, reason=why or None)
        values = [dict(name=v.name, label=v.words, column=v.column, each_boundary=bool(v.each))
                  for v in offered(session.case, scope, kind)]
    catalogue = []
    if kind in ('point', 'surface', 'force_report'):
        from . import monitor_reports as reports
        why = reports.refusal(session.case, scope, kind)
        row = dict(row, offered=not why, reason=why or None)
        if kind != 'force_report' and not why:
            catalogue = [dict(field=f.expression, label=f.words, component=f.component, unit=f.unit)
                         for f in reports.fields(session.case, scope, context.get('dimension'))]
    names = sorted({n for c in contexts(session.case, scope, context.get('dimension')) for n in c['primitives']})
    from .output_choices import suggestions
    return dict(row, dimension=context.get('dimension'),
                fields=(names if kind in ('point', 'surface') else
                        sorted(suggestions(session.case, scope, 'HISTORY_OUTPUT')) if kind == 'function' else []),
                surfaces=sorted(context.get('markers') or ()) if kind in ('surface', 'force_report') or
                kind in KINDS and KINDS[kind].markers else [], values=values, catalogue=catalogue)


# ------------------------------------------------------------ history tables
def limit(value, name):
    if value is not None and type(value) not in (int, float):
        raise ValueError(f'{name} is a time in seconds.')
    return value


def merged(columns):
    """SU2 repeats a column for each request that matches it. Equal ones count as one under their own name."""
    from .monitoring_su2 import REPEATED
    groups = {}
    for name in columns:
        groups.setdefault(REPEATED.sub('', name), []).append(name)
    out = {}
    for name, found in groups.items():
        if all(columns[n] == columns[found[0]] for n in found):
            out[name] = columns[found[0]]
        else:
            out.update((n, columns[n]) for n in found)
    return out


def table(folder, wanted, since_row=0, max_rows=10000, after=None, first=None, last=None):
    """Worker thread. The wanted(column names) columns of one history file, with the row index of each value."""
    from .monitoring_su2 import history
    timed = any(v is not None for v in (after, first, last))
    held = history(folder, since_row, 10**7 if timed else max_rows)
    columns = merged(held['columns'])
    out = dict(run=folder.name if folder else None, history=held['history'], columns={}, time=None, rows=0,
               row_index=[], next_row=held['next_row'], total_rows=held['total_rows'], truncated=held['truncated'])
    if not columns:
        return out
    names = wanted(list(columns))
    keep = list(range(held['rows']))
    clock = columns.get('Cur_Time')
    if timed:
        if clock is None:
            raise ValueError('This history has no Cur_Time column. Add CUR_TIME to HISTORY_OUTPUT, or use since_row.')
        keep = [i for i in keep if clock[i] is not None and (after is None or clock[i] > after)
                and (first is None or clock[i] >= first) and (last is None or clock[i] <= last)]
        if len(keep) > max_rows:
            keep = keep[:max_rows]
            out.update(truncated=True, next_row=since_row + keep[-1] + 1)
    out.update(columns={n: [columns[n][i] for i in keep] for n in names}, rows=len(keep),
               row_index=[since_row + i for i in keep], time=[clock[i] for i in keep] if clock is not None else None)
    return out


def pick(names, asked):
    if not isinstance(asked, list) or not asked or not all(isinstance(n, str) for n in asked):
        raise ValueError('Name the columns in a list.')
    if missing := [n for n in asked if n not in names]:
        raise ValueError(f'The history has no column {missing[0]}. It has {", ".join(names)}.')
    return list(dict.fromkeys(asked))


def series_columns(row, asked):
    def wanted(names):
        if asked is not None:
            return pick(names, asked)
        ident = row['id']
        held = [n for n in row.get('columns', ()) if n in names]
        if held and row['type'] not in ('force', 'mass_flow', 'heat_flux'):
            return held+[n for n in names if n in {f'tavg[{c}]' for c in held}]
        if ident in names:
            return [ident]
        from .monitor_kinds import FLOW_VALUES
        some = {'force': FORCE_COLUMNS, 'heat_flux': ('HF', 'maxHF', 'AvgTemp', 'Temp'),
                'mass_flow': ('Avg_Massflow', *(c for _, _, c in FLOW_VALUES), 'Pressure_Drop')}.get(row['type'])
        if some:
            found = [n for n in names if n.split('(')[0] in some]
            if row['type'] == 'force':
                found = [n for n in FORCE_COLUMNS if n in names]
        else:
            found = [n for n in names if ident in GROUPS and n.lower().startswith(GROUPS[ident])]
        if not found:
            raise ValueError(f'{ident} is not a column of this run. Name columns from {", ".join(names)}.')
        return found
    return wanted


def rows_asked(since_row, max_rows):
    from .monitoring_su2 import whole
    since = 0 if since_row is None else whole(since_row, 'since_row', 0)
    if whole(max_rows, 'max_rows', 1) > 100000:
        raise ValueError('max_rows is at most 100000.')
    return since, max_rows


# ------------------------------------------------------------ loaded results
def moments(window):
    from .desktop_series import times
    held = times(window)
    return dict(times=[str(k) for k in held['seconds']], selected=held['selected'], steady=not held['seconds'])


def frame(window, time):
    from .desktop_spatial import ready
    from .original_commands import _frame
    if not ready(window):
        raise ValueError('Load a point solution first.')
    if moments(window)['steady']:
        if time not in (None, 'latest'):
            raise ValueError('The loaded SU2 result is steady. Use latest.')
        return None
    return _frame(window, time)


def finite(array, component):
    from math import isfinite
    low, high = array.GetFiniteRange(component)
    return [low, high] if low <= high and isfinite(low) and isfinite(high) else None


def field_rows(window, region='', time='latest', association='point'):
    from .desktop_spatial import grid
    if association not in ('point', 'cell'):
        raise ValueError('association is point or cell.')
    data = grid(window, frame(window, time), region)
    arrays, rows = data.GetPointData() if association == 'point' else data.GetCellData(), []
    for i in range(arrays.GetNumberOfArrays()):
        array = arrays.GetArray(i)
        if array is None:
            continue
        count = array.GetNumberOfComponents()
        rows.append(dict(name=arrays.GetArrayName(i), association=association, components=count,
                         values=array.GetNumberOfTuples(), range=[finite(array, c) for c in range(count)],
                         magnitude_range=finite(array, -1) if count > 1 else None, unit=None))
    return rows


def region_rows(window):
    from .original_commands_more import boundary_scope, geometry
    session, zones, rows = session_of(window), geometry(window), []
    for zone in zones:
        scope = boundary_scope(window, zones, zone)
        active = session.active.get(scope, ())
        value = lambda key: session.case.get(key, scope).value  # noqa: E731
        solver = value('SOLVER')
        solid = solver in SOLID
        rows.append(dict(region=region_name(zones, zone), scope=scope, solver=solver,
                         kind=None if not solver or solver == 'MULTIPHYSICS' else 'solid' if solid else 'fluid',
                         fluid_model=value('FLUID_MODEL') if 'FLUID_MODEL' in active and not solid else None,
                         material_model=value('MATERIAL_MODEL') if 'MATERIAL_MODEL' in active and solid else None))
    return rows


# ------------------------------------------------------------ workflow states
def workflow(window, execute):
    """Mesh, setup, configuration and run states in the original words."""
    doc, issues = window.su2_document, []
    pending = bool(doc.pending)
    if not pending:
        from .setup_check import blockers
        issues = [i for i in blockers(doc.session, window) if i['severity'] == 'error']
    mesh = mesh_info(window)
    first = issues[0]['message'] if issues else ''
    busy = bool(window.su2_job.active or getattr(window, 'su2_transform_busy', False))
    points = sum(r['points'] for r in mesh['regions'])
    return dict(
        mesh=('MESH_LOADED' if mesh['has_mesh'] else 'NO_MESH',
              f"{mesh['name']}, {points} points" if mesh['has_mesh'] else 'No mesh'),
        setup=(('GUI_DIRTY', 'Edits in the window are not applied') if pending else
               ('GUI_INCOMPLETE', f'{len(issues)} errors. First: {first}') if issues else
               ('GUI_CLEAN', 'No configuration errors')),
        config=(('GENERATED_UNVALIDATED', 'Apply or revert the edits first') if pending else
                ('INVALID', first) if issues else
                ('VALIDATED', 'SU2Flow writes the configuration when a run starts')),
        run=(execute('workflow.run_state'), f'SU2 job: {window.su2_job.phase}'),
        issues=issues, busy=busy, pending=pending, has_mesh=mesh['has_mesh'])


def state_rows(states, ranks):
    return [dict(name=name, state=states[key][0], details=states[key][1])
            for name, key in (('Mesh', 'mesh'), ('Setup', 'setup'), ('Configuration', 'config'))] + [
        dict(name='Execution', state='Serial' if ranks == 1 else f'Local MPI ({ranks} ranks)',
             details='SU2 partitions the mesh itself'),
        dict(name='Solver', state=states['run'][0], details=states['run'][1])]


def run_actions(states, again, status):
    def row(action, reason):
        return dict(action=action, available=not reason, reason=reason or None)
    blocked = ('A calculation or a mesh transform is active.' if states['busy'] else
               'Apply or revert pending desktop edits first.' if states['pending'] else '')
    fresh = blocked or ('Load an SU2 mesh first.' if not states['has_mesh'] else '') or (
        states['issues'][0]['message'] if states['issues'] else '')
    more = blocked or again['problem'] or ('' if again['restart_available'] else 'This run left no restart file.') or (
        'Increase TIME_ITER first.' if again['increase_time_iter'] else '')
    stop = '' if status['can_stop'] else 'No calculation can be stopped now.'
    return [row('run.start', fresh), row('run.continue', more), row('run.cancel', stop)]


# ---------------------------------------------------------------- media files
def fresh_file(window, name, suffixes):
    from .desktop_classic_api import file_name
    from .desktop_images import media_folder
    name, folder = file_name(name, suffixes), media_folder(window)
    if (folder / name).exists():
        raise ValueError('That file exists. Choose another name.')
    return folder, name


def save_text(window, name, text, suffixes):
    from .desktop_scene_export import _publish
    folder, name = fresh_file(window, name, suffixes)
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='su2-export-') as temp:
        source = Path(temp).resolve() / name
        source.write_text(text, encoding='utf-8-sig' if name.lower().endswith('.csv') else 'utf-8', newline='')
        try:
            target = _publish(source, folder, name)
        except FileExistsError as exc:
            raise ValueError('That file exists. Choose another name.') from exc
    return dict(file=name, size=target.stat().st_size, path=str(target))


def snapshot_options(spec):
    if not isinstance(spec, dict):
        raise ValueError('spec is an object.')
    for key, value in spec.items():
        if key not in SNAPSHOT:
            raise ValueError(f'{key} is not a picture setting. Use {", ".join(SNAPSHOT)}.')
        span = SNAPSHOT[key]
        if span is None:
            if type(value) is not bool:
                raise ValueError(f'{key} is true or false.')
        elif type(value) is not int or value < span[0] or span[1] is not None and value > span[1]:
            raise ValueError(f'{key} is a whole number ' + (f'from {span[0]} to {span[1]}.' if span[1] is not None
                                                            else f'of {span[0]} or more.'))
    return dict(spec)


# ------------------------------------------------------------------ commands
def commands(window, execute=None):
    """{original name: callable}. execute is Commands.execute of this API session."""
    if execute is None:
        def execute(op, **params):
            raise ValueError('The API session is not ready.')

    async def call(op, **params):
        value = execute(op, **params)
        return await value if iscoroutine(value) else value

    out = {}

    def add(name, fn, described, /, alias=False, **arguments):
        contract(fn, described, **arguments)
        if alias:                       # calls execute, which applies the rules of each SU2 operation
            fn._su2_alias = True
        out[name] = fn

    # -------------------------------------------------------------- monitors
    def given(**values):
        return {k: v for k, v in values.items() if v is not None}

    def point_create(field, coordinate, name=None, scope='master', console=None, file=None, plot=None,
                     time_average=None, stop=None, average_over=None):
        return write(window, 'point', scope, given(
            field=field, coordinate=coordinate, console=console, file=file, plot=plot,
            time_average=time_average, stop=stop, average_over=average_over), name)

    def point_edit(id, name=None, field=None, coordinate=None, scope='master', console=None, file=None, plot=None,
                   time_average=None, stop=None, average_over=None):
        return write(window, 'point', scope, given(
            field=field, coordinate=coordinate, console=console, file=file, plot=plot,
            time_average=time_average, stop=stop, average_over=average_over), name, id)

    def surface_create(report_type, field=None, surface=None, name=None, scope='master', console=None, file=None, plot=None,
                       second_surface=None, each_boundary=None, time_average=None, stop=None, average_over=None):
        return write(window, 'surface', scope, given(
            report_type=report_type, field=field, surface=surface, second_surface=second_surface, each_boundary=each_boundary,
            console=console, file=file, plot=plot, time_average=time_average, stop=stop, average_over=average_over), name)

    def surface_edit(id, name=None, report_type=None, field=None, surface=None, scope='master', console=None, file=None,
                     plot=None, second_surface=None, each_boundary=None, time_average=None, stop=None, average_over=None):
        return write(window, 'surface', scope, given(
            report_type=report_type, field=field, surface=surface, second_surface=second_surface, each_boundary=each_boundary,
            console=console, file=file, plot=plot, time_average=time_average, stop=stop, average_over=average_over), name, id)

    def force_create(boundaries=None, center_of_rotation=None, scope='master', values=None, each_boundary=None,
                     console=None, file=None, plot=None, time_average=None, stop=None, average_over=None):
        return write(window, 'force', scope, given(
            boundaries=boundaries, center_of_rotation=center_of_rotation, values=values, each_boundary=each_boundary,
            console=console, file=file, plot=plot, time_average=time_average, stop=stop, average_over=average_over))

    def force_edit(id=FORCE, boundaries=None, center_of_rotation=None, scope='master', values=None, each_boundary=None,
                   console=None, file=None, plot=None, time_average=None, stop=None, average_over=None):
        return write(window, 'force', scope, given(
            boundaries=boundaries, center_of_rotation=center_of_rotation, values=values, each_boundary=each_boundary,
            console=console, file=file, plot=plot, time_average=time_average, stop=stop, average_over=average_over), ident=id)

    def get(id, scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        return find(session, id, scope)

    def offered(id=None, kind=None, scope='master'):
        if (id is None) == (kind is None):
            raise ValueError('Supply id, or kind for the settings of a new monitor.')
        if id is not None:
            return get(id, scope)
        row = choices(window, kind, scope)
        if not row['offered']:
            raise ValueError(row['reason'])
        case = window.su2_document.session.case
        from .monitor_kinds import KINDS
        name = KINDS[kind].ident if kind in KINDS else new_name(case, scope, _records(case, scope), _history(case, scope),
                                                      None, kind)
        return dict(id=name, type=kind, scope=scope, settings=dict.fromkeys(SPEC[kind]), etag=None)

    def set_enabled(id, enabled, scope='master'):
        return enable(window, id, enabled, scope)

    def create(kind, spec, name=None, scope='master'):
        return write(window, kind, scope, spec, name)

    def edit(id, patch, if_match=None, scope='master'):
        row = get(id, scope)
        check_etag(row, if_match)
        if row['type'] not in SPEC:
            raise ValueError(f'{id} is a history field without settings. Use results.monitors.set_enabled.')
        if not isinstance(patch, dict) or not patch:
            raise ValueError('patch is an object with the settings to change.')
        return write(window, row['type'], scope, {k: v for k, v in patch.items() if k != 'name'},
                     patch.get('name'), id)

    def validate(kind, spec, id=None, scope='master'):
        return dry(window, kind, scope, spec, ident=id)

    def plan(id_or_spec, scope='master'):
        if isinstance(id_or_spec, str):
            row = get(id_or_spec, scope)
            return dict(valid=True, error=None, id=row['id'], changes=[], warnings=[], new_issues=[], record=row)
        if not isinstance(id_or_spec, dict) or set(id_or_spec) - {'kind', 'name', 'spec'}:
            raise ValueError('Supply a monitor id, or an object with kind, spec and optionally name.')
        return dict(dry(window, id_or_spec.get('kind'), scope, id_or_spec.get('spec'), id_or_spec.get('name')),
                    record=None)

    async def read_series(id, time_range=None, columns=None, since_time=None, run=None, since_row=None,
                          max_rows=10000, scope='master'):
        from .monitoring_su2 import chosen
        row = get(id, scope)
        first = last = None
        if time_range is not None:
            if not isinstance(time_range, list) or len(time_range) != 2:
                raise ValueError('time_range is a list with the first and the last time. null leaves one side open.')
            first, last = (limit(v, 'time_range') for v in time_range)
        since, count = rows_asked(since_row, max_rows)
        found = await asyncio.to_thread(table, chosen(window, run), series_columns(row, columns), since, count,
                                        limit(since_time, 'since_time'), first, last)
        return dict(found, id=id)

    async def residuals(fields=None, since_time=None, since_row=None, max_rows=10000, run=None):
        from .monitoring_su2 import chosen
        since, count = rows_asked(since_row, max_rows)

        def wanted(names):
            found = [n for n in names if RESIDUAL.match(n)]
            return found if fields is None else pick(found, fields)
        return await asyncio.to_thread(table, chosen(window, run), wanted, since, count, limit(since_time, 'since_time'))

    ident = dict(type='string', nullable=False, description='id from monitors.list.')
    named = dict(type='string', nullable=True, description='Column name in the history file. Omit it for the next '
                 'free name, or to keep the name of an existing monitor.')
    word = 'SU2 expression of flow variables, such as PRESSURE. Read monitors.choices.'
    where = ('One number for each mesh dimension, in mesh coordinates, or in feet with SYSTEM_MEASUREMENTS US. SU2 uses the nearest mesh point.')
    numbers = dict(type='array', items=dict(type='number'), minItems=2, maxItems=3)
    three = dict(type='array', items=dict(type='number'), minItems=3, maxItems=3)
    surface_ = dict(oneOf=[TEXT, dict(type='array', items=TEXT, minItems=1)])
    mean = 'What is calculated from the field, see report_types in monitors.choices.'
    about = 'One SU2 marker, or a list of markers that are evaluated together.'
    markers_ = dict(type='array', nullable=True, schema=dict(type='array', items=TEXT, minItems=1),
                    description='Markers summed by SU2 (MARKER_MONITORING). Omit to keep them.')
    centre = dict(type='array', nullable=True, schema=three, description='X, Y and Z of REF_ORIGIN_MOMENT, in the '
                  'length unit of the mesh file: metres, or inches with SYSTEM_MEASUREMENTS US. Omit to keep it.')
    settings = dict(type='object', nullable=False, description='Settings of the kind: ' + '; '.join(
        f'{k}: {", ".join(v)}' for k, v in SPEC.items()) + '.')
    kind_ = dict(type='string', nullable=False, choices=list(SPEC), description='Monitor kind.')
    tag = dict(type='string', nullable=True, description='etag read before. A changed monitor is then refused.')
    stored = result('The monitor as stored, with its etag.', id=TEXT, type=TEXT, kind=TEXT, scope=TEXT,
                    operation=NOTE, expression=NOTE, targets=NAMES, in_history=FLAG, history_note=dict(
                        TEXT, description='Why SU2 writes a listed output to no file. Empty when it does.'),
                    etag=TEXT, warnings=NAMES,
                    boundaries=dict(NAMES, description='Markers of a force, mass flow or heat flux monitor.'),
                    values=dict(NAMES, description='Values that such a monitor reports, see monitors.choices.'),
                    each_boundary=dict(FLAG, description='Each boundary has a value of its own beside the total.'),
                    console=dict(FLAG, description='SU2 prints it on the screen.'),
                    file=dict(FLAG, description='A run writes it to the history file.'),
                    enabled=dict(FLAG, description='False for a monitor that is switched off. console, file and plot '
                                 'are then what it does again when it is switched on.'),
                    plot=dict(FLAG, description='The window draws it as a curve.'),
                    center_of_rotation=dict(type=['array', 'null'], description='Origins x, y and z of a force monitor.'),
                    report_type=TEXT, field=TEXT, surface=NAMES, second_surface=NAMES, quantity=TEXT, amount=TEXT,
                    direction=dict(type='array', description='Direction of the force, one number for each axis.'),
                    members=dict(NAMES, description='The outputs that the monitor is made of, with its helper values.'),
                    columns=dict(NAMES, description='Its columns in the history file.'),
                    time_average=dict(FLAG, description='A run writes the time average too (TAVG_).'),
                    stop=dict(NAMES, description='Its values that have to settle before the run stops.'),
                    average_over=dict(type='integer', description='The chart also shows the average over so many of the '
                                      'last iterations. 0 for none.'))
    stored['properties']['boundaries'] = dict(type=['array', 'null'], description=(
        'Markers of a force, mass flow or heat flux monitor. Null for a force report on all boundaries of the forces.'))
    record_ = result('The monitor and its etag.', **{**{k: v for k, v in stored['properties'].items() if k != 'warnings'},
                                                     'etag': NOTE})
    trial = result('Whether the monitor would be accepted and what it would write. Nothing is written.', valid=FLAG,
                   error=NOTE, id=NOTE, changes=OBJECTS, warnings=NAMES, new_issues=OBJECTS)
    tick = lambda text: dict(type='boolean', nullable=True, description=text+' Omit to keep it.')  # noqa: E731
    outs = dict(console=tick('Print it on the screen of the run (SCREEN_OUTPUT).'),
                file=tick('Write it to the history file (HISTORY_OUTPUT).'),
                plot=tick('Draw it as a curve. It needs file. The choice is kept in the project, not in the configuration.'),
                time_average=tick('Also write its time average, in a time-dependent run (TAVG_).'),
                stop=dict(type='array', nullable=True, schema=dict(type='array', items=TEXT), description=(
                    'Names of its values that have to settle before the run stops (CONV_FIELD, or CONV_WINDOW_FIELD in a '
                    'time-dependent run). An empty list for none. Omit to keep it.')),
                average_over=dict(type='integer', nullable=True, schema=dict(minimum=0), description=(
                    'Draw the average over so many of the last iterations beside the curve. 0 for none. Omit to keep it.')))
    more = dict(values=dict(type='array', nullable=True, schema=dict(type='array', items=TEXT, minItems=1), description=(
                    'Names of the values, see monitors.choices. Omit to keep them, or for all forces.')),
                each_boundary=tick('Add the value of each boundary (AERO_COEFF_SURF) to the total.'), **outs)
    need = lambda spec: {**spec, 'nullable': False}  # noqa: E731
    opt = lambda text, **more: dict(type='string', nullable=True, description=text, **more)  # noqa: E731

    add('monitors.point.create', point_create, stored, name=named, scope=SCOPE, field=need(opt(word)),
        coordinate=dict(type='array', nullable=False, schema=numbers, description=where), **outs)
    add('monitors.point.edit', point_edit, stored, id=ident, name=named, scope=SCOPE,
        field=opt(word + ' Omit to keep it.'),
        coordinate=dict(type='array', nullable=True, schema=numbers, description=where + ' Omit to keep it.'), **outs)
    parts = dict(second_surface=dict(type='any', nullable=True, schema=surface_, description=(
                     'Only for DifferenceArea and DifferenceMass: the markers whose average is subtracted.')),
                 each_boundary=tick('Add the value of each boundary to the common one.'), **outs)
    add('monitors.surface.create', surface_create, stored, name=named, scope=SCOPE,
        field=opt(word+' Omit it for a report type without a field.'), report_type=need(opt(mean, choices=list(TYPES))),
        surface=dict(type='any', nullable=True, schema=surface_, description=about), **parts)
    add('monitors.surface.edit', surface_edit, stored, id=ident, name=named, scope=SCOPE,
        field=opt(word + ' Omit to keep it.'), report_type=opt(mean + ' Omit to keep it.', choices=list(TYPES)),
        surface=dict(type='any', nullable=True, schema=surface_, description=about + ' Omit to keep it.'), **parts)
    add('monitors.force.create', force_create, stored, boundaries=markers_, center_of_rotation=centre, scope=SCOPE, **more)
    add('monitors.force.edit', force_edit, stored, id=dict(ident, description='Always AERO_COEFF.'),
        boundaries=markers_, center_of_rotation=centre, scope=SCOPE, **more)
    form_ = {**record_, 'properties': {**record_['properties'], 'settings': dict(
        type='object', description='Only without id: the settings that a new monitor of this kind takes.')}}
    add('monitors.get', offered, form_, id=dict(ident, nullable=True), scope=SCOPE, kind=dict(
        kind_, nullable=True, description='Without id: the settings that a new monitor of this kind takes.'))
    add('results.monitors.get', get, record_, id=ident, scope=SCOPE)
    switched = result('The new state.', id=TEXT, scope=TEXT, enabled=FLAG, changed=FLAG)
    for name in ('monitors.set_enabled', 'results.monitors.set_enabled'):
        add(name, lambda id, enabled, scope='master': set_enabled(id, enabled, scope), switched, id=ident, scope=SCOPE,
            enabled=dict(type='boolean', nullable=False, description='List it in HISTORY_OUTPUT or not. '
                         'The definition in CUSTOM_OUTPUTS stays.'))
    add('monitors.choices', lambda kind, scope='master': choices(window, kind, scope), result(
        'What a monitor of this kind can use.', kind=TEXT, label=TEXT, options=NAMES, offered=FLAG, reason=NOTE,
        report_types=OBJECTS, dimension=dict(type=['integer', 'null']), fields=NAMES, surfaces=NAMES,
        catalogue=dict(OBJECTS, description='Fields with a name: field (the SU2 expression), label, component and unit.'),
        values=dict(OBJECTS, description='Values of a force, mass flow or heat flux monitor: name, label with the unit, '
                    'column in the history file, and whether each boundary can have its own.')),
        kind=dict(type='string', nullable=False, choices=list(SPEC),
                  description='Monitor kind.'), scope=SCOPE)
    listed = listing('Monitor kinds: kind, label, options, report_types, offered and the reason when SU2 has none.')
    add('monitors.add_menu', lambda: kinds(), listed)
    add('results.monitors.kinds', lambda: kinds(), listed)
    add('results.monitors.create', create, stored, kind=kind_, spec=settings, name=named, scope=SCOPE)
    add('results.monitors.set', edit, stored, id=ident, if_match=tag, scope=SCOPE, patch=dict(
        type='object', nullable=False, description='Settings to change, and name to rename a custom output.'))
    add('results.monitors.validate', validate, trial, kind=kind_, spec=settings, scope=SCOPE,
        id=dict(ident, nullable=True, description='The monitor the settings would change. Omit for a new one.'))
    planned_ = {**trial, 'properties': {**trial['properties'], 'record': {
        **record_, 'type': ['object', 'null'], 'description': 'The stored monitor when an id is given, or null.'}}}
    add('results.monitors.plan', plan, planned_, scope=SCOPE, id_or_spec=dict(
        type='any', nullable=False, schema=dict(oneOf=[TEXT, dict(type='object')]),
        description='A monitor id, or an object with kind, spec and optionally name.'))
    run_ = dict(type='string', nullable=True, description='Run folder name. Omit it for the last run.')
    seconds = dict(type='number', nullable=True, description='Only rows after this time in seconds. Needs CUR_TIME.')
    since_ = dict(type='integer', nullable=True, schema=dict(minimum=0), description='First row, from zero.')
    most = dict(type='integer', nullable=False, schema=dict(minimum=1, maximum=100000), description='Most rows.')
    series = result('Columns of the history file by name. A value that is not finite is null.', run=NOTE, history=NOTE,
                    columns=dict(type='object'), time=dict(type=['array', 'null']), row_index=dict(
                        type='array', items=COUNT), rows=COUNT, next_row=COUNT, total_rows=COUNT, truncated=FLAG)
    add('results.monitors.read_series', read_series, series, id=ident, scope=SCOPE, run=run_, since_time=seconds,
        since_row=since_, max_rows=most, columns=dict(
            type='array', nullable=True, schema=dict(type='array', items=TEXT, minItems=1),
            description='Columns to read. Omit it for the columns of this monitor.'),
        time_range=dict(type='array', nullable=True, schema=dict(
            type='array', minItems=2, maxItems=2, items=dict(type=['number', 'null'])),
            description='First and last time in seconds. null leaves one side open. Needs CUR_TIME.'))
    add('monitoring.residuals.get', residuals, series, run=run_, since_time=seconds, since_row=since_, max_rows=most,
        fields=dict(type='array', nullable=True, schema=dict(type='array', items=TEXT, minItems=1),
                    description='Residual columns such as rms[Rho]. Omit it for all. SU2 writes base 10 logarithms.'))

    # ------------------------------------------------------- loaded results
    def snapshot():
        have = loaded(window)
        from .desktop_spatial import ready
        solved = bool(have and ready(window))
        return dict(mesh_info(window), solved=solved, has_runs=existing_files(), **(
            moments(window) if have else dict(times=[], selected=None, steady=True)),
            fields=field_rows(window) if solved else [], zones=region_rows(window) if have else [],
            markers=patches(window) if have else [])

    async def refresh(hard=False):
        if type(hard) is not bool:
            raise ValueError('hard is true or false.')

        def seen():
            from .desktop_spatial import ready
            if not (loaded(window) and ready(window)):
                return set(), set()
            return {r['name'] for r in field_rows(window)}, set(moments(window)['times'])
        fields, times = seen()
        await call('results.load_latest')
        now, later = seen()
        return dict(fields=sorted(now), times=moments(window)['times'], fields_added=sorted(now - fields),
                    fields_removed=sorted(fields - now), times_added=sorted(later - times, key=float),
                    times_removed=sorted(times - later, key=float))

    def resolve_time(time='latest', region=''):
        patches(window, region)         # refuses an unknown zone
        key = frame(window, time)
        return dict(time=key, steady=key is None)

    region = dict(type='string', nullable=False, description='Zone such as zone0. Empty for the current zone.')
    stamp = dict(type='any', nullable=False, schema=dict(oneOf=[TEXT, dict(type='number')]),
                 description='latest, or a loaded time in seconds. A time between frames is refused.')
    timed = dict(times=NAMES, selected=dict(type=['string', 'number', 'null']), steady=FLAG)
    add('results.context.fields', lambda region='', time='latest', association='point': field_rows(
        window, region, time, association), listing('Fields of the loaded result: name, association, components, '
        'values, range of each component, magnitude_range and unit. unit is null: SU2 files carry no units.'),
        region=region, time=stamp, association=dict(type='string', nullable=False, choices=['point', 'cell'],
                                                    description='Where the values are stored. SU2 writes point data.'))
    add('results.context.regions', lambda: region_rows(window), listing(
        'Mesh zones: region, scope, solver, kind (fluid or solid), fluid_model and material_model.'))
    add('results.context.times', lambda: moments(window), result(
        'Loaded times in seconds as SU2Flow keeps them. A steady result has none.', **timed))
    add('results.context.resolve_time', resolve_time, result(
        'The loaded time. null for a steady result.', time=NOTE, steady=FLAG), time=stamp, region=region)
    add('results.context.snapshot', snapshot, result(
        'Mesh, times, fields, zones and markers of the open project.', has_mesh=FLAG, name=NOTE, regions=OBJECTS,
        solved=FLAG, has_runs=FLAG, fields=OBJECTS, zones=OBJECTS, markers=OBJECTS, **timed))
    add('results.context.refresh', refresh, result(
        'The latest result was loaded again. Lists what changed.', fields=NAMES, times=NAMES, fields_added=NAMES,
        fields_removed=NAMES, times_added=NAMES, times_removed=NAMES), alias=True, hard=dict(
            type='boolean', nullable=False, description='Both values read the files again: nothing is kept.'))

    # ------------------------------------------------------ plots by their id
    async def show(id):
        if not isinstance(id, str) or not id:
            raise ValueError('Supply a saved plot id from results.plots.list. Create one with '
                             'workspace.plot_editor.new.')
        held = await call('results.plots.get', id=id)
        await call('workspace.plot_editor.select', plot=id)
        return held

    async def draw(id):
        held = await show(id)
        await call('workspace.plot_editor.control.run', plot=id, control='results.plots.plot')
        return held

    async def build(id_or_spec, from_line=0, max_lines=500):
        held = await draw(id_or_spec)
        page = await call('workspace.plot_editor.data', from_line=from_line, max_lines=max_lines)
        return dict(plot=id_or_spec, name=held['name'], kind=held['kind'], data=page)

    async def export_data(id, path, fmt=None):
        fmt = fmt or Path(str(path)).suffix.lower()[1:]
        if fmt not in ('csv', 'txt') or Path(str(path)).suffix.lower() != '.' + fmt:
            raise ValueError('Use a .csv or .txt file name with the same format.')
        fresh_file(window, path, ('.csv', '.txt'))
        await draw(id)
        return dict(await call('workspace.plot_editor.export_data', path=path, fmt=fmt), plot=id)

    async def export_image(id_or_data, path, fmt=None):
        if fmt is not None and Path(str(path)).suffix.lower() != f'.{fmt}':
            raise ValueError('fmt and the file type of path differ.')
        fresh_file(window, path, IMAGE)
        await draw(id_or_data)
        return dict(await call('workspace.plot_editor.export_image', path=path), plot=id_or_data)

    async def rename(id, name):
        await show(id)
        await call('workspace.plot_editor.control.set', plot=id, control='results.plots.name', value=name)
        await call('workspace.plot_editor.save')
        return await call('results.plots.get', id=id)

    async def plot_set(id, patch, if_match=None):
        if not isinstance(patch, dict) or not patch:
            raise ValueError('patch is an object of control names and values from workspace.plot_editor.state.')
        held = await call('results.plots.get', id=id)
        if if_match is not None and if_match != held['etag']:
            raise ValueError('The plot changed since it was read. Read results.plots.get again.')
        await show(id)
        done = []
        for control, value in patch.items():
            try:
                await call('workspace.plot_editor.control.set', plot=id, control=control, value=value)
            except ValueError as exc:
                raise ValueError(f'{control}: {exc}' + (f' Already set: {", ".join(done)}.' if done else '')) from exc
            done.append(control)
        await call('workspace.plot_editor.save')
        return await call('results.plots.get', id=id)

    plot = dict(type='string', nullable=False, description='Saved plot id from results.plots.list. The Plots page must '
                'be open. The plot is selected there.')
    file = lambda kinds: dict(type='string', nullable=False, description=(  # noqa: E731
        f'New file name for the project media folder, without a folder: {", ".join(kinds)}. '
        'An existing file is not replaced.'))
    saved = result('The new file in the project media folder.', file=TEXT, size=COUNT, plot=TEXT)
    whole_plot = result('The stored plot.', id=TEXT, name=TEXT, kind=TEXT, options=dict(type='object'), etag=TEXT)
    add('results.plots.build_data', build, result('The plotted table, one page at a time.', plot=TEXT, name=TEXT,
        kind=TEXT, data=dict(type='object')), alias=True, id_or_spec=plot,
        from_line=dict(type='integer', nullable=False, schema=dict(minimum=0), description='First line, from zero.'),
        max_lines=dict(type='integer', nullable=False, schema=dict(minimum=1), description='Lines in this page.'))
    add('results.plots.export_data', export_data, saved, alias=True, id=plot, path=file(('.csv', '.txt')),
        fmt=opt('csv or txt. Omit it to follow the file name.', choices=['csv', 'txt']))
    add('results.plots.export_image', export_image, saved, alias=True, id_or_data=plot, path=file(IMAGE),
        fmt=opt('png, svg or pdf. Omit it to follow the file name.', choices=['png', 'svg', 'pdf']))
    add('results.plots.rename', rename, whole_plot, alias=True, id=plot,
        name=dict(type='string', nullable=False, description='New plot name.'))
    add('results.plots.set', plot_set, whole_plot, alias=True, id=plot, if_match=dict(
        tag, description='etag read before. A changed plot is then refused.'), patch=dict(
        type='object', nullable=False, description='Control names and values as workspace.plot_editor.state lists them '
        'with controls=true. They are set in order. A refused one names those already set.'))

    # --------------------------------------------------------------- reports
    async def report_validate(kind, options):
        try:
            await call('reports.quantity.schema', kind=kind, options=options)
        except ValueError as exc:
            return dict(valid=False, error=str(exc))
        return dict(valid=True, error=None)

    async def report_plan(kind, options):
        held = await call('reports.quantity.schema', kind=kind, options=options)
        if not held['supported']:
            raise ValueError(held['reason'])
        return dict(kind=kind, region=held['region'], times=held['times'], unavailable=held['unavailable'],
                    unavailable_report_types=held['unavailable_report_types'], preview=held['preview'],
                    runs_solver=False)

    async def report_export(kind, options, path, over_time=None):
        fmt = Path(str(path)).suffix.lower()[1:]
        fresh_file(window, path, TABLE)
        held = await call('reports.quantity.export', kind=kind, options=options, over_time=over_time, format=fmt)
        return save_text(window, path, held['text'], TABLE)

    async def figures(plots):
        if not isinstance(plots, list) or not plots or not all(isinstance(p, str) for p in plots) \
                or len(set(plots)) != len(plots):
            raise ValueError('plots is a list of different saved plot ids.')
        for item in plots:              # nothing is written when one id is wrong
            await call('results.plots.get', id=item)
        rows = []
        for item in plots:
            held = await draw(item)
            name = f'SU2Flow_{uuid4().hex}.png'
            await call('workspace.plot_editor.export_image', path=name)
            rows.append(dict(caption=held['name'], plot=item, file=name))
        from .desktop_case_report import D, _image_entries
        refs = _image_entries(D.defaultCaseDir())
        found = {Path(ref.path).name: (key, str(ref.path)) for key, ref in refs.items()}
        return [dict(row, image=found.get(row['file'], (None, None))[0], path=found.get(row['file'], (None, None))[1])
                for row in rows]

    def report_path(format='pdf'):
        if format not in ('pdf', 'docx', 'md'):
            raise ValueError('format is pdf, docx or md.')
        return dict(folder='SU2Reports', pattern=f'SU2Flow_<random>.{format}', exact=False)

    about_kind = dict(type='string', nullable=False, description='Quantity kind from reports.quantity.catalogue.')
    about_options = dict(type='object', nullable=False, description='Settings as reports.quantity.schema lists them.')
    add('results.reports.validate', report_validate, result('Nothing is calculated or stored.', valid=FLAG,
                                                            error=NOTE), alias=True, kind=about_kind,
        options=about_options)
    add('results.reports.plan', report_plan, result(
        'What the calculation reads. It uses the loaded result and starts no solver.', kind=TEXT, region=TEXT,
        times=NAMES, unavailable=dict(type='object'), unavailable_report_types=dict(type='object'), preview=TEXT,
        runs_solver=FLAG), alias=True, kind=about_kind, options=about_options)
    add('results.reports.export', report_export, result('The new file in the project media folder.', file=TEXT,
                                                        size=COUNT, path=TEXT), alias=True, kind=about_kind,
        options=about_options, path=file(TABLE), over_time=dict(
            type='boolean', nullable=True, description='One row for each loaded time. Omit it to follow the options.'))
    add('results.reports.case_report_figures', figures, listing(
        'One new PNG for each plot: caption, plot, file and image. Pass image to reports.case.export.'), alias=True,
        plots=dict(type='array', nullable=False, schema=dict(type='array', items=TEXT, minItems=1, uniqueItems=True),
                   description='Saved plot ids in report order. The Plots page must be open.'))
    add('results.reports.case_report_output_path', report_path, result(
        'Folder in the project and name pattern. The exact name is in the answer of reports.case.export.', folder=TEXT,
        pattern=TEXT, exact=FLAG), format=dict(type='string', nullable=False, choices=['pdf', 'docx', 'md'],
                                               description='File format of the report.'))

    # ----------------------------------------------------------------- media
    def check_picture(spec):
        try:
            snapshot_options(spec)
        except ValueError as exc:
            return dict(valid=False, error=str(exc))
        return dict(valid=True, error=None)

    async def screenshot(spec):
        return await call('viewport.snapshot', **snapshot_options(spec))

    async def video(on, path=None, graphic=None, fps=15.0, scale=1, quality=80, loop=True, legend=True,
                    annotations=True, frame_range=False, frame_start=1, frame_end=None, confirm=False):
        from . import desktop_classic_api as classic
        confirmed(confirm)
        if type(on) is not bool:
            raise ValueError('on is true or false.')
        classic._view(window, dict(graphic=graphic))
        if not on:
            return await classic._call('results.graphic_view.video_record', dict(on=False, graphic=graphic))
        for name, value, low, high in (('fps', fps, 1, 120), ('scale', scale, 1, 8), ('quality', quality, 1, 100)):
            if type(value) not in ((int, float) if name == 'fps' else (int,)) or not low <= value <= high:
                raise ValueError(f'{name} is a number from {low} to {high}.')
        folder, name = fresh_file(window, path, VIDEO)
        folder.mkdir(parents=True, exist_ok=True)
        found = await classic._call('results.graphic_view.video_record', dict(
            on=True, path=str(folder / name), graphic=graphic, fps=fps, scale=scale, quality=quality, loop=loop,
            legend=legend, annotations=annotations, frame_range=frame_range, frame_start=frame_start,
            frame_end=frame_end))
        if not found.get('path'):
            raise ValueError('A recording is already running. Stop it first.')
        return dict(recording=bool(found['recording']), file=name, path=str(folder / name))

    picture = dict(type='object', nullable=False, description='Picture settings: ' + ', '.join(SNAPSHOT) + '.')
    add('results.media.validate_screenshot', check_picture, result('Nothing is written.', valid=FLAG, error=NOTE),
        spec=picture)
    add('results.media.screenshot', screenshot, result(
        'A new PNG of the current view in the project media folder; path is the file.', name=TEXT, path=TEXT,
        id=TEXT, bytes=COUNT,
        dimensions=dict(type=['array', 'string', 'null']), readable=FLAG, reason=TEXT, sha256=TEXT), alias=True, spec=picture)
    yes = lambda text: dict(type='boolean', nullable=False, description=text)  # noqa: E731
    size = lambda text, high: dict(type='integer', nullable=False, description=text,  # noqa: E731
                                   schema=dict(minimum=1, maximum=high))
    add('results.graphic_view.video_record', video, result(
        'Whether the view is being recorded. The file is complete after the recording is stopped.', recording=FLAG,
        file=TEXT, path=TEXT), on=yes('Start with true, stop with false.'),
        path=dict(file(VIDEO), nullable=True), graphic=opt('Shown graphic UUID. Omit it for the current view.'),
        fps=dict(type='number', nullable=False, schema=dict(minimum=1, maximum=120), description='Frames per second.'),
        scale=size('Resolution multiplier.', 8), quality=size('Encoder quality.', 100), loop=yes('Repeat a GIF.'),
        legend=yes('Draw the colour legends.'), annotations=yes('Draw the annotations.'),
        frame_range=yes('Film the loaded times from frame_start to frame_end, one picture each. The film ends by itself.'),
        frame_start=dict(type='integer', nullable=False, schema=dict(minimum=1), description='First time, counted from 1.'),
        frame_end=dict(type='integer', nullable=True, schema=dict(minimum=1),
                       description='Last time, counted from 1. Omit it for the last loaded time.'),
        confirm={**CONFIRM, 'description': 'Set true to start or stop the recording.'})

    # -------------------------------------------------------------- workflow
    def states():
        return workflow(window, execute)

    def ranks():
        from .run_control import project_ranks
        return project_ranks()

    def can_validate():
        reason = ('Wait for the mesh transform to finish.' if getattr(window, 'su2_transform_busy', False) else
                  'Apply or revert pending desktop edits first.' if window.su2_document.pending else '')
        return dict(success=not reason, message=reason, blocking=bool(reason))

    def whole_state():
        now = states()
        return dict(mesh_state=now['mesh'][0], setup_state=now['setup'][0], config_state=now['config'][0],
                    run_state=now['run'][0], ranks=ranks(), errors=now['issues'], pending_edits=now['pending'])

    def page_status(mode='live'):
        if mode == 'batch':
            return dict(mode=mode, batch=execute('run.batch.status'))
        if mode != 'live':
            raise ValueError('mode is live or batch.')
        from .run_control import continue_plan
        now, status = states(), window.su2_job.status()
        return dict(mode=mode, status=now['run'][0], text=status['state'], started=status['started'],
                    exit_code=status['exit_code'], actions=run_actions(now, continue_plan(window), status),
                    rows=state_rows(now, ranks()))

    state = lambda text, names: dict(type='string', enum=names, description=text)  # noqa: E731
    add('workflow.mesh_state', lambda: states()['mesh'][0], state('Whether an SU2 mesh is loaded.',
                                                                  ['NO_MESH', 'MESH_LOADED']), alias=True)
    add('workflow.setup_state', lambda: states()['setup'][0], state(
        'GUI_DIRTY has unapplied edits. GUI_INCOMPLETE has configuration errors.',
        ['GUI_DIRTY', 'GUI_INCOMPLETE', 'GUI_CLEAN']), alias=True)
    add('workflow.config_state', lambda: states()['config'][0], state(
        'The configuration as config.validate finds it. SU2Flow writes the file when a run starts.',
        ['GENERATED_UNVALIDATED', 'INVALID', 'VALIDATED']), alias=True)
    add('workflow.can_validate', can_validate, result('Whether config.validate can run now.', success=FLAG,
                                                      message=TEXT, blocking=FLAG), alias=True)
    add('workflow.status_rows', lambda: state_rows(states(), ranks()),
        listing('Mesh, setup, configuration, execution and solver: name, state and details.'), alias=True)
    add('workflow.snapshot', whole_state, result(
        'All states and the configuration errors.', mesh_state=TEXT, setup_state=TEXT, config_state=TEXT,
        run_state=TEXT, ranks=COUNT, errors=OBJECTS, pending_edits=FLAG), alias=True)
    add('run.page.status', page_status, result(
        'Solver state, which run actions are available and why not, and the status rows. In batch mode, the batch.',
        mode=TEXT, status=TEXT, text=TEXT, started=dict(type=['number', 'string', 'null']),
        exit_code=dict(type=['integer', 'null']), actions=OBJECTS, rows=OBJECTS, batch=dict(type='object')),
        alias=True, mode=dict(type='string', nullable=False, choices=['live', 'batch'], description='Run page mode.'))

    # The page exports the table it shows. The file is new and in the project media folder.
    from su2flow_ui.commands import default_registry
    from .desktop_classic_api import Route, _route
    operations = default_registry().operations
    if 'workspace.quantities.export' in operations:
        out['workspace.quantities.export'] = _route(window, operations['workspace.quantities.export'],
                                                    Route('quantities', suffixes=TABLE))
    return out
