# -*- coding: utf-8 -*-
"""Show steps, field locator (plan SHOW_STEPS_PLAN_2026-12-20, WF1 + the data side of WF5).

Given an operation that came over the local API and its parameters, say where
on screen each value it sets lives, so the show-steps controller (lane B) can
open the page, select the item, open the dialog and enter the value visibly.

    locate(op_id, params) -> [FieldTarget, ...]   # in parameter order; [] when no field is known
    page_of(op_id, params) -> FieldTarget | None  # the page only (object_name '')
    gaps() -> [(op_id, param), ...]               # write parameters with no widget (static)

Read only: nothing here touches a widget or the store. The index is built on
the first call (lazily, off the start-up path) and cached; :func:`reset`
drops it.

Sources
-------
* ``COVERS`` of every family's ``su2flow_ui/commands/<family>/coverage.py``
  (``{operation id: [control ids]}``), read live. Control ids come in three
  forms: ``s:<file>:<Class>:widget:<WidgetClass>:<objectName>`` (source scan),
  ``w:<probe>:<objectName>`` (the window harvest: ``w:page:<PageClass>:..``,
  ``w:bc:<BoundaryType name>:..``, ``w:auto:<DialogClass>:..``,
  ``w:results:<Class>:..``, ``w:<named probe>:..``) and ``r:<route path>``.
* ``locator_index.json`` beside this module, baked by
  ``tools/show_steps_gap_report.py`` because neither ``planning/`` nor the view
  sources ship with a build: per control id its widget class, owner class,
  file and label (from ``planning/app_api/control_coverage.json``), and per
  view class the widgets its save code reads, by key (``bindings``).
* The operation registry (``su2flow_ui.commands.registry.default_registry``):
  parameters, schemas, ``writes``, ``source`` (the view method the operation
  came from).

How a parameter finds its widget, first hit wins
------------------------------------------------
1. :data:`OVERRIDES` / :data:`VALUE_RADIOS` (WF5: mapping fixes, a small
   explicit table; the coverage maps' meaning is never changed);
2. ``bindings`` of the operation's view classes (the class named in the
   operation's ``source`` and the owner classes of its controls): the page's
   own ``{'operating_pressure': self._ui.operatingPressure.text()}``;
3. the name: the parameter's key against the object names of the operation's
   controls (camelCase and snake_case words, widget suffixes such as Edit /
   Combo dropped; a vector element ``gravity[1]`` also tries ``gravityY``);
4. a choice made by a radio button: the value against the radio buttons'
   names (``'P1'`` -> ``p1Radio``); the target is that radio with value True.

``object_name`` is the Qt objectName; when only the Python attribute of the
page or dialog is known it is ``@<attribute>`` (for example ``@_nPhiEdit``),
to be read with ``getattr`` on the page / dialog instance.

``widget_class`` is one of ``QLineEdit``, ``QComboBox``, ``QCheckBox``,
``QSpinBox``, ``QDoubleSpinBox``, ``QRadioButton``, ``table``, ``vector``, and
also ``QPlainTextEdit`` (multi-line text), ``QListWidget`` (a list whose
selection is the value), ``QSlider``, ``QGroupBox`` (a checkable group),
``color``; ``''`` when unknown.

Items, region tabs, dialogs
---------------------------
``item`` comes from the identity parameters (:data:`ITEM_PARAMS`): ``bcid``
and ``boundary`` -> ``{'kind': 'patch', 'name', 'id'}``, ``czid`` -> zone,
``mid`` -> material, ``region`` -> region; the name is read from the store
when it can be (else ``''``, with the id). ``region_tab`` is the region's
name on the Initialization page (its regions are tabs of ``tabWidget``;
the single region's tab is the default region's).

``dialog`` is the class name of the dialog that holds the field (the owner
class of the control when it is not a navigator page; else the class named in
the operation's source when that is a dialog). :func:`dialog_opener` says how
the person opens it: the page, the tree or list to select the item in, and the
button (all by objectName).

Lists: a list parameter expands to one target per element, in order
(``boundaries[0]``, ``boundaries[1]`` ...; rows of dicts as ``rows[2].name``).
The "first 10, then the rest in one hold" rule is the controller's.
"""
from __future__ import annotations

import fnmatch
import json
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

INDEX_FILE = Path(__file__).with_name('locator_index.json')


@dataclass(frozen=True)
class FieldTarget:
    op_id: str
    param: str                 # parameter name; for list params 'name[i]' / 'name.key'
    page: str                  # navigator page id the shell uses to open the page (window.page.open)
    item: Optional[dict]       # {'kind': 'region'|'patch'|'zone'|'material'|..., 'name': str, ...} or None
    region_tab: Optional[str]
    dialog: Optional[str]      # dialog class name when the control lives in a dialog
    object_name: str           # Qt objectName ('@attr' = Python attribute; '' if only the page is known)
    widget_class: str
    value: object


# -------------------------------------------------------------------- pages

