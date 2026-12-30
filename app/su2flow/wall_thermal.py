"""Walls: the heat of a wall as a total, walls that this case cannot have, and a warning when no wall stops the flow.

SU2 keeps the heat of a wall per area in MARKER_HEATFLUX and adds it to the zone (CIncNSSolver.cpp 567, CNSSolver.cpp 546,
CHeatSolver.cpp 446), so a positive value heats. The surface output of a flow solver has the opposite sign
(CFVMFlowSolverBase.inl 2546).
"""
from functools import lru_cache
from math import isfinite, pi
import sys
from typing import NamedTuple

import numpy as np

from . import boundary_form as form, given_values
from .boundary_choices import FIXED, label, solid
from .boundary_names import shown
from .boundary_support import COMPRESSIBLE, DG_VISCOUS, INC, INC_VISCOUS, NEMO, NEMO_VISCOUS, SOLVERS, VISCOUS, finding, names

KEY, TOPIC = 'MARKER_HEATFLUX', 'total_heat'
SIGN = 'A positive value heats this zone, a negative value cools it.'
NO_MESH = 'Load the mesh to enter the total heat. The area of this wall comes from the mesh.'


# ------------------------------------------------------------ total heat
class Size(NamedTuple):
    area: float
    unit: str           # of the total heat
    area_unit: str
    flux_unit: str
    per: str            # 'metre of depth' or 'foot of depth' in 2D
    round: bool         # the whole circumference of an axisymmetric case

    @property
    def title(self):
        return f'Total heat {f"per {self.per} " if self.per else ""}({self.unit})'


def total_already(case, *scopes):
    """The stored value is a total heat itself, see list_fields.columns."""
    return any(case.get('INTEGRATED_HEATFLUX', scope).value is True for scope in scopes)


def measure(case, scope, zone, marker):
    """The Size of a wall. ``scope`` is the zone of the wall.

    An axisymmetric flow solver turns the mesh about the x axis, so an edge of length s at the radius y is a ring of
    2 pi y s. CHeatSolver and the DG solver have no such terms and stay planar.
    """
    from .interface_geometry import _measures, surface
    from .mesh_scale import computed, us
    if zone is None:
        raise ValueError(f'The area of {marker} is not known without a mesh.')
    size, centre, _ = _measures(surface(computed(zone, case, scope), marker))
    solver = case.get('SOLVER', scope).value
    ring = zone.ndime == 2 and case.get('AXISYMMETRIC', scope).value is True and solver in (*COMPRESSIBLE, *INC, *NEMO)
    area = float((size*2*pi*np.abs(centre[:, 1])).sum() if ring else size.sum())
    if not (area > 0 and isfinite(area)):
        raise ValueError(f'{marker} has no area in the mesh.')
    feet, flat = us(case, scope), zone.ndime == 2 and not ring
    if feet:
        return Size(area, 'lbf/s' if flat else 'lbf·ft/s', 'ft²', 'lbf/(ft·s)', 'foot of depth' if flat else '', ring)
    return Size(area, 'W/m' if flat else 'W', 'm²', 'W/m²', 'metre of depth' if flat else '', ring)


def flux(total, area):
    """Heat per area as the text that goes into the case."""
    return '%.12g' % (float(total)/area)


def close(one, two):
    return abs(float(one)-float(two)) <= 1e-6*max(abs(float(one)), abs(float(two)))


def remembered(case, scope, marker, value):
    """{total, unit} from which the stored heat flux ``value`` came, or None."""
    held = given_values.read(case, scope, marker, TOPIC, [value])
    try:
        return held if held and isfinite(float(held['total'])) and isinstance(held['unit'], str) else None
    except (KeyError, TypeError, ValueError):
        return None


def given_row(total, size, value):
    return TOPIC, dict(total=str(total), unit=size.unit), ['%.12g' % float(value)]


def stored_flux(session, scope, marker):
    """The text of the stored heat flux, or ''."""
    values = form.row(session, scope, KEY, marker)[1]
    return str(values[1]) if len(values) > 1 else ''


