"""Find SU2 settings that depend on mesh coordinates before an affine mesh edit.

Every row names one key of one zone. `proposed` holds the text that fits the edited
mesh, or None when the user has to decide. Nothing in this module changes a case.
"""
import math
import re

import numpy as np

from .mesh_transform import affine

TOKEN = re.compile(r'[^\s,(){}|;\[\]\'"]+')
FAR = 1e14      # SU2 uses 1e15 as "no limit" in its box defaults.

# CConfig.cpp 5357-5390: SU2_CFD divides these by 12 with SYSTEM_MEASUREMENTS= US, like the mesh.
# SU2_DEF and SU2_GEO read the mesh and their keys without conversion.
INCHES = {'REF_ORIGIN_MOMENT_X', 'REF_ORIGIN_MOMENT_Y', 'REF_ORIGIN_MOMENT_Z', 'SURFACE_MOTION_ORIGIN',
          'EA_INT_LIMIT', 'GEO_LOCATION_STATIONS', 'GEO_BOUNDS', 'GEO_WATERLINE_LOCATION',
          'GEO_NACELLE_LOCATION', 'SUBSONIC_ENGINE_CYL', 'FFD_DEFINITION', 'FFD_AXIS'}

POINT = 'Position in mesh coordinates.'
VECTOR = 'Direction or vector. Keep it if only the body turns in the same flow.'
LENGTH = 'Length. Keep it if it is already given for the edited mesh.'
AREA = 'Area. Keep it if it is already given for the edited mesh.'

COMPRESSIBLE = ('EULER', 'NAVIER_STOKES', 'RANS', 'NEMO_EULER', 'NEMO_NAVIER_STOKES',
                'FEM_EULER', 'FEM_NAVIER_STOKES', 'FEM_LES', 'FEM_RANS')
# marker records: values per record, first index of each point, first index of each vector
RECORDS = {'MARKER_ACTDISK_BEM_CG': (8, (2, 5), ()), 'MARKER_ACTDISK_BEM_AXIS': (8, (), (2, 5)),
           'MARKER_INLET': (6, (), (3,)), 'MARKER_SUPERSONIC_INLET': (6, (), (3,)),
           'MARKER_LOAD': (6, (), (3,)), 'MARKER_DISPLACEMENT': (6, (), (3,)),
           'MARKER_RIEMANN': (7, (), (4,))}
VECTORS = ('BODY_FORCE_VECTOR', 'FREESTREAM_VELOCITY', 'INC_VELOCITY_INIT', 'TRANSLATION_RATE',
           'ROTATION_RATE', 'SURFACE_TRANSLATION_RATE', 'SURFACE_ROTATION_RATE')
LENGTHS = ('REF_LENGTH', 'REYNOLDS_LENGTH', 'SEMI_SPAN', 'GUST_WAVELENGTH', 'DEFORM_STIFF_LAYER_SIZE',
           'TOPOL_OPTIM_FILTER_RADIUS')
SIZES = ('WALL_ROUGHNESS', 'HROUGHNESS', 'MARKER_DISPLACEMENT', 'MARKER_NORMAL_DISPL',
         'REFERENCE_NODE_DISPLACEMENT', 'STREAMWISE_PERIODIC_MASSFLOW', 'STREAMWISE_PERIODIC_OUTLET_HEAT',
         'INLET_MATCHING_TOLERANCE', 'RADIAL_BASIS_FUNCTION_PARAMETER')
PLAIN_DESIGN = {'NO_DEFORMATION', 'FFD_SETTING', 'ANGLE_OF_ATTACK', 'FFD_ANGLE_OF_ATTACK', 'ELECTRIC_FIELD',
                'YOUNG_MODULUS', 'POISSON_RATIO', 'STRUCTURAL_DENSITY', 'DEAD_WEIGHT'}


