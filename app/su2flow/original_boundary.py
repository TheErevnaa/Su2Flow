"""Commands for boundary types, motion, zone coupling, hand-off and setup rules.

A marker takes the place of the boundary id and a configuration (``scope``) the place of the region.
Every edit is prepared on a copy of the case and written as one ``fields.apply`` transaction with one
undo step. A command that SU2 8.6.0 cannot carry out is refused with the reason and the source line.
"""
import asyncio
from copy import copy, deepcopy
from math import hypot, isfinite, tau
import re

from core.su2model.objects import boundary as tables
from core.su2model.objects.boundary import (ALIGNED, COMPANIONS, MOVING, MOVING_UNITS, NOT_USED, PAIR_ROLES,
                                            WEAK_KINDS)
from .boundary_choices import FIXED, KIND_BY_KEY, KIND_BY_NAME, label as choice_label, real
from . import boundary_form as form, boundary_panels, contact_pairs, formula_links, motion_inputs, wall_radiation
from .config_rules import several_zones
from .list_fields import API_NAMES
from .original_commands_more import (FLAG, NAMES, NOTE, OBJECTS, boundary_scope, geometry, inspect, listing, loaded,
                                     mesh_file, mesh_info, offered, region_name, try_fields)
from .setup_ops import CONFIRM, SCOPE, TEXT, check_marker, check_scope, confirmed, contract, markers, result, session_of

# Reads that need no configuration, so desktop_api answers them while an edit is pending.
DIRECT = frozenset('''mesh.handoff.bodies mesh.handoff.datums mesh.handoff.offers mesh.import.foammesh.check
mesh.import.status mesh.import.summary mesh.quality.last setup.materials.material_exists setup.rules.first_refusal
setup.rules.positive_absolute_temperature'''.split())

#: The values of a choice with fixed numbers, by the names of boundary.fields.get.
FIXED_VALUES = {'adiabatic_wall': ('heat_flux',)}
WALLS = ('euler_wall', 'isothermal_wall', 'heatflux_wall', 'heattransfer_wall', 'smoluchowski_maxwell', 'cht_interface')
STRUCTURAL = ('clamped', 'normal_displacement', 'pressure', 'damper', 'load', 'displacement')
RADIATING = ('isothermal_wall', 'heatflux_wall', 'farfield', 'inlet', 'outlet', 'euler_wall', 'fluid_interface',
             'cht_interface')
GRID = {   # name -> (key, dimension in MOVING_UNITS)
    'motion_origin': 'MOTION_ORIGIN', 'translation_rate': 'TRANSLATION_RATE', 'rotation_rate': 'ROTATION_RATE',
    'pitching_omega': 'PITCHING_OMEGA', 'pitching_ampl': 'PITCHING_AMPL', 'pitching_phase': 'PITCHING_PHASE',
    'plunging_omega': 'PLUNGING_OMEGA', 'plunging_ampl': 'PLUNGING_AMPL'}
# CIteration.cpp 45-95 and CGeometry.cpp 3948-3960, 4017-4023: what each grid movement reads.
READS = {'RIGID_MOTION': tuple(GRID), 'ROTATING_FRAME': ('motion_origin', 'translation_rate', 'rotation_rate'),
         'STEADY_TRANSLATION': ('translation_rate',), 'GUST': ()}
ZONE_MOTION = ('RIGID_MOTION', 'ROTATING_FRAME', 'STEADY_TRANSLATION')
MODES = ('none', 'moving_cell_zone', 'moving_boundary')
PRESETS = ('fixed', 'slip', 'translation', 'rotation', 'oscillation')
MOTION_NAME = 'grid_motion'
FACE_ROLES = ('MARKER_DEFORM_MESH', 'MARKER_DEFORM_MESH_SYM_PLANE')


# --------------------------------------------------------------- transaction
def draft_of(session):
    """A private copy of the session. Edits to it reach nobody until commit."""
    view = copy(session)
    view.case = deepcopy(session.case, {id(session.case.table): session.case.table})
    view.undo_stack, view.redo_stack, view.events = [], [], []
    view.active = {k: set(v) for k, v in session.active.items()}
    return view


def difference(before, after):
    rows = []
    for scope in before.scopes():
        old, new = set(before.keys(scope)), set(after.keys(scope))
        for key in sorted(old | new):
            a = before.get(key, scope).raw if key in old else None
            b = after.get(key, scope).raw if key in new else None
            if a != b:
                rows.append(dict(scope=scope, key=key, before=a, after=b))
    return rows


def commit(session, view, label, formulas=False):
    """Write what the draft changed through fields.apply. Returns the changed keys.
    formulas removes the formulas of a condition that the change takes away."""
    before = session.case
    rows = difference(session.case, view.case)
    fields = [dict(scope=r['scope'], key=r['key'], value=r['after'], raw=True) for r in rows if r['after'] is not None]
    gone = [r for r in rows if r['after'] is None]
    def finish(case):
        for r in gone:
            case.unset(r['key'], r['scope'])
        if formulas:
            formula_links.follow(before, case)
        now = copy(session)
        now.case = case
        for r in rows:
            if r['after'] is None:
                continue
            records = case.get(r['key'], r['scope']).value or ()
            if r['key'] == 'MARKER_INLET_TURBULENT':
                from .list_fields import check_turbulence
                check_turbulence(case, r['scope'], [len(x.values) for x in records])
            elif r['key'] == 'MARKER_WALL_FUNCTIONS':
                from .wall_functions import check_methods
                check_methods(now, r['scope'], [x.kind for x in records])
    if fields:
        session.apply_checked_fields(fields, finish)
    elif gone:
        session.edit(label, finish)
    return rows


# -------------------------------------------------------------- named values
UNITS = sorted({u[s] for name, u in vars(tables).items() if name.startswith('U_') and isinstance(u, dict)
                for s in ('si', 'us') if u.get(s)} | {'W', 'W/m', 'lbf*ft/s', 'lbf/s', 'lbm/s', 'rad'}, key=len, reverse=True)
# The labels show m^2*K as m²·K.
UNITS = sorted({*UNITS, *(u.replace('^2', '²').replace('^3', '³').replace('*', '·') for u in UNITS)}, key=len, reverse=True)


def split_label(label):
    for unit in UNITS:
        if label.endswith(f' ({unit})'):
            return label[:-len(unit)-3], unit
    return label, None


def slug(text):
    text = text.casefold().replace('<', ' below ').replace('≥', ' from ')
    return re.sub(r'[^a-z0-9]+', '_', text).strip('_')


def described(cells):
    """Boxes of the boundary form with a name for each value. A name comes from its label."""
    rows = []
    for label, kind, options in cells:
        text, unit = split_label(label)
        base = re.sub(r' X$| Y$| Z$', '', text)
        plain = re.sub(r'\([^)]*\)', '', text).strip()
        rows.append(dict(name=API_NAMES.get(plain) or slug(plain), full=slug(text), label=text, unit=unit, type=kind,
                         choices=list(options), used=not base.startswith(NOT_USED)))
    names = [r['name'] for r in rows]
    for r in rows:
        if names.count(r['name']) > 1:
            r['name'] = r['full']
    names = [r['name'] for r in rows if r['used']]
    if len(set(names)) != len(names):
        raise ValueError('Two values of this record have the same name: '
                         + ', '.join(sorted({n for n in names if names.count(n) > 1}))+'. Nothing was written.')
    return rows


def number(row, given):
    """One finite number, alone or as {value, unit}. SU2Flow converts no unit here."""
    if isinstance(given, dict):
        if set(given) != {'value', 'unit'}:
            raise ValueError(f"{row['name']} takes a number, or value and unit.")
        if given['unit'] != row['unit']:
            raise ValueError(f"{row['name']} is in {row['unit'] or 'no unit'} in this case, not {given['unit']}.")
        given = given['value']
    if type(given) not in (int, float) or not isfinite(given):
        raise ValueError(f"{row['name']} ({row['label']}) needs one finite number.")
    if row['type'] == 'integer' and (type(given) is not int or given < 0):
        raise ValueError(f"{row['name']} needs a whole number.")
    return repr(given)


def numeric(text):
    try:
        return isfinite(float(text))
    except (TypeError, ValueError):
        return False


def fill(session, scope, key, index, head, held, given, choice=None, what=''):
    """(texts, cells, rows): the record of one key in SU2 order. Given names win, then the held values."""
    given = dict(given)
    fresh = form.boxes(session, scope, key, index, (), choice)
    texts = list(held)
    if key in ('MARKER_INLET_TURBULENT', 'MARKER_INLET_SPECIES', 'MARKER_WALL_SPECIES') and len(texts) != len(fresh):
        texts = []
    for _ in range(len(fresh)+8):
        cells = form.boxes(session, scope, key, index, (*head, *texts) if texts else (), choice)
        rows = described(cells)
        texts = (texts+['']*len(cells))[:len(cells)]
        for i, row in enumerate(rows):
            if row['type'] != 'enum' or row['name'] not in given or texts[i] == given[row['name']]:
                continue
            value = given[row['name']]
            if value not in row['choices']:
                raise ValueError(f"{row['name']} takes one of "+', '.join(row['choices'])+'.')
            texts[i] = value
            for j in range(i+1, len(rows)):      # the old numbers have another meaning now
                if rows[j]['type'] == 'enum':
                    break
                texts[j] = ''
            break
        else:
            break
    missing = []
    for i, row in enumerate(rows):
        if row['type'] == 'enum':
            if texts[i] not in row['choices']:
                missing.append(f"{row['name']} (one of {', '.join(row['choices'])})")
        elif row['name'] in given and row['used']:
            texts[i] = number(row, given[row['name']])
        elif not numeric(texts[i]):
            if row['used']:
                missing.append(row['name']+(f" ({row['unit']})" if row['unit'] else ''))
            else:
                texts[i] = '0'
    unknown = sorted(set(given)-{r['name'] for r in rows if r['used']})
    if unknown:
        raise ValueError(f"{what or key} has no value {unknown[0]}. Its values are "
                         + (', '.join(r['name'] for r in rows if r['used']) or 'none')+'.')
    if missing:
        raise ValueError(f'{what or key} also needs '+', '.join(missing)+'.')
    return texts, cells, rows


def public(rows, texts=()):
    out = []
    for i, r in enumerate(rows):
        if not r['used']:
            continue
        text = texts[i] if i < len(texts) else ''
        out.append(dict(name=r['name'], label=r['label'], unit=r['unit'], type=r['type'], choices=r['choices'],
                        value=(float(text) if r['type'] != 'enum' else text) if text and (
                            r['type'] == 'enum' or numeric(text)) else None))
    return out


# ---------------------------------------------------------------- conditions
def kind_of(name, what='type'):
    if name in KIND_BY_NAME or name in FIXED:
        return real(name)
    if name in KIND_BY_KEY:
        return KIND_BY_KEY[name].name
    if name == 'none':
        return None
    raise ValueError(f'{name!r} is not an SU2 boundary condition. Read boundary.type.offered for {what}.')


def record(session, scope, marker):
    """(owner, condition, fields) of a marker. A list membership alone is no condition."""
    owner, values = form.condition(session, scope, marker)
    kind = values['kind'] if values else None
    if kind in WEAK_KINDS or kind not in KIND_BY_NAME:
        kind = None
    return (owner if kind else scope), kind, values or {}


def zone_of(window, session, marker, near):
    """The configuration whose mesh zone holds a marker, the given one first."""
    scopes = list(session.case.zone_scopes()) or ['master']
    if near in scopes and marker in markers(window, near):
        return near
    found = [s for s in scopes if marker in markers(window, s)]
    if not found:
        raise ValueError(f'{marker!r} is not a marker of this mesh.')
    if len(found) > 1:
        raise ValueError(f'{marker} exists in {", ".join(found)}. SU2 joins zones by name, so rename one first.')
    return found[0]