SETUP_PAGES = ('MENU_SETUP_GENERAL', 'MENU_SETUP_MODELS', 'MENU_SETUP_MATERIALS', 'MENU_SETUP_CELL_ZONE_CONDITIONS',
               'MENU_SETUP_BOUNDARY_CONDITIONS', 'MENU_SETUP_REFERENCE_VALUES', 'MENU_SOLUTION_NUMERICAL_CONDITIONS',
               'MENU_SOLUTION_MONITORS', 'MENU_SOLUTION_INITIALIZATION', 'MENU_SOLUTION_RUN_CONDITIONS',
               'MENU_OPTIMIZATION_OBJECTIVES', 'MENU_OPTIMIZATION_CONSTRAINTS', 'MENU_OPTIMIZATION_DESIGN_VARIABLES',
               'MENU_OPTIMIZATION_FFD_BOXES', 'MENU_OPTIMIZATION_ADJOINT', 'MENU_OPTIMIZATION_SETTINGS')
SETUP_PAGE_TITLES = {
    'MENU_SETUP_GENERAL': 'General', 'MENU_SETUP_MODELS': 'Models', 'MENU_SETUP_MATERIALS': 'Materials',
    'MENU_SETUP_CELL_ZONE_CONDITIONS': 'Zone Conditions', 'MENU_SETUP_BOUNDARY_CONDITIONS': 'Boundary Conditions',
    'MENU_SETUP_REFERENCE_VALUES': 'Reference Values', 'MENU_SOLUTION_NUMERICAL_CONDITIONS': 'Numerics',
    'MENU_SOLUTION_MONITORS': 'Monitors', 'MENU_SOLUTION_INITIALIZATION': 'Initialization',
    'MENU_SOLUTION_RUN_CONDITIONS': 'Run Conditions',
    'MENU_OPTIMIZATION_OBJECTIVES': 'Objectives', 'MENU_OPTIMIZATION_CONSTRAINTS': 'Constraints',
    'MENU_OPTIMIZATION_DESIGN_VARIABLES': 'Design Variables', 'MENU_OPTIMIZATION_FFD_BOXES': 'FFD Boxes',
    'MENU_OPTIMIZATION_ADJOINT': 'Adjoint', 'MENU_OPTIMIZATION_SETTINGS': 'Settings',
}

# the page classes main_window.py puts on each Outline row
PAGE_CLASSES = {
    'GeneralPage': 'MENU_SETUP_GENERAL', 'ModelsPage': 'MENU_SETUP_MODELS', 'MaterialPage': 'MENU_SETUP_MATERIALS',
    'CellZoneConditionsPage': 'MENU_SETUP_CELL_ZONE_CONDITIONS',
    'BoundaryConditionsPage': 'MENU_SETUP_BOUNDARY_CONDITIONS',
    'MultiRegionCouplingPage': 'MENU_SETUP_MULTI_REGION_COUPLING', 'DynamicMeshPage': 'MENU_SETUP_DYNAMIC_MESH',
    'ReferenceValuesPage': 'MENU_SETUP_REFERENCE_VALUES',
    'NumericalConditionsPage': 'MENU_SOLUTION_NUMERICAL_CONDITIONS', 'MonitorsPage': 'MENU_SOLUTION_MONITORS',
    'InitializationPage': 'MENU_SOLUTION_INITIALIZATION', 'RunConditionsPage': 'MENU_SOLUTION_RUN_CONDITIONS',
    'ProcessInformationPage': 'MENU_SOLUTION_RUN', 'FunctionObjectsPage': 'MENU_SOLUTION_FUNCTION_OBJECTS',
    'ExpressionsPage': 'MENU_SOLUTION_EXPRESSIONS',
    'ObjectivesPage': 'MENU_OPTIMIZATION_OBJECTIVES', 'ConstraintsPage': 'MENU_OPTIMIZATION_CONSTRAINTS',
    'DesignVariablesPage': 'MENU_OPTIMIZATION_DESIGN_VARIABLES', 'FFDBoxesPage': 'MENU_OPTIMIZATION_FFD_BOXES',
    'AdjointPage': 'MENU_OPTIMIZATION_ADJOINT', 'OptimizationSettingsPage': 'MENU_OPTIMIZATION_SETTINGS',
    'RunOptimizationPage': 'MENU_OPTIMIZATION_RUN', 'DesignHistoryPage': 'MENU_OPTIMIZATION_HISTORY',
}

