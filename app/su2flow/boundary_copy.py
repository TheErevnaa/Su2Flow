"""One condition copied to several boundaries, in one undo step.

A user can give a velocity as normal to the boundary, as a flow rate, a heat as the total of the wall, or a speed as a built
profile. SU2 gets numbers for one boundary then, and those of another boundary differ: it faces another way or has another
area. So a copy takes what the user gave and works out the numbers again for each target. ``mesh`` gives the zone of a
boundary, or None when no mesh is loaded: then the numbers are copied as they are, and the notes say so.
"""
from copy import deepcopy
from typing import Any, NamedTuple

from . import boundary_form as form, given_values, inlet_velocity_math as math, profile_shapes as shapes, turbulence_state as turbulence, \
    wall_thermal as heat
from .boundary_area import patch as measure
from .inlet_velocity_state import KEYS, TOPIC as VELOCITY, Known

#: Positions in the mesh. Those of the first inlet lie elsewhere for another one. The ground is the same for all.
PLACES = ('cx', 'cy', 'cz', 'low', 'high')
PLACE_NAMES = dict(cx='centre', cy='centre', cz='centre', low='walls', high='walls')


class Own(NamedTuple):
    """What differs from the source at one target."""
    record: dict
    optional: dict
    given: list         # (topic, inputs, result) of given_values.keep
    notes: list


def low_ground(profile):
    """The profile counts from the ground, and its level comes from the mesh."""
    over = profile.get('shape') in ('wind', 'power') or profile.get('shape') == 'table' and profile.get('over', 'height') == 'height'
    return over and not str(profile.get('ground') or '').strip()