def effective(window, session):
    """Condition and values of every mesh marker in every zone, as SU2 will read them."""
    found = {}
    for scope in list(session.case.zone_scopes()) or ['master']:
        for marker in markers(window, scope):
            _, kind, values = record(session, scope, marker)
            found[scope, marker] = kind, repr(sorted((k, repr(v)) for k, v in values.items()
                                                     if k != 'roles' and not k.endswith('_partner'))) if kind else ''
    return found


def pair_lists(case, marker):
    """Two-marker lists that join this marker to another one."""
    found = []
    for scope in case.scopes():
        for key in PAIR_ROLES.values():
            if key in case.keys(scope) and any(marker in map(str, pair) for pair in case.get(key, scope).value or ()):
                found.append((key, scope))
    return found


def held_texts(session, owner, key, marker):
    index, row = form.row(session, owner, key, marker)
    skip = 2 if key in form.PAIRED else 1
    return index, tuple(row[:skip]), tuple(row[skip:])


def aligned_choice(session, scope, marker, kind, given, held):
    found = form.aligned(session, scope, kind)
    if not found:
        return None, None
    field, _, options = found
    choice = given.pop(field, None)
    if choice is None:
        choice = held.get(field)
    if choice is None:
        raise ValueError(f'{marker} also needs {field}, one of {", ".join(options)}. An incompressible solver reads it '
                         'for each marker.')
    if choice not in options:
        raise ValueError(f'{field} takes one of '+', '.join(options)+'.')
    return field, choice


def condition_values(session, home, scope, marker, kind, given, partner=None):
    """Checked record of one condition in the field names of the boundary form."""
    given = named_input(given, 'values')
    spec = KIND_BY_NAME[kind]
    _, now, fields = record(session, scope, marker)
    same = now == kind
    index, head, held = held_texts(session, home, spec.key, marker) if same else (
        form.row(session, home, spec.key, marker)[0], (), ())
    field, choice = aligned_choice(session, scope, marker, kind, given, fields if same else {})
    if field and same and fields.get(field) != choice:
        held = ()                                        # the numbers have another meaning
    head = (marker, partner) if spec.partner else (marker,)
    texts, cells, _ = fill(session, scope, spec.key, index, head, held, given, choice, spec.label)
    values = form.named(kind, form.convert(cells, texts))
    if field:
        values[field] = choice
    return values


def optional_values(session, scope, marker, kind, given):
    given = named_input(given, 'options')
    allowed = {f: (key, title) for f, key, title in form.extras(session, scope, kind)}
    out = {}
    for field, value in given.items():
        if field not in allowed:
            raise ValueError(f'{field} does not act for this condition and solver. Options are '
                             + (', '.join(allowed) or 'none')+'.')
        if value is None:
            out[field] = None
            continue
        key, title = allowed[field]
        index, _, held = held_texts(session, scope, key, marker)
        head = (marker, '') if key in form.PAIRED else (marker,)
        if not isinstance(value, dict) or set(value) == {'value', 'unit'}:
            rows = described(form.boxes(session, scope, key, index, ()))
            if len(rows) != 1:
                raise ValueError(f'{field} takes named values: '+', '.join(r['name'] for r in rows)+'.')
            value = {rows[0]['name']: value}
        texts, cells, _ = fill(session, scope, key, index, head, held, value, None, title)
        if field == 'emissivity':
            from .radiation import check_number
            check_number(key, float(texts[0]))
            wall_radiation.refuse(session.case, scope, marker, texts[0], kind == wall_radiation.KIND)
        out[field] = form.companion(field, form.convert(cells, texts))
    return out


def output_names(given):
    """The output boxes of the boundary form that are on. None keeps what is set."""
    if given is None:
        return None
    names = [name for name, _ in form.ROLES]
    if not isinstance(given, (list, tuple)) or any(not isinstance(x, str) or x not in names for x in given):
        raise ValueError(f'outputs is a list of {", ".join(names)}.')
    return [name for name in names if name in given]


def named_input(given, what):
    if given is None:
        return {}
    if not isinstance(given, dict) or not all(isinstance(k, str) for k in given):
        raise ValueError(f'{what} is an object with one named entry for each value.')
    return dict(given)


def acts(session, scope, kind):
    names = [k.name for k in form.kinds(session, scope)]
    if kind not in names:
        from .setting_support import why
        key = KIND_BY_NAME[kind].key
        raise ValueError(' '.join(filter(None, (f'{key} does not act with the current solver of {scope}.',
                         why(session.case, scope, key), 'Choose one of '+', '.join(names)+'.'))))


def refuse_hidden(session, zone, marker, kind, options, roles):
    """A record in Master does not reach a zone that has its own list of the same key."""
    own = session.case.keys(zone)
    owner, now, fields = record(session, zone, marker)
    keys = [KIND_BY_NAME[now].key] if now and owner == zone else []
    if kind and kind not in form.INTERFACES:
        key = KIND_BY_NAME[kind].key
        keys += [key]+[aligned for aligned, primary in form.ALIGNED.values() if primary == key]
    keys += [form.COMPANIONS[f][0] for f in options or {} if f in form.COMPANIONS]
    keys += [form.ROLE_KEYS[name] for name, _ in form.ROLES
             if roles is not None and (name in roles) != (name in fields.get('roles', ()))]
    hidden = [key for key in dict.fromkeys(keys) if key in own]
    if hidden:
        raise ValueError(f'{marker} is in {zone}, which has its own {", ".join(hidden)}. A change in Master has no '
                         f'effect there. Use scope {zone}.')


def change_type(window, view, scope, marker, kind, values=None, partner=None, partner_type=None, partner_values=None,
                options=None, outputs=None):
    """Change one marker on a draft. Everything the change also touches is returned, never hidden."""
    session = view
    check_scope(session, scope)
    check_marker(window, scope, marker)
    roles = output_names(outputs)
    zones = list(session.case.zone_scopes())
    if scope == 'master' and zones:
        holders = [s for s in zones if marker in markers(window, s)]
        if len(holders) > 1:
            raise ValueError(f'{marker} exists in {", ".join(holders)} and they share the Master list. '
                             'Set the condition in each zone.')
        if holders:
            refuse_hidden(session, holders[0], marker, kind, options, roles)
    before = effective(window, session)
    owner, old, fields = record(session, scope, marker)
    caption = form.caption(session, scope, marker)
    home = 'master' if kind in form.INTERFACES else scope
    if old and owner != scope and old not in form.INTERFACES:
        raise ValueError(f'The condition of {marker} is set in {owner}, which other zones can use too. '
                         f'Use scope {owner}.')
    if kind:
        acts(session, scope, kind)
    spec, mate = KIND_BY_NAME.get(kind), fields.get('partner') if old and KIND_BY_NAME[old].partner else None
    joins = bool(spec and spec.partner)
    if joins and partner is None and mate and kind == old:
        partner = mate
    if joins:
        if not isinstance(partner, str) or partner == marker:
            raise ValueError(f'{spec.label} joins two markers. Name another marker as partner.')
        place = zone_of(window, session, partner, scope if kind not in form.INTERFACES else 'master')
        if kind not in form.INTERFACES and place != scope and scope != 'master':
            raise ValueError(f'{partner} is not a marker of {scope}.')
        if kind == 'cht_interface':
            if len(zones) < 2 or zone_of(window, session, marker, scope) == place:
                raise ValueError('A CHT interface joins markers of two zones. Name a partner in another zone.')
    elif partner is not None:
        raise ValueError(f'{spec.label if spec else "none"} takes no partner. Use partner_type for {mate or "the old partner"}.')
    stays = joins and kind == old and partner == mate
    drops = mate if mate and not stays and mate != partner else None
    if drops and partner_type is None:
        raise ValueError(f'{marker} and {drops} share one {KIND_BY_NAME[old].label.lower()} record. Give partner_type '
                         f'for {drops}, or none to leave it without a condition.')
    if not drops and (partner_type is not None or partner_values is not None):
        raise ValueError('partner_type applies only when the change takes a marker out of a pair.')
    for name, changes in ((marker, old and old != kind or bool(drops)), (drops, bool(drops))):
        listed = pair_lists(session.case, name) if name and changes else []
        if listed:
            key, place = listed[0]
            raise ValueError(f'{name} is joined to another marker in {key} of {place}. Remove that pair first'
                             + (' with mesh_interfaces.coupling.save.' if key == 'MARKER_ZONE_INTERFACE' else '.'))
    replaced, lost = [], []
    if old:
        replaced.append(dict(marker=marker, condition=caption))
        lost = form.consequences(session, scope, marker, kind) if kind != old else []
    joined = None
    if joins and not stays:
        place = zone_of(window, session, partner, scope if kind not in form.INTERFACES else 'master')
        where, theirs, held = record(session, place, partner)
        if theirs and held.get('partner') == marker:
            theirs = None                                # the pair itself, removed with the marker's own condition
        if theirs and KIND_BY_NAME[theirs].partner:
            raise ValueError(f'{partner} is already joined to {held["partner"]}. Change that pair first.')
        if theirs and where != place:
            raise ValueError(f'The condition of {partner} is set in {where}. Change it there first.')
        joined = place, theirs
        if theirs:
            if listed := pair_lists(session.case, partner):
                raise ValueError(f'{partner} is joined to another marker in {listed[0][0]} of {listed[0][1]}. '
                                 'Remove that pair first.')
            replaced.append(dict(marker=partner, condition=form.caption(session, place, partner)))
            lost += [f'{title} on {partner}' for title in form.consequences(session, place, partner, kind)]
    if kind:
        values = take_early_type(session, home, scope, kind, values)
    record_values = condition_values(session, home, scope, marker, kind, values, partner) if kind else None
    if kind is None and (values or options):
        raise ValueError('none takes no values.')
    extra = optional_values(session, home, marker, kind, options) if kind else {}
    case = session.case
    keep = form.KIND_COMPANIONS.get(kind, ())
    if kind == old == 'actuator_disk' and not stays:     # the blade element lists follow the disk to its new face
        extra = {**{f: fields[f] for f in form.DISK if fields.get(f) is not None}, **extra}
    if old and (owner != home or (joins or drops) and not stays):
        form.write(case, owner, marker, None, keep=keep)
    if joined and joined[1]:
        form.write(case, joined[0], partner, None, keep=keep)
    if joins and not stays:
        record_values['partner'] = partner
    form.write(case, home, marker, kind, record_values, extra if home == scope else None,
               roles if home == scope else None)
    if home != scope:
        form.set_shared(case, scope, home, marker, extra, roles)
    if drops:
        other = kind_of(partner_type, 'partner_type')
        place = zone_of(window, session, drops, scope if old not in form.INTERFACES else 'master')
        if scope == 'master' and old not in form.INTERFACES:
            place = 'master'
        if other and KIND_BY_NAME[other].partner:
            raise ValueError('partner_type cannot be a pair. Join the old partner with its own command.')
        if other:
            acts(session, place, other)
            given = condition_values(session, place, place, drops, other, partner_values)
            form.write(case, place, drops, other, given)
        elif partner_values:
            raise ValueError('none takes no values.')
    after = effective(window, session)
    touched = {marker, partner, drops}
    for (place, name), state in after.items():
        if state != before[place, name] and name not in touched:
            raise ValueError(f'This would also change {name} in {place}. Nothing was written.')
        if state != before[place, name] and scope != 'master' and place != scope and name == marker and (
                kind not in form.INTERFACES and old not in form.INTERFACES):
            raise ValueError(f'This would also change {name} in {place}. Nothing was written.')
    return dict(marker=marker, scope=scope, previous=caption, condition=form.caption(session, scope, marker),
                condition_scope=home if kind else None, partner=partner if joins else None, released_partner=drops,
                replaced=replaced, also_removes=list(dict.fromkeys(lost)))


