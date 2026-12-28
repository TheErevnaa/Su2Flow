#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Results > Plots builder backends (no widgets).

The mockup's plot builder (sections 3-7 and the action row) acts on the
frame a plot kind samples. Everything here is plain data in, data out, so
the editor only wires controls to it:

* ``seriesColumns``      keep the picked series (``p``, ``mag(U)``, ``U_x``)
* ``scaleFrame``         "As computed" / "Divide by the largest value" /
                         "Non-dimensional with Reference Values"
* ``combineTimes``       several times overlaid, one column per time
* ``timesFor``           which times "Plot at" names
* ``scatterFrame``       one field against another at every cell
* ``histogramFrame``     cell histogram weighted by volume or by count
* ``timeWindow`` / ``movingAverage``  From - to [s] and the moving average
* ``fftFrame`` / ``strouhal``         the spectrum and its Strouhal axis
* ``readXYFile``         an experiment CSV / .dat (x, y columns)
* ``pointsFromCsv`` / ``pointsFromStlEdge``  curve points from a file
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal
from pathlib import Path

import numpy as np
from su2flow_core.late_imports import pd

from su2flow_ui.base import field_files

logger = logging.getLogger(__name__)

KIND_INFO = {   # mockup PT: icon, label, description
    'line': ('╱', 'Along a line',
             'Straight line from P1 to P2'),
    'curve': ('∿', 'Along a curve', 'polyline, spline or arc through points you give or pick'),
    'wall': ('◠', 'Around a wall',
             'along a marker cut by a plane: wetted length s, s/L or angle (curve length)'),
    'time': ('◷', 'Over time', 'a monitor, probe or report against time'),
    'fft': ('∿∿', 'Frequency (FFT)', 'spectrum of a time series: shedding frequency, Strouhal number'),
    'hist': ('▥', 'Histogram', 'how a field is distributed over the whole domain or one zone'),
    'scatter': ('⁘', 'Field vs field', 'one field against another at every cell, e.g. Pressure against |Velocity|'),
}
SCALE_MODES = (('none', 'As computed'), ('max', 'Divide by the largest value'),
               ('ref', 'Non-dimensional with Reference Values (U∞, p∞, ρ)'))
SERIES_STYLES = (('line', 'Line'), ('markers', 'Markers'), ('both', 'Line + markers'))
LEGEND_MODES = (('inside', 'Inside the plot'), ('outside', 'Outside, on the right'),
                ('off', 'Hidden'))
WEIGHTS = (('vol', 'Cell volume'), ('count', 'Cell count'))
FFT_WINDOWS = (('hann', 'Hann'), ('none', 'None (rectangular)'))
SAMPLED_KINDS = ('line', 'curve', 'wall')        # kinds an OpenFOAM `sets` FO can write
# ---------------------------------------------------------------- series
def baseField(column: str) -> str:
    """``mag(U)`` -> ``U``, ``U_x`` -> ``U``, ``p`` -> ``p``."""
    name = str(column).split(' @ ', 1)[0]
    m = re.fullmatch(r'mag\((.+)\)', name)
    if m:
        return m.group(1)
    m = re.fullmatch(r'(.+)_[xyz]', name)
    return m.group(1) if m else name


def seriesFields(series) -> list:
    """The unique field names a list of series quantities needs, in order."""
    out = []
    for q in series:
        base = baseField(q)
        if q and base not in out:
            out.append(base)
    return out


def seriesColumns(frame: pd.DataFrame, series) -> pd.DataFrame:
    """Only the picked series, in their order; every column when none is
    picked. A picked series the sample does not have raises ValueError."""
    wanted = [q for q in series if q]
    if frame is None or not wanted:
        return frame
    columns, missing = [], []
    for q in wanted:
        if q in frame.columns:
            hits = [q]
        else:   # a bare vector name (``U``): its magnitude and components
            hits = [c for c in frame.columns if baseField(c) == q]
        if not hits:
            missing.append(q)
        columns += [c for c in hits if c not in columns]
    if missing:
        raise ValueError('Not in the sample: {0}. Available: {1}'.format(
            ', '.join(missing), ', '.join(map(str, frame.columns))))
    return frame[columns]


