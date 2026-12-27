"""The head lines of an exported report table: what was reported, of which field, run and time.

The column names and the units stay directly above the numbers."""
import csv
import io

NO_FIELD = ('massFlowRate', 'volumeFlowRate')


def heading(window, kind, options, result, name=''):
    """[[label, value], ...]; a value that is not known has no line."""
    report = str(options.get('reportType') or '')
    field = '' if report in NO_FIELD or kind == 'force' else str(options.get('field') or '')
    folder = getattr(getattr(window, 'su2_job', None), 'folder', None)
    when = getattr(result, 'time', None)
    lines = [['Report', name or kind], ['Type', report], ['Field', ([''] + [part for part in field.split(':') if part])[-1]],   # 'SU2:Density:' ends in ':'
             ['Run', getattr(folder, 'name', '')],
             ['Time', 'all written times' if getattr(result, 'computedOverTime', False)
              else '' if when is None else f'{when} s']]
    return [line for line in lines if line[1]]


def headed(text, fmt, lines):
    """``text`` of a CSV or TXT table under its head lines and one empty line."""
    if fmt not in ('csv', 'txt') or not lines:
        return text
    out = io.StringIO()
    csv.writer(out, lineterminator='\n', delimiter=',' if fmt == 'csv' else '\t').writerows(lines)
    return out.getvalue() + '\n' + text