def take_early_type(session, home, scope, kind, values):
    """An inlet or outlet type set before any marker had a condition goes to the first marker that gets one."""
    found = form.aligned(session, scope, kind)
    if not found or not isinstance(values, (dict, type(None))):
        return values
    field, case = found[0], session.case
    key, primary = ALIGNED[field]
    if any(case.get(primary, place).value for place in ('master', *case.zone_scopes())):
        return values
    for place in dict.fromkeys((home, scope)):
        if key in case.keys(place):
            values = {field: case.get(key, place).value[0], **(values or {})}
            case.unset(key, place)
    return values


def type_set(window, marker, kind, values, partner, partner_type, partner_values, options, scope, confirm, outputs=None):
    session = session_of(window)
    view = draft_of(session)
    if kind in FIXED:
        if values:
            raise ValueError(f'{kind} takes no values. Use {real(kind)} to give one.')
        values = {name: 0 for name in FIXED_VALUES[kind]}
    report = change_type(window, view, scope, marker, kind_of(kind), values, partner, partner_type, partner_values,
                         options, outputs)
    changed = bool(difference(session.case, view.case))
    if changed and report['replaced'] and confirm is not True:
        raise ValueError('This replaces '+', '.join(f"{r['condition']} on {r['marker']}" for r in report['replaced'])
                         + (' and removes '+', '.join(report['also_removes']) if report['also_removes'] else '')
                         + '. Set confirm to true to proceed.')
    formula_links.follow(session.case, view.case)
    rows = commit(session, view, 'boundary '+marker, formulas=True)
    return dict(report, changed=changed, changes=rows)


def fields_get(window, marker, scope, kind=None, choice=None):
    session = session_of(window)
    check_scope(session, scope)
    check_marker(window, scope, marker)
    owner, now, held = record(session, scope, marker)
    name = kind_of(kind) if kind is not None else now
    base = dict(marker=marker, scope=scope, condition=name, current=now, condition_scope=owner if now else None,
                partner=held.get('partner') or None, outputs=list(held.get('roles') or ()), values=[], options=[],
                notes=[])
    if name is None:
        base['notes'] = ['No condition is set. Give type to see the values one needs.']
        return base
    spec = KIND_BY_NAME[name]
    base.update(key=spec.key, label=choice_label(session, scope, name), needs_partner=spec.partner)
    if name != now:
        acts(session, scope, name)
        base['partner'] = None
    base['notes'] += form.order(session, scope, marker, name, base['partner'])
    place = owner if name == now else ('master' if name in form.INTERFACES else scope)
    index, head, texts = held_texts(session, place, spec.key, marker) if name == now else (
        form.row(session, place, spec.key, marker)[0], (), ())
    found = form.aligned(session, scope, name)
    if found:
        field, _, options = found
        held_choice = held.get(field) if name == now else None
        if choice is not None and choice not in options:
            raise ValueError(f'choice is one of {", ".join(options)}.')
        base['values'].append(dict(name=field, label='Type of this marker', unit=None, type='enum', choices=options,
                                   value=held_choice))
        if choice and choice != held_choice:
            texts = ()
        choice = choice or held_choice
        if not choice:
            base['notes'].append('The other values depend on '+field+'. Give it as choice.')
    first = form.boxes(session, scope, spec.key, index, (), choice)
    if not found and first and first[0][1] == 'enum':
        if choice is not None and choice not in first[0][2]:
            raise ValueError(f'choice is one of {", ".join(first[0][2])}.')
        if choice and (not texts or texts[0] != choice):
            texts = (choice,)
        if not texts:
            base['notes'].append('The other values depend on '+described(first)[0]['name']+'. Give it as choice.')
        shown = '' if texts and name == now and choice in (None, texts[0]) else choice
        rows = described(form.boxes(session, scope, spec.key, index, (marker, *texts) if texts else ()))
        got = public(rows, texts)
        if shown and got:
            got[0]['value'] = None if name != now else got[0]['value']
        base['values'] += got
    else:
        if choice is not None and not found:
            raise ValueError(f'{spec.label} has no choice of type.')
        base['values'] += public(described(form.boxes(session, scope, spec.key, index, (*head, *texts) if texts else (),
                                                      choice)), texts)
    for field, key, title in form.extras(session, scope, name):
        at, first_names, own = held_texts(session, scope, key, marker) if name == now else (0, (), ())
        cells = form.boxes(session, scope, key, at, (*first_names, *own) if own else ())
        base['options'].append(dict(name=field, key=key, label=title, set=bool(own), values=public(described(cells), own)))
    return base


def turbulence_get(window, marker, scope):
    session = session_of(window)
    state = fields_get(window, marker, scope)
    def get(key):
        return session.case.get(key, scope).value
    model = get('KIND_TURB_MODEL') if get('SOLVER') in ('RANS', 'INC_RANS') else None
    row = next((o for o in state['options'] if o['name'] == 'inlet_turbulent'), None)
    fallback = []
    if row and not row['set']:
        keys = {'SA': ('FREESTREAM_NU_FACTOR',), 'SST': ('FREESTREAM_TURBULENCEINTENSITY', 'FREESTREAM_TURB2LAMVISCRATIO')}
        fallback = [dict(key=k, value=session.case.get(k, scope).raw) for k in keys.get(str(model), ())
                    if session.case.table.has(k)]
    return dict(marker=marker, scope=scope, condition=state['condition'], model=model, applies=bool(row and model),
                set=bool(row and row['set']), values=row['values'] if row else [], free_stream=fallback,
                note=None if row else 'MARKER_INLET_TURBULENT acts for inlets of a turbulent case only.')


def structural_get(window, marker, scope):
    session = session_of(window)
    state = fields_get(window, marker, scope)
    offers = [dict(condition=k.name, label=choice_label(session, scope, k.name), key=k.key) for k in form.kinds(session, scope) if k.name in STRUCTURAL]
    held = state['condition'] in STRUCTURAL
    return dict(marker=marker, scope=scope, condition=state['condition'] if held else None, offered=offers,
                values=state['values'] if held else [], fluid_load='fluid_load' in state['outputs'],
                note=None if offers else 'Structural conditions act with the ELASTICITY solver only.')


def wall_get(window, marker, scope):
    state = fields_get(window, marker, scope)
    if state['condition'] not in WALLS:
        raise ValueError(f'{marker} is not a wall. Its condition is {state["condition"] or "not set"}.')
    session = session_of(window)
    rows, issue = moving_rows(session, scope)
    motion = next((public_motion(session, scope, r) for r in rows if r['marker'] == marker), None)
    return dict(state, motion=motion, motion_issue=issue)


# ------------------------------------------------------------------ periodic
def cyclic_get(window, marker, scope):
    session = session_of(window)
    state = fields_get(window, marker, scope, 'periodic')
    now = state['current'] == 'periodic'
    zone_marks = {}
    zones = geometry(window)
    where = zone_of(window, session, marker, scope)
    for z in zones:
        if len(zones) == 1 or boundary_scope(window, zones, z) in (where, 'master') and any(
                m.name == marker for m in z.markers):
            zone_marks = {m.name: len(m.cells) for m in z.markers}
    size = zone_marks.get(marker)
    rows = []
    for name, faces in zone_marks.items():
        if name == marker:
            continue
        _, kind, held = record(session, where, name)
        mate = held.get('partner') if kind and KIND_BY_NAME[kind].partner else None
        rows.append(dict(marker=name, faces=faces, same_face_count=faces == size, condition=kind,
                         free=mate in (None, marker)))
    return dict(marker=marker, scope=scope, periodic=now, partner=state['partner'] if now else None,
                values=state['values'], candidates=rows,
                match=periodic_match(window, session, scope, marker) if now else None)


def periodic_match(window, session, scope, marker):
    """Geometry check of a stored pair. None when the mesh rows are not available."""
    from .mesh_scale import computed
    from .periodic import check
    owner, kind, _ = record(session, scope, marker)
    _, head, texts = held_texts(session, owner, 'MARKER_PERIODIC', marker)
    zone = next((z for z in geometry(window) if {m.name for m in z.markers} >= set(head)), None)
    if kind != 'periodic' or zone is None or not hasattr(zone, 'points'):
        return None
    reason, _ = check(computed(zone, session.case, owner), *head, tuple(map(float, texts)))
    return dict(matches=not reason, reason=reason or None)


def cyclic_set(window, marker, partner, values, partner_type, scope, confirm):
    done = type_set(window, marker, 'periodic', values, partner, partner_type, None, None, scope, confirm)
    return dict(done, match=periodic_match(window, session_of(window), scope, marker))


# -------------------------------------------------------------------- motion
def system(session, scope):
    return 'us' if session.case.get('SYSTEM_MEASUREMENTS', scope).value == 'US' else 'si'


def motion_unit(session, scope, name):
    unit = MOVING_UNITS.get(name)
    return unit[system(session, scope)] if unit else None


def triple(session, scope, name, given, held=None):
    """Three separate numbers as {x, y, z}. A missing one keeps the held value."""
    unit = motion_unit(session, scope, name)
    if isinstance(given, dict):
        factor = 1.
        if 'unit' in given and given['unit'] != unit:
            if name != 'rotation_rate' or given['unit'] != 'rpm':
                raise ValueError(f'{name} is in {unit} in this case, not {given["unit"]}.')
            factor = tau/60
        parts = {k: v for k, v in given.items() if k != 'unit'}
        if not parts or set(parts)-set('xyz'):
            raise ValueError(f'{name} takes x, y and z.')
        if held is None and set(parts) != set('xyz'):
            raise ValueError(f'{name} needs x, y and z.')
        for k, v in parts.items():
            if type(v) not in (int, float) or not isfinite(v*factor):
                raise ValueError(f'{name} {k} needs one finite number.')
        return tuple(parts[k]*factor if k in parts else held[i] for i, k in enumerate('xyz'))
    raise ValueError(f'{name} takes an object with x, y and z.')


def token(value):
    return getattr(value, 'text', None) or (repr(value) if isinstance(value, (int, float)) else str(value))


def raw(values):
    return '( '+', '.join(map(token, values))+' )'


def vector_out(session, scope, name, values):
    return dict(zip('xyz', map(float, values)), unit=motion_unit(session, scope, name))


def inheriting(session, scope):
    return list(session.case.zone_scopes()) if scope == 'master' else []


def guard_inherited(session, scope, keys):
    """A zone list replaces the Master list, so it is never written by accident."""
    if scope != 'master':
        for key in keys:
            if key not in session.case.keys(scope) and session.case.get(key, scope).is_set:
                raise ValueError(f'{scope} uses {key} from Master. Edit it in Master, or give the zone its own list first.')


def master_question(session, scope, keys):
    """Zones that follow a Master value and so move with it."""
    follow = [s for s in inheriting(session, scope) if any(k not in session.case.keys(s) for k in keys)]
    return ['It also applies to '+', '.join(follow)+', which follow Master.'] if follow else []


def issues_of(session, scope):
    found = []
    get = motion_inputs._get(session.case, scope)
    def add(severity):
        return lambda key, text, lines, source: found.append(
            dict(severity=severity, key=key, message=text, source=f'{source}:{lines}'))
    motion_inputs.audit(get, add('error'), add('note'), single=not session.case.zone_scopes())
    return found


def grid_get(session, scope):
    case = session.case
    kind = case.get('GRID_MOVEMENT', scope).value or 'NONE'
    values, stored = {}, {}
    for name, key in GRID.items():
        held = case.get(key, scope)
        shown = vector_out(session, scope, name, held.value or (0., 0., 0.))
        if name in READS.get(kind, ()):
            values[name] = shown
        elif held.is_set:
            stored[name] = shown
    return kind, values, stored


def definition(session, scope):
    kind, values, stored = grid_get(session, scope)
    case = session.case
    if kind == 'NONE':
        return None
    held = case.get('GRID_MOVEMENT', scope)
    return dict(name=MOTION_NAME, scope=scope, movement=kind, values=values, stored_unused=stored,
                mach_motion=float(case.get('MACH_MOTION', scope).value or 0.) if case.is_set('MACH_MOTION', scope) else None,
                set_in=scope if 'GRID_MOVEMENT' in case.keys(scope) else 'master' if held.is_set else None)


