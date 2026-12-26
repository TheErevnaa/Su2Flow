"""Show the kind of an optimization case on the Optimization heading, and remember whether the heading is folded.

The heading is folded for an ordinary case and unfolded when an optimization case is loaded. A choice made by hand is
stored in the display record of the project and wins when the project is opened again.
"""
import json
from functools import wraps
from pathlib import Path

from . import optimization_case

KEY = 'optimization_folded'         # in the display record of a saved project
CHOICE = 'su2_optimization_folded'  # window attribute: True or False after a click on the heading, else absent


def latest_mode(folder):
    """The mode of the newest run in the SU2Runs folder of a project, or None. Configuration checks do not count."""
    found = []
    try:
        for run in Path(folder).iterdir():
            path = run/'manifest.json'
            if run.is_symlink() or path.is_symlink() or not path.is_file():
                continue
            found.append((path.stat().st_mtime_ns, path))
    except OSError:
        return None
    for _, path in sorted(found, reverse=True):
        try:
            report = json.loads(path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            continue
        mode = report.get('mode') if isinstance(report, dict) else None
        if mode != 'check':
            return mode
    return None


def _run_mode(window):
    """The mode of the run of this window, else that of the newest run in the project."""
    job = getattr(window, 'su2_job', None)
    if job is not None and job.folder and job.files and job.files.report['mode'] != 'check':
        return job.files.report['mode']
    from su2flow_ui.coredb.project import Project
    if not Project.loaded():
        return None
    return latest_mode(Path(Project.instance().path)/'SU2Runs')


def heading(kind):
    """The HeadingMark of a Kind, or None."""
    from su2flow_ui.view.main_window.navigator_view import HeadingMark
    if not kind.text:
        return None
    # the outline shows one short word, the hint the whole text
    short = next((word for part, word in (('shape', 'Shape'), ('topology', 'Topology'), ('adjoint', 'Adjoint'))
                  if any(part in name for name in kind.kinds)), '')
    return HeadingMark(kind.text, kind.marked, (short,) if short else (kind.text, kind.text.replace(' box', '')))


def show(window, loaded=False):
    """Bring the heading, the icon rail and, after loading, the fold state and the console up to date."""
    nav, document = getattr(window, '_navigatorView', None), getattr(window, 'su2_document', None)
    if nav is None or document is None:
        return
    kind = optimization_case.of(document.session)
    before = nav.mark()
    nav.setMark(heading(kind))
    choice = getattr(window, CHOICE, None)
    if loaded:
        nav.setFolded(folded=not kind.marked if choice is None else choice)
        if kind.marked:
            window.appendConsole(f'Optimization case: {kind.summary}\n')
    elif kind.marked and choice is None and not (before and before.highlighted) and kind.kinds == ('shape',) \
            and document.session.latest_run_mode == 'optimization':
        nav.setFolded(folded=False)         # marked by its run, which is found after the case was loaded


def _load_of(window):
    """What identifies the last load of a configuration: its session and the number of the load event."""
    session = window.su2_document.session
    seen = getattr(window, 'su2_optimization_load', (None, 0, 0))
    number, read = (seen[1], seen[2]) if seen[0] is session else (0, 0)
    for event in session.events[read:]:
        if event.get('action') == 'load':
            number = event['sequence']
    window.su2_optimization_load = (session, number, len(session.events))
    return seen[0] is not session or number != seen[1]


def refreshed(window, refresh):
    """Around Document.refresh, which follows every load, edit, undo and redo."""
    document = window.su2_document
    loaded = _load_of(window)
    if loaded:
        window.__dict__.pop(CHOICE, None)   # a stored choice comes back after this, see restored
        document.session.latest_run_mode = _run_mode(window)
    try:
        return refresh()
    finally:
        show(window, loaded)


def run_changed(window):
    """A run started, ended or was found: it can mark the case."""
    document = getattr(window, 'su2_document', None)
    if document is None:
        return
    mode = _run_mode(window)
    if mode != getattr(document.session, 'latest_run_mode', None):
        document.session.latest_run_mode = mode
        show(window)


def saved(window, display):
    """Add the choice made by hand to the display record of a project."""
    choice = getattr(window, CHOICE, None)
    if choice is None:
        return display
    if not isinstance(display, dict):
        display = dict(point=display)
    return {**display, KEY: choice}


def restored(window, display):
    choice = display.get(KEY) if isinstance(display, dict) else None
    if choice is None:
        return
    if not isinstance(choice, bool):
        raise ValueError('Invalid saved state of the Optimization heading.')
    setattr(window, CHOICE, choice)
    nav = getattr(window, '_navigatorView', None)
    if nav is not None:
        nav.setFolded(folded=choice)


def answer(window):
    """The kind of the open case for the document API."""
    kind = optimization_case.of(window.su2_document.session)
    return dict(marked=kind.marked, kinds=list(kind.kinds), text=kind.text, summary=kind.summary)


def with_kind(window, summary):
    """models.summary with the kind of optimization as one more field."""
    @wraps(summary)
    def call(scope=None):
        return dict(summary(scope), optimization=answer(window))
    text = dict(type='string')
    kind = dict(type='object', description='Kind of optimization case. All zones count. text and summary are empty for an '
                'ordinary case.', properties=dict(
                    marked=dict(type='boolean', description='True for shape and topology optimization and adjoint cases.'),
                    kinds=dict(type='array', items=dict(type='string', enum=list(optimization_case.TEXT))),
                    text=text, summary=text))
    held = summary._su2_result
    call._su2_result = dict(held, properties=dict(held['properties'], optimization=kind),
                            description=held['description']+' optimization names the kind of optimization case.')
    return call


def install(cls):
    from . import setup_charts
    from .desktop_config import Document
    from .desktop_run import Job
    if not getattr(Document.refresh, 'su2_optimization', False):
        refresh, write, read = Document.refresh, setup_charts.saved, setup_charts.restored

        @wraps(refresh)
        def refresh_and_mark(self):
            if getattr(self.window, 'su2_document', None) is not self:
                return refresh(self)
            return refreshed(self.window, lambda: refresh(self))
        refresh_and_mark.su2_optimization = True
        Document.refresh = refresh_and_mark

        @wraps(write)
        def save(window, display):
            return saved(window, write(window, display))

        @wraps(read)
        def restore(window, display):
            read(window, display)
            restored(window, display)
        setup_charts.saved, setup_charts.restored = save, restore

        def follow(name):
            original = getattr(Job, name)

            @wraps(original)
            def call(self, *args, **kwargs):
                result = original(self, *args, **kwargs)
                if getattr(self.window, 'su2_job', None) is self:
                    run_changed(self.window)
                return result
            setattr(Job, name, call)
        follow('refresh')
        follow('discover')

    init, reset = cls.__init__, cls._resetForReload

    @wraps(init)
    def setup(window):
        init(window)
        window._navigatorView.foldChosen.connect(lambda folded: setattr(window, CHOICE, folded))
    cls.__init__ = setup

    @wraps(reset)
    def reload(window, *args, **kwargs):
        result = reset(window, *args, **kwargs)
        window.__dict__.pop(CHOICE, None)
        window.__dict__.pop('su2_optimization_load', None)
        show(window, loaded=True)
        return result
    cls._resetForReload = reload