@lru_cache(maxsize=None)
def _editor():
    """The class of the boxes. desktop_boundary imports this module."""
    from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QWidget
    from su2flow_ui.view.widgets.combo_items import setComboItemEnabled
    from .box_need import BOX_WIDTH
    from .desktop_boundary import Boxes

    class HeatFlux(Boxes):
        """The box of the heat flux, or one for the total heat of the wall. The case always gets the heat flux."""

        def __init__(self, where, cells, texts, draft):
            super().__init__(cells, texts, key=KEY, dimension=where.dimension, condition='heatflux_wall')
            self.where, self.size, self.total = where, None, None
            self.stored = stored_flux(where.session, where.scope, where.marker)
            self.held = remembered(where.case, where.scope, where.marker, self.stored)
            self.opened = False                 # as a total heat
            if where.choice in FIXED or total_already(where.case, where.home, where.scope):
                return
            self.refusal = self.no_area()
            if self.held and not self.refusal:
                self.opened = close(float(self.held['total'])/self.area().area, self.stored)
            self.rows()
            draft = draft or {}
            total = draft.get('total', self.held['total'] if self.opened else '')
            self.total.setText(total)
            if draft.get('by_total', self.opened):
                self.way.setCurrentIndex(1)
            self.way.currentIndexChanged.connect(self.switched)
            self.total.textChanged.connect(lambda *_: (self.say(), self.changed.emit()))
            self.arrange()

        def no_area(self):
            """Why the total heat cannot be used, or ''."""
            zone = self.where.mesh()
            if zone is None:
                return NO_MESH
            if not any(m.name == self.where.marker and len(m.cells) for m in zone.markers):
                return f'The loaded mesh has no faces for {self.where.marker}, so the total heat cannot be used.'
            try:
                self.area()
            except ValueError as exc:
                return f'{exc} The total heat cannot be used.'
            return ''

        def area(self):
            if self.size is None:
                self.size = measure(self.where.case, self.where.home, self.where.mesh(), self.where.marker)
            return self.size

        def rows(self):
            self.form = self.fields[0].parentWidget().layout()
            self.way = QComboBox()
            self.way.setObjectName('su2_heat_given_as')
            self.way.setAccessibleName('Heat given as')
            self.way.addItems(['Heat flux', 'Total heat of this wall'])
            self.way.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.way.setMinimumContentsLength(10)
            if self.refusal:
                setComboItemEnabled(self.way, 1, False, self.refusal)
            name = self.size.title if self.size else 'Total heat'
            self.total = QLineEdit()
            self.total.setObjectName('su2_total_heat')
            self.total.setAccessibleName(name)
            self.total.setMinimumWidth(BOX_WIDTH)
            tip = 'The heat of the whole wall as it is in the mesh. For a sector or half model enter the heat of that part. '+SIGN
            self.total.setProperty('su2_help', tip)
            self.total.setToolTip(tip)
            self.line = QLabel(wordWrap=True)
            self.line.setObjectName('su2_heat_line')
            title = QLabel(name, wordWrap=True)
            title.setBuddy(self.total)
            title.setToolTip(tip)
            self.form.insertRow(0, 'Heat given as', self.way)
            self.form.insertRow(1, title, self.total)
            self.form.addRow(self.line)
            QWidget.setTabOrder(self.way, self.total)
            QWidget.setTabOrder(self.total, self.fields[0])

        def by_total(self):
            return self.total is not None and self.way.currentIndex() == 1

        def switched(self, *_):
            """The number is carried over, so a change of the way changes no heat."""
            if self.by_total():
                now = self.fields[0].text()
                if not self.problem(self.fields[0]) and (self.problem(self.total) or not close(self.computed(), now)):
                    self.total.setText('%.12g' % (float(now)*self.area().area))
            elif not self.problem(self.total):
                self.fields[0].setText(self.computed())
            for field in (self.total, self.fields[0]):
                self.refuse(field, '')
            self.arrange()
            self.changed.emit()

        def arrange(self):
            self.form.setRowVisible(self.total, self.by_total())
            self.form.setRowVisible(self.fields[0], not self.by_total())
            self.say()

        def say(self):
            if self.by_total():
                size = self.area()
                text = f'Area of the wall: {size.area:.6g} {size.area_unit}' + (
                    f' for each {size.per}.' if size.per else ' around the whole axis.' if size.round else '.')
                if not self.problem(self.total):
                    text += f' Heat flux: {float(self.computed()):.6g} {size.flux_unit}.'
            else:
                text = self.refusal
                if self.held and not self.opened:
                    text = (f'This heat flux came from a total heat of {self.held["total"]} {self.held["unit"]}. ' + (
                        self.refusal or 'The wall now has another area, so the total is not the same any more.'))
            self.line.setText(' '.join(filter(None, (text, SIGN))))

        def computed(self):
            if self.opened and self.total.text().strip() == self.held['total']:
                return self.stored              # rounding must not change the case
            return flux(self.total.text(), self.area().area)

        def texts(self):
            if not self.by_total():
                return super().texts()
            return [self.computed() if not self.problem(self.total) else '']

        def problem(self, field):
            """texts() can be the result of the other box, so each box is asked for its own text."""
            try:
                form.number(field.accessibleName(), field.text())
            except ValueError as exc:
                return str(exc)
            return ''

        def refuse(self, field, text):
            if self.by_total() and text:
                field = self.total              # the box of the heat flux is hidden
            if field is self.total:
                from .field_errors import mark
                mark([field], [str(text)], self.problem)
            else:
                super().refuse(field, text)

        def values(self):
            if not self.by_total():
                return super().values()
            found = self.problem(self.total)
            self.refuse(self.total, found)
            self.wrong = [self.total] if found else []
            if found:
                raise ValueError(found)
            return form.convert(self.cells, self.texts())

        def draft(self):
            return None if self.total is None else dict(by_total=self.by_total(), total=self.total.text())

        def given(self):
            texts = self.texts()
            if self.by_total():
                return [given_row(self.total.text().strip(), self.area(), texts[0])]
            if self.held and not self.opened and given_values.same(texts, [self.stored]):
                return []                       # nothing was edited
            return [(TOPIC, None, [])]

    return HeatFlux