def moving_rows(session, scope):
    """One row per moving marker, or the reason the aligned lists cannot be read."""
    case = session.case
    names = [str(m) for m in case.get('MARKER_MOVING', scope).value or () if str(m) != 'NONE']
    rows = [dict(marker=m) for m in names]
    for field, (key, width, _) in MOVING.items():
        held = case.get(key, scope)
        values = list(held.value or ()) if held.is_set and not isinstance(held.value, (str, int, float)) else (
            [held.value] if held.is_set and held.value is not None else [])
        if not values or not names:
            continue
        step = max(1, width)
        if len(values) != step*len(names):
            return [dict(marker=m) for m in names], (f'{key} has {len(values)} values for {len(names)} moving markers. '
                                                     'SU2 stops on that (CConfig.cpp:4641, 4711-4777).')
        for i, row in enumerate(rows):
            row[field] = tuple(values[step*i:step*i+3]) if width == 3 else values[i]
    if names and any('surface_movement' not in r for r in rows):
        return rows, 'SURFACE_MOVEMENT needs one entry for each marker of MARKER_MOVING (CConfig.cpp:4641).'
    return rows, None


def public_motion(session, scope, row):
    out = dict(boundary=row['marker'], movement=str(row['surface_movement']) if 'surface_movement' in row else None)
    for field, (_, width, _) in MOVING.items():
        if width == 3 and field in row:
            out[field] = vector_out(session, scope, field, row[field])
    if 'move_motion_origin' in row:
        out['move_motion_origin'] = yes(row['move_motion_origin'])
    return out


def yes(value):
    return value is True or str(value).upper() in ('YES', '1', 'TRUE', '1.0')


def write_rows(view, scope, rows):
    """Rewrite the aligned lists together, so each value stays with its marker."""
    case, table = view.case, [('MARKER_MOVING', [r['marker'] for r in rows])]
    for field, (key, width, _) in MOVING.items():
        if not any(field in r for r in rows):
            table.append((key, []))
        elif width == 3:
            table.append((key, [v for r in rows for v in r.get(field, (0., 0., 0.))]))
        elif field == 'move_motion_origin':
            table.append((key, ['1' if yes(r.get(field)) else '0' for r in rows]))
        else:
            table.append((key, [r[field] for r in rows]))
    for key, values in table:
        if values:
            view.write_field(case, key, raw(values), scope, True)
        elif key in case.keys(scope):
            case.unset(key, scope)


def surface_keys():
    return ('MARKER_MOVING', *(key for key, _, _ in MOVING.values()))


def readable(session, scope):
    guard_inherited(session, scope, surface_keys())
    rows, issue = moving_rows(session, scope)
    if issue:
        raise ValueError(issue+' Repair the lists with fields.apply first.')
    return rows


def require_active(session, scope, key):
    if key not in session.active[scope]:
        raise ValueError(f'{key} does not act with the current solver of {scope}.')


def require_time(session, scope, movement, key):
    if not session.case.get('TIME_DOMAIN', scope).value:
        raise ValueError(f'{key}= {movement} needs TIME_DOMAIN= YES. SU2 stops on it in a steady run '
                         '(CConfig.cpp:4668-4685).')


def change_surface(window, view, scope, boundary, values):
    """Edit one moving marker on a draft. Returns the row it had."""
    check_scope(view, scope)
    check_marker(window, scope, boundary)
    values = named_input(values, 'values')
    allowed = {'movement', *(f for f in MOVING if f != 'surface_movement')}
    if not values or set(values)-allowed:
        raise ValueError('values takes '+', '.join(sorted(allowed))+'.')
    require_active(view, scope, 'MARKER_MOVING')
    rows = readable(view, scope)
    held = next((r for r in rows if r['marker'] == boundary), None)
    movement = values.pop('movement', str(held['surface_movement']) if held else None)
    before = deepcopy(held)
    if movement == 'none':
        if values:
            raise ValueError('movement none takes no other values.')
        if held is None:
            raise ValueError(f'{boundary} does not move.')
        write_rows(view, scope, [r for r in rows if r is not held])
        return before
    choices = list(view.options('SURFACE_MOVEMENT', scope))
    if movement not in choices:
        raise ValueError('movement is none or one of '+', '.join(choices)+'. SU2 8.6.0 has no other surface motion '
                         '(option_structure.hpp:899-906).')
    if movement != 'MOVING_WALL':
        require_time(view, scope, movement, 'SURFACE_MOVEMENT')
    unread = [f for f in values if f.startswith(('pitching', 'plunging', 'move_'))] if movement == 'MOVING_WALL' else []
    if unread:
        raise ValueError(f'SU2 does not read {unread[0]} for MOVING_WALL. It takes the origin, rotation and translation '
                         'only (CGeometry.cpp:4056-4058).')
    if movement in motion_inputs.EXTERNAL and values:
        raise ValueError(f'{movement} takes its positions from files, not from values. Name them in DV_FILENAME.')
    row = held if held is not None else dict(marker=boundary)
    row['surface_movement'] = movement
    for field, given in values.items():
        if field == 'move_motion_origin':
            if type(given) is not bool:
                raise ValueError('move_motion_origin is true or false.')
            row[field] = given
        else:
            row[field] = triple(view, scope, field, given, row.get(field))
    flat_mesh(window, scope, row)
    write_rows(view, scope, rows if held is not None else rows+[row])
    return before


def flat_mesh(window, scope, row):
    zones = [z for z in geometry(window) if any(m.name == row['marker'] for m in z.markers)]
    if zones and all(z.ndime == 2 for z in zones):
        for field, bad in (('rotation_rate', (0, 1)), ('translation_rate', (2,)), ('plunging_ampl', (2,)),
                           ('pitching_ampl', (0, 1))):
            if any(float(row[field][i]) for i in bad if field in row):
                raise ValueError(f'{field} leaves the plane of this 2D mesh. '
                                 + ('Rotate about z only.' if bad == (0, 1) else 'Set z to 0.'))


def set_role(view, scope, key, marker, present):
    guard_inherited(view, scope, (key,))
    held = [str(m) for m in view.case.get(key, scope).value or () if str(m) != 'NONE']
    if (marker in held) == present:
        return False
    names = held+[marker] if present else [m for m in held if m != marker]
    if names:
        view.write_field(view.case, key, raw(names), scope, True)
    else:
        view.case.unset(key, scope)
    return True


def change_grid(view, scope, movement, values, replace=False):
    """Set the grid motion of one configuration on a draft."""
    values = named_input(values, 'values')
    require_active(view, scope, 'GRID_MOVEMENT')
    case = view.case
    if movement not in READS:
        raise ValueError('movement is one of '+', '.join(READS)+'. SU2 8.6.0 has no other grid motion '
                         '(option_structure.hpp:883-889).')
    if movement == 'RIGID_MOTION':
        require_time(view, scope, movement, 'GRID_MOVEMENT')
    mach = values.pop('mach_motion', None)
    wrong = [n for n in values if n not in READS[movement]]
    if wrong:
        raise ValueError(f'{movement} does not read {wrong[0]}. It takes '+(', '.join(READS[movement]) or 'no values')+'.')
    if replace:
        clear_grid(view, scope, origin='motion_origin' in values)
    for name, given in values.items():
        key = GRID[name]
        held = case.get(key, scope).value if case.get(key, scope).is_set else None
        view.write_field(case, key, raw(triple(view, scope, name, given, held)), scope, True)
    if mach is not None:
        if type(mach) not in (int, float) or not isfinite(mach) or mach < 0:
            raise ValueError('mach_motion needs one finite number of 0 or more.')
        view.write_field(case, 'MACH_MOTION', repr(mach), scope, True)
    view.write_field(case, 'GRID_MOVEMENT', movement, scope, True)


def clear_grid(view, scope, origin=False):
    """Turn the grid motion off. The origin stays unless it is written again."""
    case = view.case
    keys = [k for n, k in GRID.items() if n != 'motion_origin' or origin]+['MACH_MOTION']
    for key in keys:
        if key in case.keys(scope):
            case.unset(key, scope)
    if 'GRID_MOVEMENT' in case.keys(scope):
        case.unset('GRID_MOVEMENT', scope)
    if (case.get('GRID_MOVEMENT', scope).value or 'NONE') != 'NONE':
        view.write_field(case, 'GRID_MOVEMENT', 'NONE', scope, True)      # Master still sets one


def finish(session, view, scope, label, confirm, reasons):
    changed = bool(difference(session.case, view.case))
    if changed and reasons and confirm is not True:
        raise ValueError(' '.join(reasons)+' Set confirm to true to proceed.')
    rows = commit(session, view, label)
    return dict(changed=changed, changes=rows, motion=motion_state(session, scope))


def motion_state(session, scope):
    rows, issue = moving_rows(session, scope)
    kind = session.case.get('GRID_MOVEMENT', scope).value or 'NONE'
    mode = ('moving_cell_zone' if kind in ZONE_MOTION else 'gust' if kind == 'GUST'
            else 'moving_boundary' if rows or session.case.get('DEFORM_MESH', scope).value else 'none')
    return dict(scope=scope, mode=mode, grid=definition(session, scope),
                moving_boundaries=[public_motion(session, scope, r) for r in rows], list_issue=issue,
                deform_mesh=bool(session.case.get('DEFORM_MESH', scope).value),
                time_domain=bool(session.case.get('TIME_DOMAIN', scope).value), issues=issues_of(session, scope))


def scopes_of(session):
    return list(session.case.zone_scopes()) or ['master']


def mode_plan(session, mode, scope, model=None):
    """The draft and the questions of a change of motion type."""
    check_scope(session, scope)
    if mode not in MODES:
        raise ValueError('mode is one of '+', '.join(MODES)+'.')
    view, now = draft_of(session), motion_state(session, scope)
    if mode != 'moving_cell_zone' and model is not None:
        raise ValueError('model applies to moving_cell_zone only.')
    if mode == 'moving_cell_zone':
        held = now['grid']['movement'] if now['grid'] else None
        if model is None and held not in ZONE_MOTION:
            raise ValueError('Give model: '+', '.join(ZONE_MOTION)+'.')
        if model is not None and model not in ZONE_MOTION:
            raise ValueError('model is one of '+', '.join(ZONE_MOTION)+'.')
        if model and model != held:
            change_grid(view, scope, model, {})
    elif mode == 'moving_boundary':
        if not now['moving_boundaries'] and not now['deform_mesh']:
            raise ValueError('SU2 has no switch for this type. Add a moving boundary with '
                             'dynamic_mesh.moving_boundary.update, which turns it on.')
        clear_grid(view, scope)
    else:
        clear_grid(view, scope)
        guard_inherited(view, scope, surface_keys())
        write_rows(view, scope, [])
        if view.case.get('DEFORM_MESH', scope).value:
            view.case.set('DEFORM_MESH', False, scope)
    changes = difference(session.case, view.case)
    gone = [r['key'] for r in changes if r['before'] is not None and r['key'] != 'DEFORM_MESH']
    reasons = ['This replaces or removes '+', '.join(gone)+'.'] if gone else []
    if any(r['key'] == 'DEFORM_MESH' for r in changes):
        reasons.append('This sets DEFORM_MESH= NO, so the mesh no longer deforms.')
    reasons += master_question(session, scope, [r['key'] for r in changes]) if changes else []
    return view, now, changes, reasons