# ---------------------------------------------------------------- scale
def referenceValues() -> dict:
    """``{'U', 'p', 'rho', 'L', 'kinematic'}`` of the loaded case (Setup >
    Reference Values); raises ValueError when no case is loaded."""
    try:
        from su2flow_ui.coredb.coredb_reader import CoreDBReader
        from su2flow_ui.coredb.reference_values_db import ReferenceValuesDB
        db = CoreDBReader()
        x = ReferenceValuesDB.REFERENCE_VALUES_XPATH
        values = {k: float(db.getValue(f'{x}/{p}'))
                  for k, p in (('U', 'velocity'), ('p', 'pressure'),
                               ('rho', 'density'), ('L', 'length'))}
    except Exception as exc:
        raise ValueError(f'Reference Values are not available: {exc}') from exc
    values['kinematic'] = False    # SU2 writes the pressure in Pa
    return values


def scaleFrame(frame: pd.DataFrame, mode: str, ref: dict | None = None,
               units: dict | None = None) -> pd.DataFrame:
    """Scale every column. ``max``: divide by the largest |value|. ``ref``:
    pressure ``p`` -> Cp = (p - p∞) / (½ ρ U∞²) (kinematic p: p∞/ρ and no ρ),
    velocity ``U`` -> U / U∞; other fields are left as computed and keep
    their name, so nothing is relabelled that was not scaled.

    ``units`` (or ``frame.attrs['shownUnits']``, set by ``shownFrame``): the
    unit each column is shown in; a kinematic ``p`` column already shown in
    'Pa' (x the reference density) is not divided by ρ a second time."""
    if frame is None or mode in (None, '', 'none'):
        return frame
    out = frame.copy()
    if mode == 'max':
        for c in out.columns:
            peak = np.nanmax(np.abs(out[c].to_numpy(dtype=float))) if len(out) else 0.0
            if np.isfinite(peak) and peak > 0:
                out[c] = out[c] / peak
        return out.rename(columns={c: f'{c} / max' for c in out.columns})
    if mode != 'ref':
        raise ValueError(f'unknown scale {mode!r}')
    ref = ref if ref is not None else referenceValues()
    U, p, rho = float(ref['U']), float(ref['p']), float(ref['rho'])
    if U == 0:
        raise ValueError('Reference velocity U∞ is 0: non-dimensional values are undefined.')
    renames = {}
    shown = dict(frame.attrs.get(SHOWN_UNITS_ATTR) or {})
    if units:
        shown.update(units)
    for c in out.columns:
        base = baseField(c)
        if base == 'p' and str(c).split(' @ ')[0] == 'p':
            # GH U-2: a kinematic p already shown in Pa (x rho) takes the Pa formula
            if ref.get('kinematic') and shown.get(c) != 'Pa':
                out[c] = (out[c] - p / rho) / (0.5 * U * U)
            else:
                out[c] = (out[c] - p) / (0.5 * rho * U * U)
            renames[c] = str(c).replace('p', 'Cp', 1)
        elif base == 'U':
            out[c] = out[c] / U
            renames[c] = f'{c} / U∞'
    return out.rename(columns=renames)


SHOWN_UNITS_ATTR = 'shownUnits'
#: A4-04: column -> factor the shown values carry (shown = stored x factor)
SHOWN_FACTORS_ATTR = 'shownFactors'


