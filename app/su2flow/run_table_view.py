"""SU2 run tables: the X axis to start with, short numbers, column widths and where the chart shows."""
import math

ITERATIONS = ('Inner_Iter', 'Outer_Iter', 'Time_Iter', 'Screen_Row')


def _varies(column) -> bool:
    values = list(column)
    return any(value != values[0] for value in values[1:])


def start_axis(data, preferred=None):
    """The column X starts with: a time when there are several, else what counts the rows; never a constant."""
    for name in ('Cur_Time', 'Time_Iter'):
        if name in data and _varies(data[name]):
            return name
    for name in (preferred, *ITERATIONS):
        if name in data and _varies(data[name]):
            return name
    first = preferred if preferred in data else next(iter(data), None)
    return next((name for name in data if _varies(data[name])), first)


def short(value) -> str:
    if not math.isfinite(value):
        return '—'
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f'{value:.6g}'


def share_width(table) -> None:
    """Columns as wide as their headings, sharing what is left of the table."""
    header, model = table.horizontalHeader(), table.model()
    if model is None or not model.columnCount():
        return
    metrics = header.fontMetrics()
    needed = [min(420, max(70, metrics.horizontalAdvance(str(model.headerData(i, header.orientation()))) + 32))
              for i in range(model.columnCount())]
    spare = max(0, table.viewport().width() - sum(needed)) // len(needed)
    for i, width in enumerate(needed):
        header.resizeSection(i, width + spare)


def show_chart(window, dock) -> None:
    """Large in Results; from another page, where that chart is not seen, in its own window."""
    navigator = getattr(window, '_navigatorView', None)
    results = navigator is not None and navigator.currentMenu() in getattr(window, '_resultsMenuCategories', {})
    viewer = getattr(dock, 'viewer', None)
    if results and viewer is not None and viewer.showPlot(dock):
        return
    from su2flow_ui.view.shell.chart_pop_out import popOut
    popOut(dock)