def grid_edit(window, values, scope, confirm, add):
    session = session_of(window)
    check_scope(session, scope)
    values = named_input(values, 'values')
    held = definition(session, scope)
    if add and held:
        raise ValueError(f'{scope} already has {held["movement"]}. SU2 takes one grid motion for each configuration. '
                         'Use dynamic_mesh.motion_definition.update.')
    if not add and not held:
        raise ValueError(f'{scope} has no grid motion. Use dynamic_mesh.motion_definition.add.')
    movement = values.pop('movement', held['movement'] if held else None)
    if movement is None:
        raise ValueError('Give movement: '+', '.join(READS)+'.')
    view = draft_of(session)
    change_grid(view, scope, movement, values)
    reasons = [] if add else [f'This replaces the {held["movement"]} settings of {scope}.']
    if add:
        # Rates left over from an earlier motion act again, so they are named before anything is written.
        used = {GRID[n] for n in READS[movement]}-{GRID[n] for n in values if n in GRID}
        again = [k for k in sorted(used) if session.case.get(k, scope).is_set and any(session.case.get(k, scope).value)]
        reasons += ['Values that are already set act again: '+', '.join(again)+'.'] if again else []
    return finish(session, view, scope, 'grid motion', confirm,
                  reasons+master_question(session, scope, ('GRID_MOVEMENT',)))


def surface_edit(window, boundary, values, scope, confirm):
    session = session_of(window)
    view = draft_of(session)
    held = change_surface(window, view, scope, boundary, values)
    reasons = [f'This replaces the motion of {boundary}.'] if held else []
    done = finish(session, view, scope, 'moving boundary '+boundary, confirm,
                  reasons+master_question(session, scope, surface_keys()))
    return dict(done, notes=wall_note(session, scope, boundary))


def wall_note(session, scope, boundary):
    rows, _ = moving_rows(session, scope)
    row = next((r for r in rows if r['marker'] == boundary), None)
    if row and str(row.get('surface_movement')) == 'MOVING_WALL' and record(session, scope, boundary)[1] not in (
            'isothermal_wall', 'heatflux_wall', 'heattransfer_wall', 'cht_interface'):
        return [f'{boundary} has no viscous wall condition, so a tangential wall velocity has no effect on it.']
    return []


def motion_preset(window, boundary, name, values, movement, scope, confirm):
    session = session_of(window)
    check_scope(session, scope)
    check_marker(window, scope, boundary)
    values = named_input(values, 'values')
    if name not in PRESETS:
        raise ValueError('preset is one of '+', '.join(PRESETS)+'.')
    wanted = dict(translation={'velocity'}, rotation={'origin', 'axis', 'rpm'},
                  oscillation={'amplitude', 'frequency'}).get(name, set())
    if set(values) != wanted:
        raise ValueError(f'{name} takes '+(', '.join(sorted(wanted)) or 'no values')+'.')
    if name in ('translation', 'rotation') and movement not in ('MOVING_WALL', 'DEFORMING'):
        raise ValueError('Give movement: MOVING_WALL (wall velocity, the mesh stays) or DEFORMING (the mesh follows).')
    if name == 'oscillation' and movement not in (None, 'DEFORMING') or name in ('fixed', 'slip') and movement:
        raise ValueError(f'{name} does not take movement {movement}.')
    view, notes = draft_of(session), []
    rows = readable(view, scope)
    held = next((r for r in rows if r['marker'] == boundary), None)
    listed = [k for k in FACE_ROLES if boundary in map(str, session.case.get(k, scope).value or ())]
    rest = [r for r in rows if r is not held]
    if name in ('fixed', 'slip'):
        if name == 'slip' and not (session.case.get('DEFORM_MESH', scope).value or any(
                str(r.get('surface_movement')) == 'DEFORMING' for r in rest)):
            raise ValueError('Slip acts only when the mesh deforms. Set DEFORM_MESH= YES or move a boundary with '
                             'DEFORMING first.')
        if held:
            write_rows(view, scope, rest)
        for key in FACE_ROLES:
            set_role(view, scope, key, boundary, name == 'slip' and key == FACE_ROLES[1])
        if name == 'fixed':
            notes.append('SU2 holds every marker without a motion in place (CMeshSolver.cpp:700-710).')
    else:
        if held:
            write_rows(view, scope, rest)
        given = dict(movement=movement or 'DEFORMING')
        if name == 'translation':
            given['translation_rate'] = values['velocity']
        elif name == 'rotation':
            axis, rpm = triple(view, scope, 'axis', values['axis']), values['rpm']
            size = hypot(*axis)
            if not size or not isfinite(size) or type(rpm) not in (int, float) or not isfinite(rpm):
                raise ValueError('rotation needs a nonzero axis and one finite rpm.')
            if given['movement'] == 'DEFORMING' and sum(bool(v) for v in axis) != 1:
                raise ValueError('SU2 turns a deforming surface about x, y and z in turn (CMeshSolver.cpp:1103-1230). '
                                 'Use one coordinate axis.')
            rate = [rpm*tau/60*v/size for v in axis]
            given['motion_origin'] = values['origin']
            given['rotation_rate'] = dict(zip('xyz', rate))
        else:
            frequency = values['frequency']
            if type(frequency) not in (int, float) or not isfinite(frequency) or frequency <= 0:
                raise ValueError('frequency needs one positive number in Hz.')
            size = triple(view, scope, 'plunging_ampl', values['amplitude'])
            given['plunging_ampl'] = dict(zip('xyz', size))
            given['plunging_omega'] = {k: tau*frequency if v else 0. for k, v in zip('xyz', size)}
            notes.append('SU2 moves the surface by -amplitude*sin(2*pi*frequency*t) (CMeshSolver.cpp:1356-1358). '
                         'Give a negative amplitude to start the other way.')
        change_surface(window, view, scope, boundary, given)
        if FACE_ROLES[1] in listed:
            set_role(view, scope, FACE_ROLES[1], boundary, False)
    reasons = [f'This replaces the motion of {boundary}.'] if held or listed else []
    done = finish(session, view, scope, 'motion preset '+boundary, confirm,
                  reasons+master_question(session, scope, surface_keys()))
    return dict(done, notes=notes+wall_note(session, scope, boundary))


def model_set(window, model, scope, confirm):
    """Replace the motion of one configuration. A part left out keeps its settings."""
    session = session_of(window)
    check_scope(session, scope)
    model = named_input(model, 'model')
    if not model or set(model)-{'grid', 'moving_boundaries'}:
        raise ValueError('model takes grid and moving_boundaries.')
    view = draft_of(session)
    if 'grid' in model:
        if model['grid'] is None:
            clear_grid(view, scope)
        else:
            grid = named_input(model['grid'], 'grid')
            if set(grid)-{'movement', 'values', 'mach_motion'} or 'movement' not in grid:
                raise ValueError('grid takes movement, values and mach_motion.')
            values = named_input(grid.get('values'), 'values')
            if grid.get('mach_motion') is not None:
                values['mach_motion'] = grid['mach_motion']
            change_grid(view, scope, grid['movement'], values, replace=True)
    if 'moving_boundaries' in model:
        listed = model['moving_boundaries']
        if not isinstance(listed, list) or not all(isinstance(r, dict) and isinstance(r.get('boundary'), str) for r in listed):
            raise ValueError('moving_boundaries is a list of objects with boundary, movement and values.')
        if len({r['boundary'] for r in listed}) != len(listed):
            raise ValueError('Name each boundary once.')
        guard_inherited(view, scope, surface_keys())
        write_rows(view, scope, [])
        for row in listed:
            change_surface(window, view, scope, row['boundary'],
                           {k: v for k, v in row.items() if k != 'boundary' and v is not None})
    changes = difference(session.case, view.case)
    gone = [r['key'] for r in changes if r['before'] is not None]
    return finish(session, view, scope, 'motion model', confirm,
                  (['This replaces or removes '+', '.join(gone)+'.'] if gone else [])
                  + (master_question(session, scope, [r['key'] for r in changes]) if changes else []))


# ------------------------------------------------------------- zone coupling
COUPLINGS = {'cht': 'cht_interface', 'fluid': 'fluid_interface'}


def coupled_pairs(window, session):
    case, found = session.case, {}
    for key in ('MARKER_CHT_INTERFACE', 'MARKER_FLUID_INTERFACE', 'MARKER_ZONE_INTERFACE'):
        for scope in case.scopes():
            if key not in case.keys(scope):
                continue
            for pair in case.get(key, scope).value or ():
                a, b = map(str, tuple(pair)[:2])
                row = found.setdefault(frozenset((a, b)), dict(marker=a, partner=b, kind=None, zone_interface=False, stored=[]))
                row['stored'].append(dict(key=key, scope=scope))
                if key == 'MARKER_ZONE_INTERFACE':
                    row['zone_interface'] = True
                else:
                    row['kind'] = 'cht' if 'CHT' in key else 'fluid'
    for row in found.values():
        places = []
        for name in (row['marker'], row['partner']):
            places.append([s for s in scopes_of(session) if name in markers(window, s)])
        row['zones'] = [p[0] if len(p) == 1 else None for p in places]
        row['issues'] = [f'{n} is in no zone of the mesh.' if not p else f'{n} is in {len(p)} zones.'
                         for n, p in zip((row['marker'], row['partner']), places) if len(p) != 1]
        if row['kind'] and not row['zone_interface']:
            row['issues'].append('The pair is missing in MARKER_ZONE_INTERFACE, so SU2 transfers nothing between them.')
    return list(found.values())


def coupling_get(window, region):
    session = session_of(window)
    zones = scopes_of(session)
    if region is not None and region not in zones:
        raise ValueError(f'{region!r} is not a zone configuration. Use '+', '.join(zones)+'.')
    rows = [r for r in coupled_pairs(window, session) if region is None or region in r['zones']]
    return dict(zones=zones, single_zone=len(zones) == 1, pairs=rows,
                settings=[dict(key=k, value=session.case.get(k).raw, set=session.case.is_set(k, 'master'))
                          for k in ('MULTIZONE', 'KIND_INTERPOLATION', 'CHT_COUPLING_METHOD')])


def ownership(window):
    session = session_of(window)
    pairs = coupled_pairs(window, session)
    rows = []
    for scope in scopes_of(session):
        mine = [r for r in pairs if scope in r['zones']]
        rows.append(dict(zone=scope, solver=session.case.get('SOLVER', scope).value,
                         neighbours=sorted({z for r in mine for z in r['zones'] if z and z != scope}),
                         entries=[dict(marker=r['marker'], partner=r['partner'], kind=r['kind']) for r in mine],
                         stored=sorted({s['scope'] for r in mine for s in r['stored']})))
    return dict(rows=rows)


