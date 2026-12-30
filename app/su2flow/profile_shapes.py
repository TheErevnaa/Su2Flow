"""Speed profiles of an inlet and the file that carries them to SU2 8.6.0. No window.

The file holds the numbers that SU2 uses: temperature or density, speed, direction, and the turbulence variables
themselves (k and omega, or nu tilde), not an intensity or a ratio. SU2 reads one file for all inlets of a zone and leaves
an inlet without an entry at zero (CDriver.cpp 1102-1149, CFVMFlowSolverBase.inl 112-120), so an inlet with typed numbers
gets a constant profile. See species_profiles.py for the columns.
"""
import hashlib
import math
import re
from dataclasses import dataclass, field

import numpy as np

from . import given_values, species_profiles as files

KAPPA, CMU, CV1 = .41, .09, 7.1             # CTurbSSTSolver.cpp 98-106 and CTurbSASolver.cpp 137
GAS = 8.3144598                             # option_structure.hpp 95
TOPIC = 'profile'                           # of given_values
#: CConfig.cpp 4307-4311 for lists that the case leaves out.
UNSET = dict(MU_CONSTANT=1.716e-5, MU_REF=1.716e-5, MU_T_REF=273.15, SUTHERLAND_CONSTANT=110.4, MOLECULAR_WEIGHT=28.96)
STEM = 'inlet_profile_su2flow'
MAKER = re.compile(rf'(?:.*/)?{STEM}_[0-9a-f]{{10}}(?:_\d+)*(?:\.dat)?')
ROWS = 200                                  # of a table in the window

#: Roughness length in m of a neutral wind over open terrain. Source: WMO-No. 8, Guide to Instruments and Methods of
#: Observation, Volume I, chapter 5, annex: terrain classification after Davenport, Wieringa and others.
TERRAIN = (('Open sea', .0002), ('Open flat ground, grass', .03), ('Low crops, few obstacles', .1),
           ('High crops, scattered obstacles', .25), ('Parkland, bushes, many obstacles', .5), ('Suburb, forest', 1.))

SHAPES = {'wind': 'Atmospheric wind, neutral', 'power': 'Power law over height', 'pipe': 'Pipe, laminar',
          'channel': 'Channel, laminar', 'turbulent_pipe': 'Pipe, turbulent', 'swirl': 'Swirl', 'table': 'Table'}
ROUND = ('pipe', 'turbulent_pipe')
#: Name and unit of each number. The window and the API use the same words.
NAMES = {'speed': ('Reference speed', 'm/s'), 'height': ('Reference height', 'm'), 'roughness': ('Roughness length', 'm'),
         'ground': ('Ground level', 'm'), 'exponent': ('Exponent', ''), 'mean': ('Mean speed', 'm/s'),
         'forward': ('Forward speed', 'm/s'), 'rpm': ('Rotation speed', 'rpm'), 'swirl': ('Swirl speed', 'm/s'),
         'flow': ('Flow rate', 'm³/s'), 'n': ('Power n', ''), 'radius': ('Radius', 'm'),
         'cx': ('Centre X', 'm'), 'cy': ('Centre Y', 'm'), 'cz': ('Centre Z', 'm'),
         'low': ('First wall at', 'm'), 'high': ('Second wall at', 'm'),
         'x': ('Direction X', ''), 'y': ('Direction Y', ''), 'z': ('Direction Z', ''),
         'intensity': ('Turbulence intensity', 'fraction'), 'ratio': ('Viscosity ratio', ''), 'factor': ('Turbulent viscosity factor', '')}
POSITIVE = {'speed', 'forward', 'height', 'roughness', 'mean', 'flow', 'n', 'radius', 'ratio'}
#: An empty box of these takes the number from the mesh.
FROM_MESH = {'ground', 'radius', 'cx', 'cy', 'cz', 'low', 'high'}
DEFAULTS = {'shape': 'wind', 'up': 'Z', 'given': 'mean', 'turn': 'rpm', 'direction': 'normal', 'over': 'height', 'n': '7', 'exponent': '0.143',
            'roughness': '0.03', 'height': '10', 'intensity': '0.05', 'ratio': '10', 'factor': '3', 'rows': []}


class Wrong(ValueError):
    """An entry that cannot be used. ``at`` names its box, or (row, column) of the table."""

    def __init__(self, at, text):
        super().__init__(text)
        self.at = at


def label(name, ndim=3):
    text, unit = NAMES[name]
    if name == 'flow' and ndim == 2:
        unit = 'm²/s'                       # per metre of depth
    return f'{text} ({unit})' if unit else text


