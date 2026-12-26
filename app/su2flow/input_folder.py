"""The extra input files of a case: profiles, tables, restart and property files.

The files stay where they are. Each one is searched on its own: in the folder of the configuration, of the mesh, of
the project and in the remembered folders. The open case remembers the folders and the files that a person chose, and
the project keeps them. Every copy and every undo step of a case shares one memory. A new or another case starts
without one.
"""
from contextlib import contextmanager
import json
from pathlib import Path, PurePosixPath

KEY = 'input_folder'            # in the display record of a saved project
FILES = 'input_files'           # beside it: further folders and the files chosen one by one
WHERE = 'Choose the file under Input Files on the Run page.'


class MissingInputs(ValueError):
    """Files that a run needs and the folders that were searched. ``choices``: names with different files."""

    def __init__(self, names, places, choices=None):
        self.names, self.places, self.choices = tuple(names), tuple(places), dict(choices or {})
        if not self.names:
            super().__init__(' '.join(f"Different files have the name {name}: {' and '.join(map(str, found))}."
                                      for name, found in self.choices.items())+' '+WHERE)
            return
        looked = (' Looked in ' + ' and '.join(f'{p}' if p.is_dir() else f'{p} (this folder no longer exists)'
                                               for p in self.places) + '.'
                  if self.places else ' This case has no input folder yet.')
        super().__init__(f"Missing case input {', '.join(self.names)}.{looked} {WHERE}")


class Memory:
    """``used``: a run or a saved project named the folder. ``chosen``: a person or an API call selected it.
    ``folders``: more folders that runs read. ``files``: name and file that a person chose. ``mesh``: folder of the mesh."""
    __slots__ = ('folder', 'used', 'chosen', 'stays', 'copying', 'folders', 'files', 'mesh')

    def __init__(self):
        self.folder, self.used, self.chosen, self.stays, self.copying = None, False, False, False, False
        self.folders, self.files, self.mesh = [], {}, None

    def __copy__(self):
        return self

    def __deepcopy__(self, _memo):
        return self


def memory(case):
    held = getattr(case, 'su2flow_inputs', None)
    if held is None:
        held = case.su2flow_inputs = Memory()
    return held


def carry(old, new):
    """The edited, saved or rebuilt form of the same case keeps the folder."""
    held = new.su2flow_inputs = memory(old)
    if held.folder is None and old.path and new.path and Path(old.path).resolve().parent != Path(new.path).resolve().parent:
        held.folder = Path(old.path).resolve().parent       # the configuration moved, its files did not
    if held.folder is not None and new.path and new.path != old.path:
        held.used = True
    from .plot_choice import carry as carry_plots
    return carry_plots(old, new)


def remember(case, folder, chosen=False):
    held = memory(case)
    folder = Path(folder).resolve()
    held.chosen = chosen or held.chosen and held.folder == folder
    held.folder, held.used = folder, True
    if chosen:                          # its files take the place of those chosen before
        held.files = {name: path for name, path in held.files.items() if not has(folder, name)}


# ------------------------------------------------------------------ search
def has(folder, name):
    path = folder/name
    return path.is_file() and path.resolve().is_relative_to(folder)


def places(case, source=None, project=None):
    """The folders that are searched, in this order. A folder that a person chose comes first."""
    held = memory(case)
    rows = [held.folder if held.chosen else None, Path(case.path).parent if case.path else None, source, held.mesh,
            project, held.folder, *held.folders]
    return list(dict.fromkeys(Path(p).resolve() for p in rows if p))


_checksums = {}


def _content(path):
    from .job_files import digest
    state = path.stat()
    key = path, state.st_size, state.st_mtime_ns
    if key not in _checksums:
        _checksums[key] = digest(path)
    return _checksums[key]


def _different(paths):
    """One path for each content."""
    if len(paths) < 2:
        return paths
    if len({p.stat().st_size for p in paths}) == len(paths):
        return paths                    # large files are read only when their sizes agree
    return list({_content(p): p for p in reversed(paths)}.values())[::-1]


