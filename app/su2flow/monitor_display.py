"""The charts of the Monitor tab: one for each monitor, one for each value of a monitor that has several.

The history file of a run has columns, and each column goes to the chart of the monitor that asks for it. A column that
belongs to no monitor stays in the chart of its kind (Force coefficients, Moment coefficients, Pressure probes), as for
a run that another program started. Nothing here changes a file.
"""
from collections import deque, namedtuple
import math
import re

from . import monitor_kinds as kinds, monitor_reports as reports, plot_choice

MORE = 'Monitors'               # the group of the reader for the columns that it does not read by itself
# title, on (draw it), front (the zone before each column), columns ((column, text of the curve, unit)), raw (names of the
# older charts that it replaces), extra (more curves of the same chart: (column, words)), average (over the last ... rows)
Chart = namedtuple('Chart', 'title on front column unit each raw kind extra average', defaults=((), 0))

SHORT = {'SURFACE_MASSFLOW': '', 'TOTAL_HEATFLUX': 'Heat flow', 'MAXIMUM_HEATFLUX': 'Highest heat flux',
         'AVG_TEMPERATURE': 'Average temperature', 'SURFACE_PRESSURE_DROP': 'Pressure drop'}


def zone_name(case, scope):
    """The name that the run history gives to a zone (residual_history._run)."""
    return '' if scope == 'master' else re.sub(r'\.cfg$', '', case.zone_filename(scope).rsplit('/', 1)[-1])


def report(row):
    """The report of a row of the list."""
    return reports.Report(row['id'], row['type'], {k: row[k] for k in reports.SETTINGS[row['type']] if k in row},
                          row['members'], row['columns'], '')


def unit(case, scope, row):
    """The unit of a value, or '' where the solver writes a scaled number."""
    if row['type'] in reports.KINDS:
        return reports.unit(case, scope, report(row))
    if row['type'] != 'point' or not reports.plain_units(case, scope):
        return ''
    found = reports.field(case, scope, row['expression'].strip())
    return '' if found is None or found.unit == '-' else found.unit


def named_curves(case, row):
    """The further curves of a monitor with a name: its boundaries and the time averages."""
    marks = row.get('surface') or row.get('boundaries') or reports.monitored(case, row['scope'])
    single = list(zip(row['columns'][1:], marks))
    average = [(f'tavg[{row["id"]}]', 'Time average'), *((f'tavg[{c}]', f'{m}, time average') for c, m in single)]
    return tuple(single+(average if row['time_average'] else []))


def short(kind, value):
    if kind == 'force':
        return value.words.replace(' coefficient', '')
    return SHORT.get(value.name, re.sub(r' \(.*\)$', '', value.words))


def layout(session):
    """Every chart that the monitors of the case ask for, in the order of the list."""
    case, found = session.case, []
    for row in kinds.rows(session):
        zone = zone_name(case, row['scope'])
        front, where = (f'{zone} · ', f' ({zone})') if zone else ('', '')
        choice = plot_choice.chosen(case, row['scope'], row['id'])
        by_itself = row['type'] == 'force' or row['type'] == 'point' and row['expression'].strip() == 'PRESSURE'
        on = row['enabled'] and (by_itself if choice is None else choice)
        if row['type'] not in kinds.KINDS:
            found.append(Chart(row['id']+where, on, front, row['id'], unit(case, row['scope'], row), False, (front+row['id'],),
                               'probe' if by_itself else row['type'], named_curves(case, row), row['average_over']))
            continue
        label = kinds.KINDS[row['type']].label+where
        for value in kinds.offered(case, row['scope'], row['type']):
            wanted = value.name in row['values']
            if not wanted and (choice is None or row['type'] != 'force') or choice is None and value.name == 'REFERENCE_FORCE':
                continue
            text = short(row['type'], value)
            size = re.search(r'\(([^()]*)\)$', value.words)
            found.append(Chart(label+(f' - {text}' if text else ''), on and wanted, front, value.column, size[1] if size else '',
                               bool(value.each) and (row['each_boundary'] or row['type'] == 'mass_flow'), (front+value.column,), row['type'],
                               ((f'tavg[{value.column}]', 'Time average'),) if row['time_average'] and kinds.settles(
                                   row['type'], value.name) else (), row['average_over']))
    return tuple(found)