# ------------------------------------------------------------------ what a shape asks for
def boxes(inputs, ndim, model):
    """The numbers of this shape in the order of the window."""
    shape = inputs.get('shape', DEFAULTS['shape'])
    found = {'wind': ['speed', 'height', 'roughness', 'ground'], 'power': ['speed', 'height', 'exponent', 'ground'],
             'channel': [inputs.get('given', 'mean'), 'low', 'high'], 'table': [],
             'swirl': ['forward', inputs.get('turn', 'rpm'), 'cx', 'cy', 'cz'][:2+ndim]}.get(shape)
    if found is None:
        found = [inputs.get('given', 'mean'), 'cx', 'cy', *(['cz'] if ndim == 3 else []), 'radius']
        if ndim == 2:                       # the axis of an axisymmetric case is y = 0
            found = found[:1]+['radius']
        if shape == 'turbulent_pipe':
            found.insert(1, 'n')
    if shape == 'table':
        found = ['ground'] if inputs.get('over', 'height') == 'height' else ['cx', 'cy', 'cz'][:ndim]
    if inputs.get('direction') == 'xyz':
        found += ['x', 'y', 'z'][:ndim]
    if shape != 'wind':                     # the wind has its own turbulence
        found += {'SST': ['intensity', 'ratio'], 'SA': ['factor']}.get(model, [])
    return found


def trimmed(texts, ndim, model):
    """Only what acts for this shape. These inputs are remembered."""
    kind = texts['shape']
    keep = ['shape', *(['over'] if kind == 'table' else []), *(['given'] if kind in ('channel', *ROUND) else []),
            *(['turn'] if kind == 'swirl' else []), 'direction']
    if kind in ('wind', 'power', 'channel') or kind == 'table' and texts.get('over', 'height') == 'height':
        keep.insert(-1, 'up')
    found = {name: texts.get(name, DEFAULTS[name]) for name in keep}
    found.update((name, str(texts.get(name, DEFAULTS.get(name, ''))).strip()) for name in boxes(texts, ndim, model))
    if kind == 'table':
        found['rows'] = [list(map(str, row)) for row in texts.get('rows') or []]
    return found


#: The argument profile of the API.
HELP = ('shape is wind, power, pipe, channel, turbulent_pipe, swirl or table. direction is normal, or xyz with x, y and z. '
        'wind: speed (m/s) at height (m), roughness (m), ground (m), up (X, Y or Z). power: speed, height, exponent, ground, up. '
        'pipe, turbulent_pipe and channel: given is mean with mean (m/s), or flow with flow (m³/s, in 2D m²/s), and radius, cx, cy, cz, or low '
        'and high along up. turbulent_pipe also n. swirl, in 3D only: forward (m/s), turn is rpm with rpm, or swirl with swirl (m/s), the same '
        'at every radius. The axis is cx, cy, cz with the direction. A positive rotation is clockwise seen along the axis. table: over is height or distance, and rows of [position in m, speed in m/s]. All but '
        'wind take intensity (fraction) and ratio for SST, or factor for SA. ground, radius, the centre, low and high come from the mesh when '
        'they are left out. Null builds the remembered profile again.')


def checked(profile, ndim, model):
    """The inputs of an API call, as the window would remember them."""
    if not isinstance(profile, dict) or profile.get('shape') not in SHAPES:
        raise ValueError('profile needs a shape: '+', '.join(SHAPES)+'.')
    choices = dict(direction=('normal', 'xyz'), given=('mean', 'flow'), turn=('rpm', 'swirl'), over=('height', 'distance'), up=tuple('XYZ'[:ndim]))
    for name, allowed in choices.items():
        if name in profile and profile[name] not in allowed:
            raise ValueError(f'{name} is one of these: '+', '.join(allowed)+'.')
    rows = profile.get('rows', [])
    if not isinstance(rows, list) or not all(isinstance(r, (list, tuple)) and len(r) == 2 for r in rows):
        raise ValueError('rows is a list of [position, speed].')
    found = trimmed({'up': 'XYZ'[ndim-1], **{k: v for k, v in profile.items() if v is not None}}, ndim, model)
    extra = sorted(set(profile)-set(found))
    if extra:
        raise ValueError(f'These entries do not belong to the shape {profile["shape"]}: '+', '.join(extra)+'.')
    numbers(found, ndim, model)
    return found


def number(name, text, ndim=3):
    from .field_errors import problem
    said = problem(label(name, ndim), str(text), optional=name in FROM_MESH)
    if said:
        raise Wrong(name, said)
    if not str(text).strip():
        return None
    value = float(text)
    if not math.isfinite(value):
        raise Wrong(name, f'{label(name, ndim)} is too large.')
    if name in POSITIVE and value <= 0:
        raise Wrong(name, f'{label(name, ndim)} must be above 0.')
    if name in ('intensity', 'factor', 'exponent') and value < 0:
        raise Wrong(name, f'{label(name, ndim)} cannot be below 0.')
    if name == 'intensity' and value > 1:
        raise Wrong(name, 'The intensity is a fraction. Enter 0.05 for 5 percent.')
    return value