# view folder -> page (first match wins)
DIR_PAGES = (
    ('su2flow_ui/view/setup/general/', 'MENU_SETUP_GENERAL'),
    ('su2flow_ui/view/setup/models/', 'MENU_SETUP_MODELS'),
    ('su2flow_ui/view/setup/materials/', 'MENU_SETUP_MATERIALS'),
    ('su2flow_ui/view/setup/cell_zone_conditions/', 'MENU_SETUP_CELL_ZONE_CONDITIONS'),
    ('su2flow_ui/view/setup/boundary_conditions/', 'MENU_SETUP_BOUNDARY_CONDITIONS'),
    ('su2flow_ui/view/setup/multi_region_coupling', 'MENU_SETUP_MULTI_REGION_COUPLING'),
    ('su2flow_ui/view/setup/dynamic_mesh/', 'MENU_SETUP_DYNAMIC_MESH'),
    ('su2flow_ui/view/setup/reference_values/', 'MENU_SETUP_REFERENCE_VALUES'),
    ('su2flow_ui/view/solution/numerical_conditions/', 'MENU_SOLUTION_NUMERICAL_CONDITIONS'),
    ('su2flow_ui/view/solution/monitors/', 'MENU_SOLUTION_MONITORS'),
    ('su2flow_ui/view/solution/function_objects/', 'MENU_SOLUTION_FUNCTION_OBJECTS'),
    ('su2flow_ui/view/solution/expressions/', 'MENU_SOLUTION_EXPRESSIONS'),
    ('su2flow_ui/view/solution/initialization/', 'MENU_SOLUTION_INITIALIZATION'),
    ('su2flow_ui/view/solution/run_conditions/', 'MENU_SOLUTION_RUN_CONDITIONS'),
    ('su2flow_ui/view/solution/run/', 'MENU_SOLUTION_RUN'),
)

# family -> page, when neither the controls nor the source name a view folder
FAMILY_PAGES = {
    'general': 'MENU_SETUP_GENERAL', 'models': 'MENU_SETUP_MODELS', 'models_multiphase': 'MENU_SETUP_MODELS',
    'models_radiation': 'MENU_SETUP_MODELS', 'materials': 'MENU_SETUP_MATERIALS',
    'setup.materials': 'MENU_SETUP_MATERIALS', 'cell_zones': 'MENU_SETUP_CELL_ZONE_CONDITIONS',
    'boundary': 'MENU_SETUP_BOUNDARY_CONDITIONS', 'setup.boundary_expressions': 'MENU_SETUP_BOUNDARY_CONDITIONS',
    'mesh_interfaces': 'MENU_SETUP_MULTI_REGION_COUPLING', 'dynamic_mesh': 'MENU_SETUP_DYNAMIC_MESH',
    'reference': 'MENU_SETUP_REFERENCE_VALUES', 'numerics': 'MENU_SOLUTION_NUMERICAL_CONDITIONS',
    'monitors': 'MENU_SOLUTION_MONITORS', 'monitoring': 'MENU_SOLUTION_MONITORS',
    'expressions': 'MENU_SOLUTION_EXPRESSIONS', 'initialization': 'MENU_SOLUTION_INITIALIZATION',
    'run_conditions': 'MENU_SOLUTION_RUN_CONDITIONS', 'run': 'MENU_SOLUTION_RUN', 'batch': 'MENU_SOLUTION_RUN',
    'results_graphics': 'MENU_RESULTS_GRAPHICS', 'results.graphic_edit': 'MENU_RESULTS_GRAPHICS',
    'results.graphic_view': 'MENU_RESULTS_GRAPHICS', 'results.scenes': 'MENU_RESULTS_SCENES',
    'results.surfaces': 'MENU_RESULTS_SCAFFOLDS', 'results.sections': 'MENU_RESULTS_SCAFFOLDS',
    'results.reports': 'MENU_RESULTS_REPORTS', 'results_reports': 'MENU_RESULTS_REPORTS',
}
# Results workspace sub-pages by a word of the operation id (workspace / results families)
RESULTS_WORDS = (('animation', 'MENU_RESULTS_ANIMATIONS'), ('display_state', 'MENU_RESULTS_DISPLAY_STATES'),
                 ('view_setting', 'MENU_RESULTS_VIEW_SETTINGS'), ('image', 'MENU_RESULTS_IMAGES'),
                 ('plot', 'MENU_RESULTS_PLOTS'), ('report', 'MENU_RESULTS_REPORTS'), ('scene', 'MENU_RESULTS_SCENES'),
                 ('surface', 'MENU_RESULTS_SCAFFOLDS'), ('scaffold', 'MENU_RESULTS_SCAFFOLDS'),
                 ('section', 'MENU_RESULTS_SCAFFOLDS'), ('graphic', 'MENU_RESULTS_GRAPHICS'),
                 ('contour', 'MENU_RESULTS_GRAPHICS'), ('vector', 'MENU_RESULTS_GRAPHICS'),
                 ('streamline', 'MENU_RESULTS_GRAPHICS'), ('pathline', 'MENU_RESULTS_GRAPHICS'))

# how a person opens a dialog: the page, the tree / list the item is selected in, the button (objectNames)
# a Models page dialog: select its row in the page's 'list', press 'edit'
_MODELS_OPENER = {'page': 'MENU_SETUP_MODELS', 'select_in': 'list', 'button': 'edit',
                  'how': "select the model's row in the page's 'list', press 'edit' (or double-click)"}


def dialog_opener(dialog: Optional[str]) -> Optional[dict]:
    """How a person opens ``dialog``: ``{page, select_in, button, how}`` (objectNames), or None."""
    if not dialog:
        return None
    page = _index().dialog_pages.get(dialog)
    if page == 'MENU_SETUP_MODELS':
        return dict(_MODELS_OPENER)
    if page:
        return {'page': page, 'select_in': '', 'button': '', 'how': f'opened from {page}'}
    return None


# ------------------------------------------------------------ parameters