def shownFrame(frame: pd.DataFrame, dimsOf=None, case=None):
    """GH U-2: ``(frame, units)`` with each column as the display rule shows it.

    Columns of the kinematic pressure family (``p``, ``p_rgh``,
    ``wallShearStress_x``, ``areaAverage(p)`` ...) on an incompressible case are
    multiplied by the reference density and shown in Pa, unless the project
    shows kinematic pressure; every other column is returned as it is.
    ``dimsOf(baseName)`` gives a field's stored dimensions (None: unknown);
    ``units`` maps each column to its shown unit ('' when unknown).  The units
    are also kept in ``frame.attrs['shownUnits']`` so ``scaleFrame`` knows a
    column is already in Pa."""
    from su2flow_ui.base.units import field_units
    if frame is None or not len(frame.columns):
        return frame, {}
    out, units, factors = frame.copy(), {}, {}
    for c in frame.columns:
        base = baseField(c)
        dims = None
        if dimsOf is not None:
            try:
                dims = dimsOf(field_units.splitName(base)[0])
            except Exception:   # noqa: BLE001 - an unreadable header leaves the unit unknown
                logger.debug('dimensions of %s not read', base, exc_info=True)
        try:
            display = field_units.displayFor(base, dims, case)
        except Exception:   # noqa: BLE001 - a unit problem never stops a plot
            logger.debug('plot unit not resolved for %s', c, exc_info=True)
            units[c] = ''
            continue
        units[c] = display.unit
        if display.factor != 1.0:
            out[c] = pd.to_numeric(out[c], errors='coerce') * display.factor
            factors[c] = float(display.factor)
    out.attrs[SHOWN_UNITS_ATTR] = dict(units)
    out.attrs[SHOWN_FACTORS_ATTR] = factors
    return out, units


def profileTable(frame: pd.DataFrame, column=None):
    """``(x, y, comment, dropped)`` for an OpenFOAM profile table of ``column``
    (default: the first).

    A4-04: a profile is solver input, so ``y`` is the value as the solver
    stores it: a column ``shownFrame`` multiplied for display (kinematic
    pressure shown in Pa) is divided back, and the comment says so.
    T3-21: rows whose x or y is not finite are left out (OpenFOAM cannot read
    a nan / inf entry); ``dropped`` counts them."""
    import numpy as np
    column = frame.columns[0] if column is None else column
    x = pd.to_numeric(pd.Series(frame.index), errors='coerce').to_numpy(dtype=float)
    y = pd.to_numeric(frame[column], errors='coerce').to_numpy(dtype=float)
    factor = float((frame.attrs.get(SHOWN_FACTORS_ATTR) or {}).get(column, 1.0))
    comment = f'{column} profile exported by SU2Flow'
    if factor not in (0.0, 1.0):
        y = y / factor
        shown = (frame.attrs.get(SHOWN_UNITS_ATTR) or {}).get(column, '')
        comment += (f'; values as the solver stores them, '
                    f'the plot shows them x {factor:.6g}' + (f' in {shown}' if shown else ''))
    keep = np.isfinite(x) & np.isfinite(y)
    return x[keep], y[keep], comment, int((~keep).sum())


def sharedUnit(units: dict) -> str:
    """The one unit every column shares ('' when they differ or one is unknown)."""
    values = set(units.values()) if units else {''}
    return values.pop() if len(values) == 1 else ''


# ---------------------------------------------------------------- times
def timesFor(mode: str, text: str, available, current):
    """The times "Plot at" names: ``current`` -> [current]; ``list`` -> each
    typed time as the written time directory of equal value; ``all`` -> every
    written time. Times are strings as the time directories spell them.

    W4 PLOT G3: a typed time that is not written raises ValueError naming the
    written times; it used to be snapped silently to the nearest one, the same
    rule ``results().plots`` refuses (``stale_or_missing_reference``)."""
    avail = [str(t) for t in (available or [])]
    if mode == 'all':
        return avail or [current]
    if mode != 'list':
        return [current]
    picked = []
    for token in re.split(r'[\s,;]+', text or ''):
        if not token:
            continue
        try:
            value = float(token)
        except ValueError:
            raise ValueError(f'Not a time: {token!r}')
        if avail:
            match = [t for t in avail if Decimal(t) == Decimal(token)]
            if not match or not np.isfinite(value):
                raise ValueError(f'Time {token} is not written (written: {", ".join(avail)})')
            token = match[0]
        if token not in picked:
            picked.append(token)
    if not picked:
        raise ValueError('Type the times to plot, e.g. 6, 12, 18')
    return picked


