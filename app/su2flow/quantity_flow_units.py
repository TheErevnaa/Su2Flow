"""Only assign dimensional flow units to matching steady SU2Flow jobs."""

from functools import wraps
import math
from pathlib import Path
from types import SimpleNamespace


def _run(window):
    """Only recover the specific steady result selected by project discovery."""
    job = window.su2_job
    if getattr(job, "folder", None):
        return window, None
    if getattr(job, "phase", None) != "Idle" or getattr(job, "series_last", None):
        raise ValueError("No matching steady run.")
    recovered = getattr(job, "volume_last", None)
    if recovered:
        folder, _, output = recovered
    else:
        folder, output = job.restart_folder, job.last
    if not folder or not output:
        raise ValueError("No recovered steady output.")
    return SimpleNamespace(
        _project=window._project, su2_job=SimpleNamespace(folder=folder),
        su2_geometry=window.su2_geometry, su2_document=window.su2_document,
        su2_raw_mesh=window.su2_raw_mesh,
    ), Path(output)


def _output(case, ext, raw, folder, manifest):
    from .motion_frames import EXTENSIONS, steady_volume
    from .output_names import restart_plan
    from .staging import portable
    from .tecplot_volume import TITLE

    outputs = case.get("OUTPUT_FILES").value or ()
    if ext == ".csv" or (ext == ".dat" and not raw.startswith(TITLE)):
        spec = restart_plan(case, [])
        if spec and ext in spec["extensions"]:
            return spec["prefix"] + ext
    else:
        formats = dict(EXTENSIONS, TECPLOT_ASCII=".dat", CGNS=".cgns")
        prefix = portable(case.get("VOLUME_FILENAME").value or "vol_solution")
        if ext == ".vtu" and "PARAVIEW_MULTIBLOCK" in outputs:
            # Never infer a volume from the .vtu suffix of a boundary dataset.
            spec = manifest.get("fixed_volumes", {})
            name = prefix + "/zone_0/Internal.vtu"
            configured = list(dict.fromkeys(formats[k] for k in outputs if k in formats))
            if (spec.get("extensions") == configured and spec.get("prefix") == prefix
                    and spec["step"] is None and steady_volume(folder, manifest) == folder / name):
                return name
        if any(formats.get(writer) == ext for writer in outputs):
            return prefix + ext
    raise ValueError("Solution format not requested by this run.")


def _matches(folder, name, raw, recovered, manifest):
    from .job_files import is_output
    from .quantity_provenance import _stat

    path = folder / name
    if not raw or (recovered is not None and path != recovered):
        return False
    parent = folder
    for part in Path(name).parent.parts:
        parent /= part
        _stat(parent)
    before = _stat(path)
    if before[1] != len(raw) or path.resolve(strict=True) != path or not path.is_file():
        return False
    if not is_output(folder, manifest, path):
        return False
    # Compare exactly without allocating another complete volume.
    view = memoryview(raw)
    chunk = 1024 * 1024
    with path.open("rb") as stream:
        for start in range(0, len(raw), chunk):
            if stream.read(chunk) != view[start:start + chunk]:
                return False
    return before == _stat(path)


def verified_case(window):
    """Reports require physical units even if a solver-scaled plot is supported."""
    return matched_case(window, dimensional=True)


def matched_case(window, *, dimensional):
    solution = getattr(window, "su2_solution", None)
    if not (
        isinstance(solution, tuple)
        and len(solution) == 2
        and isinstance(solution[1], bytes)
        and solution[0] in (".dat", ".csv", ".vtu", ".vtk", ".cgns")
        and not getattr(window, "su2_frames", None)
    ):
        return None
    if not getattr(window, "su2_job", None):
        return None
    import json
    from .quantity_force import _file, _verified_inputs
    from .motion_inputs import moves
    from .quantity_provenance import _report_folder

    try:
        source, recovered = _run(window)
        project_run = _report_folder(source, None)
        folder, case = _verified_inputs(source)
        get = lambda key: case.get(key).value
        solver = get("SOLVER")
        if (
            folder != project_run
            or get("TIME_DOMAIN")
            or get("SYSTEM_MEASUREMENTS") != "SI"
            or get("MATH_PROBLEM") != "DIRECT"
            or get("GRID_MOVEMENT") != "NONE"
            or get("DEFORM_MESH")
            or moves(case)
            or get("MESH_FORMAT") != "SU2"
            or solver not in ("EULER", "NAVIER_STOKES", "RANS", "INC_EULER", "INC_NAVIER_STOKES", "INC_RANS")
        ):
            return None
        mode = "INC_NONDIM" if solver.startswith("INC_") else "REF_DIMENSIONALIZATION"
        if dimensional and get(mode) != "DIMENSIONAL":
            return None
        ext, raw = solution
        manifest = json.loads(_file(folder, "manifest.json").read_text(encoding="utf8"))
        name = _output(case, ext, raw, folder, manifest)
        if recovered is not None and recovered != folder / name:
            # Discovery keeps the restart for Continue while Results shows a volume of that run.
            # The settings are the same for every output of one verified direct run.
            from .job_files import result_file
            from .quantity_provenance import _stat
            if (getattr(window.su2_job, "volume_last", None)
                    or recovered != result_file(folder, manifest)
                    or recovered.resolve(strict=True) != recovered):
                return None
            _stat(recovered)
            recovered = None
        if not _matches(folder, name, raw, recovered, manifest):
            return None
        dim = window.su2_geometry[1].zones[0].ndime
        if dim == 2 or (dim == 3 and not get("AXISYMMETRIC")):
            return case
    except (AttributeError, KeyError, IndexError, OSError, ValueError, TypeError, RuntimeError):
        pass
    return None


