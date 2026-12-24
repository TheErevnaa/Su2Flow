"""Packages: a master config plus the zone configs it names (plan §11.0, P6).

A multizone case is several files: the master names its zone configs in
``CONFIG_LIST``. SU2 opens those names relative to its working folder,
which is the master's folder; the GUI does the same. This module is the
file side of a package; the scopes themselves live in :class:`Case`.

Inheritance (SU2 v8.6.0, ``Common/src/CConfig.cpp``)
----------------------------------------------------
A zone config is built by ``CConfig::CConfig(CConfig* config, ...)``
(line 140): it parses the zone file (``SetConfig_Parsing``, which removes
every key it finds from ``all_options``, line 3434), then calls
``SetDefaultFromConfig(config)`` (line 3475): every option still in
``all_options`` (not set in the zone file) whose value was set in the
master file takes the master's value, **except** ``SCREEN_OUTPUT`` and
``HISTORY_OUTPUT``. Only then do the remaining options get SU2's default
(``SetDefault``). So a zone key resolves: zone file, else master file
(unless the key is in :data:`NO_INHERITANCE`), else SU2's default.

Zone arrangement (``CConfig::SetnZone``, line 3630; proven on the binary)
---------------------------------------------------------------------------
* ``SOLVER= MULTIPHYSICS`` forces ``MULTIZONE= YES`` and requires
  ``CONFIG_LIST``.
* ``MULTIZONE= YES`` with a normal ``SOLVER`` (single-physics multizone):
  with ``MULTIZONE_MESH= YES`` (the default) the number of zones is the
  ``NZONE`` of the mesh; ``CONFIG_LIST`` is optional and, when given, must
  have that many entries. Without ``CONFIG_LIST`` every zone reads the
  master file itself, so the case has no zone scopes. With
  ``MULTIZONE_MESH= NO`` ``CONFIG_LIST`` is required, the zone count is its
  length, and each zone names its own mesh (or inherits the master's).
  Zones may use different solvers without ``MULTIPHYSICS``.
* A zone whose effective ``SOLVER`` is ``MULTIPHYSICS`` (it sets no
  ``SOLVER`` and inherits the master's) makes SU2 fail.

Writing
-------
:func:`write` writes the master to ``path`` and every zone beside it under
its ``CONFIG_LIST`` name (relative sub-folders kept). A file is written only
when its bytes differ from what is on disk, so writing into the source
folder overwrites only the files that changed, and writing elsewhere writes
the whole package. A zone whose file was missing and that nobody edited is
not written. Missing folders (of the master or of a zone sub-folder) are
created, as ``Case.write`` does for a single file. Strict: refuses when the
case has an error in any scope, unless ``allow_invalid=True``.

Paths (review 2, D3; proven on the SU2 v8.6.0 binary): SU2 opens the
CONFIG_LIST names and every zone's ``MESH_FILENAME`` relative to its working
folder, the master's folder, and accepts sub-folders (``sub/a.cfg``) and
``../`` paths. Reading keeps any such path. Writing never creates or
changes a file outside the master's folder: a zone path that leaves it is
refused with ``CaseError("zone_path_outside_package")`` when writing
elsewhere, and in place when that zone file would change. Meshes are never
copied; after a write, ``case.last_write_diagnostics`` holds a
``mesh_not_in_target`` warning for each mesh that is not beside the written
master (the return value stays the list of written files).

Standard library only; no Qt.
"""
from __future__ import annotations

import os
import re
from pathlib import Path, PurePath

from .diagnostics import InvalidDocumentError, errors
from .document import CfgDocument

#: Keys a zone does not take from the master (``CConfig::SetDefaultFromConfig``,
#: CConfig.cpp:3477 in v8.6.0).
NO_INHERITANCE = frozenset({"SCREEN_OUTPUT", "HISTORY_OUTPUT"})

#: ``CConfig::GetMesh_FileName`` (CConfig.hpp:5878): the extension SU2 adds
#: for each ``MESH_FORMAT``.
MESH_EXTENSIONS = {"SU2": ".su2", "RECTANGLE": ".su2", "BOX": ".su2",
                   "SU2B": ".su2b", "CGNS": ".cgns"}
_TRIMMED = (".su2", ".su2b", ".cgns")


def is_absolute(name: str) -> bool:
    return PurePath(name).is_absolute() or bool(re.match(r"^[A-Za-z]:", name))


def zone_path(base_dir: Path | None, name: str) -> Path | None:
    """Where SU2 finds the zone file ``name`` when it runs in ``base_dir``."""
    if is_absolute(name):
        return Path(name)
    if base_dir is None:
        return None
    return Path(os.path.normpath(Path(base_dir) / name))


