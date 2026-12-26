"""Bind saved report summaries to the SU2 data they were computed from."""
from hashlib import sha256
from core.source_store import digest_of
import json
from pathlib import Path
import re
import stat
from types import SimpleNamespace
from urllib.parse import unquote

from su2flow_ui.services.results_api import _quantity as qc

from . import quantity_times
from .project_store import ZoneSnapshot
from .series import Series, time_key

RUN_KINDS = {"force", "collateral"}
KINDS = RUN_KINDS | {"point", "volume", "surface", "flux", "functionObject"}
MARKS = {"outdated": " (out of date, compute again)", "unverified": " (saved, source unverified)"}
_RUN_NAME = re.compile(r"[0-9]{8}-[0-9]{6}-[a-z0-9_]+")


class _Other(ValueError):
    """The loaded data is known, and the saved value does not belong to it."""


def _needs_run(kind, fields):
    return kind == "force" or bool(fields & {"totalPressure", "wallShearStress"})


def _active(window, kind):
    """The run a report reads: the one of the loaded result for forces, else the last run."""
    if kind == "force":
        from .quantity_force import run_folder
        return run_folder(window)
    return getattr(window.su2_job, "folder", None)


def _report_folder(window, saved, kind=None):
    """Only a detached job can use the report's exact project-relative copy."""
    project = Path(window._project.path).resolve(strict=True)
    base = project / "SU2Runs"
    active = _active(window, kind)
    if saved and not _RUN_NAME.fullmatch(saved):
        raise ValueError("Invalid saved run name")
    if active:
        active = Path(active)
        if saved and active.name != saved:
            raise _Other("A different run is selected")
        if active.parent != base and not (
            saved and active.parent.name == "SU2Runs" and project not in active.parents
        ):
            raise ValueError("Run folder outside this project")
    elif not saved:
        raise ValueError("No tracked run")
    folder = base / (saved or active.name)
    for path in (base, folder):
        _stat(path)
        if path.resolve(strict=True) != path or not path.is_dir():
            raise ValueError("Redirected run directory")
    return folder


def _volumes(window, kind, options):
    """Use the same region and frame selection as the calculation of this kind."""
    solution = window.su2_solution
    if solution is None or not window.su2_blocks:
        raise ValueError("No solution is loaded")
    # The selection needs the time keys only. Reading the frames here would decode the whole series.
    window = SimpleNamespace(su2_blocks=window.su2_blocks, su2_solution=solution,
                             su2_frames=dict.fromkeys(getattr(window, "su2_frames", None) or ()))
    try:
        region = quantity_times.region(window, options)
    except ValueError as exc:
        raise _Other(str(exc)) from exc
    if kind == "collateral":
        over = bool(quantity_times.seconds(window)) and options.get("timeMode") != "latest"
    else:
        over = qc.flag(options.get("overTime"), False)
        if kind == "functionObject":
            options = {"timeMode": "latest"}
        else:
            options = {"timeMode": "latest", **options}
            over = over or options["timeMode"] == "range"
    try:
        frames = quantity_times.frames(window, options, overTime=over)
    except ValueError as exc:
        raise _Other(str(exc)) from exc
    if isinstance(solution, ZoneSnapshot):
        sources = dict(solution.frames) if solution.frames else {None: solution.sources}
        volumes = {t: next((ext, raw) for zone, ext, raw in sources[t] if zone == region)
                   for t, _ in frames}
    elif isinstance(solution, Series):
        volumes = {t: (ext, raw) for t, ext, raw in solution.frames}
    else:
        volumes = {None: solution}
    for t, _ in frames:
        ext, raw = volumes[t]
        yield (region, t, ext), raw


