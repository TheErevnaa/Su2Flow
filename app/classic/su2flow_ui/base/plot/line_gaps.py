"""Where a sampling line leaves the model: empty values, a curve that breaks there, and a start line that lies inside."""
from __future__ import annotations

import numpy as np

from su2flow_core.late_imports import pd

GAPS = 'gaps'           # attrs key: the x values of the points outside the model
WALL = 1e-6             # a point this near to the model (of its size) lies on its wall
LINE_POINTS = 100
ENOUGH = 0.8


def outsideEmpty(columns: dict, x, xLabel, valid) -> pd.DataFrame:
    """The sample with empty values where a point lies outside. Without any point inside: no rows."""
    valid = np.asarray(valid, dtype=bool)
    frame = pd.DataFrame(columns, index=pd.Index(x, name=xLabel))
    if valid.all() or not valid.any():
        return frame[valid]
    frame = frame.astype({c: float for c in frame if frame[c].dtype.kind in 'biu'})
    frame = frame.where(np.repeat(valid[:, None], len(frame.columns), axis=1))
    frame.attrs[GAPS] = np.unique(np.asarray(x, dtype=float)[~valid]).tolist()
    return frame


def drawn(frame, column):
    """The values of a curve. An empty value stays only where the line left the model (the curve breaks there); one
    that comes from joining other samples goes."""
    ys = frame[column]
    keep = ys.notna()
    gaps = frame.attrs.get(GAPS)
    if gaps:
        keep = keep | pd.Series(np.isin(ys.index.to_numpy(dtype=float), gaps), index=ys.index)
    return ys[keep.to_numpy()]


def cutResampled(frame, column, xs, ys):
    """``ys`` resampled at ``xs`` with the gaps of ``column`` cut out again."""
    values = drawn(frame, column)
    x = values.index.to_numpy(dtype=float)
    order = np.argsort(x, kind='stable')
    x, empty = x[order], values.isna().to_numpy()[order]
    if empty.any() and len(x) > 1:
        right = np.clip(np.searchsorted(x, xs), 0, len(x) - 1)
        left = np.where(x[right] == xs, right, np.clip(right - 1, 0, None))
        ys = np.where(empty[left] | empty[right], np.nan, ys)
    return ys


# ---------------------------------------------------------------- the first line of a new plot
class Inside:
    """Is a point inside one of these grids?"""

    def __init__(self, grids):
        from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator
        self.grids, self._locators = [g for g in grids if g is not None and g.GetNumberOfCells()], []
        size = max((g.GetLength() for g in self.grids), default=0.0)
        self._near = (WALL * size) ** 2
        for grid in self.grids:
            locator = vtkStaticCellLocator()
            locator.SetDataSet(grid)
            locator.BuildLocator()
            self._locators.append(locator)

    def __call__(self, points):
        from vtkmodules.vtkCommonDataModel import vtkGenericCell
        cell, out = vtkGenericCell(), np.zeros(len(points), dtype=bool)
        for i, p in enumerate(np.asarray(points, dtype=float).tolist()):
            out[i] = any(loc.FindCell(p, self._near, cell, [0.0] * 3, [0.0] * 27) >= 0
                         for loc in self._locators)
        return out


def _lines(bounds, grids, centre):
    """The centre line, then lines along each direction through a few cells: ``(axis, p1, p2)``."""
    yield centre
    lo, hi = np.array(bounds[0::2], dtype=float), np.array(bounds[1::2], dtype=float)
    for grid in grids:
        for i in np.unique(np.linspace(0, grid.GetNumberOfCells() - 1, 40).astype(int)):
            b = grid.GetCell(int(i)).GetBounds()
            through = 0.5 * (np.array(b[0::2]) + np.array(b[1::2]))
            for axis in range(3):
                if hi[axis] > lo[axis]:
                    p, q = through.copy(), through.copy()
                    p[axis], q[axis] = lo[axis], hi[axis]
                    yield p, q


def startLine(bounds, grids, centre, inside=None):
    """``(p1, p2)`` inside the model: ``centre`` when most of it is inside, else the line with the longest part
    inside, cut to the model. ``centre`` when nothing is known of the model."""
    if centre is None or not grids:
        return centre
    inside = inside or Inside(grids)
    best, length = centre, 0.0
    t = np.linspace(0, 1, LINE_POINTS)[:, None]
    for i, (p, q) in enumerate(_lines(bounds, grids, centre)):
        p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
        points = p + t * (q - p)
        ok = inside(points)
        if not i and ok.mean() >= ENOUGH:
            return _cut(points, ok, inside)
        if not ok.any():
            continue
        # From the first point inside to the last one; only the longest part when too much of it lies outside.
        at = np.flatnonzero(ok)
        if ok[at[0]:at[-1] + 1].mean() < ENOUGH:
            parts = np.split(at, np.flatnonzero(np.diff(at) > 1) + 1)
            part = max(parts, key=len)
            ok = np.zeros_like(ok)
            ok[part] = True
        count = ok.sum() * float(np.linalg.norm(q - p))
        if count > length * (1 + 1e-9):
            best, length = _cut(points, ok, inside), count
    return best


def _cut(points, ok, inside):
    """The two ends on the model: bisected between the last point inside and the next one outside."""
    at = np.flatnonzero(ok)
    ends = []
    for i, step in ((at[0], -1), (at[-1], 1)):
        end = points[i]
        if 0 <= i + step < len(points):
            a, b = end, points[i + step]
            for _ in range(20):
                middle = 0.5 * (a + b)
                a, b = (middle, b) if inside([middle])[0] else (a, middle)
            end = a
        ends.append(tuple(float(v) for v in end))
    return tuple(ends)


def startCurve(line, bounds, grids, inside=None):
    """Three points along ``line``, the middle one raised where the model has room for it."""
    p, q = np.array(line[0]), np.array(line[1])
    size = np.array(bounds[1::2], dtype=float) - np.array(bounds[0::2], dtype=float)
    axis = int(np.argmax(np.abs(q - p)))
    side = max((i for i in range(3) if i != axis), key=lambda i: size[i])
    inside = inside or (Inside(grids) if grids else None)
    middle = 0.5 * (p + q)
    for part in (.1, .03, .01, -.1, -.03, -.01):
        raised = middle.copy()
        raised[side] += part * size[side]
        if inside is None or inside([raised])[0]:
            middle = raised
            break
    return tuple(tuple(float(v) for v in row) for row in (p, middle, q))