# identity parameters: they name the item, not a field
ITEM_PARAMS = {'bcid': 'patch', 'czid': 'zone', 'mid': 'material', 'region': 'region'}
# a 'boundary' string names the patch for these operations (elsewhere it may be a value)
ITEM_PARAM_OPS = {}
# {operation id prefix: (parameter, kind)}: the monitor / object an operation names by id
ITEM_PARAM_PREFIXES = (('monitors.', 'id', 'monitor'),)
# never fields: words a refusal uses, confirmations, bookkeeping
SKIP_PARAMS = {'labels', 'label', 'confirm', 'origin_baseline', 'apply_rules', 'tolerate', 'replaces', 'save_as'}
SKIP_OP_PARAMS = {('fields.set', 'params')}


def _item_kind(op_id: str, param: str) -> Optional[str]:
    kind = ITEM_PARAM_OPS.get((op_id, param)) or ITEM_PARAMS.get(param)
    if kind:
        return kind
    for prefix, p, k in ITEM_PARAM_PREFIXES:
        if op_id.startswith(prefix) and p == param:
            return k
    return None


def _skipped(op_id: str, param: str) -> bool:
    return param in SKIP_PARAMS or (op_id, param) in SKIP_OP_PARAMS or _item_kind(op_id, param) is not None

# WF5 overrides: {(op id, leaf path pattern (fnmatch, indexes as [*])): (objectName, widget class, dialog or None)}
OVERRIDES: dict = {
    # Boundary Conditions: a person changes the type with the page's 'Change Type...' button (a picker popup
    # the show does not open); the patch row is selected and the button outlined (live check 2026-12-20)
    ('boundary.type.set', 'type'): ('changeType', '', None),
}

# leaves a write operation takes but never sets (read-only keys of the answer of its get): no field, no hold
NOT_FIELDS: dict = {}


def _not_field(op_id: str, path: str) -> Optional[str]:
    for (oid, pattern), reason in NOT_FIELDS.items():
        if oid == op_id and fnmatch.fnmatchcase(path, pattern):
            return reason
    return None
# a value shown by choosing one radio button: {(op, leaf): {value: radio objectName, '*': '...{value}...'}}
VALUE_RADIOS: dict = {
    ('models.radiation.save', 'model'): {'off': 'offRadio', 'p1': 'p1Radio', 'fvdom': 'fvdomRadio',
                                         'viewfactor': 'viewFactorRadio', 'opaqueSolid': 'opaqueSolidRadio'},
}

# an operation with no map rows of its own takes them from its twin (same dialog): explicit pairs first,
# then the same id with these last words
SIBLING_ROUTES: dict = {}
_SIBLING_WORDS = ('create', 'edit', 'set', 'save', 'add', 'update')


# {op id: fn(params, leaf path) -> (objectName, widget class) | None}: a widget that depends on another value
DEPENDENT: dict = {}

_SUFFIX_WORDS = {'edit', 'combo', 'combobox', 'box', 'check', 'checkbox', 'radio', 'button', 'btn', 'spin', 'spinbox',
                 'widget', 'line', 'lineedit', 'field', 'input', 'selector', 'picker', 'cb', 'chk', 'le', 'ui'}
_VALUE_CLASSES = ('QLineEdit', 'QComboBox', 'QCheckBox', 'QSpinBox', 'QDoubleSpinBox', 'QRadioButton', 'table',
                  'vector', 'QPlainTextEdit', 'QListWidget', 'QSlider', 'QGroupBox', 'color')


def widget_kind(raw: str) -> str:
    """The contract's widget class of a raw widget class name ('' when it holds no value)."""
    r = raw or ''
    if r in ('QPushButton', 'QToolButton', 'FlatPushButton', 'action', 'shortcut', 'file_picker', 'mouse', 'QLabel',
             'QTabWidget', 'QTabBar', 'QProgressBar', 'ResetArrowButton', 'ExpandTableButton', 'StatusStrip',
             'ElidedLabel', 'QFrame', 'QWidget', 'PlotWidget', 'GalleryView', 'ValueHistogram', 'QTreeWidget'):
        return ''
    if r in ('QRadioButton', 'QCheckBox', 'QGroupBox', 'QSlider', 'QListWidget', 'QSpinBox', 'QDoubleSpinBox',
             'QComboBox', 'QLineEdit', 'QPlainTextEdit'):
        return r
    if r == 'QTextEdit':
        return 'QPlainTextEdit'
    if 'Combo' in r:
        return 'QComboBox'
    if r in ('CheckedDoubleSpin', 'CheckedDoubleSpinBox', 'SciSpinBox'):
        return 'QDoubleSpinBox'
    if 'Spin' in r:
        return 'QSpinBox'
    if r in ('QTableWidget', 'QTableView', 'SimpleExcelSheet') or 'Table' in r:
        return 'table'
    if 'Swatch' in r or 'Color' in r or 'Colour' in r:
        return 'color'
    if r.endswith('Edit'):
        return 'QLineEdit'
    if r in ('WallLayersBox',):
        return 'QSpinBox'
    return ''