def _stat(path):
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Redirected run file")
    return s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _names(kind, options):
    """Field names a report can read, in every spelling that quantity_point accepts."""
    from .quantity_point import field_token
    found = set()
    for token in [*qc.words(options.get("fields")), field_token(options)]:
        parts = str(token).split(":")
        name = unquote(parts[1] if len(parts) == 3 and parts[0] in ("SU2", "SU2Cell") else
                       str(token).split(":", 2)[-1] if parts[0] == "su2" else str(token))
        found.add(name)
        if name.startswith("mag(") and name.endswith(")"):
            found.add(name[4:-1])
        elif name[-2:] in ("_x", "_y", "_z"):
            found.add(name[:-2])
    if kind == "surface":
        for token in qc.surfaceTokens(options):
            if token.startswith("scaffold:"):
                cut = qc._scaffold(token.removeprefix("scaffold:"))
                found.add(getattr(getattr(cut, "field", None), "name", ""))
    if kind == "volume" and options.get("over") == "selection":
        from .quantity_volume import _selection_record
        found.update(c.quantity.field for c in _selection_record(options)[2].conditions)
    return found - {"", None}


def _made(window, kind, options):
    """What the report reads apart from the files: the definition of each field that SU2Flow computed,
    and the way of calculation where it changed. Empty for every other report."""
    from .run_units import LEVEL
    rules = []
    if (kind == "force" and options.get("specificationMethod") == "AoA_AoS"
            and qc.number(options.get("AoS"))):
        rules.append("sideslip as in the solver")
    if kind == "volume":
        from .quantity_point import field_token
        from .quantity_volume import EXTREMES
        token = field_token(options)
        if token and options.get("reportType") in EXTREMES and not str(token).startswith(("SU2Cell:", "su2:cell:")):
            rules.append("extremes of point values")
    plans = getattr(getattr(window, "su2_expression_fields", None), "plans", ())
    pressure = getattr(window, "su2_pressure_level", None)
    if kind in ("force", "flux", "collateral") or not (plans or pressure):
        return rules
    names, region = _names(kind, options), quantity_times.region(window, options)
    programs = [[plan.field, place, program] for plan in plans
                for zone, place, program in plan.programs if zone == region]
    while found := [p for p in programs if p[0] in names and p not in rules]:
        rules.extend(found)     # an expression can read the field of another one
        names.update(name for p in found for name in p[2]["fields"])
    if LEVEL in names:
        if region not in getattr(pressure, "scales", {}):
            raise ValueError("The level is not available in this zone")
        rules.append([LEVEL, pressure.reference, pressure.scales[region]])
    return rules