class Move:
    """x' = matrix x + offset, with its simple properties."""

    def __init__(self, kind, values, dimension):
        self.kind, self.dimension = kind, dimension
        self.matrix, self.offset = affine(kind, values)
        if dimension == 2:      # The Z factor has no effect on a 2D mesh.
            self.matrix[2, 2] = 1.
            self.offset[2] = 0.
        self.turns = kind == 'rotate'
        self.diagonal = not (self.matrix - np.diag(np.diag(self.matrix))).any()
        used = np.diag(self.matrix)[:dimension]
        self.factor = 1. if self.turns else float(used[0]) if (used == used[0]).all() else None
        self.shifts = bool(self.offset.any())

    def similar(self):
        """Matrix that keeps angles. A uniform 2D scale also scales the unused Z axis."""
        return self.matrix if self.turns else np.eye(3) * self.factor

    def point(self, p, unit=1.):
        return self.matrix @ p + self.offset * unit

    def about_z(self):
        m = self.matrix
        if self.turns and m[2, 2] == 1 and not m[2, :2].any():
            return math.degrees(math.atan2(m[1, 0], m[0, 0]))
        return None


def _name(text):
    return str(text).strip().upper()


def _numbers(tokens):
    try:
        values = np.array([float(t) for t in tokens])
    except ValueError:
        return None
    return values if np.isfinite(values).all() else None


def _clean(new, old, move):
    """Drop rounding noise, so 6e-17 does not stand for zero."""
    scale = max(np.abs(old).max(initial=0.), np.abs(move.offset).max(), 1e-300)
    new = np.asarray(new, dtype=float).copy()
    new[np.abs(new) <= 1e-14 * scale] = 0.
    return new


class _Text:
    """Configuration text whose numbers can be replaced in place."""

    def __init__(self, raw):
        self.raw = raw
        self.spans = [m.span() for m in TOKEN.finditer(raw)]
        self.tokens = [raw[a:b] for a, b in self.spans]
        self.new = dict()

    def numbers(self, ids):
        return _numbers([self.tokens[i] for i in ids]) if max(ids, default=0) < len(self.tokens) else None

    def put(self, ids, values, old):
        for i, value, before in zip(ids, values, old):
            if not math.isclose(value, before, rel_tol=1e-13, abs_tol=0.):
                self.new[i] = format(float(value), '.15g')

    def text(self):
        out, at = [], 0
        for i, (a, b) in enumerate(self.spans):
            out.extend((self.raw[at:a], self.new.get(i, self.raw[a:b])))
            at = b
        return ''.join(out) + self.raw[at:]