def coupling_save(window, marker, partner, kind, remove, confirm):
    session = session_of(window)
    zones = list(session.case.zone_scopes())
    if len(zones) < 2:
        raise ValueError('Coupling needs a case with two or more zone configurations.')
    if kind is not None and kind not in COUPLINGS:
        raise ValueError('kind is cht, fluid or null for MARKER_ZONE_INTERFACE alone.')
    if type(remove) is not bool:
        raise ValueError('remove is true or false.')
    places = [zone_of(window, session, n, 'master') for n in (marker, partner)]
    if places[0] == places[1]:
        raise ValueError('Coupling joins markers of two different zones.')
    foreign = [s for s in zones if 'MARKER_ZONE_INTERFACE' in session.case.keys(s)]
    if foreign:
        raise ValueError(f'{foreign[0]} has its own MARKER_ZONE_INTERFACE. SU2Flow keeps the pairs in Master. '
                         'Move that list first.')
    view = draft_of(session)
    held = [tuple(map(str, tuple(p)[:2])) for p in view.case.get('MARKER_ZONE_INTERFACE').value or ()]
    here = [p for p in held if set(p) == {marker, partner}]
    rest = [p for p in held if set(p) != {marker, partner}]
    replaced = []
    _, now, fields = record(session, places[0], marker)
    joined = now in form.INTERFACES and fields.get('partner') == partner
    def pairs(rows):
        if rows:
            view.write_field(view.case, 'MARKER_ZONE_INTERFACE', raw([n for p in rows for n in p]), 'master', True)
        elif 'MARKER_ZONE_INTERFACE' in view.case.keys('master'):
            view.case.unset('MARKER_ZONE_INTERFACE', 'master')
    if remove:
        if kind is not None:
            raise ValueError('Leave kind out when you remove a pair.')
        if not here and not joined:
            raise ValueError(f'{marker} and {partner} are not coupled.')
        pairs(rest)
        if joined:
            change_type(window, view, places[0], marker, None, partner_type='none')
        replaced = [f'the coupling of {marker} and {partner}']
    else:
        busy = [n for p in rest for n in p if n in (marker, partner)]
        if busy:
            raise ValueError(f'{busy[0]} is already coupled to another marker. Remove that pair first.')
        if kind:
            pairs(rest)
            report = change_type(window, view, places[0], marker, COUPLINGS[kind], partner=partner) if not (
                joined and now == COUPLINGS[kind]) else dict(replaced=[])
            replaced = [f"{r['condition']} on {r['marker']}" for r in report['replaced']]
        order = held if here else held+[(marker, partner)]
        if kind and not (joined and now == COUPLINGS[kind]) and any(
                contact_pairs.KEY in view.case.keys(s) for s in view.case.scopes()):
            # SU2 finds the contact resistances only when the CHT pairs come first.
            heat = [set(p) for p in contact_pairs.pairs(view.case, 'MARKER_CHT_INTERFACE')]
            order = [p for p in rest if set(p) in heat]+(here or [(marker, partner)])+[p for p in rest if set(p) not in heat]
        pairs(order)
    leaves = joined and now == 'cht_interface' and kind != 'cht' and (remove or kind)
    dropped = contact_pairs.follow(session.case, view.case, frozenset((marker, partner)) if leaves else None)
    if difference(session.case, view.case) and replaced and confirm is not True:
        raise ValueError('This replaces '+', '.join(replaced)+'. Set confirm to true to proceed.')
    rows = commit(session, view, 'zone coupling '+marker)
    notes = []
    if remove and joined:
        notes.append(f'{marker} and {partner} have no condition now. Set one on each before the next run.')
    notes += [f'The contact resistance {v:g} of {marker} and {partner} is removed too.' for v in dropped]
    if kind == 'cht' and not (joined and now == COUPLINGS[kind]):
        given, count = session.case.get(contact_pairs.KEY).value or (), len(contact_pairs.pairs(session.case, 'MARKER_CHT_INTERFACE'))
        if len(given) == 1 and given[0] and count > 1:
            notes.append(f'The one contact resistance {given[0]:g} acts on {marker} and {partner} too.')
        elif 1 < len(given) < count:
            notes.append(f'Enter the contact resistance of {marker} and {partner} in {contact_pairs.KEY}. '
                         'SU2 needs one value for all CHT pairs or one for each.')
    if not remove and not several_zones(session.case):
        notes.append('MULTIZONE is NO, so SU2 does not solve the zones together.')
    return dict(changed=bool(rows), changes=rows, pairs=coupled_pairs(window, session), notes=notes)


# ------------------------------------------------------------------ hand-off
def handoff(window):
    info = getattr(window, 'su2_handoff', None)
    if not loaded(window) or not info:
        raise ValueError('Load a FoamMesh project first.')
    return info


def items(info, kind):
    from su2flow_ui.mesh.handoff_items import CarriedItem
    rows = (info['manifest'].get('setup') or {}).get(kind) or []
    return [CarriedItem.fromSetup(kind, r) for r in rows if isinstance(r, dict)]


def datums(window, kind=''):
    from su2flow_ui.mesh import handoff_items as hd
    if kind not in ('', *hd.KINDS):
        raise ValueError('kind is empty or one of '+', '.join(hd.KINDS)+'.')
    found, skipped = [], []
    for item in items(handoff(window), 'datums'):
        datum = None if item.failed else hd.datumOf(item)
        if datum is None:
            skipped.append(dict(name=item.name or item.id or '?',
                                reason=item.reason or ('FoamMesh check failed' if item.failed else 'kind or vectors not readable')))
        elif not kind or datum.kind == kind:
            found.append(datum.toDict())
    return dict(datums=found, skipped=skipped)


def bodies(window):
    info = handoff(window)
    manifest = info['manifest']
    regions = items(info, 'regions')
    def usable(item, key):
        return None if item.failed else item.data.get(key)
    return dict(
        materials=[dict(region=r.data.get('region'), carried=usable(r, 'material'), density=usable(r, 'density'),
                        failed=r.failed, reason=r.reason or None) for r in regions if r.data.get('material') is not None],
        bodies=[dict(id=r.id, name=r.name, region=r.data.get('region'), mass=usable(r, 'mass'), centre=usable(r, 'centre'),
                     inertia=usable(r, 'inertia'), failed=r.failed, reason=r.reason or None)
                for r in regions if r.data.get('mass') is not None or r.data.get('inertia') is not None],
        porous_zones=[dict(region=z.get('region'), zone=z.get('name')) for z in manifest.get('zones') or []
                      if isinstance(z, dict) and z.get('purpose') == 'porous'],
        jump_surfaces=[dict(name=j.name, data=j.data, failed=j.failed, reason=j.reason or None)
                       for j in items(info, 'jumpSurfaces')],
        notes=['Nothing here is written. SU2 8.6.0 has no six-degree-of-freedom solver, so mass and inertia are for reading only.',
               'The file gives densities without a unit.'])


def offers(window, flow_rate=None, marker=None):
    from .mesh_setup import frame_review
    info = handoff(window)
    manifest, setup = info['manifest'], info['manifest'].get('setup') or {}
    names = [p['name'] for p in manifest['patches']]
    if marker is not None and marker not in names:
        raise ValueError(f'{marker!r} is not in the FoamMesh file.')
    if flow_rate is not None and (type(flow_rate) not in (int, float) or not isfinite(flow_rate)):
        raise ValueError('flow_rate needs one finite number in m³/s.')
    openings = []
    for item in items(info, 'surfaces'):
        name = item.data.get('patch') or item.data.get('surfaceName')
        name = name.get('patch') if isinstance(name, dict) else name
        area = item.number('area')
        if item.failed or name not in names or marker not in (None, name) or not area or area <= 0:
            continue
        row = dict(marker=name, area=area, normal=item.vector('normal'), hydraulic_diameter=item.number('hydraulicDiameter'))
        if flow_rate is not None:
            row.update(flow_rate=flow_rate, mean_velocity=flow_rate/area)
        openings.append(row)
    return dict(dimension=geometry(window)[0].ndime,
                rotating_parts=[dict(origin=i.data.get('origin'), axis=i.data.get('axis'), walls=i.data.get('walls'))
                                for i in items(info, 'rotatingParts') if not i.failed],
                domain=setup.get('domain') or {}, frame=setup.get('frame') or {}, openings=openings,
                roles={k: v or None for k, v in info['roles'].items() if marker in (None, k)},
                applied=dict(info['written']), frame_review=frame_review(setup) or None, notes=list(info['notes']))


def import_summary(window):
    from .mesh_handoff import grade
    info = handoff(window)
    m = info['manifest']
    return dict(filename=info['filename'], producer=m.get('producer'), revision=m['mesh']['revision'],
                mesh=mesh_info(window), regions=m.get('regions') or [], filled=dict(info['written']),
                left_for_you=list(info['notes']), without_condition=[k for k, v in info['roles'].items() if not v],
                validation=m.get('validation') or {}, mesh_grade=grade(m), revision_review=info.get('revision_review'))


def import_plan(window, format, path):
    from .original_commands_more import ready_for_mesh
    file = mesh_file(window, format, path)
    try:
        ready_for_mesh(window)
        blocked = None
    except ValueError as exc:
        blocked = str(exc)
    keys = {'su2': [], 'cgns': ['MESH_FORMAT', 'MESH_FILENAME'],
            'foammesh': ['MESH_FORMAT', 'MESH_FILENAME', 'keys the file carries']}[format]
    return dict(format=format, name=file.name, can_run=blocked is None, blocked_by=blocked, replaces_mesh=False,
                deletes_results=False, writes=keys,
                notes=['mesh.import.run needs a project without a mesh. mesh.replace.preview shows what another mesh changes.'])


# --------------------------------------------------------------- setup rules
def pages(session):
    return {p.id: (p.title, [e.key for panel in p.panels for g in panel.groups for e in g.items])
            for section in session.nav.sections if section.id == 'setup' for p in section.pages}


def setup_fields(window, page, scope):
    session = session_of(window)
    check_scope(session, scope)
    known = pages(session)
    if page and page not in known:
        raise ValueError(f'{page!r} is not a Setup page. Use '+', '.join(known)+'.')
    rows = []
    for ident, (label, keys) in known.items():
        for key in dict.fromkeys(keys) if page in ('', ident) else ():
            held = session.case.get(key, scope)
            rows.append(dict(id=key, page=ident, page_label=label, active=key in session.active[scope],
                             set=bool(held.is_set), value=held.raw, kind=session.case.table.get(key).codec,
                             options=list(session.options(key, scope) or ()) if page else None))
    return rows


def imagined(session, scope, solver):
    """The case with another solver, without touching the open one."""
    check_scope(session, scope)
    if solver not in session.options('SOLVER', scope):
        raise ValueError(f'{solver!r} is not a solver of SU2 8.6.0.')
    view = draft_of(session)
    view.write_field(view.case, 'SOLVER', solver, scope)
    view.active = {s: set(view.case.applicable(s)) for s in view.case.scopes()}
    return view


def free_stream(session, scope):
    check_scope(session, scope)
    if any(k.name == 'farfield' for k in form.kinds(session, scope)):
        return ''
    return f'MARKER_FAR does not act with SOLVER= {session.case.get("SOLVER", scope).value}.'


def case_state(window, scope):
    session = session_of(window)
    check_scope(session, scope)
    from .operating import FLOW, INC, energy
    def get(key):
        return session.case.get(key, scope).value
    solver = get('SOLVER')
    on, reason = energy(session.case, scope)
    return dict(scope=scope, solver=solver, flow=solver in FLOW, incompressible=solver in INC,
                compressible=solver in FLOW and solver not in INC, energy=on, energy_reason=reason,
                turbulence_model=get('KIND_TURB_MODEL') if solver in ('RANS', 'INC_RANS') else None,
                species=get('KIND_SCALAR_MODEL'), radiation=get('RADIATION_MODEL'), time_domain=bool(get('TIME_DOMAIN')),
                multizone=bool(session.case.get('MULTIZONE').value), zones=list(session.case.zone_scopes()),
                motion=motion_state(session, scope)['mode'])


def density_keys(session, scope):
    solver = session.case.get('SOLVER', scope).value or ''
    if solver.startswith('INC_'):
        return 'INC_DENSITY_MODEL', ('INC_DENSITY_INIT', 'FLUID_MODEL', 'MOLECULAR_WEIGHT', 'THERMODYNAMIC_PRESSURE')
    if solver in ('ELASTICITY', 'HEAT_EQUATION'):
        return None, ('MATERIAL_DENSITY',)
    if solver.startswith('NEMO_'):
        return None, ('GAS_MODEL', 'GAS_COMPOSITION')
    return 'FLUID_MODEL', ('GAMMA_VALUE', 'GAS_CONSTANT', 'CRITICAL_TEMPERATURE', 'CRITICAL_PRESSURE', 'ACENTRIC_FACTOR')


def density(window, scope):
    session = session_of(window)
    check_scope(session, scope)
    model, keys = density_keys(session, scope)
    rows = [dict(key=k, value=session.case.get(k, scope).raw, set=bool(session.case.get(k, scope).is_set))
            for k in keys if session.case.table.has(k) and k in session.active[scope]]
    return dict(scope=scope, specification=dict(key=model, value=session.case.get(model, scope).raw) if model else None,
                values=rows)