class Work:
    """A copy that is planned. ``targets`` may change, the measured boundaries stay."""

    def __init__(self, session, scope, source, mesh=lambda marker: None):
        self.session, self.scope, self.source, self.mesh = session, scope, source, mesh
        self.owner, self.values = form.condition(session, scope, source)
        self.kind = (self.values or {}).get('kind')
        self.patches, self.told = {}, {}

    def patch(self, target):
        if target not in self.patches:
            zone = self.mesh(target)
            self.patches[target] = None if zone is None else measure(zone, target)
        return self.patches[target]

    def own(self, target):
        """The Own of a target. ValueError names the target."""
        found = Own({}, {}, [], [])
        try:
            self.velocity(target, found)
            self.turbulence(target, found)
            self.heat(target, found)
        except ValueError as exc:
            raise ValueError(f'{target}: {exc}') from exc
        return found

    # ------------------------------------------------------------ velocity
    def velocity(self, target, found):
        spec = form.KIND_BY_NAME.get(self.kind)
        if spec is None or spec.key not in KEYS:
            return
        known = Known(self.session, self.owner, self.scope, self.source, spec.key)
        at = math.BEFORE.get(known.form)
        if at is None:
            return
        case = self.session.case
        built = shapes.inputs_of(case, self.owner).get(self.source)
        if built is not None:                   # the record holds numbers that SU2 does not use
            if built.get('direction') == 'xyz':
                self.facing(target, [float(built.get(a) or 0) for a in 'xyz'], found)
            return
        typed_values = shapes.inputs_of(case, self.owner) or case.get('SPECIFIED_INLET_PROFILE', self.owner).value is not True
        if typed_values and known.form in ('velocity', 'direction', 'supersonic') and not (
                known.inputs and {'inward', 'area'} & set(math.needs(known.form, known.inputs['method']))):
            self.facing(target, known.stored[2:5], found)
        if not known.inputs:
            return
        method, typed = known.inputs['method'], known.inputs['values']
        placed = {'inward', 'area'} & set(math.needs(known.form, method))
        patch = self.patch(target) if placed else None
        if placed and patch is None:
            found.notes.append(f'{target}: No mesh is loaded, so it gets the direction and the speed of {self.source} as numbers.')
            return
        before = [float(t) for t in known.stored[:at]]
        numbers = {r: form.number(math.label(known.where, r), typed[r]) for r in math.roles(known.where, known.form, method)}
        tail, base, _ = known.result(method, numbers, before, patch)
        found.record.update(form.named(self.kind, before+tail))
        first = math.methods(known.where, known.form)[0]
        plain = method == first and given_values.same(list(typed.values()), tail[:len(typed)])
        found.given.append((VELOCITY, None if plain else dict(method=method, values=dict(typed), basis=base), tail))
        if placed:
            found.notes.append(f'{target}: For the solver: '+math.result_text(known.where, known.form, method, tail, base))

    def facing(self, target, way, found):
        """A typed direction is copied as it is. It may point out of the domain at a boundary that faces another way."""
        try:
            patch = self.patch(target)
            way = [float(t) for t in way]
            inward = [float(v) for v in patch.inward] if patch is not None else []
        except ValueError:                  # a boundary without a mean direction, or an expression
            return
        if inward and any(way) and sum(a*b for a, b in zip(way, inward)) <= 1e-9*sum(a*a for a in way)**.5:
            found.notes.append(f'{target}: The copied direction does not point into the domain here. Open this boundary and change it.')

    # ------------------------------------------------------------ turbulence
    def turbulence(self, target, found):
        if self.kind not in ('inlet', 'supersonic_inlet'):
            return
        case, session = self.session.case, self.session
        model = turbulence.model_of(case, self.scope)
        row = form.row(session, self.owner, turbulence.KEY, self.source)[1]
        inputs = turbulence.remembered(case, self.owner, self.source, turbulence.TOPIC, model, row[1:]) if model and row else None
        if not inputs:
            return
        spec = form.KIND_BY_NAME[self.kind]
        choice = form.aligned(session, self.owner, self.kind)
        texts = list(form.row(session, self.owner, spec.key, self.source)[1][1:])
        if found.record:
            texts = [part for f in spec.fields for value in [found.record[f.name]] for part in (value if f.width > 1 else (value,))]
        flow = turbulence.inlet_flow(case, self.scope, self.kind, self.values.get(choice[0]) if choice else
                                     turbulence.stored_type(session, self.scope, self.source, self.owner), texts)
        numbers = turbulence.numbers_of(model, inputs, flow, turbulence.inches(case, self.scope))
        found.optional['inlet_turbulent'] = form.companion('inlet_turbulent', [float(t) for t in numbers])
        found.given.append((turbulence.TOPIC, inputs, numbers))

    # ------------------------------------------------------------ total heat
    def heat(self, target, found):
        if self.kind != 'heatflux_wall' or heat.total_already(self.session.case, self.scope, self.owner):
            return
        case = self.session.case
        held = heat.remembered(case, self.owner, self.source, heat.stored_flux(self.session, self.owner, self.source))
        if not held:
            return
        zone = self.mesh(target)
        if zone is None:
            found.notes.append(f'{target}: No mesh is loaded, so it gets the heat per area of {self.source} and not the total heat.')
            return
        size = heat.measure(case, self.scope, zone, target)
        value = heat.flux(held['total'], size.area)
        found.record[form.KIND_BY_NAME[self.kind].fields[0].name] = float(value)
        found.given.append(heat.given_row(held['total'], size, value))
        found.notes.append(f'{target}: The total heat {held["total"]} {size.unit} is {float(value):.6g} {size.flux_unit} here.')

    # ------------------------------------------------------------ built profile
    def profiles(self, targets):
        """{inlet: inputs} after the copy, or None when no built profile takes part."""
        case = self.session.case
        if self.kind not in ('inlet', 'supersonic_inlet') or not (held := shapes.inputs_of(case, self.owner)):
            return None
        found = {name: row for name, row in held.items() if name not in targets}
        if self.source in held:
            found.update((t, {k: '' if k in PLACES else v for k, v in held[self.source].items()}) for t in targets)
        return found

    def notes(self, targets):
        """What the user should know before the copy. ValueError for a target that cannot take it."""
        for target in targets:
            if target not in self.told:
                self.told[target] = self.own(target).notes
        found = [text for target in targets for text in self.told[target]]
        case, names = self.session.case, ', '.join(targets)
        if not targets or self.kind not in ('inlet', 'supersonic_inlet'):
            return found
        held = shapes.inputs_of(case, self.owner)
        if self.source in held:
            typed = dict.fromkeys(PLACE_NAMES[k] for k in PLACES if held[self.source].get(k))
            found.append(f'{names}: The profile is built from the points of each boundary.'
                         + (f' The position of the {" and ".join(typed)} comes from the mesh there.' if typed else '')
                         + (' Its height counts from the lowest point of each boundary. For one common ground, type the ground level at '
                            f'{self.source} first.' if low_ground(held[self.source]) else ''))
        elif held:
            found.append('Another inlet has a built profile. Its file is made again with the numbers of these boundaries.')
        elif case.get('SPECIFIED_INLET_PROFILE', self.owner).value is True:
            found.append(f'The inlets of this zone take their values from the file {case.get("INLET_FILENAME", self.owner).value}. '
                         f'It needs the points of {names} too.')
        return found


def copy(session, scope, source, targets, mesh=lambda marker: None, folder=lambda: None):
    """Write the condition of ``source`` to every target. ``folder`` gives the place of a profile file. One undo step."""
    work = Work(session, scope, source, mesh)
    own: dict[str, Any] = {t: work.own(t) for t in dict.fromkeys(targets) if t != source} if work.kind in form.KIND_BY_NAME else {}
    settings, profiles = [], work.profiles(list(own))
    targets, change = form.copier(session, scope, source, targets, own)
    if profiles is not None:
        from .inlet_built import rows
        zones = [work.mesh(name) for name in (source, *targets)]
        if zones[0] is None or any(z is not zones[0] for z in zones):
            raise ValueError('Load the mesh first. The built profile needs the points of the inlets.')
        draft = deepcopy(session.case, {id(session.case.table): session.case.table})
        change(draft)
        settings = rows(session.case, draft, work.owner, zones[0], profiles, folder())[0]

    def both(case):
        for key, value in settings:
            session.write_field(case, key, value, work.owner, False)
        change(case)
        for target in targets:
            for topic, inputs, result in own[target].given:
                given_values.keep(case, work.owner, target, topic, inputs, result)
            if profiles is not None:
                given_values.keep(case, work.owner, target, shapes.TOPIC, profiles.get(target), [])
    session.edit('copy boundary '+source, both)
    return targets