def candidates(case, name, source=None, chosen=False, project=None):
    """The file for this name: none, one, or several with different content."""
    held = memory(case)
    own = held.files.get(name)
    if chosen:                          # only this folder, and what was chosen for the single file
        folder = Path(source).resolve()
        return [folder/name] if has(folder, name) else [own] if own and own.is_file() else []
    if own:
        return [own] if own.is_file() else []
    if held.chosen and has(held.folder, name):
        return [held.folder/name]
    return _different(list(dict.fromkeys((p/name).resolve() for p in places(case, source, project) if has(p, name))))


def locate(case, names, source=None, chosen=False, project=None):
    """{name: file}. Raises MissingInputs when a file is missing, or when different files have its name.

    ``source`` is the folder of the configuration or mesh. With ``chosen`` it was selected for this call, so only
    that folder is searched."""
    found = {name: candidates(case, name, source, chosen, project) for name in names}
    missing = [name for name, paths in found.items() if not paths]
    unclear = {name: paths for name, paths in found.items() if len(paths) > 1}
    if missing or unclear:
        looked = [Path(source).resolve()] if chosen else places(case, source, project)
        raise MissingInputs(missing, looked, unclear)
    return {name: paths[0].resolve() for name, paths in found.items()}


def main_folder(found):
    """The folder of the first file, seen from the name it is used under."""
    for name, path in found.items():
        root = path.parents[len(PurePosixPath(name).parts)-1]
        return root if has(root, name) else path.parent
    return None


def keep(case, found):
    """After a search for a run: the project remembers the folders of these files."""
    held = memory(case)
    roots = []
    for name, path in found.items():
        if held.files.get(name) != path:
            root = path.parents[len(PurePosixPath(name).parts)-1]
            if has(root, name) and root not in roots:
                roots.append(root)
    if roots:
        if not held.chosen:
            old, held.folder, held.used = held.folder if held.used else None, roots[0], True
            roots = [*roots[1:], *([old] if old else [])]
        held.folders = list(dict.fromkeys(p for p in (*roots, *held.folders) if p != held.folder))


def choose_file(case, name, path):
    """This file is used under this name, wherever it lies."""
    memory(case).files[name] = Path(path).resolve()


def note(window, case=None):
    """Remember the folder of the loaded mesh. After a mesh from another folder, that folder comes first."""
    held = memory(case or window.su2_document.session.case)
    geometry = getattr(window, 'su2_geometry', None)
    path = Path(geometry[2]) if geometry else None
    if (path is None or not path.is_absolute() or getattr(window, 'su2_transform', None)
            or getattr(window, 'su2_replacement', None)):
        return
    folder = path.parent.resolve()
    if held.mesh and held.mesh != folder:
        if held.folder and held.folder != folder:
            held.folders = list(dict.fromkeys((held.folder, *held.folders)))
        held.folder, held.chosen = folder, False
    held.mesh = folder


def beside(window):
    """The folder of the open configuration, else of the loaded mesh file. None after a project was reopened."""
    case = window.su2_document.session.case
    if case.path:
        return Path(case.path).resolve().parent
    geometry = getattr(window, 'su2_geometry', None)
    path = Path(geometry[2]) if geometry else None
    return path.parent if path is not None and path.is_absolute() else None


def folder(window):
    """The input folder of the open case, or None."""
    held = memory(window.su2_document.session.case)
    if not held.used:
        held.folder = beside(window) or held.folder         # kept when the mesh is replaced later
    return held.folder


def pin(window):
    """Keep the present folder although the mesh gets another place."""
    if folder(window) is not None:
        memory(window.su2_document.session.case).used = True


def initial(window, default):
    """Where a folder choice starts."""
    note(window)
    held = memory(window.su2_document.session.case)
    return held.folder if held.used and held.folder.is_dir() else default


# ------------------------------------------------------------------ project
def _project(window):
    path = getattr(getattr(window, '_project', None), 'path', None)
    return Path(path).resolve() if path else None


@contextmanager
def by_path(window, stays):
    """While a copy is written that does not hold the folder: record its full path, also inside the project."""
    held = memory(window.su2_document.session.case)
    held.stays, held.copying = bool(stays), True
    try:
        yield
    finally:
        held.stays = held.copying = False


def _record(path, root, inside=True):
    if inside and root is not None and path.is_relative_to(root):
        return dict(project=path.relative_to(root).as_posix())
    return dict(path=str(path))