def numbers(inputs, ndim, model):
    """{name: number or None} of the boxes that act. Raises Wrong for the first wrong one."""
    shape = inputs.get('shape')
    if shape not in SHAPES:
        raise ValueError('Choose one of these shapes: '+', '.join(SHAPES)+'.')
    found = {name: number(name, inputs.get(name, DEFAULTS.get(name, '')), ndim) for name in boxes(inputs, ndim, model)}
    if inputs.get('direction') == 'xyz' and not any(found[a] for a in 'xyz'[:ndim]):
        raise Wrong('x', 'The direction needs one number that is not 0.')
    if None not in (found.get('low'), found.get('high')) and found['low'] == found['high']:
        raise Wrong('high', 'The two walls need different positions.')
    return found


def table(rows, over='height'):
    """(positions, speeds) of the rows, sorted. ``rows`` is a list of [position, speed]."""
    from .field_errors import problem
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError('The table needs at least two rows.')
    if len(rows) > ROWS:
        raise ValueError(f'The table takes up to {ROWS} rows. For more, write a profile file.')
    found = []
    for i, row in enumerate(rows):
        for j, name in enumerate(('Height (m)' if over == 'height' else 'Distance (m)', 'Speed (m/s)')):
            said = problem(name, str(row[j]), optional=False)
            if not said and not math.isfinite(float(row[j])):
                said = f'{name} needs a finite number.'
            if said:
                raise Wrong((i, j), said)
        found.append((float(row[0]), float(row[1])))
    order = sorted(range(len(found)), key=lambda i: found[i][0])
    for a, b in zip(order, order[1:]):
        if found[a][0] == found[b][0]:
            raise Wrong((b, 0), f'Row {b+1} has the same position as row {a+1}.')
    where, speed = np.array([found[i] for i in order]).T
    return where, speed


def read_table(text):
    """Rows of a text file with a position and a speed in the first two columns. A first line with names is skipped."""
    rows = []
    for at, line in enumerate(text.lstrip('\ufeff').splitlines(), 1):
        if not line.strip() or line.lstrip().startswith(('#', '%')):
            continue
        if ';' in line:                     # a table of a program with decimal commas
            parts = [p.strip().replace(',', '.') for p in line.split(';')]
        elif ',' in line:
            parts = [p.strip() for p in line.split(',')]
        else:
            parts = line.split()
        try:
            rows.append([f'{float(p):.12g}' for p in parts[:2]])
            if len(rows[-1]) < 2 or not all(math.isfinite(float(p)) for p in rows[-1]):
                raise ValueError
        except ValueError as exc:
            if not rows or len(rows) == 1 and len(rows[0]) < 2:
                rows = []
                if at == 1:
                    continue
            raise ValueError(f'Line {at} needs two numbers: the position and the speed.') from exc
        if len(rows) > ROWS:
            raise ValueError(f'The table takes up to {ROWS} rows. For more, write a profile file.')
    if len(rows) < 2:
        raise ValueError('The file needs at least two rows with a position and a speed.')
    return rows


# ------------------------------------------------------------------ shapes
def wind(height, speed, reference, roughness):
    """(speed, k, omega, eddy viscosity / rho) of the neutral boundary layer. Richards and Hoxey 1993, height above ground."""
    height = np.maximum(height, 0.)
    friction = KAPPA*speed/math.log((reference+roughness)/roughness)
    u = friction/KAPPA*np.log((height+roughness)/roughness)
    k = np.full(len(height), friction**2/math.sqrt(CMU))
    # omega = eps/(Cmu k) with eps = u*^3/(kappa (z+z0))
    omega = friction/(KAPPA*math.sqrt(CMU)*(height+roughness))
    return u, k, omega, k/omega


def power(height, speed, reference, exponent):
    return speed*(np.maximum(height, 0.)/reference)**exponent


def pipe(share, mean):
    """``share`` is r/R. The speed on the axis is twice the mean."""
    return 2*mean*np.maximum(1-share**2, 0.)


def channel(share, mean):
    """``share`` is the distance from the middle over half the gap. The highest speed is 1.5 times the mean."""
    return 1.5*mean*np.maximum(1-share**2, 0.)


def turbulent_pipe(share, mean, n):
    """u = Umax (1 - r/R)^(1/n). The factor is the mean of the profile over the circle."""
    return mean*(n+1)*(2*n+1)/(2*n*n)*np.maximum(1-share, 0.)**(1/n)


