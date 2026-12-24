"""SU2 dry-run harness: is a config accepted by ``SU2_CFD -d``?

SU2 itself is the judge of a generated file (plan §8.3). This module runs
``SU2_CFD -d`` on a copy of a case in a temporary directory: the config
(and, for a multizone master, the zone configs named in ``CONFIG_LIST``)
is copied, every mesh the case names is replaced by a 4-line stub mesh,
and ``RESTART_SOL= YES`` is either overridden to ``NO`` in the copy or
reported as needing a restart file. The source files are never written.

Meshes are placed under the name SU2 opens (``su2_mesh_filename``:
``MESH_FILENAME= mymesh`` means ``mymesh.su2``). The restart override
touches only a plain one-line ``RESTART_SOL= YES``; anything else is left
for SU2 to judge. A CGNS or SU2B mesh cannot be stubbed and a file that would land
outside the temporary folder is never written: both come out
``not_checkable`` (categories ``needs_mesh``, ``path_outside_case``).

SU2 is located by: the ``su2_home`` argument, then the environment
variable ``SU2GUI_SU2_HOME``, then ``tools/su2_harness.json``
(``{"su2_home": "..."}``) in the repository. ``PATH`` is never used.

Two installs (rule 5.1). The native Windows package has no
``SU2_CFD_AD``, so it cannot check a discrete adjoint file. An SU2 built
with AD inside WSL can: ``dry_run(..., wsl=True, tool="SU2_CFD_AD")`` runs
that one through ``wsl.exe``. It is located by ``SU2GUI_SU2_WSL``
(``distro:/path/to/install``) or the ``"wsl"`` entry of the harness file
(``{"distro": "...", "su2_home": "/..."}``). Every result names the
install it came from in ``engine``.

Standard library only; no Qt.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePath

from .document import CfgDocument

ENV_VAR = "SU2GUI_SU2_HOME"
ENV_VAR_WSL = "SU2GUI_SU2_WSL"
REPO_ROOT = Path(__file__).resolve().parents[3]
HARNESS_JSON = REPO_ROOT / "tools" / "su2_harness.json"
DEFAULT_MESH = "mesh.su2"  # SU2's default MESH_FILENAME

STATUSES = ("ok", "rejected", "crash", "timeout", "not_checkable")
#: finer reason behind a status
CATEGORIES = {
    "ok": "ok",
    "invalid": "rejected",
    "crash": "crash",
    "timeout": "timeout",
    "needs_restart": "not_checkable",
    "needs_ad": "not_checkable",
    "needs_mlpcpp": "not_checkable",
    "zone_inherits_mesh": "not_checkable",
    "placeholder": "not_checkable",
    "needs_mesh": "not_checkable",         # a mesh format the harness cannot stub
    "path_outside_case": "not_checkable",  # a file would land outside the temp folder
}


class _HarnessRefusal(Exception):
    """The harness cannot build the case copy; the run is not_checkable."""

    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category
        self.message = message

_PLACEHOLDER = re.compile(r"__[A-Z][A-Z0-9_]*__")
_ERROR_BLOCK = re.compile(r"Error in (.*?)\n-+\r?\n(.*?)\r?\n-+ Error Exit", re.S)
_TOKENIZER_ERROR = re.compile(r"Error in (?:CConfig::)?TokenizeString\(\): ?(.*)")


class Su2NotFoundError(RuntimeError):
    """No SU2 v8.6 installation could be located."""


@dataclass
class DryRunResult:
    cfg: str
    status: str
    category: str
    returncode: int | None = None
    message: str = ""
    log_tail: str = ""
    notes: list[str] = field(default_factory=list)
    restart_overridden: bool = False
    seconds: float = 0.0
    engine: str = ""  # which SU2 gave the verdict, e.g. "Windows SU2 SU2_CFD"

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- locate SU2
def _exe_name(tool: str) -> str:
    return tool + (".exe" if os.name == "nt" else "")


def _normalise_home(path: str | os.PathLike) -> Path | None:
    p = Path(path)
    for cand in (p, p / "bin"):
        if (cand / _exe_name("SU2_CFD")).is_file():
            return cand.parent if cand.name.lower() == "bin" else cand
    return None


def find_su2_home(su2_home: str | os.PathLike | None = None) -> Path:
    """The SU2 install folder (the one holding ``bin/SU2_CFD``)."""
    tried = []
    sources: list[tuple[str, str | os.PathLike | None]] = [("argument", su2_home),
                                                           (ENV_VAR, os.environ.get(ENV_VAR))]
    if HARNESS_JSON.is_file():
        try:
            sources.append((str(HARNESS_JSON),
                            json.loads(HARNESS_JSON.read_text(encoding="utf-8")).get("su2_home")))
        except (OSError, ValueError) as exc:
            tried.append(f"{HARNESS_JSON}: unreadable ({exc})")
    for where, value in sources:
        if not value:
            continue
        home = _normalise_home(value)
        if home is not None:
            return home
        tried.append(f"{where}: {value} has no bin/{_exe_name('SU2_CFD')}")
    raise Su2NotFoundError("SU2 not found. Set the su2_home argument, the "
                           f"{ENV_VAR} environment variable or {HARNESS_JSON}. "
                           + "; ".join(tried))


def su2_tool(tool: str = "SU2_CFD", su2_home=None) -> Path:
    return find_su2_home(su2_home) / "bin" / _exe_name(tool)


def wsl_su2(require: bool = True) -> tuple[str, str] | None:
    """(distro, install folder) of the SU2 built with AD inside WSL."""
    value = os.environ.get(ENV_VAR_WSL)
    if value and ":" in value:
        distro, home = value.split(":", 1)
        return distro, home.rstrip("/")
    if HARNESS_JSON.is_file():
        try:
            entry = json.loads(HARNESS_JSON.read_text(encoding="utf-8")).get("wsl") or {}
        except (OSError, ValueError):
            entry = {}
        if entry.get("distro") and entry.get("su2_home"):
            return entry["distro"], str(entry["su2_home"]).rstrip("/")
    if require:
        raise Su2NotFoundError(f"no WSL SU2 configured. Set {ENV_VAR_WSL} (distro:/install/folder) "
                               f"or the \"wsl\" entry of {HARNESS_JSON}.")
    return None


def su2_command(tool: str, workdir: Path, *, su2_home=None, wsl: bool = False) -> tuple[list[str], str]:
    """(argv without the tool's own arguments, name of the install) to run
    ``tool`` with ``workdir`` as its working folder."""
    if not wsl:
        native = "Windows" if os.name == "nt" else "Native"
        return [str(su2_tool(tool, su2_home))], f"{native} SU2 {tool}"
    distro, home = wsl_su2()
    return (["wsl.exe", "-d", distro, "--cd", str(workdir), "--", f"{home}/bin/{tool}"],
            f"WSL SU2 {tool} ({distro})")


# ------------------------------------------------------------- case copying
def _doc_from(data: bytes) -> CfgDocument:
    return CfgDocument.from_bytes(data)


def _first_token(doc: CfgDocument, key: str) -> str | None:
    try:
        toks = doc.get_tokens(key)
    except (KeyError, ValueError):
        return None
    return toks[0] if toks else None


def _tokens(doc: CfgDocument, key: str) -> list[str]:
    try:
        return doc.get_tokens(key)
    except (KeyError, ValueError):
        return []


def _mesh_header(path: Path) -> tuple[int | None, int]:
    ndime, nzone = None, 1
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i > 200:
                    break
                m = re.match(r"\s*NDIME\s*=\s*(\d)", line)
                if m and ndime is None:
                    ndime = int(m.group(1))
                m = re.match(r"\s*NZONE\s*=\s*(\d+)", line)
                if m:
                    nzone = int(m.group(1))
                if ndime is not None and i > 5:
                    break
    except OSError:
        pass
    return ndime, nzone


def write_stub_mesh(path: Path, ndime: int = 2, nzone: int = 1) -> None:
    """A mesh SU2 accepts for a dry run: no points, no elements, no markers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    parts = []
    if nzone > 1:
        parts.append(f"NZONE= {nzone}\n")
    for z in range(nzone):
        if nzone > 1:
            parts.append(f"IZONE= {z + 1}\n")
        parts.append(f"NDIME= {ndime}\nNELEM= 0\nNPOIN= 0\nNMARK= 0\n")
    path.write_text("".join(parts), encoding="ascii", newline="\n")


def _ups(rel: str) -> int:
    """How many levels ``rel`` climbs above its folder at its highest point
    (``sub/../../x`` climbs 1)."""
    depth = lowest = 0
    for part in PurePath(rel).parts:
        if part == "..":
            depth -= 1
            lowest = min(lowest, depth)
        elif part != ".":
            depth += 1
    return -lowest


#: ``GetMesh_FileName`` (CConfig.hpp, v8.6): the extension written for each
#: MESH_FORMAT after ".su2", ".su2b" and ".cgns" are trimmed, in that order.
_MESH_EXT = {"SU2": ".su2", "RECTANGLE": ".su2", "BOX": ".su2", "SU2B": ".su2b",
             "CGNS": ".cgns"}


#: mesh formats an SU2 ASCII stub cannot stand in for (measured: with a
#: stub, CGNS crashes and SU2B reports "not a valid SU2 binary file")
_NO_STUB_FORMATS = {"CGNS", "SU2B"}


def su2_mesh_filename(name: str | None, fmt: str | None) -> str:
    """The file SU2 opens for ``MESH_FILENAME= name`` and ``MESH_FORMAT= fmt``
    (defaults ``mesh`` and ``SU2``): ``mymesh`` -> ``mymesh.su2``,
    ``m.cgns`` with SU2 format -> ``m.su2``. Case-sensitive, like SU2."""
    name = "mesh" if name is None else name
    ext = _MESH_EXT.get(fmt or "SU2")
    if ext is None:  # SU2 stops with "Unrecognized mesh format"; keep the name
        return name
    for trim in (".su2", ".su2b", ".cgns"):
        if name.endswith(trim):
            name = name[:-len(trim)]
    return name + ext


def _plain_yes(doc: CfgDocument, key: str) -> bool:
    """``key`` occurs once, on one line, with exactly the token ``YES``
    and no continuation mark or carriage return."""
    found = doc.entries(key)
    if len(found) != 1:
        return False
    e = found[0]
    if len(e.lines) != 1:
        return False
    line = e.lines[0]
    content = line[:-2] if line.endswith("\r\n") else line[:-1] if line.endswith("\n") else line
    if "\\" in content or "\r" in content:
        return False
    try:
        return e.tokens == ["YES"]
    except ValueError:
        return False


def _inside(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


def _is_abs(p: str) -> bool:
    return PurePath(p).is_absolute() or bool(re.match(r"^[A-Za-z]:", p))


@dataclass
class _Prepared:
    workdir: Path
    cfg_name: str
    notes: list[str]
    restart_overridden: bool
    restart_requested: bool


def _prepare(cfg_path: Path, data: bytes, tmp: Path, *, stub_meshes: bool,
             restart: str, zones: "dict[str, bytes] | None" = None) -> _Prepared:
    src_dir = cfg_path.parent
    notes: list[str] = []
    master = _doc_from(data)

    # zone configs of a multizone master
    zone_names = _tokens(master, "CONFIG_LIST")
    configs: list[tuple[str, bytes, CfgDocument]] = [(cfg_path.name, data, master)]
    for z in zone_names:
        if zones is not None and z in zones:  # in-memory zone document (a package)
            zdata = zones[z]
            configs.append((z, zdata, _doc_from(zdata)))
            continue
        zp = Path(z) if _is_abs(z) else src_dir / z
        try:
            zdata = zp.read_bytes()
        except OSError:
            notes.append(f"zone config {z} not found")
            continue
        configs.append((z, zdata, _doc_from(zdata)))

    # where to put the master so that '..' paths stay inside the temp dir
    refs = [z for z in zone_names] + [m for _, _, d in configs
                                      for m in [_first_token(d, "MESH_FILENAME")] if m]
    depth = max([_ups(r) for r in refs if not _is_abs(r)] + [0])
    workdir = tmp
    for k in range(depth):
        workdir = workdir / f"up{k}"
    workdir.mkdir(parents=True, exist_ok=True)

    restart_overridden = False
    restart_requested = False
    master_mesh = None
    master_fmt = None
    nz_list = len(zone_names)
    for idx, (name, raw, doc) in enumerate(configs):
        changed = False
        if _first_token(doc, "RESTART_SOL") == "YES":
            restart_requested = True
            if restart == "override" and _plain_yes(doc, "RESTART_SOL"):
                doc.set_raw("RESTART_SOL", "NO")
                restart_overridden = changed = True
                notes.append(f"{PurePath(name).name}: RESTART_SOL= YES overridden to NO in the copy")
            elif restart == "override":  # do not hide what SU2 says about this entry
                notes.append(f"{PurePath(name).name}: RESTART_SOL is not a plain 'YES' entry; "
                             "not overridden")
        mesh = _first_token(doc, "MESH_FILENAME")
        if mesh is not None and _is_abs(mesh):
            doc.set_raw("MESH_FILENAME", PurePath(mesh).name)
            notes.append(f"{PurePath(name).name}: absolute MESH_FILENAME {mesh} replaced by its file name")
            mesh = PurePath(mesh).name
            changed = True
        if idx == 0 and any(_is_abs(z) for z in zone_names):
            local = [PurePath(z).name if _is_abs(z) else z for z in zone_names]
            doc.set_raw("CONFIG_LIST", "( " + ", ".join(local) + " )")
            notes.append("absolute CONFIG_LIST entries replaced by their file names")
            changed = True
        out_name = PurePath(name).name if _is_abs(name) else name
        target = workdir / out_name
        if not _inside(target, tmp):
            raise _HarnessRefusal("path_outside_case",
                                  f"config {name} would be copied outside the harness folder")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(doc.to_bytes() if changed else raw)

        # meshes: the file SU2 opens (GetMesh_FileName), not the name as written
        fmt = _first_token(doc, "MESH_FORMAT")
        if idx == 0:
            master_fmt = fmt
            mesh_name = su2_mesh_filename(mesh, fmt)
            master_mesh = mesh_name
        else:
            fmt = fmt or master_fmt
            if mesh is None or su2_mesh_filename(mesh, fmt) == master_mesh:
                continue
            mesh_name = su2_mesh_filename(mesh, fmt)
        real = src_dir / mesh_name
        dest = workdir / mesh_name
        if not _inside(dest, tmp):
            raise _HarnessRefusal("path_outside_case",
                                  f"mesh {mesh_name} would be placed outside the harness folder")
        if dest.exists():
            continue
        if not stub_meshes and real.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(real, dest)
            continue
        if fmt in _NO_STUB_FORMATS:
            raise _HarnessRefusal(
                "needs_mesh", f"{PurePath(name).name}: MESH_FORMAT= {fmt}; the harness can only "
                "stub an SU2 ASCII mesh (run with stub_meshes=False and the real mesh)")
        if fmt not in (None, "SU2"):
            notes.append(f"{PurePath(name).name}: MESH_FORMAT= {fmt}; an SU2-format stub is used")
        ndime, nzone = _mesh_header(real)
        mesh_known = ndime is not None
        if not mesh_known:
            ndime = 2
            notes.append(f"mesh {mesh_name} absent, stub assumes 2D")
        if idx == 0 and nz_list > 1 and _first_token(doc, "MULTIZONE_MESH") != "NO":
            if not mesh_known:
                nzone = max(nzone, nz_list)
            elif nzone != nz_list:
                # the real mesh decides: SU2 rejects a CONFIG_LIST count that
                # differs from NZONE, and the stub must not hide that
                notes.append(f"mesh {mesh_name} has {nzone} zone(s), CONFIG_LIST names {nz_list}")
        try:
            write_stub_mesh(dest, ndime, nzone if idx == 0 else 1)
        except OSError as exc:
            notes.append(f"could not create stub mesh {mesh_name}: {exc}")
    return _Prepared(workdir, PurePath(cfg_path.name).name, notes,
                     restart_overridden, restart_requested)


def _is_zone_config(cfg_path: Path, doc: CfgDocument) -> bool:
    """A zone config of a master in the same folder, with no mesh of its own."""
    if doc.has("MESH_FILENAME") or not cfg_path.parent.is_dir():
        return False
    for other in cfg_path.parent.glob("*.cfg"):
        if other.name == cfg_path.name:
            continue
        try:
            odoc = CfgDocument.read(other)
        except OSError:
            continue
        if any(PurePath(z).name == cfg_path.name for z in _tokens(odoc, "CONFIG_LIST")):
            return True
    return False


# ----------------------------------------------------------- classification
def _classify(rc: int, out: str) -> tuple[str, str]:
    """(category, message) for a finished run."""
    if rc == 0 and "Exit Success" in out:
        return "ok", ""
    m = _ERROR_BLOCK.search(out)
    if m:
        msg = m.group(2).strip()
    else:
        t = _TOKENIZER_ERROR.search(out)
        msg = t.group(0).strip() if t else ""
    low = msg.lower()
    if "requires ad support" in low:
        return "needs_ad", msg
    if "mlpcpp" in low:
        return "needs_mlpcpp", msg
    if "restart file" in low:
        return "needs_restart", msg
    if _PLACEHOLDER.search(msg):  # e.g. OBJECTIVE_FUNCTION= __OBJ_FUNC__
        return "placeholder", msg
    if m:
        return "invalid", msg
    tail = " | ".join(line for line in out.strip().splitlines()[-4:] if line.strip())
    return "crash", msg or f"no SU2 error message (exit code {rc}): {tail}"


def dry_run(cfg_path: str | os.PathLike, *, su2_home=None, timeout: float = 120,
            stub_meshes: bool = True, restart: str = "override",
            text: str | bytes | None = None, keep_dir: str | os.PathLike | None = None,
            zone_check: bool = True, zones: "dict[str, bytes] | None" = None,
            tool: str = "SU2_CFD", wsl: bool = False) -> DryRunResult:
    """Dry-run one config with ``SU2_CFD -d``.

    ``tool`` and ``wsl``: the program and the install that judge the file.
    The default is the native ``SU2_CFD``; a discrete adjoint file needs
    ``tool="SU2_CFD_AD", wsl=True`` (the Windows package has no AD build).

    ``restart``: "override" sets ``RESTART_SOL= NO`` in the copy (noted in
    the result); "report" leaves it and reports a missing restart file as
    not_checkable/needs_restart.
    ``text``: run this content instead of the file's (the file's folder is
    still used to find zone configs and mesh headers; it need not exist).
    ``keep_dir``: build the case there instead of a deleted temp folder.
    ``zones``: zone config contents by their ``CONFIG_LIST`` entry, used
    instead of the files on disk (a package checked as it is in memory).
    """
    if restart not in ("override", "report"):
        raise ValueError("restart must be 'override' or 'report'")
    if not wsl:
        su2_tool(tool, su2_home)  # fail early when SU2 is not installed
    else:
        wsl_su2()
    cfg_path = Path(cfg_path).resolve()
    if text is None:
        data = cfg_path.read_bytes()
    elif isinstance(text, bytes):
        data = text
    else:
        data = text.encode("utf-8", "surrogateescape")
    result = DryRunResult(cfg=str(cfg_path), status="", category="")

    if zone_check and _is_zone_config(cfg_path, _doc_from(data)):
        result.category = "zone_inherits_mesh"
        result.status = CATEGORIES[result.category]
        result.message = "zone config without MESH_FILENAME; checked through its master"
        return result

    tmp_ctx = None
    if keep_dir is not None:
        tmp = Path(keep_dir)
        tmp.mkdir(parents=True, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="su2dry_")
        tmp = Path(tmp_ctx.name)
    try:
        try:
            prep = _prepare(cfg_path, data, tmp, stub_meshes=stub_meshes, restart=restart,
                            zones=zones)
        except _HarnessRefusal as exc:
            result.category = exc.category
            result.status = CATEGORIES[exc.category]
            result.message = exc.message
            result.notes = [exc.message]
            return result
        result.notes = prep.notes
        result.restart_overridden = prep.restart_overridden
        argv, result.engine = su2_command(tool, prep.workdir, su2_home=su2_home, wsl=wsl)
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(argv + ["-d", prep.cfg_name], cwd=prep.workdir,
                                  capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            result.seconds = time.perf_counter() - t0
            out = ((exc.stdout or b"") + (exc.stderr or b"")).decode("utf-8", "replace")
            result.category, result.status = "timeout", "timeout"
            result.message = f"no result after {timeout} s"
            result.log_tail = out[-2000:]
            return result
        result.seconds = time.perf_counter() - t0
        out = (proc.stdout + proc.stderr).decode("utf-8", "replace").replace("\r\n", "\n")
        result.returncode = proc.returncode
        result.log_tail = out[-2000:]
        result.category, result.message = _classify(proc.returncode, out)
        if result.category == "needs_restart" and prep.restart_overridden:
            result.notes.append("a solution file is needed even with RESTART_SOL= NO")
        result.status = CATEGORIES[result.category]
        return result
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


# ------------------------------------------------------- SU2 python parser
_PY_CHECK = r"""
import sys, io, contextlib
sys.path.insert(0, sys.argv[1])
try:
    import SU2
    with contextlib.redirect_stdout(io.StringIO()):
        SU2.io.Config(sys.argv[2])
except BaseException as exc:
    print("FAIL", type(exc).__name__ + ": " + str(exc)[:300])
    sys.exit(1)
print("OK")
"""


def python_parser_check(cfg_path: str | os.PathLike, su2_home=None,
                        timeout: float = 60) -> tuple[bool, str]:
    """Load ``cfg_path`` with SU2's Python parser (``SU2.io.Config``) in a
    subprocess. Returns (ok, message)."""
    bin_dir = find_su2_home(su2_home) / "bin"
    p = Path(cfg_path).resolve()
    if not p.is_file():  # SU2.io.Config silently swallows a missing file
        return False, f"file not found: {p}"
    env = dict(os.environ)  # child only; the user's environment is not changed
    env["SU2_RUN"] = str(bin_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run([sys.executable, "-c", _PY_CHECK, str(bin_dir), str(p)],
                              capture_output=True, timeout=timeout, env=env, cwd=tempfile.gettempdir())
    except subprocess.TimeoutExpired:
        return False, f"timeout after {timeout} s"
    out = proc.stdout.decode("utf-8", "replace").strip().splitlines()
    last = out[-1] if out else proc.stderr.decode("utf-8", "replace").strip()[-300:]
    if proc.returncode == 0 and last == "OK":
        return True, "OK"
    return False, last[5:] if last.startswith("FAIL ") else last


_PY_VIEW = r"""
import sys, io, json, re, contextlib
sys.path.insert(0, sys.argv[1])
try:
    import SU2
    with contextlib.redirect_stdout(io.StringIO()):
        cfg = SU2.io.Config(sys.argv[2])
except BaseException as exc:
    print(json.dumps({"__error__": type(exc).__name__ + ": " + str(exc)[:300]}))
    sys.exit(0)
def canon(v):
    # the same value written another way reads the same: 1E3 and 1000.0, the order of a dict's keys
    if isinstance(v, dict):
        return {str(k): canon(v[k]) for k in sorted(v, key=str)}
    if isinstance(v, (list, tuple)):
        return [canon(x) for x in v]
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return float(v)
    text = str(v).strip()
    if re.fullmatch(r"\(?[^()]*\)?", text) and ("," in text or text[:1] == "("):
        parts = [t.strip() for t in text.strip("()").split(",")]
        body = ",".join(str(canon(t)) for t in parts)
        return "(" + body + ")" if text[:1] == "(" else body
    try:
        return float(text)
    except ValueError:
        return text
print(json.dumps({str(k): json.dumps(canon(v), sort_keys=True) for k, v in cfg.items()}))
"""


def python_view(cfg_path: str | os.PathLike, su2_home=None, timeout: float = 60) -> dict[str, str]:
    """What SU2's Python reader makes of every key of ``cfg_path``: each
    value of ``SU2.io.Config`` as JSON text. SU2's scripts work on these
    values, not on the file, so two files the scripts treat alike have the
    same view. Numbers are compared as numbers (``1E3`` and ``1000.0``) and
    a dict by its keys; text stays as it is, parentheses included, because
    the scripts use some keys as plain text. ``{"__error__": ...}`` when
    the reader fails."""
    bin_dir = find_su2_home(su2_home) / "bin"
    p = Path(cfg_path).resolve()
    if not p.is_file():
        return {"__error__": f"file not found: {p}"}
    env = dict(os.environ)  # child only; the user's environment is not changed
    env["SU2_RUN"] = str(bin_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run([sys.executable, "-c", _PY_VIEW, str(bin_dir), str(p)],
                              capture_output=True, timeout=timeout, env=env, cwd=tempfile.gettempdir())
        lines = proc.stdout.decode("utf-8", "replace").strip().splitlines()
        return json.loads(lines[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError) as exc:
        return {"__error__": f"{type(exc).__name__}: {exc}"[:300]}


_SCRIPT_KEYS: dict[str, frozenset[str]] = {}


def python_script_keys(su2_home=None) -> frozenset[str]:
    """Every upper-case name SU2's Python package uses as a config key
    (``config["KEY"]``, ``config.KEY``, ``case("KEY")``, ``get("KEY")``).
    A key outside this set is carried by the scripts as text and never
    looked at. ``historyMap.py`` is left out: it names history fields."""
    pkg = find_su2_home(su2_home) / "bin" / "SU2"
    found = _SCRIPT_KEYS.get(str(pkg))
    if found is None:
        names: set[str] = set()
        pattern = re.compile(r"""(?:\[\s*["']|\b(?:case|get|pop)\(\s*["']|\.(?=[A-Z]))([A-Z][A-Z0-9_]{3,})""")
        for f in pkg.rglob("*.py"):
            if f.name == "historyMap.py":
                continue
            try:
                names.update(pattern.findall(f.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
        found = _SCRIPT_KEYS[str(pkg)] = frozenset(names)
    return found