class _Review:
    def __init__(self, case, scope, move):
        self.case, self.scope, self.move, self.rows = case, scope, move, []
        self.us = self.word('SYSTEM_MEASUREMENTS') == 'US'

    # ---- reading
    def value(self, key):
        try:
            return self.case.get(key, self.scope)
        except (KeyError, ValueError):
            return None

    def word(self, key):
        found = self.value(key)
        return _name(found.raw) if found is not None and found.raw else ''

    def on(self, key):
        return self.word(key) in ('YES', 'TRUE', '1')

    def named(self, key):
        """Text of a marker key that names at least one marker."""
        found = self.value(key)
        if found is None or not found.is_set or not found.raw:
            return ''
        return '' if [_name(t) for t in TOKEN.findall(found.raw)] in ([], ['NONE']) else found.raw

    def number(self, key):
        found = self.value(key)
        values = _numbers(TOKEN.findall(found.raw)) if found is not None and found.raw else None
        return values if values is not None and len(values) else None

    def unit(self, key):
        return 1. if key in INCHES or not self.us else 1. / 12.

    # ---- writing rows
    def add(self, key, current, proposed, reason):
        if proposed != current:
            self.rows.append(dict(scope=self.scope, key=key, current=current, proposed=proposed, reason=reason))

    def warn(self, key, reason):
        found = self.value(key)
        self.add(key, (found.raw if found is not None else None) or '', None, reason)

    def edit(self, key, change, reason, raw=None):
        """Run change(text). It returns False when no new value can be derived."""
        found = self.value(key)
        raw = raw if raw is not None else found.raw if found is not None else None
        if not raw or [_name(t) for t in TOKEN.findall(raw)] == ['NONE']:
            return
        text = _Text(raw)
        good = change(text)
        if good is False or isinstance(good, str):
            self.add(key, raw, None, good or 'Expected complete numeric values. Review this key.')
        else:
            self.add(key, raw, text.text(), reason)

    # ---- the rules
    def points(self, key, starts=None):
        unit = self.unit(key)

        def change(text):
            count = len(text.tokens)
            places = starts if starts is not None else range(0, count, 3)
            if starts is None and count % 3:
                return False
            for at in places:
                old = text.numbers(range(at, at + 3))
                if old is None:
                    return False
                text.put(range(at, at + 3), _clean(self.move.point(old, unit), old, self.move), old)
        return change

    def vectors(self, starts=None):
        def change(text):
            count = len(text.tokens)
            if starts is None and count % 3:
                return False
            for at in starts if starts is not None else range(0, count, 3):
                old = text.numbers(range(at, at + 3))
                if old is None:
                    return False
                text.put(range(at, at + 3), _clean(self.move.matrix @ old, old, self.move), old)
        return change

    def scaled(self, power, places=None):
        def change(text):
            ids = range(len(text.tokens)) if places is None else places
            old = text.numbers(ids)
            if old is None:
                return False
            if self.move.factor is None:
                return 'The three scale factors differ, so no single new value follows.' if old.any() else None
            text.put(ids, old * self.move.factor**power, old)
        return change

    def along(self, key, axis, places=None):
        """Positions along one coordinate axis."""
        def change(text):
            ids = range(len(text.tokens)) if places is None else places
            old = text.numbers(ids)
            if old is None:
                return False
            row = self.move.matrix[axis]
            if row[axis] != 1 and self.move.turns or np.delete(row, axis).any():
                return f'The solver reads this along {"XYZ"[axis]} only. The rotation turns the geometry away from that axis.'
            text.put(ids, old * row[axis] + self.move.offset[axis] * self.unit(key), old)
        return change

    def box(self, key, low, high):
        def change(text):
            a, b = text.numbers(low), text.numbers(high)
            if a is None or b is None:
                return False
            m, axes = self.move.matrix, range(self.move.dimension)
            if (np.count_nonzero(m, axis=1) != 1).any():
                return 'The solver limits this box along X, Y and Z only. The rotated box needs new limits.'
            corners = np.array([a, b])
            new = np.sort(corners @ m.T, axis=0) + self.move.offset * self.unit(key)
            for i in range(3):
                source = int(np.flatnonzero(m[i])[0])
                for side, ids, old in ((0, low, a), (1, high, b)):
                    if i not in axes:
                        continue
                    # A side without a limit keeps SU2's large number.
                    turned = m[i, source] < 0
                    origin = corners[(1 - side) if turned else side][source]
                    value = math.copysign(abs(origin), origin * m[i, source]) if abs(origin) >= FAR else new[side, i]
                    text.put([ids[i]], [value], [old[i]])
        return change

    def periodic(self, text):
        if len(text.tokens) % 11:
            return False
        for at in range(0, len(text.tokens), 11):
            old = text.numbers(range(at + 2, at + 11))
            if old is None:
                return False
            centre, angles, shift = old[:3], old[3:6], old[6:]
            turn = rotation(angles)
            if angles.any():
                m = self.move.matrix if self.move.factor is None else self.move.similar()
                new = m @ turn @ np.linalg.inv(m)
                pair = f'{text.tokens[at]} and {text.tokens[at + 1]}'
                if not np.allclose(new @ new.T, np.eye(3), atol=1e-9):
                    return (f'The scaled surfaces {pair} no longer differ by a rotation. '
                            'Use equal factors, at least in the plane of the rotation.')
                if not np.allclose(new, turn, atol=1e-12):
                    single = single_axis(new)
                    if single is None:
                        return (f'The rotation axis of {pair} is no longer X, Y or Z. The solver returns by negating each '
                                'angle, which is not the inverse of a rotation about another axis.')
                    text.put(range(at + 5, at + 8), single, angles)
                text.put(range(at + 2, at + 5),
                         _clean(self.move.point(centre, self.unit('MARKER_PERIODIC')), centre, self.move), centre)
            text.put(range(at + 8, at + 11), _clean(self.move.matrix @ shift, shift, self.move), shift)

    def flame(self, text):
        old = text.numbers(range(8))
        if old is None or len(text.tokens) != 8:
            return False
        point, normal = old[:3], old[3:6]
        length = np.linalg.norm(normal)
        if not length:
            return False
        # A plane normal follows the inverse transpose. Distances along it change by the same length.
        turned = np.linalg.inv(self.move.matrix).T @ (normal / length)
        stretch = np.linalg.norm(turned)
        text.put(range(3), _clean(self.move.point(point, self.unit('FLAME_INIT')), point, self.move), point)
        text.put(range(3, 6), _clean(turned / stretch * length, normal, self.move), normal)
        text.put(range(6, 8), old[6:8] / stretch, old[6:8])

    def round(self, key, starts, radius):
        """Points with one radius."""
        move = self.points(key, starts)

        def change(text):
            old = text.numbers([radius])
            if old is None:
                return False
            if self.move.factor is None:
                return 'The three scale factors differ, so the round region changes shape.'
            result = move(text)
            text.put([radius], old * self.move.factor, old)
            return result
        return change

    def ffd(self, text):
        size = 25
        if len(text.tokens) % size:
            return False
        for at in range(0, len(text.tokens), size):
            for corner in range(4 if self.move.dimension == 2 else 8):
                ids = range(at + 1 + 3 * corner, at + 4 + 3 * corner)
                old = text.numbers(ids)
                if old is None:
                    return False
                text.put(ids, _clean(self.move.point(old), old, self.move), old)

    def run(self):
        move, value = self.move, self.value
        for key in dict.fromkeys((*RECORDS, 'MARKER_PERIODIC')):
            if not self.named(key):
                continue
            if key == 'MARKER_PERIODIC':
                self.edit(key, self.periodic, 'Rotation centre, angles and translation must match the moved surfaces.')
                continue
            size, places, arrows = RECORDS[key]
            if arrows and not move.turns:
                continue

            def record(text, size=size, places=places, arrows=arrows, key=key):
                if len(text.tokens) % size:
                    return False
                rows = range(0, len(text.tokens), size)
                spots = [at + i for at in rows for i in (places or arrows)]
                return (self.points(key, spots) if places else self.vectors(spots))(text)
            self.edit(key, record, POINT if places else VECTOR)
        self.motion()
        self.moments()
        if move.turns:
            for key in VECTORS:
                default = key == 'INC_VELOCITY_INIT' and self.word('SOLVER').startswith('INC_')
                if value(key) is not None and (value(key).is_set or default):
                    self.edit(key, self.vectors(), VECTOR)
        self.regions()
        self.sizes()
        self.design()
        self.assumptions()
        self.files()
        return self.rows

    def motion(self):
        move, value = self.move, self.value
        grid = self.word('GRID_MOVEMENT')
        if value('MOTION_ORIGIN').is_set or grid not in ('', 'NONE', 'STEADY_TRANSLATION', 'GUST'):
            self.edit('MOTION_ORIGIN', self.points('MOTION_ORIGIN'), POINT)
        key, walls = 'SURFACE_MOTION_ORIGIN', self.named('MARKER_MOVING')
        if value(key).is_set:
            self.edit(key, self.points(key), POINT)
        elif walls and {'DEFORMING', 'MOVING_WALL'} & self.surfaces():
            zero = '( ' + ', '.join(['0.0'] * 3 * len(TOKEN.findall(walls))) + ' )'
            self.edit(key, self.points(key), POINT + ' the solver uses zero because the key is absent.', zero)
        for prefix in ('', 'SURFACE_'):
            key = prefix + 'PLUNGING_AMPL'
            if value(key).is_set:
                old = self.number(key)
                if move.turns:
                    if old is not None and old.any():
                        self.warn(key, 'The plunging directions stay on X, Y and Z. Review them with the frequencies and phases.')
                else:
                    self.edit(key, self.vectors(), LENGTH)
            key = prefix + 'PITCHING_AMPL'
            old = self.number(key) if value(key).is_set else None
            if move.turns and old is not None and old.any():
                self.warn(key, 'The pitching axes stay on X, Y and Z. Review them with the frequencies and phases.')
        rate = self.number('ROTATION_RATE')
        if (move.kind == 'scale' and move.factor is None and rate is not None and len(rate) == 3 and rate.any()):
            m = np.diag(move.matrix)
            across = [m[i] for i in range(move.dimension) if np.count_nonzero(rate) > 1 or not rate[i]]
            if len(set(across)) > 1:
                self.warn('ROTATION_RATE', 'Unequal factors across the rotation axis make round surfaces oval. '
                                           'Rotating zone interfaces and walls then no longer fit.')

    def moments(self):
        keys = ['REF_ORIGIN_MOMENT_' + a for a in 'XYZ']
        found = [self.value(k) for k in keys]
        if any(v is None for v in found) or not (any(v.is_set for v in found) or self.named('MARKER_MONITORING')):
            return
        texts = [_Text(v.raw if v.is_set and v.raw else '0.0') for v in found]
        note = '' if all(v.is_set for v in found) else ' the solver uses zero because the key is absent.'
        numbers = [_numbers(t.tokens) for t in texts]
        sizes = {len(t.tokens) for t in texts}
        if any(n is None for n in numbers) or len(sizes) != 1:
            for key, v in zip(keys, found):
                if v.is_set:
                    self.warn(key, 'The solver needs the same number of X, Y and Z values. Review this key.')
            return
        old = np.array(numbers).T
        new = np.array([_clean(self.move.point(p), p, self.move) for p in old])
        for axis, (key, text) in enumerate(zip(keys, texts)):
            text.put(range(len(old)), new[:, axis], old[:, axis])
        # SU2 needs all three keys with the same number of values, so absent ones are listed together.
        moved = any(t.new for t in texts)
        for key, text, v in zip(keys, texts, found):
            if text.new:
                self.add(key, text.raw if v.is_set else '', text.text(), 'Moment reference point.' + note)
            elif moved and not v.is_set:
                self.add(key, '', text.raw, 'The solver needs all three moment reference keys together.')

    def regions(self):
        move = self.move
        if self.on('HEAT_SOURCE'):
            self.edit('HEAT_SOURCE_CENTER', self.points('HEAT_SOURCE_CENTER'), POINT)
            angle, axes = self.number('HEAT_SOURCE_ROTATION_Z'), self.number('HEAT_SOURCE_AXES')
            round_region = axes is not None and len(set(axes[:move.dimension])) == 1
            if move.turns and not round_region:
                turn = move.about_z()
                if turn is None:
                    self.warn('HEAT_SOURCE_ROTATION_Z', 'The solver turns the heat source about Z only.')
                else:
                    self.edit('HEAT_SOURCE_ROTATION_Z', lambda t: t.put([0], angle + turn, angle),
                              'Angle of the heat source about Z.')
            elif move.kind == 'scale':
                if move.factor is None and angle is not None and angle.any():
                    self.warn('HEAT_SOURCE_AXES', 'Unequal factors also turn a tilted heat source.')
                else:
                    self.edit('HEAT_SOURCE_AXES', self.vectors(), LENGTH)
        method = self.word('FLAME_INIT_METHOD')
        if method == 'FLAME_FRONT' or self.value('FLAME_INIT').is_set:
            self.edit('FLAME_INIT', self.flame, 'Flame plane, its normal and both thicknesses.')
        if method == 'SPARK' or self.value('SPARK_INIT').is_set:
            self.edit('SPARK_INIT', self.round('SPARK_INIT', [0], 3), 'Spark centre and radius.')
        if self.on('SUBSONIC_ENGINE') and self.value('SUBSONIC_ENGINE_CYL').is_set:      # the default has no limit
            self.edit('SUBSONIC_ENGINE_CYL', self.round('SUBSONIC_ENGINE_CYL', [0, 3], 6), 'Cylinder ends and radius.')
        if self.on('SBS_IN_BOX'):
            self.edit('SBS_BOX_BOUNDS', self.box('SBS_BOX_BOUNDS', (0, 2, 4), (1, 3, 5)), POINT)
        if self.on('HOLD_GRID_FIXED'):
            if self.us and move.shifts:
                self.warn('HOLD_GRID_FIXED_COORD', 'With US units the solver reads feet here and the mesh deformation run reads inches.')
            else:
                self.edit('HOLD_GRID_FIXED_COORD', self.box('HOLD_GRID_FIXED_COORD', (0, 1, 2), (3, 4, 5)), POINT)
        if self.on('WIND_GUST'):
            self.edit('GUST_BEGIN_LOC', self.along('GUST_BEGIN_LOC', 0), POINT)
            if move.turns:
                self.warn('GUST_DIR', 'The gust travels along X and blows along one axis.')
        if self.on('EQUIV_AREA'):
            if move.turns or move.offset[1:].any() or move.factor is None:
                self.warn('EA_INT_LIMIT', 'Limits along X and the distance to the near-field surface.')
            else:
                def limits(text):
                    if self.along('EA_INT_LIMIT', 0, (0, 1))(text) is False:
                        return False
                    return self.scaled(1, (2,))(text)
                self.edit('EA_INT_LIMIT', limits, 'Limits along X and the distance to the near-field surface.')
        shape = self.word('GEO_DESCRIPTION')
        if self.value('GEO_NACELLE_LOCATION').is_set or shape == 'NACELLE':
            self.edit('GEO_NACELLE_LOCATION', self.points('GEO_NACELLE_LOCATION', [0]), POINT)
            if move.turns:
                self.warn('GEO_NACELLE_LOCATION', 'The tilt and toe angles also change with a rotation.')
        if shape != 'NACELLE':
            axis = {'FUSELAGE': 0, 'AIRFOIL': 2}.get(shape, 1)
            for key in ('GEO_BOUNDS', 'GEO_LOCATION_STATIONS'):
                if self.value(key).is_set and axis < move.dimension:
                    self.edit(key, self.along(key, axis), f'Section positions along {"XYZ"[axis]}.')
        if self.value('GEO_WATERLINE_LOCATION').is_set and move.dimension == 3:
            self.edit('GEO_WATERLINE_LOCATION', self.along('GEO_WATERLINE_LOCATION', 2), POINT)
        self.probes()

    def probes(self):
        found = self.value('CUSTOM_OUTPUTS')
        if found is None or not found.is_set or not found.raw:
            return
        raw, unit, out, at, good = found.raw, self.unit('CUSTOM_OUTPUTS'), [], 0, True
        for item in re.finditer(r'(Probe\s*\{[^}]*\}\s*\[)([^\]]*)(\])', raw):
            text = _Text(item[2])
            old = _numbers(text.tokens)
            if old is None or len(old) not in (2, 3):
                good = False
                break
            full = np.zeros(3)
            full[:len(old)] = old
            text.put(range(len(old)), _clean(self.move.point(full, unit), full, self.move)[:len(old)], old)
            out.extend((raw[at:item.start()], item[1], text.text(), item[3]))
            at = item.end()
        if not good:
            self.warn('CUSTOM_OUTPUTS', 'Expected two or three numbers for each probe. Review the probe positions.')
        else:
            self.add('CUSTOM_OUTPUTS', raw, ''.join(out) + raw[at:], 'Probe positions in mesh coordinates.')
        if re.search(r'\bCOORD-[XYZ]\b', raw):
            self.warn('CUSTOM_OUTPUTS', 'An expression reads COORD-X, COORD-Y or COORD-Z. Review its numbers.')

    def sizes(self):
        if self.move.kind != 'scale':
            return
        forces = bool(self.named('MARKER_MONITORING'))
        for key in LENGTHS:
            if self.value(key).is_set or forces and key == 'REF_LENGTH':
                self.edit(key, self.scaled(1), LENGTH)
        planar = self.move.dimension == 2 and not self.on('AXISYMMETRIC')
        if self.value('REF_AREA').is_set or forces:
            self.edit('REF_AREA', self.scaled(1 if planar else 2), AREA)
        if self.value('HIGHLITE_AREA').is_set:
            self.edit('HIGHLITE_AREA', self.scaled(2), AREA)
        for key in SIZES:
            found = self.value(key)
            if found is not None and found.is_set and found.raw:
                numbers = [float(t) for t in TOKEN.findall(found.raw) if re.fullmatch(r'[-+.\d][-+.\deE]*', t)
                           and _numbers([t]) is not None]
                if any(numbers):
                    self.warn(key, 'This value depends on the size of the geometry. It is not scaled with the mesh.')

    def design(self):
        move, value = self.move, self.value
        if value('FFD_DEFINITION').is_set:
            self.edit('FFD_DEFINITION', self.ffd, 'Corner points of the FFD boxes.')
        system = self.word('FFD_COORD_SYSTEM')
        if system not in ('', 'CARTESIAN'):
            if move.turns or move.factor is None:
                self.warn('FFD_COORD_SYSTEM', 'The solver keeps the direction of this system. Create the FFD boxes of the '
                                              'edited mesh again.')
            self.edit('FFD_AXIS', self.points('FFD_AXIS'), POINT)
        kinds = {_name(t) for t in TOKEN.findall(value('DV_KIND').raw or '')} if value('DV_KIND').is_set else set()
        for key, active in (('DV_PARAM', kinds - PLAIN_DESIGN), ('DEFINITION_DV', True)):
            if active and value(key) is not None and value(key).is_set and self.named(key):
                self.warn(key, 'Design parameters can hold positions, axes and displacements in mesh coordinates.')

    def assumptions(self):
        """Models that fix an axis or a formula in mesh coordinates."""
        move, value = self.move, self.value
        if self.on('AXISYMMETRIC') and (move.turns or move.offset[1]):
            self.warn('AXISYMMETRIC', 'The solver takes y = 0 as the axis. The edit moves the mesh away from it.')
        if move.turns:
            gravity = np.zeros(3)
            gravity[move.dimension - 1] = -1.
            if self.on('GRAVITY_FORCE') and not np.allclose(move.matrix @ gravity, gravity, atol=1e-12):
                self.warn('GRAVITY_FORCE', f'The solver applies gravity along -{"XYZ"[move.dimension - 1]}. It does not turn with the mesh.')
            if self.word('SOLVER') in COMPRESSIBLE:
                turn = move.about_z()
                if move.dimension == 2:
                    self.edit('AOA', lambda t: t.put([0], self.number('AOA') + turn, self.number('AOA')),
                              'Flow angle. Keep it if the rotation is meant to change the angle of attack.')
                elif not np.allclose(move.matrix, np.eye(3)):
                    self.warn('AOA', 'AOA and SIDESLIP_ANGLE stay unchanged, so the flow meets the body at a new angle.')
            if self.named('MARKER_ACTDISK') and not self.on('ACTDISK_DOUBLE_SURFACE'):
                self.warn('MARKER_ACTDISK', 'The solver splits a single disk surface along X. The disk must still face X.')
        if self.named('MARKER_TURBOMACHINERY') and (move.turns or move.shifts):
            m = move.matrix
            if m[2, 2] != 1 or m[2, :2].any() or move.offset[:2].any():
                self.warn('MARKER_TURBOMACHINERY', 'The solver takes Z through the origin as the machine axis.')
        if self.on('TURB_FIXED_VALUES'):
            self.warn('TURB_FIXED_VALUES_DOMAIN', 'Limit of the position along the far-field velocity.')
        if self.word('KIND_VERIFICATION_SOLUTION') not in ('', 'NO_VERIFICATION_SOLUTION', 'NONE'):
            self.warn('KIND_VERIFICATION_SOLUTION', 'This analytic solution is a formula in mesh coordinates.')
        from . import inlet_driver, thermal
        document = self.case.document(self.scope).to_text()
        if inlet_driver.read(document):
            self.add('Inlet formulas', 'x, y, z', None, 'Formulas and their numbers use mesh coordinates.')
        if thermal.records(document):
            self.add('Thermal formulas', 'x, y, z', None, 'Formulas and their numbers use mesh coordinates.')

    def surfaces(self):
        return {_name(t) for t in TOKEN.findall(self.value('SURFACE_MOVEMENT').raw or '')}

    def files(self):
        note = 'This file holds mesh coordinates and is not changed. Prepare it again for the edited mesh.'
        disk = self.word('ACTDISK_TYPE') if self.named('MARKER_ACTDISK') else ''
        kinds = TOKEN.findall(self.value('DV_KIND').raw or '') if self.value('DV_KIND').is_set else ()
        for key, active in (('INLET_FILENAME', self.on('SPECIFIED_INLET_PROFILE')),
                            ('ACTDISK_FILENAME', disk == 'VARIABLE_LOAD'),
                            ('DV_FILENAME', 'SURFACE_FILE' in map(_name, kinds) or 'EXTERNAL' in self.surfaces()),
                            ('REFERENCE_GEOMETRY_FILENAME', self.on('REFERENCE_GEOMETRY')),
                            ('SOLUTION_FILENAME', self.on('RESTART_SOL'))):
            if active:
                self.warn(key, note)
        if disk == 'BLADE_ELEMENT' and self.move.kind == 'scale':
            self.warn('BEM_PROP_FILENAME', 'The blade geometry in this file has its own size.')
        if self.on('WIND_GUST') and self.word('GUST_TYPE') == 'VORTEX':
            self.warn('GUST_TYPE', 'The vortex file holds mesh coordinates and is not changed.')