def nu_tilde(eddy, laminar):
    """The variable of Spalart and Allmaras for an eddy viscosity / rho: nut = nt fv1(nt/nu), CTurbSASolver.cpp 137-144."""
    eddy = np.asarray(eddy, dtype=float)
    ratio = eddy/laminar
    chi = np.maximum(ratio, 1e-12)+CV1      # above the root, and the function is convex there
    for _ in range(60):
        cube = chi**3
        value = chi*cube/(cube+CV1**3)-ratio
        slope = cube*(cube+4*CV1**3)/(cube+CV1**3)**2
        step = value/slope
        chi = np.maximum(chi-step, 0.)
        if np.max(np.abs(step)/(chi+1e-300)) < 1e-13:
            break
    return chi*laminar


# ------------------------------------------------------------------ the inlet in the mesh
@dataclass
class Place:
    """The nodes of one inlet. ``patch`` is measured only for a direction or an area."""
    zone: object
    marker: str
    points: np.ndarray
    held: dict = field(default_factory=dict)

    @property
    def ndim(self):
        return self.points.shape[1]

    @property
    def patch(self):
        from .boundary_area import patch
        if 'patch' not in self.held:
            self.held['patch'] = patch(self.zone, self.marker)
        return self.held['patch']


def place(zone, marker):
    return Place(zone, marker, files.nodes_of(zone, marker)[1])


def _axis(inputs, ndim):
    up = str(inputs.get('up', 'Z' if ndim == 3 else 'Y'))
    if up not in 'XYZ'[:ndim]:
        raise ValueError('Choose the axis '+' or '.join('XYZ'[:ndim])+'.')
    return 'XYZ'.index(up)


def _centre(found, spot):
    """The typed centre. An empty box takes the middle of the area."""
    if spot.ndim == 2:
        return np.array([0., 0.])
    typed = [found.get(name) for name in ('cx', 'cy', 'cz')[:spot.ndim]]
    middle = spot.patch.centre if None in typed else typed
    return np.array([m if t is None else t for t, m in zip(typed, middle)])


def _distance(found, spot):
    """Distance of every node from the centre. In 2D the axis of the axisymmetric case is y = 0."""
    if spot.ndim == 2:
        return np.abs(spot.points[:, 1])
    return np.linalg.norm(spot.points-_centre(found, spot), axis=1)


def from_mesh(inputs, spot, axisymmetric=False):
    """{box: number} that an empty box takes."""
    shape, points = inputs.get('shape'), spot.points
    if shape == 'swirl':
        typed = {n: number(n, inputs.get(n, ''), spot.ndim) for n in ('cx', 'cy', 'cz')}
        return dict(zip(('cx', 'cy', 'cz'), map(float, _centre(typed, spot)))) if spot.ndim == 3 else {}
    if shape in ROUND:
        typed = {n: number(n, inputs.get(n, ''), spot.ndim) for n in ('cx', 'cy', 'cz')[:spot.ndim]} if spot.ndim == 3 else {}
        found = dict(zip(('cx', 'cy', 'cz'), map(float, _centre(typed, spot)))) if spot.ndim == 3 else {}
        return dict(found, radius=float(_distance(typed, spot).max()))
    axis = _axis(inputs, spot.ndim)
    if shape == 'table' and inputs.get('over') == 'distance':
        middle = _centre({}, spot) if spot.ndim == 3 else np.array([0., 0.])
        return dict(zip(('cx', 'cy', 'cz'), map(float, middle)))
    low, high = float(points[:, axis].min()), float(points[:, axis].max())
    return {'ground': low, 'low': low, 'high': high}


@dataclass
class Result:
    """One value for each node, and the curve over ``position`` for the picture."""
    position: np.ndarray
    speed: np.ndarray
    scale: float                            # the speed that the turbulence intensity refers to
    direction: np.ndarray                   # of the whole inlet, or the axis of a swirl
    along: str                              # what the position is
    curve: tuple                            # (positions, speeds)
    k: np.ndarray | None = None
    omega: np.ndarray | None = None
    eddy: np.ndarray | None = None
    notes: tuple = ()
    ways: np.ndarray | None = None          # one direction for each node where they differ


