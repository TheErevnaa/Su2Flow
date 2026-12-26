"""SU2 8.6.0 spatial plot references in the units of the stored flow variables."""
from dataclasses import dataclass
import math

KINDS = {'line', 'curve', 'scatter', 'wall'}
VELOCITIES = {'Velocity_x', 'Velocity_y', 'Velocity_z', 'mag(Velocity)'}
GUIDE = ('Reference scaling needs a matching steady single-zone SI run. '
         'Use Pressure or velocity as a spatial Y field. Other fields retain their values.')


@dataclass(frozen=True)
class Reference:
    pressure: float
    dynamic: float
    speed: float

    def __post_init__(self):
        # SU2 8.6.0 CEulerSolver and CIncEulerSolver replace q below EPS
        # with unity for coefficient output, without changing velocity scaling.
        if 0 <= self.dynamic < 1.e-16:
            object.__setattr__(self, 'dynamic', 1.)
        if not (math.isfinite(self.pressure) and 0 < self.dynamic < math.inf and 0 < self.speed < math.inf):
            raise ValueError('Reference speed and dynamic pressure must be finite and positive.')


def reference(case, dimension):
    """Compute the free stream and SU2 pressure-coefficient denominator separately."""
    def get(key):
        return case.get(key).value

    def positive(key):
        value = float(get(key))
        if not 0 < value < math.inf:
            raise ValueError(f'Use a finite positive {key} for reference scaling.')
        return value

    solver = get('SOLVER')
    if solver in ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS'):
        if get('INC_DENSITY_MODEL') != 'CONSTANT':
            raise ValueError('Incompressible reference scaling requires constant density.')
        velocity = tuple(float(v) for v in get('INC_VELOCITY_INIT'))
        if len(velocity) < dimension:
            raise ValueError('Check the initial velocity components.')
        speed = math.hypot(*velocity[:dimension])
        density = positive('INC_DENSITY_INIT')
        if not 0 < speed < math.inf:
            raise ValueError('Use a finite nonzero INC_VELOCITY_INIT for reference scaling.')
        mode = get('INC_NONDIM')
        if mode == 'DIMENSIONAL':
            return Reference(0., .5*density*speed*speed, speed)
        if mode == 'INITIAL_VALUES':
            return Reference(0., .5, 1.)
        if mode == 'REFERENCE_VALUES':
            # CIncEulerSolver uses the configured scales in Cp even though
            # the pressure and velocity arrays are already nondimensional.
            scale = positive('INC_VELOCITY_REF')
            return Reference(0., .5*positive('INC_DENSITY_REF')*scale*scale, speed/scale)
        raise ValueError('Unknown INC_NONDIM for reference scaling.')

    if solver not in ('EULER', 'NAVIER_STOKES', 'RANS'):
        raise ValueError('Use a finite-volume flow solver for reference scaling.')
    if solver != 'EULER' and get('INIT_OPTION') != 'TD_CONDITIONS':
        raise ValueError('Reynolds initialization recalculates the free stream. Use the stored Pressure_Coefficient as computed.')
    if get('FLUID_MODEL') == 'STANDARD_AIR':
        gamma, gas = 1.4, 287.058
    elif get('FLUID_MODEL') == 'IDEAL_GAS':
        gamma, gas = positive('GAMMA_VALUE'), positive('GAS_CONSTANT')
        if gamma <= 1:
            raise ValueError('GAMMA_VALUE must exceed one.')
    else:
        raise ValueError('Use standard air or ideal gas for compressible reference scaling.')
    mach = positive('MACH_NUMBER')
    pressure = positive('FREESTREAM_PRESSURE')
    if get('FREESTREAM_OPTION') == 'TEMPERATURE_FS':
        sound2 = gamma*gas*positive('FREESTREAM_TEMPERATURE')
    elif get('FREESTREAM_OPTION') == 'DENSITY_FS':
        sound2 = gamma*pressure/positive('FREESTREAM_DENSITY')
    else:
        raise ValueError('Check FREESTREAM_OPTION for reference scaling.')
    mode = get('REF_DIMENSIONALIZATION')
    if mode == 'DIMENSIONAL':
        return Reference(pressure, .5*gamma*pressure*mach*mach, mach*math.sqrt(sound2))
    if mode == 'FREESTREAM_PRESS_EQ_ONE':
        return Reference(1., .5*gamma*mach*mach, mach*math.sqrt(gamma))
    if mode == 'FREESTREAM_VEL_EQ_MACH':
        return Reference(1./gamma, .5*mach*mach, mach)
    if mode == 'FREESTREAM_VEL_EQ_ONE' and 0 < gamma*mach*mach < math.inf:
        return Reference(1./(gamma*mach*mach), .5, 1.)
    raise ValueError('Check the Mach number and REF_DIMENSIONALIZATION.')