def _more(window, display, root):
    """The further folders and the chosen files. A copy of the project reads them where they are now."""
    held = memory(window.su2_document.session.case)
    if not held.folders and not held.files:
        return display

    def inside(path):
        return not held.copying or bool(held.folder and not held.stays and path.is_relative_to(held.folder))
    record = dict(folders=[_record(p, root, inside(p)) for p in held.folders],
                  files={name: _record(p, root, inside(p)) for name, p in held.files.items()})
    return {**(display if isinstance(display, dict) else dict(point=display)), FILES: record}


def saved(window, display):
    """Add the folder to the display record. Inside the project it is relative, so it moves with the project."""
    found, root = folder(window), _project(window)
    display = _more(window, display, root)
    if found is None:
        return display
    record = _record(found, root, not memory(window.su2_document.session.case).stays)
    if not isinstance(display, dict):
        display = dict(point=display)
    return {**display, KEY: record}


def restored(window, display):
    if not isinstance(display, dict):
        return
    record, more = display.get(KEY), display.get(FILES)
    if more is not None:
        if not (isinstance(more, dict) and set(more) == {'folders', 'files'} and isinstance(more['folders'], list)
                and isinstance(more['files'], dict)):
            raise ValueError('Invalid saved case input folder.')
        folders = [p for p in (_place(window, r) for r in more['folders']) if p]
        chosen = {name: _place(window, r) for name, r in more['files'].items()}
        held = memory(window.su2_document.session.case)
        held.folders, held.files = folders, {name: p for name, p in chosen.items() if p}
    if record is None:
        return
    found = _place(window, record)
    if found is None:
        return
    held = memory(window.su2_document.session.case)
    held.folder, held.used, held.chosen = found, True, False


def _place(window, record):
    """The path of a saved record. None inside a project that has no folder."""
    if not (isinstance(record, dict) and len(record) == 1 and all(isinstance(v, str) and v for v in record.values())):
        raise ValueError('Invalid saved case input folder.')
    (kind, text), = record.items()
    if kind == 'project':
        inner, root = PurePosixPath(text), _project(window)
        if inner.is_absolute() or '..' in inner.parts or ':' in text or '\\' in text:
            raise ValueError('Invalid saved case input folder.')
        return None if root is None else root/inner
    if kind == 'path':
        return Path(text)
    raise ValueError('Invalid saved case input folder.')


# ------------------------------------------------------------------ what a run reads
def uses_loaded_mesh(window, case):
    """True when a run of the open case takes the mesh of the window and not a file. The rule is that of Job.start."""
    from core.su2model.package import mesh_file_name
    from .zone_meshes import staged
    raw = getattr(window, 'su2_raw_mesh', None)
    if raw is None:
        return False
    if (staged(case, raw) or getattr(window, 'su2_transform', None) or getattr(window, 'su2_replacement', None)
            or not case.is_set('MESH_FILENAME', 'master')):
        return True
    expected = str(mesh_file_name(case.get('MESH_FILENAME').value, case.get('MESH_FORMAT').value))
    return Path(window.su2_geometry[2]).name in (Path(expected).name, case.get('MESH_FILENAME').value)


def overview(window, mode='direct'):
    """Every input file of the open case: name, state, path, size, date, and the files to choose from.

    state: found, missing, unclear, optional (SU2 can run without it) or project (the mesh that the project holds)."""
    from datetime import datetime
    from core.su2model.package import mesh_file_name
    from .staging import optional_input, prepare
    from .zone_meshes import staged
    note(window)
    session = window.su2_document.session
    case = session.case
    from .case_cache import of
    report = of(session, 'inputs '+mode, lambda: prepare(session, mode=mode)[0])
    raw = getattr(window, 'su2_raw_mesh', None)
    held = set(staged(case, raw))
    if raw is not None and not held and case.get('MESH_FORMAT').value == 'SU2':
        expected = str(mesh_file_name(case.get('MESH_FILENAME').value, 'SU2'))
        if uses_loaded_mesh(window, case):
            held = {expected}
    rows = []
    for name in dict.fromkeys((*report['inputs'], *report.get('optional_inputs', ()))):
        row = dict(name=name, state='project', path=None, size=None, modified=None, choices=[])
        if name not in held:
            paths = candidates(case, name, project=_project(window))
            row['state'] = ('found' if len(paths) == 1 else 'unclear' if paths else
                            'optional' if optional_input(report, name) else 'missing')
            row['choices'] = [str(p) for p in paths] if len(paths) > 1 else []
            if len(paths) == 1:
                state = paths[0].stat()
                row.update(path=str(paths[0]), size=state.st_size,
                           modified=datetime.fromtimestamp(state.st_mtime).isoformat(' ', 'seconds'))
        rows.append(row)
    return rows