def material_exists(mid):
    from . import fluid_models, liquid_properties, materials, solid_materials, transport
    if not isinstance(mid, str) or not mid.strip():
        raise ValueError('mid is the id or name of a library material.')
    found = []
    for name, module in (('gases', materials), ('liquids', liquid_properties), ('transport', transport),
                         ('solids', solid_materials), ('fluid models', fluid_models)):
        if any(mid in (r.get('id'), r.get('name'), r.get('material')) for r in module.catalogue()):
            found.append(name)
    return dict(exists=bool(found), libraries=found)


def radiating(window, scope):
    session = session_of(window)
    check_scope(session, scope)
    on = session.case.get('RADIATION_MODEL', scope).value == 'P1'
    given = {str(r.marker): float(r.values[0]) for r in session.case.get('MARKER_EMISSIVITY', scope).value or ()}
    rows = []
    for name in markers(window, scope):
        _, kind, _ = record(session, scope, name)
        if on and kind in RADIATING:
            rows.append(dict(marker=name, condition=kind, emissivity=given.get(name, 0.), set=name in given,
                             uses_wall_temperature=kind != 'farfield'))
    return dict(radiation_model=session.case.get('RADIATION_MODEL', scope).value, markers=rows,
                note='SU2 takes 0 for a marker without an emissivity (CConfig.cpp:10425-10430).' if on else
                'Radiation is off. SU2 8.6.0 has the P1 model and no view factors.')


