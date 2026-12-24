"""Pressure-unit provenance for SU2 8.6.0 history spectra. Never scale by guessing from amplitudes."""
from hashlib import sha256
from pathlib import Path
import json
import math
import re
import stat

PROBE = re.compile(r"(?:^|;)\s*([A-Za-z_]\w*)\s*:\s*Probe\s*\{\s*PRESSURE\s*\}\s*\[")
UNKNOWN = "Confirm pressure units. Use 1 only for pascals."


def _bytes(path):
    info=path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size>8*1024*1024 or
            getattr(info,"st_file_attributes",0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Unavailable or oversized run metadata.")
    return path.read_bytes()


def _present(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


class _HistoryConflict(ValueError):
    """A direct run claims this path but its provenance is inconsistent."""


def history_location(root, name):
    """Resolve child case metadata or an explicitly configured direct-run subfolder."""
    if Path(name).name == name:
        return Path(root), name
    from .run_tables import _selected_table
    path = _selected_table(root, name)
    if path is None:
        raise ValueError("Choose a history inside the selected run.")
    # A named subfolder may belong to a direct run. Never inherit into a child case.
    from .output_names import recorded_history
    base = Path(root).resolve()
    folder = path.parent
    while folder!=base:
        if _present(folder/'case.cfg') or _present(folder/'manifest.json'):
            return path.parent, path.name
        folder=folder.parent
    if recorded_history(base)==name:
        return base, name
    # A changed or missing config must never silently reset a known scale to 1.
    manifest=base/'manifest.json'
    if _present(manifest):
        try:
            data=json.loads(_bytes(manifest))
            if isinstance(data,dict) and data.get('history_output')==name:
                raise _HistoryConflict(name)
            if isinstance(data,dict) and data.get('mode')=='direct' and _present(base/'case.cfg'):
                from .output_names import history_name
                values={}
                for line in _bytes(base/'case.cfg').decode('utf-8-sig').splitlines():
                    key,sep,value=line.partition('%')[0].partition('=')
                    if sep:
                        values[key.strip()]=value.strip()
                if history_name(values)==name:
                    raise _HistoryConflict(name)
        except (ValueError,OSError,RecursionError) as exc:
            raise _HistoryConflict(name) from exc
    return path.parent, path.name


def _references(folder):
    values=set()
    for name in ("solver.log","console.log"):
        path=folder/name
        if not _present(path):
            continue
        text=_bytes(path).decode("utf-8",errors="replace")
        if "Release 8.6.0 " not in text:
            continue
        for line in text.splitlines():
            cells=[token.strip() for token in line.split("|")]
            if len(cells)>=5 and cells[1]=="Static Pressure":
                if cells[4]!="Pa":
                    raise ValueError("Non-SI pressure.")
                value=float(cells[3])
                if not math.isfinite(value) or value<=0:
                    raise ValueError("Invalid pressure reference.")
                values.add(value)
    return values


def _ambiguous(source):
    return dict(mode="ambiguous",expected=None,required=True,metadata_file=source,
                    message="Conflicting or incomplete run metadata. Check all selected signals and enter their Pa conversion.")


def context(root,name,pressure):
    """Return metadata only for the configured history and verbatim pressure probes."""
    if not name.lower().endswith((".csv", ".dat")):
        return None
    source='case.cfg'
    try:
        folder, leaf=history_location(root,name)
    except _HistoryConflict:
        return _ambiguous(source)
    try:
        cfg=folder/"case.cfg"
        if leaf!=name:
            source=Path(name).with_name("case.cfg").as_posix()
        if not _present(cfg):
            return None
        raw=_bytes(cfg)
        values={}
        repeated=False
        for line in raw.decode("utf-8-sig").splitlines():
            key,sep,token=line.partition("%")[0].partition("=")
            if sep:
                key=key.strip()
                if key in values:
                    repeated=True
                values[key]=token.strip()
        from .output_names import history_name
        if leaf!=history_name(values):
            return None
        labels=PROBE.findall(values.get("CUSTOM_OUTPUTS","").strip("'"))
        selected={key.casefold() for key in pressure}
        matched=[label for label in labels if label.casefold() in selected]
        if not matched:
            return None
        solver=values.get("SOLVER","")
        inc=solver.startswith("INC_")
        mode=values.get("INC_NONDIM","INITIAL_VALUES") if inc else values.get("REF_DIMENSIONALIZATION","DIMENSIONAL")
        if (repeated or "CONFIG_LIST" in values or values.get("SYSTEM_MEASUREMENTS","SI")!="SI"
                or len(matched)!=len(selected) or len({key.casefold() for key in matched})!=len(selected)
                or solver not in {"EULER","NAVIER_STOKES","RANS","INC_EULER","INC_NAVIER_STOKES","INC_RANS"}):
            raise ValueError("Ambiguous probe source.")
        manifest=folder/"manifest.json"
        if _present(manifest):
            data=json.loads(_bytes(manifest))
            if not isinstance(data,dict) or data.get("version")!="8.6.0" or data.get("mode")!="direct":
                raise ValueError("Mismatched run manifest.")
            hashes=data.get("sha256")
            if hashes is not None and (not isinstance(hashes,dict) or hashes.get("case.cfg")!=sha256(raw).hexdigest()):
                raise ValueError("Configuration changed.")
        refs=_references(folder)
        if mode=="DIMENSIONAL":
            refs.add(1.)
        elif mode not in (("REFERENCE_VALUES","INITIAL_VALUES") if inc else
                          ("FREESTREAM_PRESS_EQ_ONE","FREESTREAM_VEL_EQ_ONE","FREESTREAM_VEL_EQ_MACH")):
            raise ValueError("Unknown pressure normalization.")
        if len(refs)>1:
            raise ValueError("Conflicting reference pressures.")
        expected=next(iter(refs),None)
        msg=f"{mode} · Raw pressure probes. "
        if expected is not None:
            msg+=f"Expected {expected:g} Pa per unit. "
        else:
            msg+="Check the solver pressure reference in Pa. "
        return dict(mode=mode,expected=expected,required=mode!="DIMENSIONAL",
                    metadata_file=source,message=msg+"Verify the history is unmodified.")
    except (OSError,ValueError,OverflowError,RecursionError):
        return _ambiguous(source)


def resolve(root,name,pressure,scale,custom):
    if type(custom) is not bool:
        raise ValueError("custom_pressure_units must be a boolean.")
    evidence=context(root,name,pressure)
    if scale is None:
        if custom or (evidence and evidence["required"]):
            hint=evidence["message"] if evidence else UNKNOWN
            raise ValueError("Specify pressure_scale in Pa per unit. "+hint)
        scale=1.
    if type(scale) not in (int,float) or not math.isfinite(scale) or scale<=0:
        raise ValueError("Enter a positive finite pressure_scale in Pa per unit.")
    expected=evidence["expected"] if evidence else None
    if not custom and evidence:
        if evidence["mode"]=="ambiguous":
            raise ValueError(evidence["message"]+" Confirm custom_pressure_units=true after verification.")
        if expected is None and scale==1:
            raise ValueError("Pressure reference unavailable for nondimensional probes. "
                             "Verify the scale before confirming custom_pressure_units=true for pascals.")
        if expected is not None and not math.isclose(scale,expected,rel_tol=6e-6):
            raise ValueError(f"Raw pressure probes require {expected:g} Pa per unit. "
                             "For converted histories confirm custom_pressure_units=true.")
    return dict(pa_per_unit=scale,mode=evidence["mode"] if evidence else "unknown",
                metadata_file=evidence["metadata_file"] if evidence else None,
                expected_pa_per_unit=expected,custom_pressure_units=custom,
                note=("User-specified conversion for edited or custom data." if custom else
                      evidence["message"] if evidence else UNKNOWN))

