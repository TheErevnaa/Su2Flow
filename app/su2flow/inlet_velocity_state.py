"""Velocity of an inlet without the window: what the case holds, and the check before a run."""
import sys

from . import boundary_form as form, given_values, inlet_velocity_math as math
from .boundary_area import patch as measure
from .boundary_choices import KIND_BY_NAME
from .boundary_support import COMPRESSIBLE
from .inlet_velocity_math import Wrong

TOPIC, TYPE = 'velocity', 'INLET_TYPE'
KEYS = ('MARKER_INLET', 'MARKER_SUPERSONIC_INLET', 'MARKER_OUTLET')
CHANGED = dict(inward='The boundary of the loaded mesh has another direction', area='The boundary of the loaded mesh has another area',
               density='The density has changed', sound='The gas or the temperature has changed')


def zone_of(case, scope, home):
    """The configuration of the zone. The condition itself may sit in Master."""
    return home if home in case.scopes() else scope


def cells_of(session, scope, key, index, choice):
    """The boxes of a record for a type that is not written yet."""
    view = session
    if key == 'MARKER_INLET' and choice and session.case.get('SOLVER', scope).value in COMPRESSIBLE:
        view, choice = form._Session(session, form._Case(session.case, TYPE, None, choice)), None
    return form.boxes(view, scope, key, index, (), choice)


class Known:
    """What the case holds for one boundary: its type, the numbers of SU2 and how the user gave them."""

    def __init__(self, session, scope, home, marker, key, choice=None, mesh=None):
        self.session, self.scope, self.marker, self.key = session, scope, marker, key
        case = session.case
        self.zone = zone_of(case, scope, home)
        self.where = math.context(case, self.zone, mesh.ndime if mesh is not None else None)
        kind = next(k.name for k in KIND_BY_NAME.values() if k.key == key and not k.partner)
        self.index, row = form.row(session, scope, key, marker)
        self.stored = list(map(str, row[1:]))
        self.stored_choice = ''
        aligned = form.aligned(session, self.zone, kind)       # a list of Master acts where the zone reads it
        if aligned:
            types = case.get(aligned[1], self.zone).value or ()
            self.stored_choice = str(types[self.index]) if row and self.index < len(types) else ''
        elif key == 'MARKER_INLET' and self.where.solver in COMPRESSIBLE:
            self.stored_choice = str(case.get(TYPE, self.zone).value)
        self.choice = self.stored_choice if choice is None else choice
        self.form = math.form_of(self.where, key, self.choice)
        self.inputs = self.read()

    def before(self, count):
        return min(math.BEFORE.get(self.form, count), count)

    def read(self):
        """The inputs of the last time while they belong to the numbers of the case, else None."""
        at = math.BEFORE.get(self.form)
        if at is None or self.choice != self.stored_choice or not self.stored:
            return None
        found = given_values.read(self.session.case, self.scope, self.marker, TOPIC, self.stored[at:])
        if not found or found.get('method') not in math.methods(self.where, self.form):
            return None
        values, base = found.get('values'), found.get('basis', {})
        roles = math.roles(self.where, self.form, found['method'])
        sound = (isinstance(values, dict) and all(isinstance(values.get(r), str) for r in roles) and isinstance(base, dict)
                 and all(isinstance(v, (int, float)) or isinstance(v, list) and all(isinstance(x, (int, float)) for x in v)
                         for v in base.values()))
        return found if sound else None

    def result(self, method, typed, before, patch=None, old=None):
        """(numbers behind the first ones, basis, note). ``typed`` maps the role to its number."""
        at, note = math.BEFORE.get(self.form), ''
        rest = self.stored[at:] if at is not None else ()
        try:
            base = math.basis(self.where, self.form, method, before, patch, old)
        except Wrong:
            raise
        except ValueError as exc:               # the new mesh has no direction for this boundary
            if patch is None or not all(n in (old or {}) for n in math.needs(self.form, method)):
                raise
            base, note = math.basis(self.where, self.form, method, before, None, old), f'{exc} The numbers of the last mesh stay.'
        return math.numbers(self.where, self.form, method, typed, base, rest), base, note


def _mesh(session, scope, marker):
    """The zone of the loaded mesh for a check, or None when the check runs without the window."""
    if 'su2flow_ui.app' not in sys.modules:
        return None
    from . import desktop_boundary
    from su2flow_ui.app import app
    try:
        if not desktop_boundary.active() or app.window.su2_document.session is not session:
            return None
        zones, scopes = app.window.su2_geometry[1].zones, list(session.case.zone_scopes())
    except (AttributeError, TypeError, IndexError):
        return None
    if len(zones) > 1 and scope in scopes and len(scopes) == len(zones):
        zones = [zones[scopes.index(scope)]]
    return next((z for z in zones if any(m.name == marker for m in z.markers)), None)


def checks(session):
    """An input of the user whose normal, area, density or sound speed is no longer the one of the case."""
    found, case = [], session.case
    for scope in case.scopes():
        for _, row in given_values.lines(case, scope):
            if row['topic'] != TOPIC:
                continue
            for key in KEYS:
                # A list of Master acts in the zones that read it. One zone that still agrees is enough.
                homes = [z for z in case.zone_scopes() if key not in case.keys(z)] if scope == 'master' else []
                told = [said for home in homes or [scope] if (said := _outdated(session, scope, home, row['marker'], key)) is not None]
                if told and all(told):
                    found.append(('warning', f'{scope} / {key} / {row["marker"]}: {told[0]}'))
    return found


def _outdated(session, scope, home, marker, key):
    """What has changed since the inputs were given, '' for nothing, None when there are no inputs here."""
    mesh = _mesh(session, home, marker)
    known = Known(session, scope, home, marker, key, None, mesh)
    if not known.inputs:
        return None
    before, old = [float(t) for t in known.stored[:math.BEFORE[known.form]]], known.inputs.get('basis', {})
    try:
        patch = measure(mesh, marker) if mesh is not None and {'inward', 'area'} & set(old) else None
        moved = math.moved(old, math.basis(known.where, known.form, known.inputs['method'], before, patch, old))
    except ValueError as exc:
        return str(exc)
    return ' '.join(CHANGED[n]+'.' for n in moved)+f' The run uses the numbers from before. Open {marker} and press OK to compute them again.' if moved else ''