def shape(inputs, spot, model=None, axisymmetric=False):
    """The Result of one inlet. Raises Wrong for a box, ValueError for the rest."""
    found, ndim, kind = numbers(inputs, spot.ndim, model), spot.ndim, inputs['shape']
    if ndim == 2 and kind in ROUND and not axisymmetric:
        raise ValueError('A pipe in 2D needs an axisymmetric case. For a plane case choose the channel.')
    if ndim == 2 and kind == 'swirl':
        raise ValueError('A swirl needs a 3D mesh. In 2D the solver has no velocity around the axis.')
    if axisymmetric and kind == 'channel':
        raise ValueError('In an axisymmetric case the inlet is a circle. Choose a pipe.')
    if ndim == 2 and kind == 'table' and inputs.get('over') == 'distance' and axisymmetric:
        found.update(cx=0., cy=0.)
    own = {} if kind == 'table' and inputs.get('over') == 'distance' and None not in (
        found.get('cx'), found.get('cy')) else from_mesh(inputs, spot, axisymmetric)
    found.update({k: v for k, v in own.items() if found.get(k) is None})
    notes, extra = [], {}
    if kind == 'swirl':
        return swirl(found, inputs, spot)
    if kind in ROUND:
        radius = found['radius']
        at = _distance(found, spot)
        if at.max() > radius*(1+1e-6):
            notes.append(f'Nodes lie up to {at.max():.4g} m from the centre, outside the radius. Their speed is 0.')
        mean = _mean(found, inputs, spot, axisymmetric)
        make = (lambda r: pipe(r/radius, mean)) if kind == 'pipe' else lambda r: turbulent_pipe(r/radius, mean, found['n'])
        along, span, scale = 'Distance from the axis (m)', (0., radius), mean
    elif kind == 'channel':
        axis = _axis(inputs, ndim)
        low, high = sorted((found['low'], found['high']))
        if not high > low:
            raise ValueError(f'The inlet has no width along {"XYZ"[axis]}. Choose the axis that leads from wall to wall.')
        at = spot.points[:, axis]
        mean = _mean(found, inputs, spot, axisymmetric)
        make = lambda y: channel(np.abs(2*y-low-high)/(high-low), mean)
        along, span, scale = f'{"XYZ"[axis]} (m)', (low, high), mean
    elif kind == 'table':
        over = inputs.get('over', 'height')
        where, speed = table(inputs.get('rows'), over)
        if over == 'height':
            at = spot.points[:, _axis(inputs, ndim)]-found['ground']
            along = 'Height above ground (m)'
        else:
            centre = np.array([found[n] for n in ('cx', 'cy', 'cz')[:ndim]])
            at = np.linalg.norm(spot.points-centre, axis=1) if not (ndim == 2 and axisymmetric) else np.abs(spot.points[:, 1])
            along = 'Distance from the centre (m)'
        make = lambda x: np.interp(x, where, speed)
        slack = 1e-6*max(abs(where).max(), 1e-300)
        if at.min() < where[0]-slack or at.max() > where[-1]+slack:
            notes.append(f'The inlet reaches from {at.min():.4g} to {at.max():.4g} m, the table from {where[0]:.4g} to '
                         f'{where[-1]:.4g} m. Outside the table the first or last speed holds.')
        span, scale = (float(at.min()), float(at.max())), float(np.abs(speed).max())
        if not scale:
            raise ValueError('The table has no speed above 0.')
    else:
        at = spot.points[:, _axis(inputs, ndim)]-found['ground']
        along, scale = 'Height above ground (m)', found['speed']
        span = (max(float(at.min()), 0.), float(at.max()))
        if at.max() <= 0:
            raise Wrong('ground', 'The whole inlet lies below this ground level.')
        if at.min() < -1e-6*np.ptp(at):
            notes.append(f'The inlet starts {-at.min():.4g} m below the ground level. The speed is 0 there.')
        if kind == 'wind':
            make = lambda z: wind(z, scale, found['height'], found['roughness'])[0]
            _, extra['k'], extra['omega'], extra['eddy'] = wind(at, scale, found['height'], found['roughness'])
        else:
            make = lambda z: power(z, scale, found['height'], found['exponent'])
    way = _way(found, inputs, spot)
    if inputs.get('direction', 'normal') == 'normal' and not spot.patch.flat:
        notes.append('The inlet is not flat. All its nodes take the mean direction.')
    line = np.linspace(*span, 101)
    return Result(at, make(at), scale, way, along, (line, make(line)), notes=tuple(notes), **extra)


def _way(found, inputs, spot):
    """The unit vector of the direction boxes."""
    if inputs.get('direction', 'normal') == 'xyz':
        way = np.array([found[a] for a in 'xyz'[:spot.ndim]])
        return way/np.linalg.norm(way)
    try:
        return np.array(spot.patch.inward[:spot.ndim])
    except ValueError as exc:
        raise ValueError(f'{exc} Give the direction as X, Y and Z.') from exc