# ------------------------------------------------------------------- commands
def commands(window):
    def refuse(reason):
        raise ValueError(reason)

    # boundary
    def fields_read(marker, scope='master', type=None, choice=None):
        return fields_get(window, marker, scope, type, choice)

    def turbulence(marker, scope='master'):
        return turbulence_get(window, marker, scope)

    def structural(marker, scope='master'):
        return structural_get(window, marker, scope)

    def wall(marker, scope='master'):
        return wall_get(window, marker, scope)

    def set_type(marker, type, values=None, partner=None, partner_type=None, partner_values=None, options=None,
                 scope='master', confirm=False, outputs=None):
        return type_set(window, marker, type, values, partner, partner_type, partner_values, options, scope, confirm,
                        outputs)

    def periodic_get(marker, scope='master'):
        return cyclic_get(window, marker, scope)

    def periodic_set(marker, partner, values=None, partner_type=None, scope='master', confirm=False):
        return cyclic_set(window, marker, partner, values, partner_type, scope, confirm)

    # motion
    def model_get():
        session = session_of(window)
        return dict(configurations=[motion_state(session, s) for s in scopes_of(session)])

    def motion_model(model, scope='master', confirm=False):
        return model_set(window, model, scope, confirm)

    def definitions(scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        held = definition(session, scope)
        return dict(scope=scope, definitions=[held] if held else [], new_name=None if held else MOTION_NAME,
                    movements={m: list(v) for m, v in READS.items()}, issues=issues_of(session, scope))

    def named(name):
        if name != MOTION_NAME:
            raise ValueError(f'SU2 has one grid motion for each configuration. Its name here is {MOTION_NAME}.')

    def definition_add(values, scope='master', confirm=False):
        return grid_edit(window, values, scope, confirm, True)

    def definition_update(name, values, scope='master', confirm=False):
        named(name)
        return grid_edit(window, values, scope, confirm, False)

    def definition_remove(name, scope='master', confirm=False):
        named(name)
        session = session_of(window)
        check_scope(session, scope)
        held = definition(session, scope)
        if not held:
            raise ValueError(f'{scope} has no grid motion.')
        confirmed(confirm)
        view = draft_of(session)
        clear_grid(view, scope)
        return finish(session, view, scope, 'remove grid motion', confirm, [])

    def type_get(scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        return motion_state(session, scope)

    def type_plan(mode, scope='master', model=None):
        session = session_of(window)
        _, now, changes, reasons = mode_plan(session, mode, scope, model)
        return dict(scope=scope, mode=mode, current=now['mode'], changed=bool(changes), changes=changes,
                    question=' '.join(reasons) or None)

    def motion_type(mode, scope='master', model=None, confirm=False):
        session = session_of(window)
        view, _, _, reasons = mode_plan(session, mode, scope, model)
        return finish(session, view, scope, 'motion type', confirm, reasons)

    def moving_list(scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        rows, issue = moving_rows(session, scope)
        by_name = {r['marker']: public_motion(session, scope, r) for r in rows}
        listed = {k: [str(m) for m in session.case.get(k, scope).value or ()] for k in FACE_ROLES}
        return dict(scope=scope, boundaries=[dict(
            by_name.get(name, dict(boundary=name, movement=None)), moving=name in by_name,
            deform_mesh=name in listed[FACE_ROLES[0]], slip=name in listed[FACE_ROLES[1]])
            for name in markers(window, scope)], movements=list(session.options('SURFACE_MOVEMENT', scope)),
            units={f: motion_unit(session, scope, f) for f, (_, width, _) in MOVING.items() if width == 3},
            list_issue=issue, issues=issues_of(session, scope))

    def moving_update(boundary, values, scope='master', confirm=False):
        return surface_edit(window, boundary, values, scope, confirm)

    def moving_preset(boundary, preset, values=None, movement=None, scope='master', confirm=False):
        return motion_preset(window, boundary, preset, values, movement, scope, confirm)

    def regions():
        session = session_of(window)
        zones = geometry(window)
        rows = []
        for z in zones:
            scope = boundary_scope(window, zones, z)
            rows.append(dict(region=region_name(zones, z), scope=scope, dimension=z.ndime,
                             solver=session.case.get('SOLVER', scope).value, mode=motion_state(session, scope)['mode']))
        return rows

    # mesh
    def handoff_bodies():
        return bodies(window)

    def handoff_datums(kind=''):
        return datums(window, kind)

    def handoff_offers(flow_rate=None, marker=None):
        return offers(window, flow_rate, marker)

    async def foammesh_check(path):
        return await asyncio.to_thread(inspect, 'foammesh', mesh_file(window, 'foammesh', path))

    def plan(format, path):
        return import_plan(window, format, path)

    def status():
        info = mesh_info(window)
        return dict(state='imported' if info['has_mesh'] else 'idle', mesh=info,
                    handoff=bool(info['has_mesh'] and getattr(window, 'su2_handoff', None)))

    def summary():
        return import_summary(window)

    def quality_last():
        from su2flow_ui.commands.mesh.check_mesh import check_result_dict, lastResult
        return check_result_dict(lastResult())

    # coupling
    def coupled(region=None):
        return coupling_get(window, region)

    def owners():
        return ownership(window)

    def coupled_save(marker, partner, kind=None, remove=False, confirm=False):
        return coupling_save(window, marker, partner, kind, remove, confirm)

    # setup
    def fields_list(page='', scope='master'):
        return setup_fields(window, page, scope)

    def offered_types(marker, scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        check_marker(window, scope, marker)
        return [r['condition'] for r in offered(session, scope, marker)[1]]

    def field_validate(field_id, scope, value):
        session = session_of(window)
        check_scope(session, scope)
        if not isinstance(field_id, str) or not session.case.table.has(field_id):
            raise ValueError(f'{field_id!r} is not an SU2 8.6.0 option.')
        found = try_fields(window, [dict(scope=scope, key=field_id, value=value)])
        return dict(found, active=field_id in session.active[scope])

    def density_specs(scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        model, _ = density_keys(session, scope)
        return dict(key=model, options=list(session.options(model, scope)) if model else [],
                    note=None if model else 'This solver has no choice of density model.')

    def density_read(scope='master'):
        return density(window, scope)

    def participating(region='master'):
        return radiating(window, region)

    def state(scope='master'):
        return case_state(window, scope)

    def first_refusal(refusals):
        if not isinstance(refusals, list):
            raise ValueError('refusals is a list.')
        return next((r for r in refusals if r), None)

    def stream_for(solver, scope='master'):
        return not free_stream(imagined(session_of(window), scope, solver), scope)

    def types_for(solver, scope='master'):
        return [k.name for k in form.kinds(imagined(session_of(window), scope, solver), scope)]

    def stream_now(scope='master'):
        return not free_stream(session_of(window), scope)

    def stream_refusal(scope='master'):
        return free_stream(session_of(window), scope)

    def temperature(kind, data):
        from su2flow_ui.services.boundary_rules import positive_absolute_temperature
        if kind not in ('piecewiseLinear', 'polynomial', 'spatial'):
            raise ValueError('kind is piecewiseLinear, polynomial or spatial.')
        return positive_absolute_temperature(kind, data)

    def refuse_stream(boundary_type, scope='master'):
        reason = free_stream(session_of(window), scope)
        if boundary_type in ('freeStream', 'farfield', 'MARKER_FAR') and reason:
            raise ValueError(reason)
        return dict(offered=True)

    # contracts
    def text(description, **more):
        return dict(type='string', nullable=False, description=description, **more)

    def obj(description, nullable=True):
        return dict(type='object', nullable=nullable, description=description)

    marker = text('Exact SU2 marker name.')
    boundary = text('Exact SU2 marker name.')
    named_values = 'One entry for each value, by the names of boundary.fields.get. A number, or value and unit.'
    confirm = {**CONFIRM, 'description': 'Set true to replace or remove settings that exist.'}
    condition = text('Condition name or MARKER_ key from boundary.type.offered, or none.')
    mode = text('Motion type.', choices=list(MODES))
    model = dict(type='string', nullable=True, choices=list(ZONE_MOTION), description='Grid motion for moving_cell_zone.')
    ANY = dict(type=['object', 'null'])
    fields_out = result('Values of the condition by name, with label, unit, choices and the stored value.', marker=TEXT,
                        scope=TEXT, condition=NOTE, current=NOTE, values=OBJECTS, options=OBJECTS, partner=NOTE, notes=NAMES,
                        condition_scope=NOTE, key=NOTE, label=NOTE, needs_partner=FLAG, outputs=NAMES)
    type_out = result('The condition now, what it replaced and the changed keys. One undo step.', marker=TEXT, scope=TEXT,
                      condition=TEXT, previous=TEXT, changed=FLAG, partner=NOTE, released_partner=NOTE, replaced=OBJECTS,
                      also_removes=NAMES, changes=OBJECTS, condition_scope=NOTE)
    motion_out = result('The changed keys and the complete motion that results. One undo step.', changed=FLAG,
                        changes=OBJECTS, motion=dict(type='object'))
    state_out = result('Motion type, grid motion, moving boundaries and problems SU2 would not report.', scope=TEXT,
                       mode=TEXT, grid=ANY, moving_boundaries=OBJECTS, list_issue=NOTE, deform_mesh=FLAG, time_domain=FLAG,
                       issues=OBJECTS)
    grid_values = obj('movement and any of '+', '.join(GRID)+', mach_motion. A vector is x, y and z. rotation_rate also '
                      'takes unit rpm.', False)
    name = text(f'Always {MOTION_NAME}.')
    fmt = text('Format of the mesh file.', choices=['su2', 'cgns', 'foammesh'])
    path = text('Mesh file inside the project folder, as a relative path.')
    table = {
        'boundary.fields.get': (fields_read, fields_out, dict(marker=marker, scope=SCOPE, type=dict(
            type='string', nullable=True, description='Another condition to describe. Omit it for the current one.'),
            choice=dict(type='string', nullable=True, description='Inlet, outlet, Riemann or Giles type to describe.'))),
        'boundary.turbulence.get': (turbulence, result('Inlet turbulence values of the marker.', marker=TEXT, model=NOTE,
                                                       applies=FLAG, set=FLAG, values=OBJECTS, free_stream=OBJECTS,
                                                       scope=TEXT, condition=NOTE, note=NOTE),
                                    dict(marker=marker, scope=SCOPE)),
        'boundary.structural.get': (structural, result('Structural condition of the marker.', marker=TEXT, condition=NOTE,
                                                       offered=OBJECTS, values=OBJECTS, fluid_load=FLAG,
                                                       scope=TEXT, note=NOTE),
                                    dict(marker=marker, scope=SCOPE)),
        'boundary.wall.get': (wall, result('Wall condition with its options and its motion.', marker=TEXT, condition=NOTE,
                                           values=OBJECTS, options=OBJECTS, motion=ANY), dict(marker=marker, scope=SCOPE)),
        'boundary.type.set': (set_type, type_out, dict(
            marker=marker, type=condition, values=obj(named_values),
            partner=dict(type='string', nullable=True, description='Second marker of a condition that joins two.'),
            partner_type=dict(type='string', nullable=True, description=(
                'New condition of the old partner when the change breaks a pair, or none.')),
            partner_values=obj('Values of partner_type.'),
            options=obj('Optional records such as wall_function, roughness, emissivity or inlet_turbulent. null removes one.'),
            outputs=dict(type='array', nullable=True, schema=dict(items=dict(type='string', enum=[n for n, _ in form.ROLES])),
                         description=('Boxes of the boundary form that are on: monitoring (forces), plotting (surface '
                                      'output) and analyze (surface averages). Omit it to keep them, [] clears all three.')),
            scope=SCOPE, confirm=confirm)),
        'boundary.cyclic.get': (periodic_get, result(
            'Periodic partner, its nine values, the markers it can pair with and the geometry check.', marker=TEXT,
            scope=TEXT, periodic=FLAG, partner=NOTE, values=OBJECTS, candidates=OBJECTS, match=ANY), dict(marker=marker, scope=SCOPE)),
        'boundary.cyclic.set': (periodic_set, type_out, dict(
            marker=marker, partner=text('Second marker of the periodic pair.'), values=obj(
                'rotation_centre_x to z, rotation_angles_x to z in degrees and translation_x to z. All nine for a new pair.'),
            partner_type=dict(type='string', nullable=True, description='New condition of an old partner, or none.'),
            scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.model.get': (model_get, result('Motion of every configuration.', configurations=OBJECTS), {}),
        'dynamic_mesh.model.set': (motion_model, motion_out, dict(model=obj(
            'grid (movement, values, mach_motion, or null) and moving_boundaries (the whole list). A part left out stays.',
            False), scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.motion_definition.list': (definitions, result(
            'The grid motion, or none, and what each movement reads.', scope=TEXT, definitions=OBJECTS, new_name=NOTE,
            movements=dict(type='object'), issues=OBJECTS), dict(scope=SCOPE)),
        'dynamic_mesh.motion_definition.add': (definition_add, motion_out,
                                               dict(values=grid_values, scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.motion_definition.update': (definition_update, motion_out,
                                                  dict(name=name, values=grid_values, scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.motion_definition.remove': (definition_remove, motion_out,
                                                  dict(name=name, scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.motion_type.get': (type_get, state_out, dict(scope=SCOPE)),
        'dynamic_mesh.motion_type.plan': (type_plan, result('What the change writes and asks.', scope=TEXT, mode=TEXT,
                                                            current=TEXT, changed=FLAG, changes=OBJECTS, question=NOTE),
                                          dict(mode=mode, scope=SCOPE, model=model)),
        'dynamic_mesh.motion_type.set': (motion_type, motion_out, dict(mode=mode, scope=SCOPE, model=model, confirm=confirm)),
        'dynamic_mesh.moving_boundary.list': (moving_list, result('Every marker with its motion.', scope=TEXT,
                                                                  boundaries=OBJECTS, movements=NAMES, units=dict(type='object'),
                                                                  list_issue=NOTE, issues=OBJECTS),
                                              dict(scope=SCOPE)),
        'dynamic_mesh.moving_boundary.update': (moving_update, motion_out, dict(boundary=boundary, values=obj(
            'movement and any of motion_origin, translation_rate, rotation_rate, pitching_*, plunging_* (x, y, z) and '
            'move_motion_origin. movement none stops the motion.', False), scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.moving_boundary.preset': (moving_preset, motion_out, dict(
            boundary=boundary, preset=text('Preset.', choices=list(PRESETS)), values=obj(
                'translation: velocity. rotation: origin, axis and rpm. oscillation: amplitude and frequency in Hz.'),
            movement=dict(type='string', nullable=True, choices=['MOVING_WALL', 'DEFORMING'],
                          description='Needed for translation and rotation.'), scope=SCOPE, confirm=confirm)),
        'dynamic_mesh.regions.list': (regions, listing('Mesh zones: region, scope, dimension, solver and motion type.'), {}),
        'mesh.handoff.bodies': (handoff_bodies, result('Bodies and regions of the FoamMesh file. Nothing is written.',
                                                       materials=OBJECTS, bodies=OBJECTS, porous_zones=OBJECTS,
                                                       jump_surfaces=OBJECTS, notes=NAMES), {}),
        'mesh.handoff.datums': (handoff_datums, result('Usable datums, and the skipped ones with the reason.',
                                                       datums=OBJECTS, skipped=OBJECTS),
                                dict(kind=text('point, axis, plane or frame. Empty for all.'))),
        'mesh.handoff.offers': (handoff_offers, result(
            'What the FoamMesh file offers. Nothing is written.', dimension=dict(type='integer'), rotating_parts=OBJECTS,
            openings=OBJECTS, roles=dict(type='object'), applied=dict(type='object'), notes=NAMES), dict(
                flow_rate=dict(type='number', nullable=True, description='Volume flow in m^3/s. Adds the mean velocity.'),
                marker=dict(type='string', nullable=True, description='Only this marker.'))),
        'mesh.import.foammesh.check': (foammesh_check, result('Counts and notes of the file. Nothing is imported.',
                                                              format=TEXT, name=TEXT, zones=OBJECTS, notes=NAMES),
                                       dict(path=path)),
        'mesh.import.plan': (plan, result('Whether mesh.import.run can start and what it writes.', format=TEXT, name=TEXT,
                                          can_run=FLAG, blocked_by=NOTE, replaces_mesh=FLAG, deletes_results=FLAG,
                                          writes=NAMES, notes=NAMES), dict(format=fmt, path=path)),
        'mesh.import.status': (status, result('imported when a mesh is loaded, else idle. A running import is reported by '
                                              'its own call.', state=TEXT, mesh=dict(type='object'), handoff=FLAG), {}),
        'mesh.import.summary': (summary, result('Summary of the FoamMesh file of this case.', filename=TEXT,
                                                filled=dict(type='object'), left_for_you=NAMES, without_condition=NAMES,
                                                validation=dict(type='object'), mesh_grade=dict(
                                                    type=['object', 'null'], description=(
                                                        'level (good, fair or poor) and text, or null.'))), {}),
        'mesh.quality.last': (quality_last, dict(type=['object', 'null'], description=(
            'Last result of the mesh quality dialog, or null. mesh.quality results are returned by that call only.')), {}),
        'mesh_interfaces.coupling.get': (coupled, result('Coupled marker pairs and the coupling settings.', zones=NAMES,
                                                         single_zone=FLAG, pairs=OBJECTS, settings=OBJECTS),
                                         dict(region=dict(type='string', nullable=True, description=(
                                             'Zone configuration such as zone_0. Omit it for all.')))),
        'mesh_interfaces.coupling.ownership': (owners, result('Neighbours and pairs of each zone, and where they are stored.',
                                                              rows=OBJECTS), {}),
        'mesh_interfaces.coupling.save': (coupled_save, result('The changed keys and all pairs. One undo step.',
                                                               changed=FLAG, changes=OBJECTS, pairs=OBJECTS, notes=NAMES),
                                          dict(marker=marker, partner=text('Marker of the other zone.'), kind=dict(
                                              type='string', nullable=True, choices=['cht', 'fluid'], description=(
                                                  'Condition of both markers. Omit it to write MARKER_ZONE_INTERFACE only.')),
                                              remove=dict(type='boolean', nullable=False,
                                                          description='Set true to take the pair apart.'), confirm=confirm)),
        'setup.fields.fields': (fields_list, listing('Fields of a Setup page: id, page, active, set, value and options.'),
                                dict(page=text('Page id. Empty for every Setup page, without options.'), scope=SCOPE)),
        'setup.fields.offered_boundary_types': (offered_types, dict(type='array', items=TEXT, description=(
            'Conditions that act for this marker.')), dict(marker=marker, scope=SCOPE)),
        'setup.fields.validate': (field_validate, result('Whether the value would be accepted. Nothing is written.',
                                                         valid=FLAG, error=NOTE, active=FLAG, new_issues=OBJECTS),
                                  dict(field_id=text('SU2 option name.'), scope=SCOPE, value=dict(
                                      type=['string', 'number', 'boolean', 'array', 'object', 'null'], nullable=True,
                                      description='Value in the form of fields.apply.'))),
        'setup.materials.material_exists': (material_exists, result('Libraries that hold the material.', exists=FLAG,
                                                                    libraries=NAMES),
                                            dict(mid=text('Id or name of a library material.'))),
        'setup.materials.offered_density_specs': (density_specs, result('Density models of the solver.', key=NOTE,
                                                                        options=NAMES, note=NOTE), dict(scope=SCOPE)),
        'setup.materials.read_density': (density_read, result('Density model and values of the case.', scope=TEXT,
                                                              specification=ANY, values=OBJECTS), dict(scope=SCOPE)),
        'setup.radiation.participating_markers': (participating, result(
            'Markers with a P1 radiation condition and their emissivity.', radiation_model=NOTE, markers=OBJECTS, note=TEXT),
            dict(region=SCOPE)),
        'setup.rules.case_state': (state, result('Model flags of a configuration.', scope=TEXT, solver=NOTE, flow=FLAG, compressible=FLAG,
                                                 incompressible=FLAG, energy=FLAG, energy_reason=NOTE, turbulence_model=NOTE,
                                                 species=NOTE, radiation=NOTE, time_domain=FLAG, motion=TEXT, multizone=FLAG,
                                                 zones=NAMES), dict(scope=SCOPE)),
        'setup.rules.first_refusal': (first_refusal, dict(type=['object', 'string', 'null'], description=(
            'The first entry that is a refusal, or null.')), dict(refusals=dict(
                type='array', nullable=False, description='Refusals or null entries, in order.'))),
        'setup.rules.free_stream_offered': (stream_for, dict(type='boolean', description='MARKER_FAR acts with this solver.'),
                                            dict(solver=text('SOLVER to try. The case is not changed.'), scope=SCOPE)),
        'setup.rules.free_stream_offered_now': (stream_now, dict(type='boolean', description='MARKER_FAR acts now.'),
                                                dict(scope=SCOPE)),
        'setup.rules.free_stream_refusal': (stream_refusal, dict(type='string', description=(
            'Why MARKER_FAR does not act. Empty when it does.')), dict(scope=SCOPE)),
        'setup.rules.offered_boundary_types': (types_for, dict(type='array', items=TEXT, description=(
            'Conditions that act with this solver.')), dict(solver=text('SOLVER to try. The case is not changed.'), scope=SCOPE)),
        'setup.rules.positive_absolute_temperature': (temperature, dict(type=['object', 'null'], description=(
            'null when every temperature is above 0 K, else code and message.')), dict(
                kind=text('Form of the data.', choices=['piecewiseLinear', 'polynomial', 'spatial']),
                data=dict(type=['array', 'string', 'null'], nullable=True,
                          description='Rows that end with the temperature in K, or the polynomial text.'))),
        'setup.rules.refuse_free_stream_type': (refuse_stream, result('offered is true, or the command is refused.',
                                                                      offered=FLAG),
                                                dict(boundary_type=text('freeStream, farfield or another condition.'),
                                                     scope=SCOPE)),
    }
    return {**{name: contract(fn, out, **args) for name, (fn, out, args) in table.items()}, **boundary_panels.commands(window)}