def combineTimes(frames, stat: str = 'off', window=(None, None)) -> pd.DataFrame | None:
    """``[(time, frame), ...]`` -> one frame. One time: the frame as is.
    Several: every column suffixed `` @ t=<time>``, rows joined on x.
    P4 PLOT-26: ``stat`` 'mean' / 'rms' / 'both' reduces the times inside
    ``window`` to their mean / rms fluctuation instead (``plot_stats``)."""
    if stat and stat != 'off' and len(frames := list(frames)) > 1:   # R5-PLOT-01: one time has no mean / rms
        from su2flow_ui.base.plot.plot_stats import timeStatistics
        return timeStatistics(frames, stat, window)
    frames = [(t, f) for t, f in frames if f is not None and not f.empty]
    if not frames:
        return None
    if len(frames) == 1:
        return frames[0][1]
    parts = []
    for t, f in frames:
        g = f.loc[~f.index.duplicated()]
        parts.append(g.rename(columns={c: f'{c} @ t={t}' for c in g.columns}))
    out = pd.concat(parts, axis=1, sort=True)
    out.index.name = frames[0][1].index.name
    gaps = sorted({x for _t, f in frames for x in f.attrs.get('gaps') or ()})
    if gaps:
        out.attrs['gaps'] = gaps
    return out