def _words(text: str) -> list:
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(text))
    s = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', s)
    return [w for w in re.split(r'[^A-Za-z0-9]+', s.lower()) if w]


def _key_words(text: str) -> tuple:
    return tuple(w for w in _words(text) if w not in _SUFFIX_WORDS)


def _norm(text: str) -> str:
    return ''.join(_key_words(text))


# ------------------------------------------------------------- the index

@dataclass(frozen=True)
class _Ctl:
    cid: str
    name: str            # objectName
    kind: str            # contract widget class ('' = holds no value)
    owner: str
    page: str
    dialog: Optional[str]
    words: tuple
    norm: str
    label: str


class _OpEntry:
    __slots__ = ('op', 'page', 'dialog', 'controls', 'bindings', 'classes', 'pool')

    def __init__(self, op, page, dialog, controls, bindings, classes, pool=()):
        self.op, self.page, self.dialog = op, page, dialog
        self.controls, self.bindings, self.classes = controls, bindings, classes
        self.pool = pool       # value widgets of the same view classes that no map row names (WF5)


class _Index:
    def __init__(self):
        self.ops: dict = {}
        self.dialog_pages: dict = {}
        self.fields: dict = {}          # registered field id -> its value control (fields.set)
        self.build_seconds = 0.0
        self.registry_seconds = 0.0


_LOCK = threading.Lock()
_INDEX: Optional[_Index] = None


def reset() -> None:
    global _INDEX
    with _LOCK:
        _INDEX = None


def build_seconds() -> float:
    """How long the first build took (s); 0 before it."""
    return _INDEX.build_seconds if _INDEX is not None else 0.0


def _page_of_file(path: str) -> str:
    for prefix, page in DIR_PAGES:
        if path.startswith(prefix):
            return page
    return ''


_SOURCE_CLASS = re.compile(r'\b([A-Z][A-Za-z0-9_]*)\.(?:[_a-z]|[A-Z][a-z])')
_SOURCE_PATH = re.compile(r'(su2flow_ui[./]view[./][a-z_./]+)')


def _source_classes(source: str) -> list:
    return list(dict.fromkeys(_SOURCE_CLASS.findall(source or '')))


def _source_page(source: str) -> str:
    m = _SOURCE_PATH.search(source or '')
    if not m:
        m2 = re.search(r'\bview[./](setup|solution)[./][a-z_./]+', source or '')
        if not m2:
            return ''
        path = 'su2flow_ui/' + m2.group(0).replace('.', '/')
    else:
        path = m.group(1).replace('.', '/')
    return _page_of_file(path.rstrip('/') + '/')


def _family_page(op) -> str:
    page = FAMILY_PAGES.get(op.family)
    if page:
        return page
    if op.family.startswith(('results', 'workspace')) or op.id.startswith(('results.', 'workspace.')):
        for word, p in RESULTS_WORDS:
            if word in op.id:
                return p
        return 'MENU_RESULTS_GRAPHICS'
    if op.id.startswith('reference.') or op.family == 'fields':
        return 'MENU_SETUP_REFERENCE_VALUES'
    return ''


def _parse_control(cid: str, row) -> Optional[_Ctl]:
    parts = cid.split(':')
    raw = owner = path = label = ''
    if row:
        raw, owner, path, label = row
    if parts[0] == 's':
        if len(parts) < 4:
            return None
        path, owner = parts[1], parts[2]
        if parts[3] == 'widget' and len(parts) >= 6:
            raw, name = parts[4], ':'.join(parts[5:])
        else:
            raw, name = parts[3], ':'.join(parts[4:])
    elif parts[0] == 'w':
        if len(parts) < 3:
            return None
        two = parts[1] in ('page', 'bc', 'auto', 'results')
        name = ':'.join(parts[3:] if two else parts[2:])
        if not owner and two:
            owner = parts[2]
    else:
        return None
    if name.startswith('<unnamed') or name.startswith('qt_'):
        return None
    page = PAGE_CLASSES.get(owner) or _page_of_file(path)
    dialog = None
    if owner and owner not in PAGE_CLASSES and (parts[0] == 'w' and parts[1] != 'page' or 'Dialog' in owner):
        dialog = owner
    return _Ctl(cid, name, widget_kind(raw), owner, page, dialog, _key_words(name), _norm(name), label)