def resolve(window, editor):
    kind = editor.kind()
    return resolve_kind(window, kind, kind == 'line' and editor.tab('line')._cumulative.isChecked())


def resolve_kind(window, kind, cumulative=False):
    from .quantity_flow_units import matched_case
    if kind not in KINDS:
        raise ValueError(GUIDE)
    if kind == 'line' and cumulative:
        raise ValueError('Turn off cumulative integration before scaling point values.')
    case = matched_case(window, dimensional=False)
    if case is None:
        raise ValueError(GUIDE + ' Load the matching output and resolve pending configuration edits.')
    return reference(case, window.su2_geometry[1].zones[0].ndime)


def scaled(frame, ref):
    if frame is None or frame.empty:
        return frame
    if not frame.columns.is_unique:
        raise ValueError('Reference scaling requires unique column names.')
    out = frame.copy()
    names = {}
    for key in frame.columns:
        if key == 'Pressure':
            out[key] = (frame[key] - ref.pressure) / ref.dynamic
            names[key] = 'Cp'
        elif key in VELOCITIES:
            out[key] = frame[key] / ref.speed
            names[key] = f'{key} / U∞'
    if not names and 'Pressure_Coefficient' not in frame.columns:
        raise ValueError('Select Pressure, Pressure_Coefficient or a velocity component or magnitude for reference scaling.')
    if set(names.values()).intersection(frame.columns):
        raise ValueError('A reference-scaled column name is already in use.')
    return out.rename(columns=names)


def _region(editor, ed):
    try:
        return editor._currentRegion(ed) or ''
    except AttributeError:      # an editor without a list of zones
        return ''


def install(pp, builder):
    from su2flow_ui.app import app
    from su2flow_ui.view.results.plots import plot_editor_builder as editor
    cls = pp.PlotEditor
    bind = cls._bindAutosave

    def invalidate(ed):
        ed._lastFrame = None
        ed.tab(ed.kind())._data = None
        ed._preview.setText(ed.tr('Press Plot to draw the plot here.'))
        # 1.1.7 also shows the plot over the 3D area.
        editor._layout().hideLarge(ed)
        editor._FRAME_CACHE.pop(str(ed._uuid), None)

    async def computed(ed):
        if ed._yScale.currentData() != 'ref':
            # Use the original sampler and normalization, before the outer
            # FoamFlow wrapper applies its kinematic pressure display rule.
            from .plot_units import shown_frame
            return shown_frame(await editor.PlotBuilderMixin.computeFrame(ed), ed.kind(), _region(editor, ed))
        # A refused replot must not leave an earlier frame exportable.
        try:
            ref = resolve(app.window, ed)
            frames = [(t, scaled(await ed._sampleAt(ed.kind(), t), ref)) for t in ed._plotTimes()]
            return builder.combineTimes(frames, **editor._p4().timeStatArgs(ed))
        except Exception:
            check = getattr(ed, '_su2_check_plot_failure', None)
            if check is not None:
                check()
            invalidate(ed)
            raise

    def refresh(ed):
        if ed._yScale.currentData() == 'ref':
            raise ValueError(GUIDE)
        return builder.scaleFrame(ed._timeSeriesFrame('time'), ed._yScale.currentData())

    def setup(ed):
        bind(ed)
        ed._yScale.setToolTip(GUIDE)
        def changed():
            if ed._loading:
                return
            invalidate(ed)
        ed._yScale.currentIndexChanged.connect(changed)

    cls.computeFrame = computed
    cls._bindAutosave = setup
    editor._liveTimeFrame = refresh
