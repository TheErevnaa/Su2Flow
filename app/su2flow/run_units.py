"""Units of a loaded SU2 result, from the configuration of the run that wrote it.

The project configuration can be edited after a run, so it never decides a unit.
The loaded bytes are compared with the files in the project's run folders. The
run that holds the same file gives the settings, also for a time step, for one
zone and after a project is reopened. Without that run there is no unit, and
``Unknown`` says why. Never import Qt here.

SU2 8.6.0 sources:
- Reference values: CEulerSolver.cpp SetNondimensionalization,
  CIncEulerSolver.cpp SetNondimensionalization, CNEMOEulerSolver.cpp 1136-1173,
  CFEM_DG_EulerSolver.cpp 1040-1045. DIMENSIONAL sets all of them to 1.
  Length_Ref is always 1 (CConfig.cpp 1596).
- Heat_Flux of a flow is multiplied by its reference before output, so it is
  physical in every mode (CFVMFlowSolverBase.inl 2649-2662). NEMO is not scaled.
- Heat solver: CHeatSolver.cpp 85-113, 649 and 680.
- Structures are solved in the units of the input (CElasticityOutput.cpp 206-237).
- TIME_AVERAGE: names CFlowOutput.cpp 4143-4189, values 4191-4273, wall values 1823-1826,
  running mean COutput.cpp 1866-1901 from WINDOW_START_ITER on (COutput.cpp 199, CConfig.cpp 4167-4176).
  Flow and NEMO solvers write it. Nothing is multiplied by a reference value.
"""
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path
import json
import math
import os
import time

from .operating import energy

VERSION = "8.6.0"
WHOLE = 64 * 1024 * 1024    # compared completely up to this size
PIECE = 256 * 1024
RETRY = 10.0                # seconds until a missing run is looked for again
CONFIG_LIMIT = 8 * 1024 * 1024

SI, US, SCALED = "SI", "US", "nondimensional"
FLOW = {"EULER", "NAVIER_STOKES", "RANS", "INC_EULER", "INC_NAVIER_STOKES", "INC_RANS"}
NEMO = {"NEMO_EULER", "NEMO_NAVIER_STOKES"}
DG = {"FEM_EULER", "FEM_NAVIER_STOKES", "FEM_RANS", "FEM_LES"}

NO_RUN = "No unit: the run that wrote this result was not found in this project."
NOT_PROVEN = "No unit: the solver gives no unit for this field."

# Names that this program adds beside the SU2 arrays.
ALIASES = {"U": "Velocity", "p": "Pressure", "T": "Temperature", "rho": "Density",
           "Q": "Q_Criterion", "Lambda2": "Q_Criterion", "swirlingStrength": "Vorticity",
           "k": "Turb_Kin_Energy", "omega": "Omega"}
_US_FLOW = {
    "Pressure": "psf", "Density": "slug/ft³", "Velocity": "ft/s", "Temperature": "°R",
    "Momentum": "slug/(ft²·s)", "Laminar_Viscosity": "lbf·s/ft²", "Eddy_Viscosity": "lbf·s/ft²",
    "Nu_Tilde": "ft²/s", "Turb_Kin_Energy": "ft²/s²", "Omega": "1/s", "Wall_Distance": "ft",
    "Vorticity": "1/s", "Q_Criterion": "1/s²", "Delta_Time": "s", "Turb_Delta_Time": "s",
}
_NEMO = {"Pressure": "Pa", "Velocity": "m/s", "Momentum": "kg/(m²·s)", "Temperature_tr": "K",
         "Temperature_ve": "K", "Energy": "J/m³", "Energy_ve": "J/m³"}
_DG = {"Pressure": "Pa", "Density": "kg/m³", "Momentum": "kg/(m²·s)", "Energy": "J/m³",
       "Temperature": "K", "Velocity": "m/s", "Laminar_Viscosity": "Pa·s"}
_SOLID = {"Displacement": "m", "Velocity": "m/s", "Acceleration": "m/s²", "Von_Mises_Stress": "Pa",
          **{name: "Pa" for name in ("Sxx", "Syy", "Szz", "Sxy", "Sxz", "Syz")}}