def swirl(found, inputs, spot):
    """One speed along the axis and a turn around it: v = U a + (w a) x r. The file gives each node its own direction."""
    axis, notes = _way(found, inputs, spot), []
    arm = spot.points-np.array([found[n] for n in ('cx', 'cy', 'cz')])
    arm = arm-np.outer(arm@axis, axis)      # from the axis to the node
    radius, around = np.linalg.norm(arm, axis=1), np.cross(axis, arm)
    reach = float(radius.max())
    if inputs.get('turn', 'rpm') == 'rpm':
        rate = found['rpm']*2*math.pi/60
        turn, make = rate*around, lambda r: rate*r
    else:                                   # a node on the axis has no direction around it
        off = radius > 1e-9*reach
        turn = np.zeros_like(around)
        turn[off] = found['swirl']*around[off]/radius[off, None]
        make = lambda r: np.full(len(r), found['swirl'])
        if not off.all():
            notes.append('The point on the axis has no swirl.')
    velocity = found['forward']*axis+turn
    speed = np.linalg.norm(velocity, axis=1)
    try:
        out = int((velocity@np.array(spot.patch.inward) <= 0).sum())
    except ValueError:                      # a closed inlet has no mean direction
        out = 0
    if out:
        notes.append(f'At {out} of {len(speed)} points the flow leaves the domain. Check the axis.')
    line = np.linspace(0., reach, 101)
    return Result(radius, speed, found['forward'], axis, 'Distance from the axis (m)', (line, make(line)), notes=tuple(notes),
                  ways=velocity/speed[:, None])


def _mean(found, inputs, spot, axisymmetric):
    """The mean speed. A flow rate is that through the boundary as it stands in the mesh."""
    if inputs.get('given', 'mean') == 'mean':
        return found['mean']
    if axisymmetric and spot.ndim == 2:
        low, high = np.abs(spot.points[:, 1]).min(), np.abs(spot.points[:, 1]).max()
        return found['flow']/(math.pi*(high**2-low**2))
    return found['flow']/spot.patch.area


# ------------------------------------------------------------------ the fluid of the case
def fluid(case, scope, temperature=None, density=None, pressure=None):
    """(density, dynamic viscosity) at an inlet, as SU2 works them out. ValueError when the program does not know them."""
    def value(key):
        return case.get(key, scope).value

    def first(key):
        held = value(key)
        held = held[0] if isinstance(held, (list, tuple)) and held else held
        return UNSET[key] if held in (None, ()) else float(held)
    kind = str(value('FLUID_MODEL'))
    unknown = ValueError('The turbulence in the file needs the density and the viscosity of the fluid. The program cannot work '
                         'them out for this fluid model.')
    if str(value('SOLVER')) in files.INCOMPRESSIBLE:                # CIncEulerSolver.cpp 326-385
        start = float(value('INC_TEMPERATURE_INIT'))
        temperature = start if temperature is None else temperature
        if str(value('INC_DENSITY_MODEL')) in ('CONSTANT', 'BOUSSINESQ') or kind == 'CONSTANT_DENSITY':     # CConfig.cpp 5491
            density = float(value('INC_DENSITY_INIT'))
        elif kind in ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY'):
            if value('INIT_OPTION_INC') == 'DENSITY_INIT' or not case.is_set('INIT_OPTION_INC', scope):      # CConfig.cpp 5514
                density = float(value('INC_DENSITY_INIT'))*start/temperature
            else:
                density = float(value('THERMODYNAMIC_PRESSURE'))*first('MOLECULAR_WEIGHT')/1000/GAS/temperature
        else:
            raise unknown
    else:
        if kind not in ('STANDARD_AIR', 'IDEAL_GAS'):
            raise unknown
        gas = 287.058 if kind == 'STANDARD_AIR' else float(value('GAS_CONSTANT'))
        temperature = float(value('FREESTREAM_TEMPERATURE')) if temperature is None else temperature
        density = pressure/gas/temperature if density is None else density
    model = str(value('VISCOSITY_MODEL'))
    if model == 'CONSTANT_VISCOSITY':
        viscosity = first('MU_CONSTANT')
    elif model == 'SUTHERLAND':                                     # CSutherland.hpp
        reference, constant = first('MU_T_REF'), first('SUTHERLAND_CONSTANT')
        viscosity = first('MU_REF')*(temperature/reference)**1.5*(reference+constant)/(temperature+constant)
    elif model == 'POLYNOMIAL_VISCOSITY':
        viscosity = sum(float(c)*temperature**i for i, c in enumerate(value('MU_POLYCOEFFS')))
    else:
        raise unknown
    if not (density > 0 and viscosity > 0):
        raise unknown
    return density, viscosity


def _row(case, scope, key, marker):
    return next((row for row in case.get(key, scope).value or () if str(getattr(row, 'marker', '')) == marker), None)


def _values(row):
    """All numbers of a record after its name."""
    return [float(v) for v in row.values]


def _typed_turbulence(case, scope, marker, model):
    """What SU2 takes for an inlet without a file: its record, else the free stream (CConfig.cpp 9744)."""
    row = _row(case, scope, 'MARKER_INLET_TURBULENT', marker)
    if row is not None:
        return _values(row)
    keys = {'SST': ('FREESTREAM_TURBULENCEINTENSITY', 'FREESTREAM_TURB2LAMVISCRATIO'), 'SA': ('FREESTREAM_NU_FACTOR',)}[model]
    return [float(case.get(key, scope).value) for key in keys]