# ---------------------------------------------------------------- fields
def fieldValues(dataset, quantity: str, cells: bool = True):
    """Values of ``p`` / ``mag(U)`` / ``U_x`` on a VTK dataset (cell data,
    else point data); None when the field is absent."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    base = baseField(quantity)
    data = dataset.GetCellData() if cells else dataset.GetPointData()
    arr = data.GetArray(base)
    if arr is None and cells:
        return fieldValues(dataset, quantity, cells=False)
    if arr is None:
        return None
    values = vtk_to_numpy(arr)
    if values.ndim == 1:
        return values.astype(float)
    if quantity.startswith('mag('):
        return np.linalg.norm(values, axis=1)
    m = re.fullmatch(r'.+_([xyz])', quantity)
    if m:
        return values[:, 'xyz'.index(m.group(1))].astype(float)
    return np.linalg.norm(values, axis=1)


def scatterFrame(dataset, xQuantity: str, yQuantity: str) -> pd.DataFrame | None:
    """One row per cell: ``yQuantity`` indexed by ``xQuantity``, sorted by x."""
    x = fieldValues(dataset, xQuantity)
    y = fieldValues(dataset, yQuantity)
    if x is None or y is None or len(x) != len(y):
        return None
    keep = np.isfinite(x) & np.isfinite(y)
    order = np.argsort(x[keep], kind='stable')
    return pd.DataFrame({yQuantity: y[keep][order]},
                        index=pd.Index(x[keep][order], name=xQuantity))


def histogramFrame(dataset, quantity: str, bins: int, weight: str = 'vol', volumes=None):
    """Cell histogram of ``quantity``: ``vol`` = fraction of the domain
    volume per bin (sums to 1), ``count`` = number of cells per bin."""
    values, volumes, dropped = finiteValues(quantity, fieldValues(dataset, quantity), volumes)
    if values is None:
        return None
    if (weight == 'vol' and volumes is not None and len(volumes) == len(values)
            and np.sum(volumes) > 0):
        counts, edges = np.histogram(values, bins=bins, weights=volumes)
        counts = counts / np.sum(volumes)
        column = f'volume fraction({quantity})'
    else:
        counts, edges = np.histogram(values, bins=bins)
        column = f'cell count({quantity})'
    centers = 0.5 * (edges[:-1] + edges[1:])
    return noteDropped(pd.DataFrame({column: counts}, index=pd.Index(centers, name=quantity)), quantity, dropped)


def caseFieldOptions(caseRoot=None, time=None):
    """``[(quantity, label)]`` for the series pickers, from the field files
    of a written time: a scalar ``p`` gives ``p``; a vector ``U`` gives
    ``mag(U)`` and ``U_x/U_y/U_z``."""
    try:
        from su2flow_ui.services.results import result_files
        root = Path(caseRoot) if caseRoot else Path(result_files.case_root())
        times = [str(t) for t in result_files.times()] if time is None else [str(time)]
    except Exception:
        return []
    if not times:
        return []
    folder = root / times[-1]
    if not folder.is_dir():
        return []
    out, seen = [], set()
    files = field_files.fieldFiles(folder)   # same order as WindowsPath on POSIX; FF-0809: .gz too
    if not files:   # R6 PLOT: a multi-region case keeps its fields in <time>/<region>/
        files = [f for sub in sorted(folder.iterdir(), key=lambda q: q.name.lower()) if sub.is_dir() and sub.name != 'uniform'
                 for f in field_files.fieldFiles(sub)]
    for f in files:
        name = field_files.fieldName(f.name)
        if name.startswith('.') or name in seen:
            continue
        seen.add(name)
        try:
            head = _head(f)   # PLT-07: the header only, not the whole field file
        except (OSError, EOFError):
            continue
        m = re.search(r'class\s+(\w+)\s*;', head)
        cls = _sampledClass(m.group(1) if m else '')   # PLT-04: no face (surface) fields
        if 'Vector' in cls:
            out.append((f'mag({name})', f'|{name}|'))
            out += [(f'{name}_{c}', f'{name} {c.upper()}') for c in 'xyz']
        elif 'Scalar' in cls:
            out.append((name, name))
    return out


# ---------------------------------------------------------------- time series
def timeWindow(frame: pd.DataFrame, lo=None, hi=None) -> pd.DataFrame:
    """Rows with lo <= t <= hi (an open end is None)."""
    if frame is None:
        return frame
    t = frame.index.to_numpy(dtype=float)
    keep = np.ones(len(t), bool)
    if lo is not None:
        keep &= t >= float(lo)
    if hi is not None:
        keep &= t <= float(hi)
    return frame[keep]


def movingAverage(frame: pd.DataFrame, seconds: float) -> pd.DataFrame:
    """Trailing moving average over ``seconds`` of time (0 = off)."""
    if frame is None or not seconds or seconds <= 0 or frame.empty:
        return frame
    t = frame.index.to_numpy(dtype=float)
    out = frame.copy()
    out.index = pd.to_timedelta(t, unit='s')
    out = out.sort_index().rolling(pd.Timedelta(seconds=float(seconds)), min_periods=1).mean()
    out.index = pd.Index(np.sort(t), name=frame.index.name)
    return out


def fftFrame(df: pd.DataFrame, column: str, window: str = 'hann', output: str = 'hz',
             lo=None, hi=None, ref: dict | None = None) -> pd.DataFrame:
    """Spectrum of ``df[column]`` between lo and hi: x in Hz, period (s) or
    Strouhal number f·L/U∞ (Reference Values length and velocity)."""
    from su2flow_ui.base.render.plot_math import fftAmplitude
    series = timeWindow(df[[column]], lo, hi)
    times = series.index.to_numpy(dtype=float)
    values = _detrendedInTime(times, series[column].to_numpy(dtype=float))
    freq, amp = fftAmplitude(times, values, window=window)
    if len(freq) == 0:
        return pd.DataFrame()
    if output == 'period':
        keep = freq > 0
        x, a = 1.0 / freq[keep], amp[keep]
        return pd.DataFrame({f'amp({column})': a[::-1]}, index=pd.Index(x[::-1], name='T (s)'))
    if output == 'St':
        ref = ref if ref is not None else referenceValues()
        if not float(ref['U']):
            raise ValueError('Reference velocity U∞ is 0: no Strouhal number.')
        return pd.DataFrame({f'amp({column})': amp},
                            index=pd.Index(freq * float(ref['L']) / float(ref['U']), name='St'))
    return pd.DataFrame({f'amp({column})': amp}, index=pd.Index(freq, name='f (Hz)'))


# ---------------------------------------------------------------- files
def _numericTable(path) -> np.ndarray:
    rows = []
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if not line or line[0] in '#/%':
            continue
        parts = [p for p in re.split(r'[\s,;()]+', line) if p]
        try:
            rows.append([float(p) for p in parts])
        except ValueError:
            continue          # a header row
    width = min((len(r) for r in rows), default=0)
    if not rows or width == 0:
        raise ValueError(f'{Path(path).name}: no numeric rows')
    return np.array([r[:width] for r in rows], dtype=float)


def readXYFile(path) -> pd.DataFrame:
    """Experiment data: the first two numeric columns as (x, y)."""
    numbers = []        # F249: a second table in the file would be drawn as part of the first
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        parts = [p for p in re.split(r'[\s,;()]+', line.strip()) if p]
        if not parts or parts[0][0] in '#/%':
            continue
        try:
            numbers.append(bool([float(p) for p in parts]))
        except ValueError:
            numbers.append(False)
    if sum(now and not before for before, now in zip([False] + numbers, numbers)) > 1:
        raise ValueError(f'{Path(path).name} holds more than one table. Save the x and y columns you want '
                         'in a file of their own.')
    table = _numericTable(path)
    if table.shape[1] < 2:
        raise ValueError(f'{Path(path).name}: needs two columns (x, y)')
    return pd.DataFrame({Path(path).stem: table[:, 1]}, index=pd.Index(table[:, 0], name='x'))


def pointsFromCsv(path) -> list:
    """Curve points from a CSV / text file of x, y[, z] rows."""
    table = _numericTable(path)
    if table.shape[1] < 2:
        raise ValueError(f'{Path(path).name}: needs x, y[, z] columns')
    if table.shape[1] == 2:
        table = np.column_stack([table, np.zeros(len(table))])
    return [tuple(float(v) for v in row[:3]) for row in table]


def pointsFromStlEdge(path, maxPoints: int = 200) -> list:
    """Ordered points of the longest open/boundary edge chain of an STL
    surface (vtkFeatureEdges boundary edges, joined by vtkStripper)."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkCommonCore import vtkIdList
    from vtkmodules.vtkFiltersCore import vtkFeatureEdges, vtkStripper
    from vtkmodules.vtkIOGeometry import vtkSTLReader
    reader = vtkSTLReader()
    reader.SetFileName(str(path))
    reader.Update()
    if reader.GetOutput().GetNumberOfPoints() == 0:
        raise ValueError(f'{Path(path).name}: no STL geometry')
    edges = vtkFeatureEdges()
    edges.SetInputConnection(reader.GetOutputPort())
    edges.BoundaryEdgesOn()
    edges.FeatureEdgesOff()
    edges.NonManifoldEdgesOff()
    edges.ManifoldEdgesOff()
    strip = vtkStripper()
    strip.SetInputConnection(edges.GetOutputPort())
    strip.JoinContiguousSegmentsOn()
    strip.Update()
    out = strip.GetOutput()
    if out.GetNumberOfLines() == 0:
        raise ValueError(f'{Path(path).name}: the surface has no open edge')
    pts = vtk_to_numpy(out.GetPoints().GetData())
    best, ids = None, vtkIdList()
    lines = out.GetLines()
    lines.InitTraversal()
    while lines.GetNextCell(ids):
        chain = [ids.GetId(i) for i in range(ids.GetNumberOfIds())]
        if best is None or len(chain) > len(best):
            best = chain
    chain = pts[best]
    if len(chain) > maxPoints:
        chain = chain[np.linspace(0, len(chain) - 1, maxPoints).round().astype(int)]
    return [tuple(float(v) for v in p) for p in chain]