def editor(where, key, cells, texts, draft):
    return _editor()(where, cells, texts, draft) if key == KEY and len(cells) == 1 else None


# ----------------------------------------------------- a wall that stops the flow
FLOWS = (*VISCOUS, *INC_VISCOUS, *NEMO_VISCOUS, *DG_VISCOUS)
SLIP = 'MARKER_EULER'
#: The gas slips only partly at a wall of a rarefied gas, so it counts as a wall with friction.
STOPS = (KEY, 'MARKER_ISOTHERMAL', 'MARKER_HEATTRANSFER', 'MARKER_SMOLUCHOWSKI_MAXWELL', 'MARKER_CHT_INTERFACE')
ALL_SLIP = ('All walls of this case let the flow slip, so there is no friction and no boundary layer. The flow stops at a real '
            'wall: choose No-slip wall (adiabatic) if these are solid walls.')
ONE_SLIPS = ('The flow slips along this wall without friction, although the solver has viscosity. '
             'For a solid wall choose No-slip wall (adiabatic).')


def all_slip(case, scope, present=(), changed=None):
    """Whether a zone with a viscous flow has slip walls only.

    ``present`` are the boundaries of the zone. Several zones can share a list, so without them only a list of the zone
    itself counts as its slip walls. ``changed`` is a boundary that becomes a slip wall now."""
    if case.get('SOLVER', scope).value not in FLOWS:
        return False

    def held(key):
        found = {str(name) for name in names(case.get(key, scope).value)}
        return found & set(present) if present else found
    shared = scope != 'master' and len(case.zone_scopes()) > 1 and not present
    slip = set() if shared and SLIP not in case.keys(scope) else held(SLIP)
    stops = set().union(*map(held, STOPS))
    if changed:
        slip, stops = slip | {changed}, stops-{changed}
    return bool(slip) and not stops


def _present(session, scope):
    if len(session.case.zone_scopes()) < 2:
        return ()
    shown = None
    if 'su2flow_ui.app' in sys.modules:         # the mesh of the window, when there is a window
        from .page_hints import mesh_markers
        shown = mesh_markers(session, scope)
    return tuple(shown or session.case.mesh_markers(scope) or ())


def checks(session):
    case = session.case
    return [('warning', f'{scope} / {SLIP} / {ALL_SLIP}') for scope in case.zone_scopes() or ['master']
            if all_slip(case, scope, _present(session, scope))]


def notes(where):
    case = where.case
    if where.kind != 'euler_wall' or case.get('SOLVER', where.home).value not in FLOWS:
        return []
    return [ALL_SLIP if all_slip(case, where.home, _present(where.session, where.home), where.marker) else ONE_SLIPS]