def _sa_transition(case, scope):
    return 'BCM' in str(case.get('SA_OPTIONS', scope).value or '').upper()


def _turbulence(case, scope, layout, model, speed, count, given, density_box):
    """Constant k and omega, or nu tilde. CTurbSSTSolver.cpp 640-642 and CTurbSASolver.cpp 642-643."""
    if model not in ('SST', 'SA'):
        return []
    if layout.kind == 'TOTAL_CONDITIONS':
        raise ValueError(f'The speed at {layout.marker} comes out of the run, so the file cannot hold its turbulence. A built profile '
                         'does not work beside an inlet with total pressure in this turbulent case.')
    temperature, density, pressure = density_box
    rho, mu = fluid(case, scope, temperature, density, pressure)
    if model == 'SA':
        return [np.full(count, given[0]*mu/rho*(.005 if _sa_transition(case, scope) else 1))]
    k = 1.5*(speed*given[0])**2
    if not k > 0 or not given[1] > 0:
        raise ValueError(f'The turbulence of {layout.marker} needs a speed, an intensity and a viscosity ratio above 0.')
    return [np.full(count, k), np.full(count, rho*k/(mu*given[1]))]


def _species(case, scope, layout, ndim):
    names = layout.columns[2+ndim:]
    names = [c for c in names if c.name not in ('TKE', 'DISSIPATION', 'NU_TILDE')]
    if not names:
        return []
    row = _row(case, scope, 'MARKER_INLET_SPECIES', layout.marker)
    held = _values(row) if row is not None else []
    if len(held) != len(names):
        raise ValueError(f'Enter the species of {layout.marker} first. The file holds them too.')
    return held


def _state(layout, record):
    """(first column, temperature, density, pressure) of an inlet from its record."""
    if layout.kind == 'MASS_FLOW':
        return record[0], None, record[0], None
    return record[0], record[0], None, record[1] if layout.kind == 'SUPERSONIC' else None


def inputs_of(case, scope):
    """{inlet: remembered input} of the built profiles of a zone. Empty when another file or none is in use."""
    if not built(case, scope):
        return {}
    from .inlet_profile import KINDS
    inlets = {str(row.marker) for key in KINDS.values() for row in case.get(key, scope).value or ()}
    return {row['marker']: row['inputs'] for _, row in given_values.lines(case, scope)
            if row['topic'] == TOPIC and row['marker'] in inlets}


def built(case, scope):
    """True when the profile file in use is one of this program."""
    return case.get('SPECIFIED_INLET_PROFILE', scope).value is True and bool(MAKER.fullmatch(str(case.get('INLET_FILENAME', scope).value)))


def refusal(case, scope, kind, choice):
    """Why this inlet takes no built profile, or ''. ``choice`` is its type."""
    solver = str(case.get('SOLVER', scope).value)
    if kind != 'inlet' or solver.startswith('NEMO') or solver not in files.COMPRESSIBLE+files.INCOMPRESSIBLE:
        return 'A built profile is for velocity inlets and mass flow inlets. This inlet takes typed numbers or a profile file.'
    if choice not in ('VELOCITY_INLET', 'MASS_FLOW'):
        return ('A built profile gives the speed, and this type of inlet takes a pressure. Choose the type '
                +('velocity inlet.' if solver in files.INCOMPRESSIBLE else 'mass flow, which takes a density and a speed.'))
    if case.get('SYSTEM_MEASUREMENTS', scope).value != 'SI':
        return 'A built profile needs SI units.'
    if scope == 'master' and case.zone_scopes():
        return 'The inlets are set for the whole case. A built profile needs an inlet list in the settings of the zone.'
    return ''


@dataclass
class Made:
    text: str
    name: str                               # for INLET_FILENAME
    opened: str                             # the file that SU2 opens
    items: list
    data: dict
    shapes: dict                            # {inlet: Result}
    notes: list


