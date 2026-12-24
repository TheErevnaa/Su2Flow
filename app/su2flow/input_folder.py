"""The folder with the extra input files of a case: profiles, tables, restart and property files.

The files stay where they are. The open case only remembers their folder, and the project keeps it. Every copy
and every undo step of a case shares one memory. A new or another case starts without one.
"""
from contextlib import contextmanager
import json
from pathlib import Path, PurePosixPath

KEY = 'input_folder'            # in the display record of a saved project
WHERE = 'Select its folder in Case Tools > SU2 design and solver package > Solver package.'


class MissingInputs(ValueError):
    """Files that a run needs and the folders that were searched."""

    def __init__(self, names, places):
        self.names, self.places = tuple(names), tuple(places)
        looked = (' Looked in ' + ' and '.join(f'{p}' if p.is_dir() else f'{p} (this folder no longer exists)'
                                               for p in self.places) + '.'
                  if self.places else ' This case has no input folder yet.')
        super().__init__(f"Missing case input {', '.join(self.names)}.{looked} {WHERE}")


class Memory:
    """``used``: a run or a saved project named the folder. ``chosen``: a person or an API call selected it."""
    __slots__ = ('folder', 'used', 'chosen', 'stays')

    def __init__(self):
        self.folder, self.used, self.chosen, self.stays = None, False, False, False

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
    return new


def remember(case, folder, chosen=False):
    held = memory(case)
    folder = Path(folder).resolve()
    held.chosen = chosen or held.chosen and held.folder == folder
    held.folder, held.used = folder, True


# ------------------------------------------------------------------ search
def has(folder, name):
    path = folder/name
    return path.is_file() and path.resolve().is_relative_to(folder)


def locate(case, names, source=None, chosen=False):
    """The one folder that holds every file. Files of two folders are never mixed.

    ``source`` is the folder of the configuration or mesh. With ``chosen`` it was selected for this call, so only
    that folder is searched."""
    held = memory(case)
    places = [source] if chosen else [held.folder, source] if held.chosen else [source, held.folder]
    places = list(dict.fromkeys(Path(p).resolve() for p in places if p))
    for folder in places:
        if folder.is_dir() and all(has(folder, name) for name in names):
            return folder
    best = min(([n for n in names if not has(p, n)] for p in places if p.is_dir()), key=len, default=list(names))
    raise MissingInputs(best, places)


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
    held = memory(window.su2_document.session.case)
    return held.folder if held.used and held.folder.is_dir() else default


# ------------------------------------------------------------------ project
def _project(window):
    path = getattr(getattr(window, '_project', None), 'path', None)
    return Path(path).resolve() if path else None


@contextmanager
def by_path(window, stays):
    """While a copy is written that does not hold the folder: record its full path, also inside the project."""
    held = memory(window.su2_document.session.case) if stays else None
    if held:
        held.stays = True
    try:
        yield
    finally:
        if held:
            held.stays = False


def saved(window, display):
    """Add the folder to the display record. Inside the project it is relative, so it moves with the project."""
    found, root = folder(window), _project(window)
    if found is None:
        return display
    if (root is not None and found.is_relative_to(root)
            and not memory(window.su2_document.session.case).stays):
        record = dict(project=found.relative_to(root).as_posix())
    else:
        record = dict(path=str(found))
    if not isinstance(display, dict):
        display = dict(point=display)
    return {**display, KEY: record}


def restored(window, display):
    record = display.get(KEY) if isinstance(display, dict) else None
    if record is None:
        return
    if not (isinstance(record, dict) and len(record) == 1 and all(isinstance(v, str) and v for v in record.values())):
        raise ValueError('Invalid saved case input folder.')
    (kind, text), = record.items()
    if kind == 'project':
        inner, root = PurePosixPath(text), _project(window)
        if inner.is_absolute() or '..' in inner.parts or ':' in text or '\\' in text:
            raise ValueError('Invalid saved case input folder.')
        if root is None:
            return
        found = root/inner
    elif kind == 'path':
        found = Path(text)
    else:
        raise ValueError('Invalid saved case input folder.')
    held = memory(window.su2_document.session.case)
    held.folder, held.used, held.chosen = found, True, False


# ------------------------------------------------------------------ changed files
def changed(base, checks, names):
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
            other = [n for n in known if before[n] != checks[n]]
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
        held, missing, places, files = folder(window), [], [], []
        try:
            staged = frozen(window, mode=mode, remember=False)
            files, used = list(staged.from_folder), staged.folder
        except MissingInputs as exc:
            missing, places, used = list(exc.names), [str(p) for p in exc.places], None
        return dict(folder=str(held) if held else None, exists=bool(held and held.is_dir()),
                    used=str(used) if used else None, files=files, missing=missing, searched=places)

    def choose(path, confirm=False):
        confirmed(confirm)
        from .run_control import idle
        idle(window)
        if not isinstance(path, str) or not path.strip() or not path.isprintable():
            raise ValueError('Supply the path of an existing folder.')
        root = _project(window)
        target = Path(path) if Path(path).is_absolute() or root is None else root/path
        if not target.is_dir():
            raise ValueError(f'No folder {path}.')
        remember(window.su2_document.session.case, target, chosen=True)
        return dict(folder=str(target.resolve()))
    folder_text = dict(type=['string', 'null'])
    return {
        'run.inputs.get': contract(read, result(
            'The input folder of the case and what a run would read from it.', folder=folder_text,
            exists=dict(type='boolean'), used=folder_text, files=names, missing=names, searched=names),
            mode=dict(type='string', description=f"Run type: {', '.join(modes)}.")),
        'run.inputs.set': contract(choose, result('The folder that runs now read.', folder=TEXT), path=dict(
            type='string', description='An existing folder. A relative path starts at the project folder.'),
            confirm=CONFIRM)}