def unit(window, kind):
    case = verified_case(window)
    if case is None:
        return ""
    if window.su2_geometry[1].zones[0].ndime == 2 and not case.get("AXISYMMETRIC").value:
        return "kg/(m·s)" if kind == "mass" else "m²/s"
    return "kg/s" if kind == "mass" else "m³/s"


def from_run(qc, window, result, kind, region):
    """Unit from the run that wrote the result: US units, time steps and zones too.

    Convention for US runs: the report keeps slug/s, the unit of the stored momentum,
    and adds lbm/s, the unit of SURFACE_MASSFLOW in the SU2 history. SU2 8.6.0 uses
    1 slug = 32.174 lbm there (CFlowOutput.cpp 440)."""
    from .quantity_flux import _zone
    from . import scaled_results
    from .run_units import LBM_PER_SLUG, SCALED, Unknown, axisymmetric, flow_unit, run_of, system
    factor, note = 1.0, ""
    try:
        run = run_of(window, region)
        depth = _zone(window, region).ndime == 2 and not axisymmetric(window, region)
        if system(run.case) == SCALED:
            unit = flow_unit(scaled_results.real_case(run), kind, depth)
            found = scaled_results.answer(run, scaled_results.dimension(window), unit)
            note = found.note
            if found.unit != unit:      # the stored numbers are shown
                result.notes.append(note)
                return ""
            factor = found.factor
        else:
            unit = flow_unit(run.case, kind, depth)
    except Unknown as exc:
        result.notes.append(str(exc))
        return ""
    result.units = [""] + [unit] * (len(result.headers) - 1)
    result.notes.append(note or "Flow unit from the settings of the run that wrote this result.")
    pounds = unit.replace("slug", "lbm") if unit.startswith("slug") else ""

    def text(value):
        extra = f" ({qc.fmt(value * LBM_PER_SLUG)} {pounds})" if pounds else ""
        return f"{qc.fmt(value)} {unit}{extra}"

    head, tail = result.lastValue, qc.fmt(result.rows[-1][-1])
    if factor != 1.0:
        result._su2_factors = {(0, 1): factor}
        result.rows = [[v * factor if isinstance(v, (float, int)) else v for v in row] for row in result.rows]
    if result.rows[0][0] == "Net flow" and len(result.rows) == 4:
        result.lastValue = " · ".join(f"{row[0]} {text(row[-1])}" for row in result.rows)
    elif head.endswith(tail):
        result.lastValue = head[:len(head) - len(tail)] + text(result.rows[-1][-1])
    else:
        result.lastValue = f"{head} [{unit}]"
    if pounds:
        result.notes.append(f"The solver writes this mass flow in {pounds} to its history (SURFACE_MASSFLOW). "
                            f"1 slug = {LBM_PER_SLUG} lbm.")
    return unit


def label(qc, result, kind):
    family = result.units[1]
    if kind == "flowSplit":
        return " · ".join(f"{row[0]} {qc.fmt(row[-1])} {family}" for row in result.rows)
    if kind == "patches":
        return f"{len(result.rows)} boundaries · {result.headers[1]} [{family}]"
    return f"{kind} {qc.fmt(result.rows[-1][-1])} {family}"


def annotate(qc, result, kind):
    result._su2_flow_label = kind
    result.lastValue = label(qc, result, kind)
    result.notes.append("Flow units verified against the matching steady job.")


def convert(qc, original, result, target):
    """Never interpret a user marker named Time or outlet [kg/s] as a column type."""
    native = getattr(result, "si", None) or result
    if target and hasattr(native, '_su2_measures'):
        from .quantity_field_units import convert as convert_fields
        return convert_fields(qc,native,target)
    kind = getattr(native, "_su2_flow_label", None)
    if not kind or not target:
        return original(result, target)
    from su2flow_ui.services.results_api._quantity_p4 import convertValue, unitFamily
    from copy import deepcopy

    source = native.units[1]
    if unitFamily(target) != source:
        raise qc.QuantityRefusal("Choose a matching flow unit.")
    out = deepcopy(native)
    out.si = native
    out.displayUnit = target
    for row in [*out.rows, *out.series]:        # the first column is the marker or the time
        for i in range(1, len(row)):
            row[i] = convertValue(row[i], source, target)
            if not math.isfinite(row[i]):
                raise qc.QuantityRefusal("The flow value exceeds the display range.")
    out.units = [""] + [target] * (len(out.headers) - 1)
    out.seriesUnits = [target if u == source else u for u in out.seriesUnits]
    out.lastValue = label(qc, out, kind)
    return out


def install(qc):
    original = qc.convertResult
    if getattr(original, "su2_flow_units", False):
        return

    @wraps(original)
    def wrapped(result, target):
        return convert(qc, original, result, target)

    wrapped.su2_flow_units = True
    qc.convertResult = wrapped