def _build() -> _Index:
    t0 = time.perf_counter()
    from su2flow_ui.commands.registry import default_registry
    from su2flow_ui.commands.route_coverage import family_coverage
    reg = default_registry()
    t1 = time.perf_counter()
    data = json.loads(INDEX_FILE.read_text(encoding='utf-8')) if INDEX_FILE.exists() else {}
    rows = data.get('controls', {})
    all_bindings = data.get('bindings', {})
    covers: dict = {}
    for _fam, cov, _nc in family_coverage():
        for route, ids in cov.items():
            covers.setdefault(route, []).extend([ids] if isinstance(ids, str) else list(ids))
    idx = _Index()
    parsed: dict = {cid: _parse_control(cid, row) for cid, row in rows.items()}
    by_owner: dict = {}
    for c in parsed.values():
        if c is not None and c.kind and c.owner:
            by_owner.setdefault(c.owner, []).append(c)

    def controls_of(route_id):
        out = []
        for cid in covers.get(route_id, ()):
            if cid not in parsed:
                parsed[cid] = _parse_control(cid, rows.get(cid))
            if parsed[cid] is not None:
                out.append(parsed[cid])
        return out

    for fid in reg.fields:
        value_ctls = [c for c in controls_of(fid) if c.kind]
        if value_ctls:
            idx.fields[fid] = value_ctls[0]
    for op_id, op in reg.operations.items():
        route = op_id
        if not covers.get(op_id):                 # WF5: an edit op whose map rows sit on its create twin
            route = SIBLING_ROUTES.get(op_id) or next(
                (alt for alt in (op_id.rsplit('.', 1)[0] + '.' + w for w in _SIBLING_WORDS) if covers.get(alt)), op_id)
        ctls = controls_of(route)
        if op_id == 'fields.set':
            ctls = list(idx.fields.values())
        src_classes = _source_classes(op.source)
        classes = list(dict.fromkeys(src_classes + [c.owner for c in ctls if c.owner]))
        bindings: dict = {}
        own = {c.name for c in ctls}
        for cls in classes:
            for k, v in all_bindings.get(cls, {}).items():
                # a class the operation only shares controls with: its keys count for those controls only
                if cls in src_classes or v.lstrip('@') in own:
                    bindings.setdefault(k, (v, cls))
        pages = [c.page for c in ctls if c.page and c.kind]
        page = (max(set(pages), key=pages.count) if pages else '') or _source_page(op.source) or _family_page(op)
        dialog = next((c for c in src_classes if 'Dialog' in c), None)
        seen = {c.cid for c in ctls}
        pool = tuple(c for cls in classes for c in by_owner.get(cls, ()) if c.cid not in seen)
        idx.ops[op_id] = _OpEntry(op, page, dialog, tuple(ctls), bindings, tuple(classes), pool)
    for c in parsed.values():
        if c is not None and c.dialog:
            if c.page:
                idx.dialog_pages.setdefault(c.dialog, c.page)
    idx.build_seconds = time.perf_counter() - t1
    idx.registry_seconds = t1 - t0
    return idx


def _index() -> _Index:
    global _INDEX
    idx = _INDEX
    if idx is None:
        with _LOCK:
            if _INDEX is None:
                _INDEX = _build()
            idx = _INDEX
    return idx


# ------------------------------------------------------------ matching

def _class_of(entry: _OpEntry, name: str, owner: str = '') -> tuple:
    """(widget class, dialog, page) of the control called ``name`` among the operation's controls."""
    for c in entry.controls:
        if c.name == name and (not owner or c.owner == owner):
            return c.kind, c.dialog, c.page
    for c in entry.controls:
        if c.name == name:
            return c.kind, c.dialog, c.page
    return '', None, ''


def _guess_kind(name: str) -> str:
    n = name.lower()
    for word, kind in (('combo', 'QComboBox'), ('radio', 'QRadioButton'), ('check', 'QCheckBox'),
                       ('enable', 'QCheckBox'), ('spin', 'QSpinBox'), ('table', 'table'), ('edit', 'QLineEdit')):
        if word in n:
            return kind
    return ''


def _split_leaf(path: str) -> tuple:
    """('settings.gravity[1]') -> (['settings', 'gravity'], 1): the keys and the last index (or None)."""
    m = re.match(r'^(.*)\[(\d+)\]$', path)
    index = None
    if m:
        path, index = m.group(1), int(m.group(2))
    keys = [k for k in re.split(r'\.|/|\[\d+\]', path) if k]
    return keys, index


def _by_name(cands, keys, index):
    """The one control whose name is the leaf's key (scored by words); None when none or a tie."""
    if not keys:
        return None
    key = keys[-1]
    tries = []
    if index is not None and index < 3:
        tries.append(_key_words(key) + ('xyz'[index],))
        tries.append(_key_words(key) + ('xyz'[index], 'component'))
    tries.append(_key_words(key))
    for kw in tries:
        if not kw:
            continue
        kn = ''.join(kw)
        best, best_score, tie = None, 0, False
        context = set(w for k in keys[:-1] for w in _key_words(k))
        for c in cands:
            if not c.words:
                continue
            cw = set(c.words)
            kws = set(kw)
            if c.norm == kn:
                score = 100
            elif cw == kws:
                score = 95
            elif kws < cw:
                score = 70 - len(cw - kws) * 5
            elif cw < kws and len(cw) >= max(1, len(kws) - 1) and len(''.join(cw)) >= 4:
                score = 60 - len(kws - cw) * 5
            else:
                continue
            score += len(cw & context)
            if score > best_score:
                best, best_score, tie = c, score, False
            elif score == best_score and best is not None and c.name != best.name:
                tie = True
        if best is not None and not tie and best_score >= 50:
            return best
    return None


def _radio_for_value(cands, value):
    if not isinstance(value, str) or not value:
        return None
    vn = _norm(value)
    hits = [c for c in cands if c.kind == 'QRadioButton' and vn and c.norm == vn]
    return hits[0] if len(hits) == 1 else None