_VECTORS = ("Velocity", "MeanVelocity", "Momentum", "Displacement", "Acceleration", "Vorticity")
_PHYSICAL = ("Heat_Flux", "Wall_Distance")   # physical in every reference mode

# TIME_AVERAGE. The unit follows from the instantaneous field, squared where SU2 stores a product.
_AVERAGE = {"MeanDensity": "Density", "MeanVelocity": "Velocity", "MeanPressure": "Pressure"}
_PRODUCTS = {
    **{f"RMS[{name}]": "Velocity" for name in ("u", "v", "w", "uv", "uw", "vw")},
    **{name: "Velocity" for name in ("u'u'", "v'v'", "w'w'", "u'v'", "w'u'", "w'v'")},
    **{f"{kind}ReynoldsStress_{axes}": "Velocity" for kind in ("Modeled", "Stochastic")
       for axes in ("XX", "YY", "ZZ", "XY", "XZ", "YZ")},
    "RMS[Pressure]": "Pressure", "p'p'": "Pressure"}
_SQUARE = {"m/s": "m²/s²", "ft/s": "ft²/s²", "Pa": "Pa²", "psf": "psf²"}
_FRICTION = ("MeanSkinFriction", "MeanSkinFriction_x", "MeanSkinFriction_y", "MeanSkinFriction_z")
_FROM = ("The average starts at WINDOW_START_ITER. Without that setting it starts at the first time step of the run, "
         "so it includes the start-up.")
VARIANCE = "p'p'"                       # SU2 8.6.0 output PPRIME
LEVEL = "Fluctuating pressure level"    # added by pressure_level.py
AVERAGED = {*_AVERAGE, *_PRODUCTS, *_FRICTION, LEVEL}
PA_PER_PSF = 47.88025898033584


class Unknown(ValueError):
    """No unit can be proven. The text is the reason shown to the user."""


class RunCase:
    """The configuration of one run, read in the scope of one zone."""

    def __init__(self, case, scope="master"):
        self.source, self.scope = case, scope

    def get(self, key, scope=None):
        return self.source.get(key, scope if scope not in (None, "master") else self.scope)

    def value(self, key):
        return self.get(key).value

    def __getattr__(self, name):
        return getattr(self.source, name)


@dataclass(frozen=True)
class Run:
    folder: Path      # the run folder
    path: Path        # the file SU2 wrote
    config: Path
    case: RunCase


# ---- which bytes are loaded --------------------------------------------------

def payload(window, region=None):
    """(suffix, content, zone name or None) of the frame on screen."""
    solution = getattr(window, "su2_solution", None)
    if isinstance(solution, tuple) and hasattr(solution, "sources"):
        wanted = region if region in {s[0] for s in solution.sources} else solution.selected
        for name, suffix, raw in solution.sources:
            if name == wanted:
                return suffix, raw, name
    elif isinstance(solution, tuple) and hasattr(solution, "selected"):
        frames = solution.frames
        chosen = [f for f in frames if f[0] == solution.selected] or [
            f for f in frames if _close(f[0], solution.selected)]
        if chosen:
            return chosen[0][1], chosen[0][2], None
    elif isinstance(solution, tuple) and len(solution) == 2:
        return solution[0], solution[1], None
    raise Unknown("No unit: no result is loaded.")


def _close(a, b):
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-15)
    except (TypeError, ValueError):
        return False


def _pieces(size):
    if size <= WHOLE:
        return range(0, size, PIECE)
    last = size - PIECE
    return sorted({round(last * i / 255) for i in range(256)})


def same_content(path, raw):
    """Exact below 64 MiB. A larger file is compared in 256 blocks spread over its length."""
    with open(path, "rb") as stream:
        for start in _pieces(len(raw)):
            stream.seek(start)
            if stream.read(PIECE) != bytes(raw[start:start + PIECE]):
                return False
    return True