def _source(window, kind, options, cached):
    fields = set(qc.words(options.get("fields"))) if kind == "collateral" else set()
    if kind == "functionObject":
        from .quantity_function import COLLATERAL
        fields = {COLLATERAL.get(options.get("key"), options.get("key") or "")}
    run = kind in RUN_KINDS and _needs_run(kind, fields)
    config = run or any(k.startswith("wall") for k in fields) or (
        kind == "functionObject" and bool(fields & {"totalPressure", "heatTransferCoeff"}))
    data = list(_volumes(window, kind, options)) if kind != "force" else []
    made = json.dumps(_made(window, kind, options), sort_keys=True)
    key = [kind, tuple(sorted(fields))]
    view = ()
    if kind not in RUN_KINDS:
        view = tuple(k for k in ("su2_relative", "su2_corotating") if getattr(window, k, False))
        key.append(view)
        if not config and getattr(window, "su2_raw_mesh", None):
            data.append(("mesh", window.su2_raw_mesh))
    if config:
        doc = window.su2_document
        if getattr(doc, "pending", None) and kind != "force":
            raise ValueError("Pending configuration changes")
        case = doc.session.case
        if kind != "force":     # a force report reads the settings of its run
            key.extend((id(case), len(doc.session.events)))
        data.append(("mesh", window.su2_raw_mesh))
    current = None
    if run:
        folder = _report_folder(window, options.get("su2Run"), kind)
        if kind == "force":
            from .quantity_force import on_walls, run_case
            case = run_case(folder)
            if on_walls(folder, case):
                data.extend(_volumes(window, kind, options))
        key.extend((folder, window._project.path, window.su2_geometry[0],
                    (folder / 'cancel.request').exists()))
        if (kind == "force" and options.get("timeMode") == "current"
                and not qc.flag(options.get("overTime"), False) and case.get("TIME_DOMAIN").value):
            current = time_key(window.su2_solution.selected)
    def with_time(digest):
        if current is None:
            return digest
        return sha256(f"{digest}|{current}".encode()).hexdigest()

    # Only the rendering path may reuse a checked digest. Immutable bytes cache
    # their Python hash. Keep no references to old solutions on the window.
    signature = (key, [(label, id(raw), len(raw), hash(raw)) for label, raw in data])
    cache = getattr(window, "_su2_report_sources", {})
    bucket = (kind, tuple(sorted(fields)), made, options.get("region"), folder.name if run else None,
              tuple(label for label, _ in data))
    if cached and bucket in cache:
        prior, stats, digest = cache[bucket]
        if signature == prior and all(_stat(p) == st for p, st in stats.items()):
            return with_time(digest)

    hasher = sha256()
    hasher.update(kind.encode())
    if view:
        hasher.update(json.dumps(view).encode())
    if made != "[]":        # the digest of every other report stays as it was saved
        hasher.update(made.encode())
    if config:
        hasher.update(sha256(case.to_bytes("master").replace(b"\r\n", b"\n")).digest())
    files = []
    if run:
        from .quantity_force import _file, _run, force_run

        # Reuse all run provenance checks without mutating the desktop job or
        # assigning a historical run to the solver controls.
        context = SimpleNamespace(_project=window._project, su2_job=SimpleNamespace(folder=folder),
                                  su2_document=window.su2_document, su2_geometry=window.su2_geometry,
                                  su2_raw_mesh=window.su2_raw_mesh)
        root = (force_run if kind == "force" else _run)(context).path
        files = [_file(root, name) for name in ("manifest.json", "run-status.json", "case.cfg")]
        files.append(_file(root, json.loads(files[0].read_text("utf8"))["mesh"]))
        if kind == "force" or "wallShearStress" in fields:
            from .output_names import history_name, output_path
            history = output_path(root,history_name(case))
            if kind != "force" or history.exists():     # else the report comes from the walls in ``data``
                files.append(history)
                with history.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(block)
        if kind == "collateral":
            volume = _file(root, str(case.get("VOLUME_FILENAME").value) + window.su2_solution[0])
            if volume.read_bytes() != window.su2_solution[1]:
                raise ValueError("Active volume differs from the run")
            files.append(volume)
    for label, raw in data:
        hasher.update(json.dumps(label).encode())
        hasher.update(bytes.fromhex(digest_of(raw)))
    digest = hasher.hexdigest()
    cache[bucket] = signature, {p: _stat(p) for p in files}, digest
    window._su2_report_sources = cache
    return with_time(digest)


def _checked(window, kind, options, cached):
    try:
        return _source(window, kind, options, cached)
    except _Other:
        return ""
    except (AttributeError, IndexError, KeyError, OSError, StopIteration, TypeError, ValueError):
        # Saving or displaying a historical result must survive detached files.
        return None


def stamp(window, kind, options):
    """Called only for a successful desktop computation before its normal save."""
    options.pop("su2Source", None)
    options.pop("su2Run", None)
    if kind in KINDS:
        digest = _checked(window, kind, options, False)
        if digest:
            options["su2Source"] = digest
            if kind in RUN_KINDS and _needs_run(kind, set(qc.words(options.get("fields")))):
                name = Path(_active(window, kind)).name
                if _RUN_NAME.fullmatch(name):
                    options["su2Run"] = name


def state(window, kind, options, *, cached=False):
    """"none", "current", "outdated" (belongs to other data) or "unverified" (nothing to compare)."""
    if not options.get("lastValue"):
        return "none"
    saved = options.get("su2Source")
    if kind not in KINDS or not saved:
        return "current" if kind not in KINDS else "unverified"
    digest = _checked(window, kind, options, cached)
    if digest is None:
        return "unverified"
    return "current" if digest == saved else "outdated"


def summary(window, kind, options, *, cached=False):
    """The saved value, with a mark unless it was computed from the loaded data."""
    value = options.get("lastValue") or ""
    return value and f"{value}{MARKS.get(state(window, kind, options, cached=cached), '')}"


def record_options(record):
    """Function reports keep their value, zone and settings in separate places."""
    if hasattr(record, "options"):
        return record.kind, record.options or {}
    from .quantity_function_store import extras
    return "functionObject", dict(extras(record), region=getattr(record, "region", ""),
                                  fields=getattr(record, "fields", None) or (),
                                  key=getattr(record, "functionObjectKey", ""), lastValue=record.lastValue)