# ------------------------------------------------------------------ changed files
def changed(base, checks, names, sources={}):
    """A warning when the last run that read one of these files read another content."""
    names = [n for n in names if n in checks]
    if not names:
        return []
    for run in sorted((p for p in base.iterdir() if p.is_dir() and not p.is_symlink()), reverse=True):
        try:
            before = json.loads((run/'manifest.json').read_text(encoding='utf8'))['sha256']
            known = [n for n in names if n in before]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if known:
            other = [n for n in known if before[n] not in (checks[n], sources.get(n))]
            return [f"Case input changed since run {run.name} · {', '.join(other)}"] if other else []
    return []


# ------------------------------------------------------------------ commands
def commands(window):
    from .setup_ops import CONFIRM, TEXT, confirmed, contract, result
    names = dict(type='array', items=TEXT)
    from .staging import MODES as modes

    def read(mode='direct'):
        from .run_control import frozen
        if mode not in modes:
            raise ValueError(f"Choose {', '.join(modes)}.")
        note(window)
        held, missing, places, files = folder(window), [], [], []
        rows = overview(window, mode)
        try:
            staged = frozen(window, mode=mode, remember=False)
            files, used = list(staged.from_folder), staged.folder
        except MissingInputs as exc:
            missing, places, used = list(exc.names), [str(p) for p in exc.places], None
        return dict(folder=str(held) if held else None, exists=bool(held and held.is_dir()),
                    used=str(used) if used else None, files=files, missing=missing, searched=places,
                    unclear=[row['name'] for row in rows if row['state'] == 'unclear'], inputs=rows)

    def choose(path, confirm=False, file=None):
        confirmed(confirm)
        from .run_control import idle
        idle(window)
        if not isinstance(path, str) or not path.strip() or not path.isprintable():
            raise ValueError('Supply the path of an existing folder.')
        root = _project(window)
        target = Path(path) if Path(path).is_absolute() or root is None else root/path
        if file is not None:
            if file not in [row['name'] for mode in ('direct', 'adjoint') for row in overview(window, mode)
                            if row['state'] != 'project']:
                raise ValueError(f'The case reads no input file {file}. Read run.inputs.get.')
            if not target.is_file():
                raise ValueError(f'No file {path}.')
            choose_file(window.su2_document.session.case, file, target)
            return dict(folder=str(target.resolve().parent), file=str(target.resolve()))
        if not target.is_dir():
            raise ValueError(f'No folder {path}.')
        remember(window.su2_document.session.case, target, chosen=True)
        return dict(folder=str(target.resolve()))
    folder_text = dict(type=['string', 'null'])
    rows = dict(type='array', items=result(
        'One input file. state is found, missing, unclear, optional or project.', name=TEXT, state=TEXT, path=folder_text,
        size=dict(type=['integer', 'null']), modified=folder_text, choices=names))
    return {
        'run.inputs.get': contract(read, result(
            'The input folder of the case and what a run would read from it.', folder=folder_text,
            exists=dict(type='boolean'), used=folder_text, files=names, missing=names, searched=names,
            unclear=names, inputs=rows),
            mode=dict(type='string', description=f"Run type: {', '.join(modes)}.")),
        'run.inputs.set': contract(choose, result('The folder or file that runs now read.', folder=TEXT, file=TEXT), path=dict(
            type='string', description='An existing folder, or with file an existing file. A relative path starts at the project folder.'),
            file=dict(type='string', nullable=True, description='The input name that the file is used for, from run.inputs.get. '
                                                               'Omit to choose a folder.'),
            confirm=CONFIRM)}