def rotation(angles):
    """SU2 turns about X, then Y, then Z (CGeometry.cpp, MatchPeriodic)."""
    a, b, c = np.radians(angles)
    x = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return z @ y @ x


def single_axis(matrix):
    """SU2 angles of a rotation about X, Y or Z, or None for another axis."""
    for axis in range(3):
        j, k = (axis + 1) % 3, (axis + 2) % 3
        if abs(matrix[axis, axis] - 1) < 1e-12:
            result = np.zeros(3)
            angle = math.degrees(math.atan2(matrix[k, j], matrix[j, j]))
            result[axis] = round(angle) if math.isclose(angle, round(angle), abs_tol=1e-11) else angle
            return result
    return None


def review(case, kind, values, dimension):
    """Rows for every zone. The master of a linked case only adds the keys it sets itself."""
    move = Move(kind, values, dimension)
    if (move.matrix == np.eye(3)).all() and not move.shifts:
        return []
    zones = [s for s in case.zone_scopes() if not case.zone_missing(s)]
    rows = []
    for scope in zones or ['master']:
        found = _Review(case, scope, move).run()
        for row in found:
            row['scope'], row['absent'] = _owner(case, scope, row['key'])
            if row not in rows:
                rows.append(row)
    return rows


def _owner(case, scope, key):
    """A zone inherits keys of the master, so the edit belongs there."""
    try:
        found = case.get(key, scope)
        return found.inherited_from or scope, not found.is_set
    except (KeyError, ValueError):
        return scope, False


def edits(rows):
    """Field edits for the rows with a new text."""
    return [dict(scope=r['scope'], key=r['key'], value=r['proposed'], raw=True)
            for r in rows if r['proposed'] is not None]


def revert(case, changes):
    """Split applied changes into those that can go back and those edited since."""
    back, kept = [], []
    for row in changes:
        found = case.get(row['key'], row['scope'])
        same = found.is_set and not found.inherited and TOKEN.findall(found.raw) == TOKEN.findall(row['proposed'])
        (back if same else kept).append(row)
    return back, kept


def summary(rows):
    out = []
    for row in rows:
        now = f' {row["current"]}' if row['current'] else ''
        new = f' → {row["proposed"]}' if row['proposed'] is not None else ''
        out.append(f'{row["scope"]} · {row["key"]}{now}{new} · {row["reason"]}')
    return out