def wanted(session):
    """What the reader of the history has to read beside its own columns: ((zone, title, names, beginnings), ...)."""
    zones = {}
    for chart in layout(session):
        if chart.on:
            names, starts = zones.setdefault(chart.front[:-3], ([], []))
            names += [chart.column, *(c for c, _ in chart.extra)]
            if chart.each:
                starts.append(chart.column+'(')
    return tuple((zone, MORE, tuple(names), tuple(starts)) for zone, (names, starts) in zones.items())


def running(values, count):
    """The average over the last ``count`` rows at each row. Rows without a number are left out."""
    held, total, size, found = deque(), 0., 0, []
    for at, value in enumerate(values):
        good = value is not None and math.isfinite(value)
        held.append(value if good else None)
        total, size = total+(value if good else 0.), size+good
        if len(held) > count and (gone := held.popleft()) is not None:
            total, size = total-gone, size-1
        if at % 1000 == 999:                # summed anew now and then, so that rounding does not add up
            total = math.fsum(v for v in held if v is not None)
        found.append(total/size if size else math.nan)
    return found


def curves(chart, data):
    """{text: values} of one chart, the total first, then the boundaries and the averages."""
    total, front = chart.front+chart.column, chart.front+chart.column+'('
    unit_ = f' ({chart.unit})' if chart.unit else ''
    single = {k: v for k, v in data.items() if chart.each and k.startswith(front)}
    force = chart.kind == 'force'
    found = {}
    if total in data:
        if force:                           # CD has no unit, and its name is known from the force report
            found[total] = data[total]
        elif not (len(single) == 1 and next(iter(single.values())) == data[total]):
            # The solver adds up the averages of the boundaries (CFlowOutput.cpp 439-542), and only a flow has a total.
            added = chart.kind == 'mass_flow' and chart.column != 'Avg_Massflow' and len(single) > 1
            found[('Sum of the boundaries' if added else 'Total' if chart.kind in kinds.KINDS or any(not c.startswith('tavg[') for c, _ in chart.extra)
                   else chart.column)+unit_] = data[total]
    for key, values in single.items():
        found[key if force else key[len(front):-1]+unit_] = values
    for column, words in chart.extra:
        if chart.front+column in data:
            found[words+('' if force else unit_)] = data[chart.front+column]
    if chart.average > 1:
        for name, values in list(found.items()):
            if 'ime average' not in name:
                found[f'{name}, average over last {chart.average}'] = running(values, chart.average)
    return found


def arrange(session, groups):
    """The charts of a history: those of the monitors, then what is left of the charts by kind of value."""
    data = {key: values for series in groups.values() for key, values in series.items()}
    result, taken = {}, set()
    for chart in layout(session):
        total = chart.front+chart.column
        taken |= {k for k in data if k == total or k.startswith(total+'(')} | {chart.front+c for c, _ in chart.extra}
        if chart.on and (found := curves(chart, data)):
            result[chart.title] = found
    for title, series in groups.items():
        rest = {k: v for k, v in series.items() if k not in taken}
        if rest and title != MORE:
            result[title] = rest
    return result


def aliases(session, items):
    """The charts of monitors that show what an older chart or curve showed."""
    from .setup_charts import GROUPS
    from .residual_history import FORCES
    found = []
    for title, name in items:
        if title not in GROUPS:
            continue
        for chart in layout(session):
            old = GROUPS[0] if chart.kind == 'probe' else next(
                (group for group, names in FORCES.items() if chart.kind == 'force' and chart.column in names), None)
            if old == title and (name is None or name in chart.raw or name == chart.column):
                found.append((chart.title, None))
    return found


# ------------------------------------------------------------------ the tab
def prepare(window):
    """Open the charts at the start of a run. The lines come with the first rows of the history."""
    from . import desktop_monitor_charts as charts, setup_charts
    document, dock = getattr(window, 'su2_document', None), getattr(window, '_monitorDock', None)
    if document is None or dock is None:
        return
    view = dock._widget
    for chart in layout(document.session):
        if chart.on and chart.title not in view._monitors and not setup_charts.hides(window, chart.title):
            view._monitors[chart.title] = charts.Monitor(window, view, chart.title)
            view._monitors[chart.title].register()


def sort(window, titles):
    """The charts stand in the order of the monitors, also when one is drawn anew."""
    from .desktop_monitor_charts import Monitor
    view = window._monitorDock._widget
    row = getattr(view, '_chartsLayout', None)
    order = [view._monitors[t]._chart for t in titles if isinstance(view._monitors.get(t), Monitor)]
    if row is None or [row.itemAt(i).widget() for i in range(row.count())] == order:
        return
    for chart in order:
        row.removeWidget(chart)
        row.addWidget(chart)