# ---------------------------------------------------------------- names
def foName(name: str) -> str:
    """A word (letters, digits, underscore) from a plot name."""
    word = re.sub(r'[^A-Za-z0-9_]', '_', str(name or 'plot')).strip('_') or 'plot'
    return word if word[0].isalpha() else 'plot_' + word


# ---------------------------------------------------------------- P3 plot helpers
def _sampledClass(cls: str) -> str:
    """``cls``, or '' for a surface (face) field: the sample holds point and
    cell arrays only, so a flux such as alphaPhi.water can never be plotted."""
    return '' if cls.startswith('surface') else cls


def _head(path, size: int = 1500) -> str:
    return field_files.readHead(path, size).decode('latin-1')   # FF-0809: a .gz header too


def finiteValues(quantity, values, volumes=None):
    """PLT-06: ``(values, volumes, (dropped, total))`` without NaN / Inf values
    (the every-region merge of a multi-region case pads a field a region lacks
    with NaN; np.histogram refused the whole field with a numpy message).
    ``values`` None stays None; no finite value left raises ValueError."""
    if values is None:
        return None, volumes, (0, 0)
    values = np.asarray(values)
    total = len(values)
    keep = np.isfinite(values)
    if keep.all():
        return values, volumes, (0, total)
    if not keep.any():
        raise ValueError(f'"{quantity}" has no finite value in the {total} cells read '
                         f'(all are NaN or Inf). On a multi-region case choose the '
                         f'region that holds it in "Region".')
    if volumes is not None:
        volumes = np.asarray(volumes)[keep] if len(volumes) == total else None
    return values[keep], volumes, (int(total - keep.sum()), total)