def _radio_name(radios: dict, value):
    if isinstance(value, (str, bool)) and value in radios:
        return radios[value]
    if isinstance(value, str) and value and '*' in radios:
        return radios['*'].format(value=value)
    return None


def _match(entry: _OpEntry, path: str, value, params=None):
    """(objectName, widget class, dialog, value) of one leaf, or None."""
    op_id = entry.op.id
    star = re.sub(r'\[\d+\]', '[*]', path)
    radios = VALUE_RADIOS.get((op_id, path)) or VALUE_RADIOS.get((op_id, star))
    name = _radio_name(radios, value) if radios is not None else None
    if name:
        _k, dlg, _p = _class_of(entry, name)
        return name, 'QRadioButton', dlg or entry.dialog, True
    dep = DEPENDENT.get(op_id)
    hit = dep(params or {}, path) if dep is not None else None
    if hit is not None:
        _k, dlg, _p = _class_of(entry, hit[0])
        return hit[0], hit[1], dlg or entry.dialog, value
    if op_id == 'fields.set' and path.startswith('values.'):
        c = _index().fields.get(path[len('values.'):])
        return (c.name, c.kind, c.dialog, value) if c is not None else None
    for (oid, pattern), (name, kind, dlg) in OVERRIDES.items():
        if oid == op_id and (star == pattern or fnmatch.fnmatchcase(path, pattern)):
            k2, d2, _p = _class_of(entry, name)
            return name, kind or k2, dlg or d2 or entry.dialog, value
    keys, index = _split_leaf(path)
    # bindings: the longest suffix of the path that the view's save code names
    segs = [s for s in re.split(r'\.(?![^\[]*\])', path) if s]
    for i in range(len(segs)):
        key = '.'.join(segs[i:])
        hit = entry.bindings.get(key)
        if hit is not None:
            ref, owner = hit
            name = ref
            kind, dlg, _p = _class_of(entry, name.lstrip('@'), owner)
            if not kind:
                kind = _guess_kind(name)
            if not dlg and 'Dialog' in owner:
                dlg = owner
            return name, kind, dlg or entry.dialog, value
    for cands in ([c for c in entry.controls if c.kind], [c for c in entry.pool if c.kind]):
        c = _by_name(cands, keys, index)
        if c is not None:
            return c.name, c.kind, c.dialog or entry.dialog, value
        c = _radio_for_value(cands, value)
        if c is not None:
            return c.name, 'QRadioButton', c.dialog or entry.dialog, True
    return None


# ------------------------------------------------------------ leaves

def _leaves(prefix: str, value, out: list):
    """Flatten a parameter's value into (path, value) leaves, lists element by element, in order."""
    if isinstance(value, dict):
        if not value:
            out.append((prefix, value))
        for k, v in value.items():
            _leaves(f'{prefix}.{k}' if prefix else str(k), v, out)
    elif isinstance(value, (list, tuple)):
        if not value:
            out.append((prefix, value))
        for i, v in enumerate(value):
            _leaves(f'{prefix}[{i}]', v, out)
    else:
        out.append((prefix, value))


def _item_name(kind: str, ident):
    try:
        if kind == 'patch' and isinstance(ident, int):
            from su2flow_ui.coredb.boundary_db import BoundaryDB
            return BoundaryDB.getBoundaryName(ident)
        if kind == 'zone' and isinstance(ident, int):
            from su2flow_ui.coredb.cell_zone_db import CellZoneDB
            return CellZoneDB.getCellZoneName(ident)
        if kind == 'material':
            from su2flow_ui.coredb.material_db import MaterialDB
            return MaterialDB.getName(ident)
    except Exception:                                    # noqa: BLE001 - no case open / unknown id: name unknown
        return ''
    return ident if isinstance(ident, str) else ''


def _item(op_id: str, params: dict) -> Optional[dict]:
    item = None
    for p, v in (params or {}).items():
        kind = _item_kind(op_id, p)
        if kind is None or v is None:
            continue
        cand = {'kind': kind, 'name': _item_name(kind, v) or '', 'id': v}
        if item is None or (item['kind'] == 'region' and kind != 'region'):
            if item is not None and item['kind'] == 'region':
                cand['region'] = item['name']
            item = cand
        elif kind == 'region':
            item['region'] = v
    return item


def _region_tab(page: str, params: dict) -> Optional[str]:
    if page == 'MENU_SOLUTION_INITIALIZATION' and isinstance((params or {}).get('region'), str):
        return params['region']
    return None


def _ordered_params(op, params: dict) -> list:
    names = [p.name for p in op.params]
    return [(k, params[k]) for k in names if k in params] + [(k, v) for k, v in params.items() if k not in names]


# ------------------------------------------------------------- the API

