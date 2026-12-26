"""Reference values of a run that SU2 8.6.0 solved in scaled numbers: a stored value times its reference is the real one.

They follow from the configuration of the run, as SU2 works them out. Where SU2 needs a gas model for that, the
table it prints at the start of the run gives them.

Sources: CIncEulerSolver.cpp 425-471, CEulerSolver.cpp 1028-1063, CHeatSolver.cpp 85-97. The length reference is 1.
"""
import math

GAS = 8.31446261815324          # UNIVERSAL_GAS_CONSTANT
# Unit of a field: exponents of density, velocity and temperature. The mesh keeps its length unit in every mode.
POWERS = {
    "Pa": (1, 2, 0), "psf": (1, 2, 0), "Pa²": (2, 4, 0), "psf²": (2, 4, 0), "J/m³": (1, 2, 0),
    "kg/m³": (1, 0, 0), "slug/ft³": (1, 0, 0), "K": (0, 0, 1), "°R": (0, 0, 1),
    "m/s": (0, 1, 0), "ft/s": (0, 1, 0), "m²/s": (0, 1, 0), "ft²/s": (0, 1, 0), "1/s": (0, 1, 0),
    "m²/s²": (0, 2, 0), "ft²/s²": (0, 2, 0), "1/s²": (0, 2, 0), "m/s²": (0, 2, 0), "ft/s²": (0, 2, 0),
    "J/kg": (0, 2, 0), "s": (0, -1, 0), "J/(kg·K)": (0, 2, -1), "W/(m·K)": (1, 3, -1),
    "kg/(m²·s)": (1, 1, 0), "slug/(ft²·s)": (1, 1, 0), "Pa·s": (1, 1, 0), "lbf·s/ft²": (1, 1, 0),
    "kg/s": (1, 1, 0), "kg/(m·s)": (1, 1, 0), "slug/s": (1, 1, 0), "slug/(ft·s)": (1, 1, 0),
    "m³/s": (0, 1, 0), "ft³/s": (0, 1, 0),
}
_ROWS = {"Density": 0, "Velocity-X": 1, "Velocity Magnitude": 1, "Temperature": 2}


def _number(value):
    value = float(value)
    if not 0 < value < math.inf:
        raise ValueError("A reference value must be positive.")
    return value


def _incompressible(case, dimension):
    mode = str(case.value("INC_NONDIM"))
    if mode == "REFERENCE_VALUES":
        return tuple(lambda key=key: _number(case.value(key))
                     for key in ("INC_DENSITY_REF", "INC_VELOCITY_REF", "INC_TEMPERATURE_REF"))

    def density():
        fluid = str(case.value("FLUID_MODEL"))
        if fluid == "CONSTANT_DENSITY" or (str(case.value("INIT_OPTION_INC")) == "DENSITY_INIT"
                                           and str(case.value("INC_DENSITY_MODEL")) != "FLAMELET"):
            return _number(case.value("INC_DENSITY_INIT"))
        if fluid not in ("INC_IDEAL_GAS", "INC_IDEAL_GAS_POLY"):
            raise ValueError("The gas model gives the density.")
        weight = case.value("MOLECULAR_WEIGHT")
        weight = _number(weight[0] if isinstance(weight, (tuple, list)) else weight)
        return _number(case.value("THERMODYNAMIC_PRESSURE")) * weight / 1000 / GAS / _number(case.value("INC_TEMPERATURE_INIT"))

    return (density,
            lambda: _number(math.hypot(*[float(v) for v in case.value("INC_VELOCITY_INIT")][:dimension])),
            lambda: _number(case.value("INC_TEMPERATURE_INIT")))


def _compressible(case):
    solver, fluid = str(case.value("SOLVER")), str(case.value("FLUID_MODEL"))
    if solver not in ("EULER", "NAVIER_STOKES", "RANS") or (
            solver != "EULER" and str(case.value("INIT_OPTION")) != "TD_CONDITIONS"):
        raise ValueError("The solver works out the free stream.")
    if fluid == "STANDARD_AIR" and str(case.value("SYSTEM_MEASUREMENTS")) != "US":
        gamma, gas = 1.4, 287.058
    elif fluid == "IDEAL_GAS":
        gamma, gas = _number(case.value("GAMMA_VALUE")), _number(case.value("GAS_CONSTANT"))
    else:
        raise ValueError("The gas model gives the free stream.")
    pressure = _number(case.value("FREESTREAM_PRESSURE"))
    if str(case.value("FREESTREAM_OPTION")) == "DENSITY_FS":
        density = _number(case.value("FREESTREAM_DENSITY"))
        temperature = pressure / density / gas
    else:
        temperature = _number(case.value("FREESTREAM_TEMPERATURE"))
        density = pressure / temperature / gas
    mode = str(case.value("REF_DIMENSIONALIZATION"))
    scale = {"FREESTREAM_PRESS_EQ_ONE": 1.0, "FREESTREAM_VEL_EQ_MACH": gamma,
             "FREESTREAM_VEL_EQ_ONE": gamma * _number(case.value("MACH_NUMBER"))**2}[mode]
    return density, _number(math.sqrt(scale * pressure / density)), temperature


def _logged(folder):
    """What SU2 printed, per row. More than one answer, for example of several zones, is none."""
    from .acoustic_units import _bytes, _present
    found = [set(), set(), set()]
    for name in ("solver.log", "console.log"):
        path = folder / name
        try:
            text = _bytes(path).decode("utf8", errors="replace") if _present(path) else ""
        except (OSError, ValueError):
            continue
        for line in text.splitlines():
            cells = [cell.strip() for cell in line.split("|")]
            if len(cells) >= 6 and cells[1] in _ROWS:
                try:
                    found[_ROWS[cells[1]]].add(_number(cells[3]))
                except ValueError:
                    pass
    return tuple(values.pop() if len(values) == 1 else None for values in found)


def references(run, dimension):
    """(density, velocity, temperature) of a scaled run in the units of its settings. None where it is not proven."""
    from .run_units import SCALED, system
    case, solver = run.case, str(run.case.value("SOLVER"))
    if system(case) != SCALED:
        return 1.0, 1.0, 1.0
    out = [None, None, None]
    try:
        if solver == "HEAT_EQUATION":       # it has no flow references
            key = "INC_TEMPERATURE_REF" if str(case.value("INC_NONDIM")) == "REFERENCE_VALUES" else "FREESTREAM_TEMPERATURE"
            return None, None, _number(case.value(key))
        if solver.startswith("INC_"):
            for i, read in enumerate(_incompressible(case, dimension)):
                try:
                    out[i] = read()
                except (ValueError, TypeError, IndexError):
                    pass
        else:
            out = list(_compressible(case))
    except (ValueError, TypeError, KeyError, IndexError, ZeroDivisionError, OverflowError):
        pass
    # A design folder has its own run, which the log of the run folder does not separate.
    if None in out and run.config.parent == run.folder:
        out = [ours if ours is not None else logged for ours, logged in zip(out, _logged(run.folder))]
    return tuple(out)


def factor(run, dimension, unit):
    """Real value in ``unit`` per stored value, or None."""
    if unit not in POWERS:
        return None
    value = 1.0
    for reference, power in zip(references(run, dimension), POWERS[unit]):
        if power:
            if reference is None:
                return None
            value *= reference**power
    return value if 0 < value < math.inf else None