def make(case, scope, zone, inputs):
    """The file of all inlets of a zone. ``inputs`` are those of the built inlets, the others get their typed numbers."""
    ndim = zone.ndime
    items = files.layouts(case, scope, ndim)
    model = case.get('KIND_TURB_MODEL', scope).value
    axisymmetric = case.get('AXISYMMETRIC', scope).value is True
    data, shapes, notes = {}, {}, []
    for layout in items:
        marker, name = layout.marker, 'MARKER_SUPERSONIC_INLET' if layout.kind == 'SUPERSONIC' else 'MARKER_INLET'
        record, spot = _values(_row(case, scope, name, marker)), place(zone, marker)
        count = len(spot.points)
        first, *state = _state(layout, record)
        if marker in inputs:
            said = refusal(case, scope, 'supersonic_inlet' if layout.kind == 'SUPERSONIC' else 'inlet', layout.kind)
            if said:
                raise ValueError(f'{marker}: {said}')
            found = shapes[marker] = shape(inputs[marker], spot, model, axisymmetric)
            notes += [f'{marker}: {text}' for text in found.notes]
            ways = np.broadcast_to(found.direction, (count, ndim)) if found.ways is None else found.ways
            if found.ways is not None and case.get('INLET_USE_NORMAL', scope).value is True:      # CIncEulerSolver.cpp 2678, CEulerSolver.cpp 7242
                raise ValueError(f'{marker}: The solver takes the direction from each face of the inlet, so the swirl would have no effect. '
                                 'Turn off “Flow Direction from Face Normal” under More settings on the page Boundary Conditions.')
            columns = [np.full(count, first), found.speed, *(ways.T+0.)]
            if inputs[marker]['shape'] != 'wind' or model not in ('SST', 'SA'):
                typed = numbers(inputs[marker], ndim, model)
                given = [typed[n] for n in ('intensity', 'ratio', 'factor') if typed.get(n) is not None]
                columns += _turbulence(case, scope, layout, model, found.scale, count, given, state)
            elif model == 'SST':
                columns += [found.k, found.omega]
            else:
                try:
                    rho, mu = fluid(case, scope, *state)
                except ValueError:          # fv1 is 1 where the eddy viscosity is far above the laminar one
                    columns.append(found.eddy)
                else:
                    columns.append(nu_tilde(found.eddy, mu/rho))
        else:
            columns = [np.full(count, v) for v in (first, record[1], *record[2:2+ndim])]
            speed = math.hypot(*record[2:2+ndim]) if layout.kind == 'SUPERSONIC' else abs(record[1])
            given = _typed_turbulence(case, scope, marker, model) if model in ('SST', 'SA') else []
            columns += _turbulence(case, scope, layout, model, speed, count, given, state)
        columns += [np.full(count, v) for v in _species(case, scope, layout, ndim)]
        data[marker] = np.column_stack([spot.points, *columns])
        files._check(layout, ndim, data[marker])
    text = files.text_of(items, data, ndim)
    name = f'{STEM}_{hashlib.sha256(text.encode()).hexdigest()[:10]}.dat'
    return Made(text, name, opened(case, scope, name), items, data, shapes, notes)


def opened(case, scope, name):
    """The file that SU2 opens for this INLET_FILENAME."""
    now = str(case.get('INLET_FILENAME', scope).value)
    for ending in ('.dat', '.csv'):
        now = now[:-4] if now.endswith(ending) else now
    return name[:-4]+files.opened_name(case, scope)[len(now):]


def store(made, folder):
    """Write the file and return the value for INLET_FILENAME. A file with other content under this name stays."""
    tail = made.opened[len(made.name)-4:]
    stem = made.name[:-4]
    for turn in range(100):
        name = stem+(f'_{turn}' if turn else '')
        path = folder/(name+tail)
        try:
            with path.open('x', encoding='utf-8', newline='\n') as stream:
                stream.write(made.text)
            return name+'.dat'
        except FileExistsError:
            if path.is_file() and path.read_bytes() == made.text.encode():
                return name+'.dat'
    raise ValueError(f'{folder} holds too many files with the name {made.name}.')


def compare(made, text, tolerance):
    """What differs between a file and the profile that belongs to the case now: '', 'nodes' or 'values'."""
    from scipy.spatial import cKDTree
    try:
        held = files.parse(text)
    except ValueError:
        return 'nodes'
    ndim, changed = next(iter(made.data.values())).shape[1]-len(made.items[0].columns), ''
    for marker, rows in made.data.items():
        there = held.get(marker)
        if there is None or there.shape[1] != rows.shape[1]:
            return 'nodes'
        distance, near = cKDTree(there[:, :ndim]).query(rows[:, :ndim])
        if not (distance < tolerance).all():
            return 'nodes'
        if not np.allclose(there[near][:, ndim:], rows[:, ndim:], rtol=1e-6, atol=1e-12):
            changed = 'values'
    return changed


def summary(inputs):
    """One line about a built profile, such as 'Atmospheric wind, neutral, 10 m/s at 10 m'."""
    name = SHAPES.get(inputs.get('shape'), 'Table')
    if inputs.get('shape') in ('wind', 'power'):
        return f'{name}, {inputs.get("speed")} m/s at {inputs.get("height")} m'
    if inputs.get('shape') == 'table':
        return f'{name} with {len(inputs.get("rows") or [])} rows'
    if inputs.get('shape') == 'swirl':
        turn = inputs.get('turn', 'rpm')
        return f'{name}, {inputs.get("forward")} m/s forward, {inputs.get(turn)} '+('rpm' if turn == 'rpm' else 'm/s around the axis')
    given = inputs.get('given', 'mean')
    return f'{name}, {inputs.get(given)} '+('m/s on average' if given == 'mean' else NAMES['flow'][1])