# --------------------------------------------- walls that this case cannot have
def unavailable(session, scope, offered):
    """[(name, label, reason)] of the usual walls that do not act here. The lists show them greyed with the reason."""
    case = session.case
    solver = case.get('SOLVER', scope).value
    if solver not in SOLVERS or solver == 'ELASTICITY':
        return []
    walls = ('heatflux_wall', 'isothermal_wall', 'cht_interface') if solid(session, scope) else (
        'heatflux_wall', 'isothermal_wall', 'heattransfer_wall', 'euler_wall', 'cht_interface')
    found = {}
    for name in walls:
        if name in offered:
            continue
        reason = finding(case, scope, form.KIND_BY_NAME[name].key)
        if reason and not reason.offered:
            found[name] = shown(reason.text)
        elif name == 'cht_interface' and len(case.zone_scopes()) < 2:
            found[name] = 'It joins two zones, such as a fluid and a solid. This case has one zone.'
    found.update({f.name: found[f.kind] for f in FIXED.values() if f.kind in found})
    return [(name, label(session, scope, name), text) for name, text in found.items()]


# ------------------------------------------------------------------------ API
def _wall(window, marker, scope):
    """(session, scope, zone of the wall, its mesh, stored heat flux) of a wall with a heat flux."""
    from .original_boundary import record, zone_of
    from .setup_ops import check_marker, check_scope, mesh_zones, session_of
    session = session_of(window)
    check_scope(session, scope)
    check_marker(window, scope, marker)
    owner, kind, _ = record(session, scope, marker)
    if kind != 'heatflux_wall':
        raise ValueError(f'{marker} has no heat flux. Set the condition heatflux_wall with boundary.type.set first.')
    if owner != scope:
        raise ValueError(f'The condition of {marker} is set in {owner}, which other zones can use too. Use scope {owner}.')
    home = zone_of(window, session, marker, scope)
    if total_already(session.case, home, scope):
        raise ValueError('INTEGRATED_HEATFLUX is on, so the value of this wall is its total heat already. '
                         'Use boundary.fields.get and boundary.type.set.')
    zones = mesh_zones(window, home)
    zone = next(z for z in zones if any(m.name == marker for m in z.markers))
    return session, home, zone, stored_flux(session, scope, marker)


def commands(window):
    from .setup_ops import SCOPE, TEXT, contract, result
    NUMBER, TRUTH = dict(type='number'), dict(type='boolean')

    def answer(session, scope, home, zone, marker, value):
        size = measure(session.case, home, zone, marker)
        held = remembered(session.case, scope, marker, value)
        return dict(marker=marker, scope=scope, total=float(value)*size.area, total_unit=size.unit, area=size.area,
                    area_unit=size.area_unit, heat_flux=float(value), heat_flux_unit=size.flux_unit,
                    given_as_total=bool(held and close(float(held['total'])/size.area, value)))

    def get(marker, scope='master'):
        session, home, zone, value = _wall(window, marker, scope)
        return answer(session, scope, home, zone, marker, value)

    def put(marker, total, scope='master'):
        if isinstance(total, bool) or not isinstance(total, (int, float)) or not isfinite(total):
            raise ValueError('total needs one finite number.')
        session, home, zone, _ = _wall(window, marker, scope)
        size = measure(session.case, home, zone, marker)
        value = flux(total, size.area)
        before = session.case
        form.apply(session, scope, marker, 'heatflux_wall', form.named('heatflux_wall', [float(value)]), home=home,
                   given=[given_row('%.12g' % total, size, value)])
        return dict(answer(session, scope, home, zone, marker, stored_flux(session, scope, marker)),
                    changed=session.case is not before)

    marker = dict(type='string', nullable=False, description='Exact SU2 marker name of a wall with a heat flux.')
    fields = dict(marker=TEXT, scope=TEXT, total=NUMBER, total_unit=TEXT, area=NUMBER, area_unit=TEXT, heat_flux=NUMBER,
                  heat_flux_unit=TEXT, given_as_total=TRUTH)
    return {
        'boundary.wall.heat.get': contract(get, result(
            'Total heat, area and heat flux of the wall. In 2D the total is for one unit of depth.', **fields),
            marker=marker, scope=SCOPE),
        'boundary.wall.heat.set': contract(put, result(
            'The stored heat flux and what it was worked out from. One undo step.', **fields, changed=TRUTH),
            marker=marker, total=dict(type='number', nullable=False,
                                      description='Heat of the whole wall in W, in 2D in W per metre of depth. '+SIGN),
            scope=SCOPE)}


DESCRIPTIONS = {
    'boundary.wall.heat.get': 'Read the total heat of a heat flux wall, with its area from the loaded mesh.',
    'boundary.wall.heat.set': 'Set the total heat of a heat flux wall. The case stores the heat flux.',
}
