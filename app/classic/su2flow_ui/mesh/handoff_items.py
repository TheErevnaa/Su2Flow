# -*- coding: utf-8 -*-
"""The items of a FoamMesh file's set-up block and the choices dialogs offer from them.

The window keeps the file's manifest as ``su2_handoff`` (su2flow/desktop_handoff.py). An item whose
FoamMesh check failed, or whose numbers are malformed, is never offered. Nothing is stored here: a
dialog fills its fields and its own OK or Save writes them.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Iterable, List, Optional, Tuple

FAILED = 'failed'
STANDARD_GRAVITY = 9.81
STANDARD_GRAVITY_US = 32.17405     # ft/s²

KIND_POINT = 'point'
KIND_AXIS = 'axis'
KIND_PLANE = 'plane'
KIND_FRAME = 'frame'
KINDS = (KIND_POINT, KIND_AXIS, KIND_PLANE, KIND_FRAME)
_ALIASES = {'coordinateSystem': KIND_FRAME, 'csys': KIND_FRAME, 'coordinate_system': KIND_FRAME,
            'line': KIND_AXIS}
KIND_TEXT = {KIND_POINT: 'point', KIND_AXIS: 'axis', KIND_PLANE: 'plane', KIND_FRAME: 'coordinate system'}


def _num(value) -> Optional[float]:
    """A finite number, else None ("not measured"; a malformed value too)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _vector(value) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = [_num(v) for v in value]
    return out if all(v is not None for v in out) else None


def _checkOutcome(check) -> Tuple[str, str]:
    """(status, reason) of a setup item's ``check``: a string, or ``{status, reason}``."""
    if isinstance(check, str):
        return check, ''
    if isinstance(check, dict):
        return str(check.get('status') or ''), str(check.get('reason') or check.get('message') or '')
    return '', ''


@dataclass(frozen=True)
class CarriedItem:
    """One carried item of the manifest (a ``setup`` item or a relation).

    ``failed``: FoamMesh's check of it failed, so it fills no field; ``reason`` is
    FoamMesh's reason, shown in the import summary. ``check`` is 'passed', 'failed',
    'notChecked' (or, for a relation, 'verified'/'failed'/'notChecked'); '' when the
    file says nothing.
    """
    kind: str
    data: dict
    check: str = ''
    reason: str = ''

    @property
    def failed(self) -> bool:
        return self.check == FAILED

    @property
    def usable(self) -> bool:
        return not self.failed

    @property
    def id(self) -> Optional[str]:
        value = self.data.get('id')
        return str(value) if value else None

    @property
    def name(self) -> Optional[str]:
        value = self.data.get('name')
        return str(value) if value else None

    def number(self, key: str) -> Optional[float]:
        return _num(self.data.get(key))

    def vector(self, key: str) -> Optional[List[float]]:
        return _vector(self.data.get(key))

    def get(self, key: str, default=None):
        value = self.data.get(key)
        return default if value is None else value

    @classmethod
    def fromSetup(cls, kind: str, item: dict) -> 'CarriedItem':
        status, reason = _checkOutcome(item.get('check'))
        reason = reason or str(item.get('checkReason') or '')
        return cls(kind=kind, data=dict(item), check=status, reason=reason)


@dataclass(frozen=True)
class Datum:
    id: str
    name: str
    kind: str
    point: Optional[List[float]] = None       # point; axis / plane base point; frame origin
    direction: Optional[List[float]] = None   # axis direction; plane normal
    e1: Optional[List[float]] = None          # frame
    e2: Optional[List[float]] = None          # frame

    def toDict(self) -> dict:
        return asdict(self)

    @property
    def label(self) -> str:
        return f'{self.name} ({KIND_TEXT.get(self.kind, self.kind)})'


def _first(item: CarriedItem, *keys) -> Optional[List[float]]:
    for k in keys:
        v = item.vector(k)
        if v is not None:
            return v
    return None


def datumOf(item: CarriedItem) -> Optional[Datum]:
    kind = str(item.data.get('kind') or '')
    kind = _ALIASES.get(kind, kind)
    name = item.name or item.id
    if kind not in KINDS or not name:
        return None
    did = item.id or f'datum:{name}'
    if kind == KIND_POINT:
        p = _first(item, 'position', 'point', 'origin')
        return Datum(did, name, kind, point=p) if p else None
    if kind == KIND_AXIS:
        p, d = _first(item, 'point', 'origin', 'position'), _first(item, 'direction', 'axis')
        return Datum(did, name, kind, point=p, direction=d) if p and d and any(d) else None
    if kind == KIND_PLANE:
        p, n = _first(item, 'point', 'origin', 'position'), _first(item, 'normal')
        return Datum(did, name, kind, point=p, direction=n) if p and n and any(n) else None
    o, e1, e2 = _first(item, 'origin', 'point'), _first(item, 'e1'), _first(item, 'e2')
    return Datum(did, name, kind, point=o, e1=e1, e2=e2) if o and e1 and e2 and any(e1) and any(e2) else None


def _setup() -> dict:
    """The set-up block of the open project's FoamMesh file ({} without one, or once the mesh was moved)."""
    from su2flow_ui.app import app
    window = app.window
    info = getattr(window, 'su2_handoff', None)
    if not info or getattr(window, 'su2_transform', None):
        return {}
    return info['manifest'].get('setup') or {}


def offeredDatums(kinds: Optional[Iterable[str]] = None) -> List[Datum]:
    """The usable datums of the open project's FoamMesh file, of the given kinds (all when None)."""
    wanted = set(kinds) if kinds is not None else set(KINDS)
    items = [CarriedItem.fromSetup('datums', r) for r in _setup().get('datums') or [] if isinstance(r, dict)]
    found = [datumOf(i) for i in items if not i.failed]
    return [d for d in found if d is not None and d.kind in wanted]


def fmt(value: float) -> str:
    return format(float(value), '.12g')


def gravityOffer(current=None, us=False) -> Optional[dict]:
    """``{vector: [3 texts], text}``: gravity opposite to the file's up axis, or None without one.

    The magnitude of ``current`` (three texts) is kept; zero or unreadable takes standard gravity,
    in ft/s² when the case is in US units (``us``), because the solver does not convert the body force."""
    frame = _setup().get('frame')
    item = CarriedItem.fromSetup('frame', frame) if isinstance(frame, dict) else None
    up = item.vector('up') if item is not None and not item.failed else None
    length = math.sqrt(sum(c * c for c in up)) if up else 0.0
    if not length:
        return None
    try:
        size = math.sqrt(sum(float(c) ** 2 for c in current)) if current else 0.0
    except (TypeError, ValueError):
        size = 0.0
    standard = STANDARD_GRAVITY_US if us else STANDARD_GRAVITY
    vector = [f'{(-c / length * (size or standard)) or 0.0:.10g}' for c in up]
    return {'vector': vector, 'text': f'From the FoamMesh file: gravity opposite to the up axis, ({" ".join(vector)}) {"ft" if us else "m"}/s².'}