def noteDropped(frame, quantity, dropped):
    n, total = dropped
    if n:
        frame.attrs['note'] = (f'{n} of {total} cells have no finite {quantity} value '
                               f'(NaN or Inf) and were left out.')
    return frame


def defaultLine(bounds):
    """PLT-13: ``(p1, p2)`` of a new line plot: the centre line of the model's
    bounding box along its longest side, or None without bounds."""
    if bounds is None or len(bounds) != 6:
        return None
    lo = np.array(bounds[0::2], dtype=float)
    hi = np.array(bounds[1::2], dtype=float)
    if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))) or np.any(hi < lo):
        return None
    axis = int(np.argmax(hi - lo))
    if hi[axis] - lo[axis] <= 0:
        return None
    centre = 0.5 * (lo + hi)
    p1, p2 = centre.copy(), centre.copy()
    inset = LINE_INSET * (hi[axis] - lo[axis]); p1[axis], p2[axis] = lo[axis] + inset, hi[axis] - inset   # RG-42
    return tuple(float(v) for v in p1), tuple(float(v) for v in p2)


def pointText(p) -> str:
    return ','.join(f'{v:.6g}' for v in p)


# R11.26 plots (RG-42, RG-74): a default line ends just inside the model -- its two
# end points lay on the outer faces, where round-off left them outside the mesh.
LINE_INSET = 0.001


def defaultCurve(bounds):
    """The three points of a new curve plot: along the centre line of the model, the
    middle one raised a tenth of the second largest side.  None without bounds."""
    line = defaultLine(bounds)
    if line is None:
        return None
    size = np.array(bounds[1::2], dtype=float) - np.array(bounds[0::2], dtype=float)
    axis = int(np.argmax(size))
    side = max((i for i in range(3) if i != axis), key=lambda i: size[i])
    p1, p2 = np.array(line[0]), np.array(line[1])
    middle = 0.5 * (p1 + p2)
    middle[side] += 0.1 * size[side]
    return tuple(tuple(float(v) for v in p) for p in (p1, middle, p2))


def _detrendedInTime(times, values):
    """``values`` without their mean and their straight-line drift in time (RG-78): a
    drift over the record fills the lowest frequencies and hides the peaks after them."""
    t, y = np.asarray(times, dtype=float), np.asarray(values, dtype=float)
    ok = np.isfinite(t) & np.isfinite(y)
    if ok.sum() < 4 or np.ptp(t[ok]) <= 0:
        return y
    slope, start = np.polyfit(t[ok] - t[ok][0], y[ok], 1)
    return y - (slope * (t - t[ok][0]) + start)
