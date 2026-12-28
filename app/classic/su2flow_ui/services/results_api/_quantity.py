#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Options, units and tables of the Results > Reports > Quantities forms.

The Quantities page edits each report definition in an inline form. The SU2
calculations are in ``su2flow.quantity_*``: ``su2flow.desktop_quantities``
installs them as :func:`compute`. This module holds what the forms, the report
dialogs and the calculations share: the result table, the option readers, the
lists of surfaces, volumes and fields, the units, and the table export.

Option keys are those of the report dialogs' ``reportDefinitionOptions`` (so a
definition opens in either), plus the multi-selection keys of the inline forms
(``surfaces``, ``fields``, ``patches``, ``filter`` ...).  Values are stored as
text in the project (``propsToElement``): every reader here accepts text.
"""
from __future__ import annotations

import logging
import math
import re
import uuid
from dataclasses import dataclass, field as _dc_field
from pathlib import Path
from typing import Optional

from su2flow_ui.base.field_files import readHead
from su2flow_ui.base.units import field_units
from su2flow_ui.services.results_api._units import is_celsius_field

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------


@dataclass
class QuantityResult:
    """One computed table.

    ``headers`` / ``units`` are per column (a unit is '' where a column mixes
    units; the row label then carries it, e.g. ``F drag [N]``).  ``rows`` hold
    floats or text.  ``series`` is the one-row-per-written-time table, filled
    when the report was computed over every written time.  ``prefixRows`` are
    exported before ``rows`` but not shown in the table (the force
    coefficients, which the page shows as a summary line)."""
    kind: str
    headers: list
    units: list
    rows: list
    time: Optional[float] = None
    summary: str = ''
    lastValue: str = ''
    prefixRows: list = _dc_field(default_factory=list)
    seriesHeaders: list = _dc_field(default_factory=list)
    seriesUnits: list = _dc_field(default_factory=list)
    series: list = _dc_field(default_factory=list)
    notes: list = _dc_field(default_factory=list)
    preview: str = ''

    def exportTable(self, overTime: bool = False):
        """(headers, units, rows) for the export form."""
        if overTime and self.series:
            return list(self.seriesHeaders), list(self.seriesUnits), [list(r) for r in self.series]
        listed = {r[0] for r in self.rows}      # a row the table already has is not written twice (F231)
        first = [r for r in self.prefixRows if r[0] not in listed]
        return list(self.headers), list(self.units), [list(r) for r in first + self.rows]


class QuantityRefusal(ValueError):
    """The definition cannot be computed as set up; the text says what to change."""


# ---------------------------------------------------------------------------
# Option helpers (values come back from the CoreDB as text)
# ---------------------------------------------------------------------------

# What a calculation wrote, and how a table is shown or written. Everything else decides the value.
RESULT_KEYS = ('lastValue', 'lastTime', 'su2Source', 'su2Run')
_NOT_INPUTS = frozenset((*RESULT_KEYS, 'title', 'includeInCaseReport', 'preview',
                         'exportPrecision', 'exportHeader', 'exportUnits', 'exportFormat',
                         'autoSave', 'autoSaveMode', 'autoSavePath'))


def inputs(options, *skip) -> dict:
    """The options a computed value depends on."""
    return {k: v for k, v in options.items() if k not in _NOT_INPUTS and k not in skip}


def flag(value, default: bool = False) -> bool:
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('true', '1', 'yes', 'on')


def words(value) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v)]
    return [w for w in str(value).replace(',', ' ').split() if w]


def number(value, default: float = 0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def vector(options: dict, keys, default=(0.0, 0.0, 0.0)) -> list:
    return [number(options.get(k), d) for k, d in zip(keys, default)]


def _optionalNumber(value):
    if value is None or str(value).strip() == '':
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise QuantityRefusal(f'{value!r} is not a number')
    if not math.isfinite(v):
        raise QuantityRefusal(f'{value!r} is not a finite number')
    return v


def fmt(value, precision: int = 9) -> str:
    if value is None:
        return ''
    if isinstance(value, float) and isSentinel(value):
        return 'undefined'
    if isinstance(value, float) or (hasattr(value, 'dtype') and not isinstance(value, (bool, int, str))):
        try:
            v = float(value)
        except (TypeError, ValueError):
            return str(value)
        return 'nan' if math.isnan(v) else f'{v:.{precision}g}'
    return str(value)


# ---------------------------------------------------------------------------
# Case accessors (thin, so tests can replace them)
# ---------------------------------------------------------------------------

def boundaryName(bcid) -> str:
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    return BoundaryDB.getBoundaryName(bcid)


def boundaryRegion(bcid) -> str:
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    return BoundaryDB.getBoundaryRegion(bcid) or ''


def boundaryText(bcid) -> str:
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    return BoundaryDB.getBoundaryText(bcid)


def boundaryItems() -> list:
    """[(bcid, label)] of every boundary of every region."""
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    return [(str(item.data), item.label) for item in BoundaryDB.getBoundarySelectorItems()]


def referenceValues() -> dict:
    from su2flow_ui.coredb.coredb_reader import CoreDBReader
    from su2flow_ui.coredb.reference_values_db import ReferenceValuesDB
    db = CoreDBReader()
    xp = ReferenceValuesDB.REFERENCE_VALUES_XPATH
    return {
        'area': float(db.getValue(xp + '/area')),
        'length': float(db.getValue(xp + '/length')),
        'velocity': float(db.getValue(xp + '/velocity')),
        'density': float(db.getValue(xp + '/density')),
    }


def isCompressible() -> bool:
    try:
        from su2flow_ui.coredb.general_db import GeneralDB
        return GeneralDB.isCompressible()
    except Exception:
        return False


def caseRoot() -> Optional[Path]:
    try:
        from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
        root = WorkflowAPIFacade.caseRoot()
        return Path(root) if root else None
    except Exception:
        return None


def latestTime() -> str:
    try:
        from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
        return str(WorkflowAPIFacade.instance().get_latest_time())
    except Exception:
        return ''


def availableFields() -> list:
    from su2flow_ui.case_io.solver_field import postProcessReportFields
    return list(postProcessReportFields())


# ---------------------------------------------------------------------------
# Units from the field files' `dimensions` (never guessed)
# ---------------------------------------------------------------------------

_DIM_RE = re.compile(r'^\s*dimensions\s*\[([^\]]*)\]', re.MULTILINE)
_NAMED_UNITS = {
    (1, -1, -2, 0, 0, 0, 0): 'Pa', (1, 1, -2, 0, 0, 0, 0): 'N', (1, 2, -2, 0, 0, 0, 0): 'N·m',
    (1, 2, -3, 0, 0, 0, 0): 'W', (1, 0, -3, 0, 0, 0, 0): 'W/m²', (0, 0, 0, 0, 0, 0, 0): '-',
    (1, 0, -3, -1, 0, 0, 0): 'W/(m²·K)',     # GH UA: heat transfer coefficient
}
_BASE = ('kg', 'm', 's', 'K', 'mol', 'A', 'cd')
_SUP = str.maketrans('-0123456789', '⁻⁰¹²³⁴⁵⁶⁷⁸⁹')


def parseDimensions(text: str):
    """The 7 exponents of a ``dimensions [...]`` entry, or None."""
    m = _DIM_RE.search(text or '')
    if not m:
        return None
    try:
        vals = [float(v) for v in m.group(1).split()]
    except ValueError:
        return None
    if len(vals) == 5:
        vals += [0.0, 0.0]
    if len(vals) != 7:
        return None
    return tuple(int(v) if float(v).is_integer() else v for v in vals)


def unitText(dims) -> str:
    """'m/s', 'Pa', 'm²/s²' ... for an exponent tuple; '' for None."""
    if dims is None:
        return ''
    dims = tuple(dims)
    if dims in _NAMED_UNITS:
        return _NAMED_UNITS[dims]
    num, den = [], []
    for name, e in zip(_BASE, dims):
        if e == 0:
            continue
        p = abs(e)
        part = name if p == 1 else name + str(p).translate(_SUP)
        (num if e > 0 else den).append(part)
    top = '·'.join(num) or '1'
    if not den:
        return top
    return f'{top}/{den[0]}' if len(den) == 1 else f'{top}/({"·".join(den)})'


def addDims(a, b):
    if a is None or b is None:
        return None
    return tuple(x + y for x, y in zip(a, b))


AREA = (0, 2, 0, 0, 0, 0, 0)
VOLUME = (0, 3, 0, 0, 0, 0, 0)


def fieldDimensions(fieldName: str, rname: str = '') -> Optional[tuple]:
    """Exponents read from ``<case>/<latest>/[<region>/]<field>``; components and
    ``mag(...)`` take the dimensions of their vector."""
    base = fieldName
    m = re.fullmatch(r'mag\((.+)\)', base)
    if m:
        base = m.group(1)
    root, t = caseRoot(), latestTime()
    if root is None or not t:
        return None
    candidates = [base]
    if base[-1:] in 'xyz' and len(base) > 1:
        candidates.append(base[:-1])
    for name in candidates:
        path = root / t / rname / name if rname else root / t / name
        try:
            head = readHead(path, 4096).decode('utf-8', errors='replace')   # FF-0809: or path.gz
        except (OSError, EOFError):
            continue
        dims = parseDimensions(head)
        if dims is not None:
            return dims
    return None


def fieldUnit(fieldName: str, rname: str = '', extra=None) -> str:
    """Unit text of ``fieldName``'s values (``extra``: AREA / VOLUME for an
    integral). GH UA U-5: TCelsius holds degC under a kelvin header (v13
    `subtract` keeps T's dimensions), so it is '°C', never 'K': a 'K' label
    made the degC display apply the 273.15 offset a second time."""
    dims = fieldDimensions(fieldName, rname)
    if dims is not None and is_celsius_field(fieldName) and tuple(dims) == (0, 0, 0, 1, 0, 0, 0):
        return '°C' if extra is None else '°C·' + unitText(extra)
    return unitText(dims if extra is None else addDims(dims, extra))


def weightDims(kind: str, rname: str = '') -> Optional[tuple]:
    """Dimensions of the weight field of a weighted surface (phi) or volume
    (rho) report; phi falls back on the case kind when no phi file is read."""
    if kind == 'volume':
        return field_units.DENSITY
    dims = fieldDimensions('phi', rname)
    if dims is not None:
        return dims
    try:
        return field_units.VOLUME_FLUX if field_units.caseUnits().kinematic else field_units.MASS_FLUX
    except Exception:   # noqa: BLE001 - no project: the unit stays unknown
        logger.debug('weight dimensions not resolved', exc_info=True)
        return None


def valueDisplay(fieldName: str, rname: str = '', operation: str = '',
                 weight: str = '') -> field_units.Display:
    """How a report value of ``fieldName`` is shown (GH U-2): the unit, and the
    factor every value is multiplied by (the reference density for kinematic
    pressure on an incompressible case, unless the project shows kinematic
    pressure).  ``weight`` is 'surface' or 'volume' for a weighted report."""
    dims = fieldDimensions(fieldName, rname)
    w = weightDims(weight, rname) if weight else None
    try:
        return field_units.operationDisplay(fieldName, dims, operation, w)
    except Exception:   # noqa: BLE001 - a unit problem never stops a report
        logger.warning('report unit of %s not resolved', fieldName, exc_info=True)
        return field_units.Display(unit=fieldUnit(fieldName, rname))


# ---------------------------------------------------------------------------
# Field choice (one combo entry per scalar, and per vector component)
# ---------------------------------------------------------------------------

COMPONENT_TEXT = (('MAGNITUDE', 'magnitude'), ('X', 'X'), ('Y', 'Y'), ('Z', 'Z'))


def fieldToken(fieldObj, component: str = '') -> str:
    return f'{fieldObj.category.value}:{fieldObj.codeName}:{component}'


def fieldChoices(fields=None) -> list:
    """[(token, text)] for the Field combos: a scalar once, a vector as its
    magnitude and its X / Y / Z components."""
    from su2flow_ui.base.constants import FieldType
    out = []
    for f in (availableFields() if fields is None else fields):
        if f.type == FieldType.VECTOR:
            for comp, text in COMPONENT_TEXT:
                out.append((fieldToken(f, comp), f'{f.text} {text}'))
        else:
            out.append((fieldToken(f, ''), f.text))
    return out


def splitToken(token: str):
    parts = (token or '').split(':')
    while len(parts) < 3:
        parts.append('')
    return parts[0], parts[1], parts[2]


def findField(category: str, codeName: str, fields=None):
    for f in (availableFields() if fields is None else fields):
        if getattr(f.category, 'value', '') == category and f.codeName == codeName:
            return f
    return None


def tokenFromOptions(options: dict) -> str:
    """The single-field token of a definition saved by a classic dialog."""
    cat, code = options.get('fieldCategory', ''), options.get('fieldCodeName', '')
    if not cat or not code:
        return ''
    comp = options.get('fieldComponent', '') or ''
    try:
        from su2flow_ui.base.constants import FieldType
        f = findField(cat, code)
        if f is not None and f.type != FieldType.VECTOR:
            comp = ''
    except Exception:
        logger.debug('tokenFromOptions: ignored', exc_info=True)
    return f'{cat}:{code}:{comp}'


def tokenOptions(token: str) -> dict:
    """The classic dialogs' keys for a token (fieldCategory / fieldCodeName / fieldComponent)."""
    cat, code, comp = splitToken(token)
    return {'fieldCategory': cat, 'fieldCodeName': code, 'fieldComponent': comp or 'MAGNITUDE'}


# ---------------------------------------------------------------------------
# Force
# ---------------------------------------------------------------------------

def _unit(v):
    n = math.sqrt(sum(float(c) ** 2 for c in v))
    if n < 1e-12:
        raise QuantityRefusal('a direction must not be zero')
    return [float(c) / n for c in v]


def _dot(a, b) -> float:
    return sum(float(x) * float(y) for x, y in zip(a, b))


def _regionOf(bcids) -> str:
    regions = {boundaryRegion(b) for b in bcids}
    if len(regions) > 1:
        raise QuantityRefusal('The boundaries are in different regions ({}); pick boundaries of one region.'
                              .format(', '.join(sorted(r or 'default' for r in regions))))
    return regions.pop() if regions else ''


def forceDirections(options: dict):
    """(drag, lift, pitch axis or None) as emitted (rotated in AOA/AOS mode)."""
    drag0 = vector(options, ('dragX', 'dragY', 'dragZ'), (1, 0, 0))
    lift0 = vector(options, ('liftX', 'liftY', 'liftZ'), (0, 1, 0))
    drag, lift = drag0, lift0
    if options.get('specificationMethod') == 'AoA_AoS':
        from su2flow_core.math import calculateDirectionsByRotation
        d, l_ = calculateDirectionsByRotation(drag0, lift0, number(options.get('AoA')), number(options.get('AoS')))
        drag, lift = [float(c) for c in d], [float(c) for c in l_]
    texts = [str(options.get(k, '') or '').strip() for k in ('pitchX', 'pitchY', 'pitchZ')]
    pitch = None
    if any(texts):
        from su2flow_ui.services.results_api._geometry import PitchAxisError, pitch_axis_for
        try:
            axis = [float(t) for t in texts]
        except ValueError:
            raise QuantityRefusal('Pitch axis needs three numbers, or none for drag x lift')
        try:
            pitch = pitch_axis_for(axis, drag0, lift0, drag, lift)
        except PitchAxisError as e:
            raise QuantityRefusal(str(e))
    return drag, lift, pitch


def forceRegion(options: dict) -> str:
    """The region of the picked boundaries (W4 REP key fix).

    The Classic force dialog also stores ``region``; it is derived from the
    boundaries and goes stale when the inline form changes them, so the
    planner never lets a stored ``region`` override the boundaries."""
    return _regionOf(words(options.get('boundaries')))


# ---------------------------------------------------------------------------
# Surface
# ---------------------------------------------------------------------------

_SURFACE_ADDITIVE = {'sum', 'sumMag', 'orientedSum', 'Integral', 'weightedSum', 'weightedAreaIntegrate',
                     'massFlowRate', 'volumeFlowRate'}


def surfaceItems() -> list:
    """[(token, label)]: every boundary with faces ('boundary:<bcid>') and every reportable scaffold."""
    out = [(f'boundary:{bcid}', label) for bcid, label in reportBoundaryItems()]
    try:
        from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
        from su2flow_ui.case_io.report_types import isScaffoldReportable
        for scaffold in ScaffoldsDB().getScaffolds().values():
            if isScaffoldReportable(scaffold):
                out.append((f'scaffold:{scaffold.uuid}', scaffold.name))
    except Exception:
        logger.debug('quantities: scaffolds unavailable', exc_info=True)
    return out


def surfaceTokens(options: dict) -> list:
    tokens = words(options.get('surfaces'))
    if not tokens and options.get('surfaceKind') and options.get('surfaceId'):
        tokens = [f"{options['surfaceKind']}:{options['surfaceId']}"]
    return tokens


def _scaffold(ident):
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    try:
        ident = uuid.UUID(str(ident))
    except ValueError:
        pass
    return ScaffoldsDB().findScaffold(ident)


def surfaceLabel(token: str) -> str:
    kind, _, ident = token.partition(':')
    try:
        if kind == 'boundary':
            return boundaryText(ident)
        s = _scaffold(ident)
        return s.name if s is not None else '(deleted scaffold)'
    except Exception:
        return ident


def uniqueLabels(labels) -> list:
    """The labels in order, a repeated one numbered ``name (2)``, ``name (3)``
    (T3-14: two distinct surfaces with one name must stay two rows)."""
    seen, out = {}, []
    for label in labels:
        label = str(label)
        seen[label] = seen.get(label, 0) + 1
        out.append(label if seen[label] == 1 else f'{label} ({seen[label]})')
    taken = set()
    for i, label in enumerate(out):      # a numbered label must not hit a real one
        while label in taken:
            label = label + "'"
        taken.add(label)
        out[i] = label
    return out


# ---------------------------------------------------------------------------
# Volume
# ---------------------------------------------------------------------------

_VOLUME_ADDITIVE = {'sum', 'sumMag', 'volumeIntegral', 'weightedSum', 'weightedVolumeIntegral'}


def cellZoneItems() -> list:
    """[(czid, label, isWholeRegion)]."""
    from su2flow_ui.coredb.cell_zone_db import CellZoneDB
    out = []
    for item in CellZoneDB.getCellZoneSelectorItems():
        out.append((str(item.data), item.label, CellZoneDB.isRegion(item.text)))
    return out


# ---------------------------------------------------------------------------
# Point
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Flux
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Collateral fields
# ---------------------------------------------------------------------------

COLLATERAL_KEYS = (
    ('age', 'Age'), ('heatTransferCoefficient', 'Heat transfer coefficient'), ('machNumber', 'Mach number'),
    ('Q', 'Q'), ('totalPressure', 'Total pressure'), ('vorticity', 'Vorticity'),
    ('wallHeatFlux', 'Wall heat flux'), ('wallShearStress', 'Wall shear stress'), ('wallYPlus', 'y+'),
)


def collateralFields(keys) -> list:
    from su2flow_ui.base.field import (AGE, HEAT_TRANSFER_COEFF, MACH_NUMBER, Q, TOTAL_PRESSURE, VORTICITY,
                                     WALL_HEAT_FLUX, WALL_SHEAR_STRESS, WALL_Y_PLUS)
    table = {'age': AGE, 'heatTransferCoefficient': HEAT_TRANSFER_COEFF, 'machNumber': MACH_NUMBER, 'Q': Q,
             'totalPressure': TOTAL_PRESSURE, 'vorticity': VORTICITY, 'wallHeatFlux': WALL_HEAT_FLUX,
             'wallShearStress': WALL_SHEAR_STRESS, 'wallYPlus': WALL_Y_PLUS}
    return [table[k] for k in keys if k in table]


def collateralAvailability() -> dict:
    """{key: why it is unavailable} -- the classic dialog's enable rules."""
    out = {}
    try:
        from su2flow_ui.coredb.general_db import GeneralDB
        from su2flow_ui.coredb.models_db import ModelsDB
        energy = ModelsDB.isEnergyModelOn()
        if GeneralDB.isTimeTransient():
            out['age'] = 'steady cases only'
        if not energy:
            for k in ('heatTransferCoefficient', 'wallHeatFlux', 'machNumber'):
                out[k] = 'needs the energy model'
    except Exception:
        logger.debug('collateralAvailability: ignored', exc_info=True)
    return out


# ---------------------------------------------------------------------------
# Function object (registry)
# ---------------------------------------------------------------------------

def functionSpecs() -> list:
    """[(key, name)] of the function reports."""
    from su2flow.quantity_function import NAMES
    return list(NAMES.items())


async def compute(kind: str, options: dict, *, overTime: bool = False) -> QuantityResult:
    """Compute a report. ``su2flow.desktop_quantities`` replaces this when the window starts."""
    raise QuantityRefusal('Open a project first.')


# ---------------------------------------------------------------------------
# Export (Export this table)
# ---------------------------------------------------------------------------

def formatCell(value, precision: int) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    try:
        import numbers
        if isinstance(value, numbers.Real):
            return f'{float(value):.{precision}g}'
    except Exception:
        logger.debug('formatCell: ignored', exc_info=True)
    return str(value)


def exportText(headers, units, rows, *, fmt_: str = 'csv', precision: int = 6, header: bool = True,
               unitsRow: bool = True) -> str:
    """The table as CSV, Markdown or TXT (tab separated)."""
    import csv
    import io
    body = [[formatCell(c, precision) for c in r] for r in rows]
    lines = []
    if header:
        lines.append([str(h) for h in headers])
    if unitsRow and any(str(u) for u in units):     # no empty row when no column has a unit
        lines.append([str(u) for u in units])
    lines += body
    if fmt_ == 'csv':
        buf = io.StringIO()
        csv.writer(buf, lineterminator='\n').writerows(lines)
        return buf.getvalue()
    if fmt_ == 'md':
        width = len(headers)
        head = lines[0] if header else [''] * width
        rest = lines[1:] if header else lines
        out = ['| ' + ' | '.join(head) + ' |', '| ' + ' | '.join('---' for _ in range(width)) + ' |']
        out += ['| ' + ' | '.join(r) + ' |' for r in rest]
        return '\n'.join(out) + '\n'
    return '\n'.join('\t'.join(r) for r in lines) + '\n'


EXPORT_EXT = {'csv': 'csv', 'md': 'md', 'txt': 'txt'}


# ---------------------------------------------------------------------------
# On column and the case-report hook
# ---------------------------------------------------------------------------

def onText(kind: str, options: dict) -> str:
    """What the definition applies to (the definitions table's On column)."""
    try:
        if kind == 'force':
            ids = words(options.get('boundaries'))
            return ', '.join(boundaryName(b) for b in ids) or '—'
        if kind == 'surface':
            return ', '.join(surfaceLabel(t) for t in surfaceTokens(options)) or '—'
        if kind == 'volume':
            czid = options.get('volumeId')
            if not czid:
                return '—'
            from su2flow_ui.coredb.cell_zone_db import CellZoneDB
            name = CellZoneDB.getCellZoneName(czid)
            return 'all cells' if CellZoneDB.isRegion(name) else CellZoneDB.getCellZoneText(czid)
        if kind == 'point':
            if all(options.get(k) not in (None, '') for k in 'xyz'):
                return '({}, {}, {})'.format(*(options.get(k) for k in 'xyz'))
            return '—'
        if kind == 'flux':
            ids = words(options.get('patches'))
            text = ', '.join(boundaryName(b) for b in ids) if ids else 'all markers'
            if options.get('filter'):
                text += f' ~ "{options.get("filter")}"'
            return text
        if kind == 'collateral':
            n = len(words(options.get('fields')))
            return f'{n} fields' if n else '—'
        if kind == 'functionObject':
            ids = words(options.get('patches'))
            return ', '.join(boundaryName(b) for b in ids) or (options.get('region') or 'region0')
    except Exception:
        logger.debug('quantities: On text failed', exc_info=True)
    return '—'


def caseReportRows() -> tuple:
    """(headers, rows) for the case report's Results summary: every saved
    definition ticked "Include in the case report", with its last computed
    value.  Read-only (WP-E's builder calls it)."""
    try:
        from su2flow_ui.base.report.report import ReportManager
        defs = ReportManager.getReportDefinitions()
    except Exception:
        return ['Report', 'Type', 'On', 'Last value'], []
    rows = []
    for d in defs:
        o = d.options or {}
        if flag(o.get('includeInCaseReport'), False):
            rows.append([d.name, d.kind, onText(d.kind, o), o.get('lastValue', '') or 'not computed yet'])
    return ['Report', 'Type', 'On', 'Last value'], rows


# ---------------------------------------------------------------------------
def carriesNoFlux(bcid) -> bool:
    """True for a boundary whose geometrical or physical type is ``empty``."""
    from su2flow_ui.coredb import coredb
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    xp = BoundaryDB.getXPath(bcid)
    for leaf in ('geometricalType', 'physicalType'):
        try:
            if coredb.CoreDB().getValue(f'{xp}/{leaf}') == 'empty':
                return True
        except Exception:      # an older project without the leaf: not empty by this test
            logger.debug('carriesNoFlux: %s/%s unreadable', bcid, leaf, exc_info=True)
    return False


class ExpressionRefRefusal(QuantityRefusal):
    """expressionRefs that name no expression."""

    def __init__(self, refs):
        self.refs = tuple(refs)
        super().__init__('No expression with id {} (deleted, or not an expression id); '
                         'remove it from the report.'.format(', '.join(self.refs)))


def missingExpressionRefs(refs) -> list:
    """The refs in ``refs`` that are not the uuid of a stored expression."""
    refs = words(refs)
    if not refs:
        return []
    from su2flow_ui.base.expression.expression import ExpressionManager
    known = {str(e.uuid) for e in ExpressionManager.getExpressions()}
    out = []
    for ref in refs:
        try:
            key = str(uuid.UUID(str(ref)))
        except ValueError:
            out.append(ref)
            continue
        if key not in known:
            out.append(ref)
    return out


# ---------------------------------------------------------------------------
# A boundary with no faces has nothing to report on: the pickers leave it out.

def reportBoundaryItems() -> list:
    """The boundaries a report can use."""
    return boundaryItems()


def isSentinel(value) -> bool:
    from su2flow_ui.services.results.report_runner import isSentinel as _isSentinel
    return _isSentinel(value)


# ---------------------------------------------------------------------------
# Units, times and rotation axis of the reports.
from su2flow_ui.services.results_api import _quantity_p4  # noqa: E402,F401


# ---------------------------------------------------------------------------
# CS C: a Volume report over a saved cell selection (over = 'selection',
# selection = 'scaffold:<uuid>') is computed in Python from the selected cells.
from su2flow_ui.services.results_api import _quantity_cells as _cs_cells  # noqa: E402

_cs_cells.install()


def _axisText(axis) -> str:
    def one(c):
        text = f'{float(c):.4g}'
        return '0' if text in ('-0', '0') else text
    return '(' + ' '.join(one(c) for c in axis) + ')'


def pitchAxisUsed(options: dict):
    """(axis, how): the emitted pitch axis Cm and M pitch are taken about for the force report ``options``,
    and how it follows from the inputs. QuantityRefusal when the inputs give none (forceDirections' reasons,
    or drag and lift parallel with the pitch axis boxes blank)."""
    from su2flow_ui.services.results_api._geometry import defaultPitchAxis
    drag, lift, pitch = forceDirections(options)
    angles = options.get('specificationMethod') == 'AoA_AoS'
    if pitch is not None:
        return pitch, ('the entered axis turned with the angle of attack / sideslip' if angles else 'as entered')
    try:
        axis = defaultPitchAxis(drag, lift)
    except ValueError:
        raise QuantityRefusal('Drag and lift are parallel, so no pitch axis follows from them: enter the pitch '
                              'axis.')
    return axis, ('drag x lift of the rotated directions' if angles else 'drag x lift') + \
        ' (the pitch axis boxes are blank)'


def pitchAxisStatement(options: dict) -> str:
    """One line for the report: the pitch axis used and why, or why there is none."""
    try:
        axis, how = pitchAxisUsed(options)
    except QuantityRefusal as e:
        return f'Pitch axis: {e}'
    return f'Cm and M pitch are taken about {_axisText(axis)}: {how}.'


# (v13 forcesBase.C:658-680). At the end: no cited line above moves.
