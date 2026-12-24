"""Case-local references for generated SU2 probe pairs in History and FFT plots."""
from pathlib import Path, PureWindowsPath
import re


class MissingProbe(ValueError):
    """A plot may be saved before both probe files are available."""


def relative(value):
    """Recognize our generated folder on either desktop, including older absolute paths."""
    path = PureWindowsPath(str(value).strip())
    if (path.name.casefold() != "probe.dat" or
            not path.parent.name.casefold().startswith("su2_") or
            path.parent.parent.name.casefold() != "postprocessing"):
        return None
    folder = path.parent.name
    if not re.fullmatch(r"[A-Za-z0-9_-]+", folder):
        raise ValueError("Invalid SU2 probe folder name.")
    return Path("postProcessing", folder, "probe.dat")


def options(kind, original, *, case=None):
    """Without a case, make XML portable. With a case, populate native editor paths."""
    key = {"history": "paths", "fft": "file"}.get(kind)
    if not key or not original.get(key):
        return original

    def convert(value):
        ref = relative(value)
        if ref is None:
            return value
        return str(case / ref) if case is not None else ref.as_posix()

    values = original[key].split("|") if kind == "history" else [original[key]]
    return {**original, key: "|".join(map(convert, values))}


def root(project, case):
    """Guard every ancestor below the project, including junctions on Windows."""
    project = Path(project).absolute()
    case = Path(case).absolute()
    canonical = project.resolve(strict=True)
    if not case.is_relative_to(project) or case == project:
        raise ValueError("The probe case must belong to the active project.")
    for component in case.relative_to(project).parts + ("postProcessing",):
        canonical = canonical / component
        if canonical.resolve() != canonical:
            raise ValueError("SU2 probes cannot use a redirected case or postProcessing folder.")
    return case / "postProcessing"


def checked(value, project, case):
    ref = relative(value)
    if ref is None:
        return value
    base = root(project, case)
    path = Path(case) / ref
    if Path(value) not in (ref, path):
        raise ValueError("Select an SU2 probe in the active case.")
    expected = base.resolve() / ref.parent.name
    if path.parent.resolve() != expected:
        raise ValueError("SU2 probe folders cannot be redirected.")
    for source in (path, path.with_suffix(".json")):
        if source.resolve() != expected / source.name:
            raise ValueError("SU2 probe files cannot be redirected.")
        if not source.is_file():
            raise MissingProbe(f"Missing SU2 {source.name} in the active case. Reattach the probe.")
    return path


def references(plots):
    """Materialize only saved probe dependencies on the main thread."""
    refs = set()
    for plot in plots:
        key = {"history": "paths", "fft": "file"}.get(plot.kind)
        if key is None:
            continue
        value = plot.options.get(key, "")
        for path in value.split("|") if key == "paths" else (value,):
            ref = relative(path)
            if ref is not None:
                refs.add(ref)
    return sorted(refs)


def copy_pairs(refs, source, destination, case_name):
    """Run inside FileSystem.saveAs's existing copy and rollback boundary."""
    import shutil
    old = Path(source) / case_name
    new = Path(destination) / case_name
    base = root(destination, new)
    missing = []
    for ref in refs:
        try:
            pair = checked(ref, source, old)
        except MissingProbe:
            missing.append(str(ref))
            continue
        target = base / pair.parent.name
        target.mkdir(parents=True, exist_ok=False)
        for item in (pair, pair.with_suffix(".json")):
            shutil.copyfile(item, target / item.name)
    return missing