def locate(op_id: str, params: dict) -> list:
    """One FieldTarget per value the call sets that has a widget, in parameter order; [] when none."""
    entry = _index().ops.get(op_id)
    if entry is None or not entry.op.writes:
        return []
    params = dict(params or {})
    item = _item(op_id, params)
    out = []
    for name, value in _ordered_params(entry.op, params):
        if _skipped(op_id, name):
            continue
        leaves: list = []
        _leaves(name, value, leaves)
        for path, v in leaves:
            if _not_field(op_id, path):
                continue
            hit = _match(entry, path, v, params)
            if hit is None:
                continue
            obj, kind, dialog, shown = hit
            page = entry.page
            out.append(FieldTarget(op_id, path, page, item, _region_tab(page, params), dialog, obj, kind,
                                   shown))
    return out


def page_of(op_id: str, params: dict) -> Optional[FieldTarget]:
    """The page (and item, region tab, dialog) of an operation, with no field; None when no page is known."""
    entry = _index().ops.get(op_id)
    if entry is None or not entry.page:
        return None
    params = dict(params or {})
    return FieldTarget(op_id, '', entry.page, _item(op_id, params), _region_tab(entry.page, params),
                       entry.dialog, '', '', None)


# ------------------------------------------------------------- gaps

def _schema_leaves(name: str, schema) -> list:
    """(leaf path, choices) of a parameter schema; '{*}' marks a free-form object."""
    if not isinstance(schema, dict):
        return [(name, ())]
    t = schema.get('type')
    t = [x for x in t if x != 'null'][0] if isinstance(t, list) and len(t) > 1 else t
    if t == 'object' or 'properties' in schema:
        props = schema.get('properties') or {}
        if not props:
            return [(name + '{*}', ())]
        out = []
        for k, v in props.items():
            out += _schema_leaves(f'{name}.{k}', v)
        return out
    if t == 'array' or 'items' in schema:
        items = schema.get('items')
        if isinstance(items, dict) and (items.get('type') == 'object' or 'properties' in items):
            return _schema_leaves(name + '[0]', items)
        return [(name + '[0]', ())]
    return [(name, tuple(schema.get('enum') or ()))]


def _static_leaf_resolves(entry: _OpEntry, path: str, choices) -> bool:
    if path.endswith('{*}'):
        base = path[:-3]
        # a free-form object: its keys are matched by name at call time; resolved when the op has value widgets
        return any(c.kind for c in entry.controls) or bool(entry.bindings)
    if _match(entry, path, None) is not None:
        return True
    if path.endswith('[0]') and _match(entry, path[:-3], None) is not None:
        return True
    if choices and any(_match(entry, path, ch) is not None for ch in choices if isinstance(ch, str)):
        return True
    return bool(VALUE_RADIOS.get((entry.op.id, path)))


def _param_rows():
    """(op id, leaf path, page, resolved, reason) of every write operation's parameter leaves."""
    idx = _index()
    for op_id in sorted(idx.ops):
        entry = idx.ops[op_id]
        op = entry.op
        if not op.writes:
            continue
        leaves = []
        for p in op.params:
            if _skipped(op_id, p.name):
                continue
            if op_id == 'fields.set' and p.name == 'values':
                leaves += [(f'values.{fid}', ()) for fid in sorted(idx.fields)]
                continue
            if p.schema:
                leaves += _schema_leaves(p.name, p.schema)
            elif p.type == 'object':
                leaves.append((p.name + '{*}', ()))
            elif p.type == 'array':
                leaves.append((p.name + '[0]', ()))
            else:
                leaves.append((p.name, tuple(p.choices or ())))
        if not leaves:
            yield op_id, '*', entry.page, None, 'no value parameter (an action: the button is shown)'
            continue
        has_widgets = any(c.kind for c in entry.controls)
        for path, choices in leaves:
            if _not_field(op_id, path):
                yield op_id, path, entry.page, None, 'not a field: ' + _not_field(op_id, path)
                continue
            ok = _static_leaf_resolves(entry, path, choices)
            if ok:
                yield op_id, path, entry.page, True, ''
                continue
            if not entry.controls:
                reason = 'the operation has no control in the coverage maps'
            elif not has_widgets:
                reason = 'the operation\'s controls are buttons / menu actions only (no value widget)'
            elif path.endswith('{*}'):
                reason = 'free-form object and no value widget of the operation'
            else:
                reason = 'no widget of the operation matches the key'
            yield op_id, path, entry.page, False, reason


def not_field_rows() -> list:
    """Write operations / leaves that set no field: actions (no value parameter) and :data:`NOT_FIELDS`."""
    return [{'op': o, 'param': p, 'page': pg, 'reason': r} for o, p, pg, ok, r in _param_rows() if ok is None]


def gap_rows() -> list:
    return [{'op': o, 'param': p, 'page': pg, 'reason': r} for o, p, pg, ok, r in _param_rows() if ok is False]


def gaps() -> list:
    """(op id, param leaf) of every write parameter with no widget."""
    return [(r['op'], r['param']) for r in gap_rows()]


def summary(pages=SETUP_PAGES) -> dict:
    """{setup page: (write parameter leaves, resolved)}."""
    out = {p: [0, 0] for p in pages}
    for _o, _p, page, ok, _r in _param_rows():
        if page in out and ok is not None:
            out[page][0] += 1
            out[page][1] += 1 if ok else 0
    return {p: tuple(v) for p, v in out.items()}