def _digest(path):
    with open(path, "rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


# ---- which run wrote them ----------------------------------------------------

def _manifest(folder):
    try:
        path = folder / "manifest.json"
        if path.is_symlink() or path.stat().st_size > CONFIG_LIMIT:
            return None
        data = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == VERSION else None


def _config(folder, manifest, path):
    """The configuration SU2 read for this file.

    SU2's design scripts write one configuration beside each solution. All other
    runs use the configuration of the run folder, which must be unchanged."""
    place = path.parent
    while place != folder:
        found = sorted(place.glob("*.cfg"))
        if found:
            direct = [p for p in found if p.name == "config_CFD.cfg"]
            chosen = direct or found
            if len(chosen) != 1:
                raise Unknown("No unit: more than one configuration lies beside this result.")
            return chosen[0]
        place = place.parent
    hashes = manifest.get("sha256") or {}
    for name in manifest.get("configs") or ["case.cfg"]:
        try:
            content = (folder / name).read_bytes()
        except OSError:
            content = b""
        if not content or sha256(content).hexdigest() != hashes.get(name):
            raise Unknown("No unit: the configuration in the run folder has changed since the run.")
    return folder / "case.cfg"


def _written(folder, manifest, suffix, raw):
    """Files of this run with exactly the loaded content."""
    from .job_files import is_output
    from .external_volume import original
    size, source = len(raw), original(raw)
    if source:      # a converted copy names the content of the file SU2 wrote
        suffix, size, digest = source
    for root, _, names in os.walk(folder):
        for name in names:
            if not name.lower().endswith(suffix.lower()):
                continue
            path = Path(root) / name
            try:
                if (path.is_symlink() or path.stat().st_size != size or not is_output(folder, manifest, path)
                        or (_digest(path) != digest if source else not same_content(path, raw))):
                    continue
            except (OSError, ValueError):
                continue
            yield path


def _runs(window):
    """The run of this session first, then the saved runs, newest first."""
    out = []
    folder = getattr(getattr(window, "su2_job", None), "folder", None)
    if folder:
        out.append(Path(folder))
    project = getattr(getattr(window, "_project", None), "path", None)
    if project:
        try:
            out += sorted((p for p in (Path(project) / "SU2Runs").iterdir() if p.is_dir()), reverse=True)
        except OSError:
            pass
    return list(dict.fromkeys(p.resolve() for p in out))


def _open(config, zone):
    from .model import Session
    session = Session()
    session.open(config)
    case = session.case
    scope = "master"
    if zone is not None and case.zone_scopes():
        scope = "zone:" + str(zone).removeprefix("zone")
        if scope not in case.scopes() or case.zone_missing(scope):
            raise Unknown(f"No unit: the run has no configuration for {zone}.")
    elif case.zone_scopes():
        raise Unknown("No unit: the zone of this result is not known.")
    return RunCase(case, scope)


def _facts(case):
    solver = str(case.value("SOLVER"))
    scales = ()
    if system(case) == SCALED:
        scales = tuple(str(case.value(key)) for key in (
            "INC_VELOCITY_INIT", "INC_VELOCITY_REF", "INIT_OPTION", "FREESTREAM_OPTION", "FREESTREAM_PRESSURE",
            "FREESTREAM_TEMPERATURE", "FREESTREAM_DENSITY", "FLUID_MODEL", "GAS_CONSTANT", "REYNOLDS_NUMBER"))
    return (scales, solver, str(case.value("MATH_PROBLEM")), str(case.value("SYSTEM_MEASUREMENTS")),
            str(case.value("REF_DIMENSIONALIZATION")), str(case.value("INC_NONDIM")),
            bool(energy(case)[0]), bool(case.value("WEAKLY_COUPLED_HEAT_EQUATION")),
            _yes(case.value("AXISYMMETRIC")))


def _yes(value):
    return str(value).upper() in ("TRUE", "YES", "1")


def _find(window, suffix, raw, zone):
    if not raw:
        raise Unknown(NO_RUN)
    found, active, problem = [], getattr(getattr(window, "su2_job", None), "folder", None), None
    for folder in _runs(window):
        manifest = _manifest(folder)
        if manifest is None:
            continue
        for path in _written(folder, manifest, suffix, raw):
            try:
                config = _config(folder, manifest, path)
                found.append(Run(folder, path, config, _open(config, zone)))
            except Unknown as exc:
                problem = exc
            except (OSError, ValueError, KeyError) as exc:
                problem = Unknown(f"No unit: the configuration of the run cannot be read ({exc}).")
        if found and active and folder == Path(active).resolve():
            break
    if problem is not None:
        raise problem
    if not found:
        raise Unknown(NO_RUN)
    if len({_facts(run.case) for run in found}) != 1:
        raise Unknown("No unit: runs with different settings hold this same result.")
    return found[0]


def _mark(raw):
    size = len(raw)
    middle = max(0, size // 2 - 32768)
    return size, sha256(bytes(raw[:65536]) + bytes(raw[middle:middle + 65536])
                        + bytes(raw[max(0, size - 65536):])).hexdigest()


def run_of(window, region=None):
    """The run that wrote the frame on screen. ``Unknown`` says why there is none."""
    suffix, raw, zone = payload(window, region)
    key = (_mark(raw), suffix, zone, str(getattr(getattr(window, "su2_job", None), "folder", None)),
           str(getattr(getattr(window, "_project", None), "path", None)))
    memory = getattr(window, "_su2_unit_runs", None)
    if not isinstance(memory, dict):
        memory = {}
        try:
            window._su2_unit_runs = memory
        except AttributeError:
            pass
    known = memory.get(key)
    if known is not None and (isinstance(known[1], Run) or time.monotonic() - known[0] < RETRY):
        result = known[1]
    else:
        try:
            result = _find(window, suffix, raw, zone)
        except Unknown as exc:
            result = str(exc)
        while len(memory) > 63:
            memory.pop(next(iter(memory)))
        memory[key] = time.monotonic(), result
    if isinstance(result, str):
        raise Unknown(result)
    return result


# ---- geometry of the run -----------------------------------------------------

def axisymmetric(window, region=None):
    """AXISYMMETRIC of the run that wrote the result. False when that run is not known."""
    try:
        return _yes(run_of(window, region).case.value("AXISYMMETRIC"))
    except Unknown:
        return False


def axis_note(window, region, dimension):
    """Notes for a 2D report when the run cannot confirm AXISYMMETRIC."""
    if dimension != 2:
        return []
    try:
        run_of(window, region)
        return []
    except Unknown as exc:
        why = str(exc).removeprefix("No unit: ")
        return [f"Axisymmetry could not be confirmed: {why} Areas, volumes, flows and averages are plain 2D "
                "values per unit depth."]


def mesh_unit(window, region=None):
    """m or ft, or in for a US mesh without results. Before a run is known the open project decides."""
    try:
        systems = {str(run_of(window, region).case.value("SYSTEM_MEASUREMENTS"))}
    except Unknown:
        case = getattr(getattr(getattr(window, "su2_document", None), "session", None), "case", None)
        systems = {str(case.get("SYSTEM_MEASUREMENTS", scope).value) for scope in case.scopes()} if case else set()
        if systems == {"US"} and getattr(window, "su2_geometry", None):
            from .mesh_scale import unit
            return unit(window, case, region)
    return {"SI": "m", "US": "ft"}.get(systems.pop(), "") if len(systems) == 1 else ""


# ---- what the values mean ----------------------------------------------------

def mode_key(solver):
    return "INC_NONDIM" if solver.startswith("INC_") or solver == "HEAT_EQUATION" else "REF_DIMENSIONALIZATION"


def system(case):
    """SI, US or SCALED for the solution arrays of a run."""
    solver = str(case.value("SOLVER"))
    if solver != "ELASTICITY" and str(case.value(mode_key(solver))) != "DIMENSIONAL":
        return SCALED
    return US if str(case.value("SYSTEM_MEASUREMENTS")) == "US" else SI


def field_unit(case, name):
    """Unit of one SU2 array of this run. ``Unknown`` says why there is none."""
    from .quantity_field_units import PRIMITIVES, THERMAL
    solver, found = str(case.value("SOLVER")), system(case)
    name = ALIASES.get(name, name)
    if name[-2:] in ("_x", "_y", "_z") and name[:-2] in _VECTORS:
        name = name[:-2]
    if str(case.value("MATH_PROBLEM")) != "DIRECT":
        raise Unknown("No unit: this is an adjoint or design result.")
    if name == "normalisedHelicity":
        raise Unknown("No unit: the cosine between velocity and vorticity.")
    if name == LEVEL:       # it exists only where the conversion to Pa is proven
        return "dB"
    if name in _FRICTION and solver in FLOW | NEMO:
        raise Unknown("No unit: a coefficient, the mean of Skin_Friction_Coefficient.")
    base = _AVERAGE.get(name) or _PRODUCTS.get(name)
    if base and solver in FLOW | NEMO:
        table = _US_FLOW if solver in FLOW and found == US else PRIMITIVES if found != US else {}
        if base not in table:
            raise Unknown(NOT_PROVEN)
        if found == SCALED:
            key = mode_key(solver)
            raise Unknown(f"Nondimensional: the run used {key}={case.value(key)}.")
        return table[base] if name in _AVERAGE else _SQUARE[table[base]]
    table = {}
    if solver in FLOW:
        table = _US_FLOW if found == US else PRIMITIVES
        table = {**table, "helicity": "ft/s²" if found == US else "m/s²"}
        if name in THERMAL and solver.startswith("INC_"):
            if not energy(case)[0] and not (name == "Temperature" and case.value("KIND_SCALAR_MODEL") == "FLAMELET"):
                raise Unknown("No unit: the run did not solve the energy equation.")
            if case.value("WEAKLY_COUPLED_HEAT_EQUATION"):
                raise Unknown("No unit: a separate heat solver wrote this field.")
    elif solver in NEMO and found != US:
        table = {**_NEMO, **({name: "kg/m³"} if name.startswith("Density_") and name[8:].isdigit() else {})}
    elif solver in DG and found != US:
        table = _DG
    elif solver == "HEAT_EQUATION" and found != US:
        table = {"Temperature": "K", "Heat_Flux": "W/m²"}
    elif solver == "ELASTICITY" and found != US:
        table = _SOLID
    if name not in table:
        raise Unknown(NOT_PROVEN)
    physical = name in _PHYSICAL and solver not in NEMO | DG and str(case.value("SYSTEM_MEASUREMENTS")) != "US"
    if found == SCALED and not physical:
        key = mode_key(solver)
        raise Unknown(f"Nondimensional: the run used {key}={case.value(key)}.")
    return table[name]


def names():
    """Every array name that can carry a unit here."""
    from .quantity_field_units import PRIMITIVES
    return {*ALIASES, "helicity", "normalisedHelicity", *PRIMITIVES, *_NEMO, *_DG, *_SOLID,
            *_AVERAGE, *_PRODUCTS, *_FRICTION, LEVEL}


def about(name):
    """What a field holds where its SU2 name can mislead, else ''. For tooltips."""
    if name == LEVEL:
        return ("10 log10(p'p' / pref²), with p'p' in Pa². It is the local pressure fluctuation and includes hydrodynamic "
                "pressure, so it is not far-field sound. Points with p'p' of zero or less are blank. " + _FROM)
    base = name[:-2] if name[-2:] in ("_x", "_y", "_z") else name
    if base in _AVERAGE:
        return "Running mean over the time steps. " + _FROM
    if base == "MeanSkinFriction":
        return "Running mean of the skin friction coefficient. " + _FROM
    if name not in _PRODUCTS:
        return ""
    if name.startswith("RMS["):
        part = "p" if name == "RMS[Pressure]" else name[4:-1]
        what = f"{part}²" if len(part) == 1 else f"{part[0]} times {part[1]}"
        return (f"The solver stores the running mean of {what} under this name. It takes no square root and does not "
                "remove the mean, so this is not an RMS fluctuation. " + _FROM)
    if name == "StochasticReynoldsStress_XY":
        return "The solver adds the xz values to this field too, so it is not the xy component alone. " + _FROM
    if name == "StochasticReynoldsStress_XZ":
        return "The solver never fills this field. It adds the xz values to StochasticReynoldsStress_XY. " + _FROM
    if "ReynoldsStress_" in name:
        return "Running mean of the stress divided by density. " + _FROM
    a, b = name[0], name[2]
    return f"Running mean of {a} times {b} minus the product of their means. " + _FROM


def unit_of(window, name, region=None):
    """(unit, reason). One of them is empty."""
    try:
        return field_unit(run_of(window, region).case, name), ""
    except Unknown as exc:
        return "", str(exc)


def shared_unit(window, name, region=""):
    """(unit, reason) of a field where the zone may be unknown: then only a unit that all zones agree on."""
    if region:
        return unit_of(window, name, region)
    found = [unit_of(window, name, zone) for zone in holding(window, name)] or [unit_of(window, name)]
    if len({unit for unit, _ in found}) > 1:
        return "", "No unit: the zones of this result do not share one."
    return found[0]


def holding(window, name):
    """The zones with this field, when the result has several."""
    blocks, wanted = getattr(window, "su2_blocks", None) or {}, {name, ALIASES.get(name, name)}

    def holds(zone):
        data = blocks[zone]["internalMesh"].dataSet
        return any(part.HasArray(array) for part in (data.GetPointData(), data.GetCellData()) for array in wanted)
    return [zone for zone in blocks if holds(zone)] if len(blocks) > 1 else []


def report_rows(window, rows):
    """Range rows [region, field, low, high] with a unit column, and one note per reason."""
    from .scaled_results import shown
    out, notes = [], []
    for region, name, low, high in rows:
        found = shown(window, name.removesuffix(" (magnitude)"), region)
        unit, reason = found.unit, found.note
        if found.factor != 1.0:
            low, high = (text and f"{float(text) * found.factor:.9g}" if high else text for text in (low, high))
        out.append([region, name, low, high, unit or "—"])
        note = f"{region} · {reason}"
        if reason and reason != NOT_PROVEN and note not in notes:
            notes.append(note)
    return out, notes


# ---- pressure in Pa ----------------------------------------------------------

_PRESSURE_ROWS = ("Static Pressure", "Dynamic Pressure", "Therm. Pressure", "Total Pressure")


def _logged_pressure(folder):
    """Every Pressure_Ref in Pa from the tables SU2 8.6.0 prints. The rules of acoustic_units, also in psf."""
    from .acoustic_units import _bytes, _present
    found = set()
    for name in ("solver.log", "console.log"):
        path = folder / name
        if not _present(path):
            continue
        text = _bytes(path).decode("utf8", errors="replace")
        if "Release 8.6.0 " not in text:
            continue
        for line in text.splitlines():
            cells = [cell.strip() for cell in line.split("|")]
            if len(cells) >= 5 and cells[1] in _PRESSURE_ROWS:
                value = float(cells[3])
                if cells[4] not in ("Pa", "psf") or not 0 < value < math.inf:
                    raise ValueError("Invalid pressure reference.")
                found.add(value * (PA_PER_PSF if cells[4] == "psf" else 1.0))
    return found


def pressure_to_pa(run):
    """Pa per unit of the stored pressure. ``Unknown`` when the run does not prove it."""
    case = run.case
    solver, found = str(case.value("SOLVER")), system(case)
    if solver not in FLOW | NEMO or str(case.value("MATH_PROBLEM")) != "DIRECT":
        raise Unknown("No conversion to Pa: this is not a flow result.")
    us = str(case.value("SYSTEM_MEASUREMENTS")) == "US"
    if us and solver in NEMO:
        raise Unknown("No conversion to Pa: the pressure unit of a NEMO run in US units is not proven.")
    try:
        logged = _logged_pressure(run.folder) if run.config.parent == run.folder else set()
    except (OSError, ValueError):
        raise Unknown("No conversion to Pa: the pressure reference in the run log cannot be read.") from None
    if found != SCALED:
        logged.add(PA_PER_PSF if us else 1.0)
    if len(logged) != 1:
        raise Unknown("No conversion to Pa: the run log "
                      + ("states different pressure references." if logged else "does not state the pressure reference."))
    return logged.pop()


def same_run(run, frames):
    """Keys of [(key, suffix, content)] whose file lies beside ``run.path``, so one configuration wrote them.

    Size and the content at the start, middle and end are compared, which stays fast for long series."""
    from .external_volume import original
    by_size, digests = {}, {}
    try:
        for entry in os.scandir(run.path.parent):
            if entry.is_file(follow_symlinks=False):
                by_size.setdefault(entry.stat(follow_symlinks=False).st_size, []).append(entry.path)
    except OSError:
        return set()
    marks, out = {}, set()
    for key, suffix, raw in frames:
        if source := original(raw):
            for path in by_size.get(source[1], ()):
                if path.lower().endswith(source[0]):
                    if path not in digests:
                        digests[path] = _digest(path)
                    if digests[path] == source[2]:
                        out.add(key)
                        break
            continue
        for path in by_size.get(len(raw), ()):
            if not path.lower().endswith(suffix.lower()):
                continue
            if path not in marks:
                marks[path] = _file_mark(path, len(raw))
            if marks[path] == _mark(raw):
                out.add(key)
                break
    return out


def _file_mark(path, size):
    try:
        with open(path, "rb") as stream:
            def read(start, count):
                stream.seek(start)
                return stream.read(count)
            return size, sha256(read(0, 65536) + read(max(0, size // 2 - 32768), 65536)
                                + read(max(0, size - 65536), 65536)).hexdigest()
    except OSError:
        return None


# ---- time of flight ----------------------------------------------------------

def _logged_velocity(folder):
    """Velocity_Ref from the table SU2 prints. Needed after a Reynolds number start."""
    values = set()
    for name in ("solver.log", "console.log"):
        path = folder / name
        try:
            if path.is_symlink() or path.stat().st_size > CONFIG_LIMIT:
                continue
            text = path.read_text(encoding="utf8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            cells = [cell.strip() for cell in line.split("|")]
            if len(cells) >= 6 and cells[1] in ("Velocity-X", "Velocity Magnitude"):
                try:
                    values.add(float(cells[3]))
                except ValueError:
                    return None
    value = values.pop() if len(values) == 1 else None
    return value if value is not None and 0 < value < math.inf else None


class _Dimensional:
    def __init__(self, case):
        self._case = case

    def get(self, key):
        class Mode:
            value = "DIMENSIONAL"
        return Mode if key in ("REF_DIMENSIONALIZATION", "INC_NONDIM") else self._case.get(key)


def velocity_reference(run, dimension):
    """Velocity_Ref in m/s or ft/s. None when the run does not prove it.

    The mesh keeps its length unit in every mode, so seconds = value / Velocity_Ref."""
    from .plot_reference import reference
    case = run.case
    solver = str(case.value("SOLVER"))
    if system(case) != SCALED:
        return 1.0
    if solver == "HEAT_EQUATION":
        return None
    if solver.startswith("INC_"):
        mode = case.value("INC_NONDIM")
        if mode == "REFERENCE_VALUES":
            value = float(case.value("INC_VELOCITY_REF"))
        else:
            value = math.hypot(*[float(v) for v in case.value("INC_VELOCITY_INIT")][:dimension])
        return value if 0 < value < math.inf else None
    standard_us = case.value("SYSTEM_MEASUREMENTS") == "US" and case.value("FLUID_MODEL") == "STANDARD_AIR"
    if not standard_us:
        try:
            return reference(_Dimensional(case), dimension).speed / reference(case, dimension).speed
        except (ValueError, TypeError, ZeroDivisionError):
            pass
    # A design folder has its own run, which the log of the run folder does not separate.
    return _logged_velocity(run.folder) if run.config.parent == run.folder else None


def flight_time(window, dimension, region=None):
    """(factor to seconds, legend unit, reason) for lengths divided by the solution velocity."""
    try:
        run = run_of(window, region)
    except Unknown as exc:
        return 1.0, "", str(exc)
    scale = velocity_reference(run, dimension)
    if scale is None:
        return 1.0, "nondimensional", "The run does not state its reference velocity."
    return 1.0 / scale, "s", ""


# ---- mass and volume flow ----------------------------------------------------

LBM_PER_SLUG = 32.174   # the factor of SU2 8.6.0, CFlowOutput.cpp 440


def flow_unit(case, kind, per_depth):
    """Unit of the integral of the stored momentum or velocity over a surface."""
    if str(case.value("SOLVER")) not in FLOW | NEMO | DG or str(case.value("MATH_PROBLEM")) != "DIRECT":
        raise Unknown(NOT_PROVEN)
    found = system(case)
    if found == SCALED:
        key = mode_key(str(case.value("SOLVER")))
        raise Unknown(f"Nondimensional: the run used {key}={case.value(key)}.")
    if found == US:
        return {"mass": ("slug/s", "slug/(ft·s)"), "volume": ("ft³/s", "ft²/s")}[kind][per_depth]
    return {"mass": ("kg/s", "kg/(m·s)"), "volume": ("m³/s", "m²/s")}[kind][per_depth]