def read_zone(base_dir: Path | None, name: str, scope_id: str) -> tuple[CfgDocument | None, str]:
    """Read one zone file. Returns ``(document, "")`` or ``(None, why)``."""
    p = zone_path(base_dir, name)
    if p is None:
        return None, "the case has no folder"
    try:
        return CfgDocument.read(p, scope=scope_id), ""
    except OSError as exc:
        return None, f"{p}: {exc.strerror or exc}"


def mesh_file_name(mesh: str, mesh_format: str | None) -> str:
    """The file SU2 opens for ``MESH_FILENAME= mesh`` (``GetMesh_FileName``)."""
    name = mesh
    for ext in _TRIMMED:
        if name.endswith(ext):
            name = name[: -len(ext)]
    ext = MESH_EXTENSIONS.get(mesh_format or "SU2")
    return name + ext if ext is not None else mesh


def package_files(case, path: str | Path | None = None) -> dict[str, Path]:
    """Scope id -> the file it is written to, for a master written at ``path``."""
    target = Path(path) if path is not None else case.path
    if target is None:
        raise ValueError("no path given and the case was not read from a file")
    out = {"master": target}
    for sid in case.zone_scopes():
        name = case.zone_filename(sid)
        out[sid] = zone_path(target.parent, name)
    return out


def write(case, path: str | Path | None = None, *, allow_invalid: bool = False) -> list[Path]:
    """Write the package (master at ``path``, zones beside it). Returns the
    files actually written (unchanged files on disk are left alone)."""
    from .case import CaseError
    target = Path(path) if path is not None else case.path
    if target is None:
        raise ValueError("no path given and the case was not read from a file")
    case.last_write_diagnostics = []
    source = case.path
    same_folder = source is not None and _same(Path(source).parent, target.parent)
    if not same_folder:
        absolute = [case.zone_filename(s) for s in case.zone_scopes()
                    if is_absolute(case.zone_filename(s))]
        if absolute:
            raise CaseError("absolute_zone_path",
                            "CONFIG_LIST names an absolute path (" + ", ".join(absolute)
                            + "); a package with absolute zone paths can only be written "
                            "into its own folder", key="CONFIG_LIST")
    outside = [sid for sid, dest in package_files(case, target).items()
               if sid != "master" and not case.zone_missing(sid)
               and not _inside(dest, target.parent)
               and (not same_folder or _would_write(dest, case.to_bytes(sid)))]
    if outside:
        names = ", ".join(case.zone_filename(s) for s in outside)
        raise CaseError("zone_path_outside_package",
                        f"CONFIG_LIST names {names}, outside the master's folder "
                        f"{target.parent}; the writer never creates or changes a file "
                        "outside it (SU2 itself accepts such paths, so a package read "
                        "with them is kept as it is)", key="CONFIG_LIST")
    if not allow_invalid:
        problems = errors(case.validate())
        if problems:
            raise InvalidDocumentError(
                f"{len(problems)} error(s); the package would not be valid SU2 v8.6 input: "
                + "; ".join(str(d) for d in problems[:5]), problems)
    files = package_files(case, target)
    planned: dict[Path, tuple[str, bytes]] = {}
    for sid, dest in files.items():
        if sid != "master" and case.zone_missing(sid):
            continue  # nobody chose its content; never invent a file
        data = case.to_bytes(sid)
        key = Path(_norm(dest))
        if key in planned and planned[key][1] != data:
            raise CaseError("zone_file_conflict",
                            f"{planned[key][0]} and {sid} are both written to {dest} "
                            "with different content", key="CONFIG_LIST")
        planned[key] = (sid, data)
    written: list[Path] = []
    for sid, dest in files.items():
        if sid != "master" and case.zone_missing(sid):
            continue
        data = case.to_bytes(sid)
        try:
            if dest.is_file() and dest.read_bytes() == data:
                continue
        except OSError:
            pass
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        written.append(dest)
    warnings = case.mesh_write_diagnostics(target)
    case._written_to(files)
    case.last_write_diagnostics = warnings
    return written


def _inside(path: Path, folder: Path) -> bool:
    try:
        Path(_norm(path)).relative_to(Path(_norm(folder)))
        return True
    except ValueError:
        return False


def _would_write(dest: Path, data: bytes) -> bool:
    try:
        return not (dest.is_file() and dest.read_bytes() == data)
    except OSError:
        return True


def _norm(p: Path) -> str:
    try:
        return os.path.normcase(str(Path(p).resolve()))
    except OSError:
        return os.path.normcase(str(p))


def _same(a: Path, b: Path) -> bool:
    return _norm(a) == _norm(b)


__all__ = ["NO_INHERITANCE", "MESH_EXTENSIONS", "is_absolute", "zone_path", "read_zone",
           "mesh_file_name", "package_files", "write"]
