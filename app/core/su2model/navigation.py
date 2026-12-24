"""Navigation tree of the SU2 GUI (plan §7.2): Section -> Page -> Panel -> Group -> Item.

The four levels follow FoamFlow's navigator: a **section** is a navigator
header (Setup, Solution, Design), a **page** is a navigator row, a **panel**
is a group box on the page, a row that opens a dialog, a collapsible
"Advanced" group or the editor of one object, and a **group** is a group box
or a tab inside a panel. Toolkit-free data, read from ``data/navigation/``
and checked against the widget schema (:mod:`.schema`) when it loads.
Standard library only; no Qt, no ``eval``.

Data
----
``data/navigation/index.json``::

    {"format": "su2gui-navigation", "version": "2", "su2_version": "8.6.0",
     "sections": [{"id": "setup", "title": "Setup", "summary": "...",
                   "pages": [{"id": "models", "title": "Models", "summary": "...",
                              "kind": "form" | "list" | "object_list",
                              "object": "Boundary",          # object_list only
                              "applies_when": <predicate>,   # optional
                              "type_groups": [...],          # Boundary page only
                              "panels": ["energy", "turbulence", ...]}]}]}

``data/navigation/panels/<panel_id>.json``::

    {"id": "turbulence", "title": "Turbulence", "summary": "one line of help",
     "kind": "box" | "dialog" | "advanced" | "object_editor",
     "object": "Boundary",                  # object_editor only (required there)
     "cardinality": "one" | "many",         # object_editor only (optional; default
                                            # OBJECT_CARDINALITY[object])
     "applies_when": <predicate>,           # optional
     "groups": [{"id": "transition", "title": "Transition", "kind": "box" | "tab",
                 "applies_when": <predicate>,               # optional
                 "see_also": [{"panel": "<panel id>", "note": "one short line"}],  # optional
                 "items": [{"key": "KIND_TRANS_MODEL"},
                           {"key": "SST_OPTIONS", "widget": "multi_select"},
                           {"key": "FREESTREAM_VELOCITY", "components": ["x", "y", "z"]}]}]}

Page kinds: ``form`` (its panels are shown on the page), ``list`` (each panel
is a row that opens a dialog with Edit, like FoamFlow's Models page; its
panels are ``dialog`` panels) and ``object_list`` (the objects of one type
with add and remove controls and a type picker, like FoamFlow's Boundary
Conditions page). An ``object_editor`` panel edits objects of the type it
names; it may sit on any page, so a page can show the editor of a related
type (the monitored boundaries on the Monitors page, the constraints next to
the objectives). Its ``cardinality`` says how many objects of the type a
scope holds: ``many`` (Boundary, FFDBox, DesignVariable, Objective,
Constraint: a list the user adds to and removes from) or ``one`` (Output and
Material: one object per scope, plan §6; the editor is a plain form). A page
is ``object_list`` only when it holds an editor of cardinality ``many`` for
its object; a page whose object exists once is a ``form``.
The Boundary page carries ``type_groups``, FoamFlow's picker groups (Inlet,
Outlet, Wall, Misc.), which list every boundary kind of
:data:`.objects.boundary.KINDS` exactly once::

    "type_groups": [{"id": "inlet", "title": "Inlet", "kinds": ["inlet", ...]}, ...]

A group's ``see_also`` points to panels on other pages that hold option
keys of a choice made in the group (for example the gas-model keys of
``FLUID_MODEL= SU2_NONEQ`` on the Models page); the GUI shows each as a
link with its note. The panel must exist and sit on another page.

List order is the display order everywhere; there are no order numbers.
Ids are unique per level; a page id names no section and a panel id names
no page, so regrouping is a change of ``index.json`` only. Predicates use
the feature-model language of :mod:`.predicates`; the schema's named
``definitions`` (for example ``{"ref": "is_incompressible"}``) can be
referenced.

Rules checked on load (:func:`check_navigation`): every schema key sits in
exactly one group; no unknown key; no empty section, page, panel or group;
ids are unique per level; every panel file is used by exactly one page and
every listed panel has a file; predicates are valid; an object list names a
known object type and holds an editor of it of cardinality ``many``; a
panel's ``cardinality`` is ``one`` or ``many``, sits only on an object
editor and matches :data:`OBJECT_CARDINALITY`; a key owned by an object
(schema ``owner``) sits in an ``object_editor`` panel of that object; page,
panel, group and widget kinds are known; ``components`` match the key's
fixed arity; the Boundary page's type groups list every boundary kind once;
a ``see_also`` names an existing panel on another page, with a short note.

Visibility is advisory (plan §5.2): :func:`page_visible`,
:func:`panel_visible` and :func:`group_visible` return True when the
predicate is true or unknown, and always when the node holds a key that has
a value in the scope.

An unset key is read the way the Case reads it: the scope's file, then the
master file, then SU2's default. A selector that is unset and has **no**
SU2 default has no value, so ``eq`` and ``in`` on it are false and a node
gated on one of its values stays hidden until the user picks a value. This
is deliberate for the scheme-specific groups (central, Roe, MUSCL ...):
SU2 rejects a finite-volume flow file without ``CONV_NUM_METHOD_FLOW``
("Config file is missing the CONV_NUM_METHOD_FLOW option", dry run), so
the scheme is chosen first and its options appear with it.

Offered values: :func:`offered_values` gives the enum values a combo box
offers in a case (the schema's allowed values, minus ``values_hidden``,
minus values whose ``values_when`` predicate is false), always keeping the
value the file holds (lenient read); :func:`value_status` tells whether a
value is offered and, if not, why.

Public API: :func:`load_navigation`, :func:`load_navigation_from`,
:func:`read_navigation_data`, :func:`check_navigation`, :func:`widget_for`,
:func:`page_visible`, :func:`panel_visible`, :func:`group_visible`,
:func:`evaluate_condition`, :func:`condition_evaluator`,
:func:`offered_values`, :func:`value_status`, :class:`ValueStatus`,
:class:`Navigation`, :class:`Section`, :class:`Page`, :class:`Panel`,
:class:`Group`, :class:`Item`, :class:`TypeGroup`, :class:`SeeAlso`,
:class:`NavigationError`.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

DATA_DIR = Path(__file__).resolve().parent / "data" / "navigation"
FORMAT = "su2gui-navigation"
VERSION = "2"
MASTER = "master"

PAGE_KINDS = ("form", "list", "object_list")
PANEL_KINDS = ("box", "dialog", "advanced", "object_editor")
GROUP_KINDS = ("box", "tab")
WIDGET_KINDS = ("checkbox", "combo", "multi_select", "integer", "number", "text", "file",
                "vector", "number_list", "marker_picker", "marker_table", "table",
                "expression")
#: the object type whose page carries the boundary-kind picker groups
TYPE_GROUP_OBJECT = "Boundary"
CARDINALITIES = ("one", "many")
#: how many objects of a type one scope holds (plan §6; objects/*.py): Output and Material
#: are one object per scope (a fixed id), the others are lists the user adds to
OBJECT_CARDINALITY: dict[str, str] = {
    "Boundary": "many", "FFDBox": "many", "DesignVariable": "many", "Objective": "many",
    "Constraint": "many", "Output": "one", "Material": "one",
}

_INDEX_MEMBERS = {"format", "version", "su2_version", "sections"}
_SECTION_MEMBERS = {"id", "title", "summary", "pages"}
_PAGE_MEMBERS = {"id", "title", "summary", "kind", "object", "applies_when", "panels",
                 "type_groups"}
_TYPE_GROUP_MEMBERS = {"id", "title", "kinds"}
_PANEL_MEMBERS = {"id", "title", "summary", "kind", "object", "cardinality", "applies_when",
                  "groups"}
_GROUP_MEMBERS = {"id", "title", "kind", "applies_when", "items", "see_also"}
_SEE_ALSO_MEMBERS = {"panel", "note"}
#: longest see-also note
SEE_ALSO_NOTE_MAX = 100
_ITEM_MEMBERS = {"key", "widget", "components", "repeat", "label", "help"}
_COMPONENT_MEMBERS = {"name", "label", "unit", "integer", "min", "max", "at_most",
                      "unit_when"}
_UNIT_MEMBERS = {"dimension", "si", "us"}
#: labels of component names that need no explicit label (axis names)
DEFAULT_COMPONENT_LABELS = {"x": "X", "y": "Y", "z": "Z"}
#: placeholder labels no item, component or field may have
PLACEHOLDER_LABEL = re.compile(r"^(value|item|component|field|p)\s*_?\d+$", re.IGNORECASE)
_ID = re.compile(r"^[a-z][a-z0-9_]*$")


class NavigationError(ValueError):
    """The navigation data is invalid. ``problems`` lists every problem."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__(f"{len(self.problems)} problem(s) in the navigation data:\n  "
                         + "\n  ".join(self.problems))


# ------------------------------------------------------------------ model
@dataclass(frozen=True)
class Component:
    """One named part of a multi-value key: its name, display label and unit
    (``{dimension, si, us}`` or None; display only, like the schema's unit)."""
    name: str
    label: str
    unit: dict | None = None
    #: the part takes a whole number (SU2 may store it as a double)
    integer: bool = False
    #: inclusive limits a GUI shows and checks (None: no limit)
    min: float | None = None
    max: float | None = None
    #: name of a sibling part this one may not exceed (CFL minimum <= maximum)
    at_most: str | None = None
    #: the unit follows the case: ``[{"when": predicate, "unit": unit or None}]``,
    #: the first rule that holds wins; none holds: ``unit``
    unit_when: tuple | None = None


@dataclass(frozen=True)
class Item:
    key: str
    #: widget kind override (None: derived by :func:`widget_for`)
    widget: str | None = None
    #: names of the components of a multi-value key (see ``parts`` for labels/units)
    components: tuple[str, ...] | None = None
    #: display label (None: the schema's label)
    label: str | None = None
    #: one short help line (None: the schema's description)
    help: str | None = None
    #: the components with their label and unit, in value order
    parts: tuple[Component, ...] | None = None
    #: how the components repeat: None (once: the whole value, or its first
    #: values where SU2 fills the rest), ``{"per": KEY}`` (one group per entry
    #: of KEY, e.g. per MARKER_MOVING marker) or ``"free"`` (any number of groups)
    repeat: Any = None


@dataclass(frozen=True)
class SeeAlso:
    """A pointer from a group to a panel on another page: the panel id and a short note."""
    panel: str
    note: str


@dataclass(frozen=True)
class Group:
    id: str
    title: str
    kind: str
    applies_when: Any
    items: tuple[Item, ...]
    panel_id: str = ""
    #: panels on other pages that hold option keys of a choice made here
    see_also: tuple[SeeAlso, ...] = ()

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(i.key for i in self.items)


@dataclass(frozen=True)
class Panel:
    id: str
    title: str
    summary: str
    kind: str
    applies_when: Any
    groups: tuple[Group, ...]
    #: the object type an ``object_editor`` panel edits (None for other kinds)
    object: str | None = None
    page_id: str = ""
    #: ``one`` or ``many`` objects per scope (object_editor only; None for other kinds)
    cardinality: str | None = None

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(k for g in self.groups for k in g.keys)

    def group(self, group_id: str) -> Group:
        for g in self.groups:
            if g.id == group_id:
                return g
        raise KeyError(group_id)


@dataclass(frozen=True)
class TypeGroup:
    """A group of FoamFlow's boundary type picker: boundary kind names in order."""
    id: str
    title: str
    kinds: tuple[str, ...]


@dataclass(frozen=True)
class Page:
    id: str
    title: str
    summary: str
    kind: str
    object: str | None
    applies_when: Any
    panels: tuple[Panel, ...]
    type_groups: tuple[TypeGroup, ...] = ()
    section_id: str = ""

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(k for p in self.panels for k in p.keys)

    def panel(self, panel_id: str) -> Panel:
        for p in self.panels:
            if p.id == panel_id:
                return p
        raise KeyError(panel_id)


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    summary: str
    pages: tuple[Page, ...]


class Navigation:
    """A loaded, checked navigation tree. Immutable."""

    def __init__(self, sections: tuple[Section, ...], schema):
        self.sections: tuple[Section, ...] = sections
        self.schema = schema
        self.definitions: dict = dict(getattr(schema, "definitions", {}) or {})
        self._sections = {s.id: s for s in sections}
        self._pages = {p.id: p for s in sections for p in s.pages}
        self._panels = {pn.id: pn for p in self._pages.values() for pn in p.panels}
        self._where: dict[str, tuple[Section, Page, Panel, Group]] = {}
        self._items: dict[str, Item] = {}
        for s in sections:
            for p in s.pages:
                for pn in p.panels:
                    for g in pn.groups:
                        for it in g.items:
                            self._where[it.key] = (s, p, pn, g)
                            self._items[it.key] = it

    def section(self, section_id: str) -> Section:
        return self._sections[section_id]

    def pages(self) -> list[Page]:
        """All pages in display order."""
        return [p for s in self.sections for p in s.pages]

    def page(self, page_id: str) -> Page:
        return self._pages[page_id]

    def panels(self) -> list[Panel]:
        """All panels in display order."""
        return [pn for p in self.pages() for pn in p.panels]

    def panel(self, panel_id: str) -> Panel:
        return self._panels[panel_id]

    def locate(self, key: str) -> tuple[Section, Page, Panel, Group]:
        """(section, page, panel, group) of a key (case-insensitive)."""
        return self._where[key.strip().upper()]

    def item(self, key: str) -> Item:
        return self._items[key.strip().upper()]

    def keys(self) -> list[str]:
        """Every key in display order."""
        return [it.key for p in self.pages() for pn in p.panels for g in pn.groups
                for it in g.items]

    def widget(self, key: str) -> str:
        """The widget kind of a placed key (item override, else :func:`widget_for`)."""
        return widget_for(self.schema.get(key), self.item(key))

    def label(self, key: str) -> str:
        """The display label of a placed key (item label, else the schema's label)."""
        return self.item(key).label or self.schema.get(key).label

    def help(self, key: str) -> str:
        """The help line of a placed key (item help, else the schema's description)."""
        return self.item(key).help or (self.schema.get(key).description or "")

    def __iter__(self) -> Iterator[Section]:
        return iter(self.sections)


# ------------------------------------------------------------- widget kind
#: token lists whose tokens are output field names chosen from a list
_FIELD_TOKEN_LISTS = re.compile(r"(_OUTPUT|^CONV_FIELD|^CONV_WINDOW_FIELD)$")
_FILE_NAME = re.compile(r"(FILENAME|_FILE)$")


def widget_for(schema_key, item: Item | dict | None = None) -> str:
    """The widget kind of a schema key.

    The item's ``widget`` override wins. Otherwise, in this order:

    ===============================================  ===============
    codec ``raw_expression``                         ``expression`` (``table``
                                                     when it has fields)
    codec ``marker_list``                            ``marker_picker``
    codec ``marker_stride``, ``marker_enum_values``,
    ``marker_pairs``                                 ``marker_table``
    codec ``semicolon_grouped``, ``python_grammar``,
    ``aligned_list``                                 ``table``
    codec ``file_list``                              ``file``
    codec ``enum`` (one value of a list)             ``combo``
    codec ``enum_list``                              ``multi_select``
    type ``bool``                                    ``checkbox``
    codec ``numeric_list`` with a fixed arity        ``vector``
    codec ``numeric_list`` without one               ``number_list``
    codec ``token_list`` of output fields (key ends
    in ``_OUTPUT``, or ``CONV_FIELD`` and
    ``CONV_WINDOW_FIELD``)                           ``multi_select``
    any other ``token_list``                         ``text``
    type ``int``                                     ``integer``
    type ``double``                                  ``number``
    a string whose key ends in ``FILENAME`` or
    ``_FILE``                                        ``file``
    anything else (strings, Python-only scalars)     ``text``
    ===============================================  ===============
    """
    if item is not None:
        w = item.get("widget") if isinstance(item, dict) else item.widget
        if w:
            return w
    codec, typ, name = schema_key.codec, schema_key.type, schema_key.key
    if codec == "raw_expression":
        # CUSTOM_OUTPUTS: a list of records with named fields
        return "table" if getattr(schema_key, "fields", None) else "expression"
    if codec == "marker_list":
        return "marker_picker"
    if codec in ("marker_stride", "marker_enum_values", "marker_pairs"):
        return "marker_table"
    if codec in ("semicolon_grouped", "python_grammar", "aligned_list"):
        return "table"
    if codec == "file_list":
        return "file"
    if codec == "enum":
        return "combo"
    if codec == "enum_list":
        return "multi_select"
    if typ == "bool":
        return "checkbox"
    if codec == "numeric_list":
        return "vector" if schema_key.arity else "number_list"
    if codec == "token_list":
        return "multi_select" if _FIELD_TOKEN_LISTS.search(name) else "text"
    if typ == "int":
        return "integer"
    if typ == "double":
        return "number"
    if typ == "string" and _FILE_NAME.search(name):
        return "file"
    return "text"


# ------------------------------------------------------------------- read
def read_navigation_data(directory: str | Path | None = None) -> dict:
    """The raw data: ``{"index": <index.json>, "panels": {file stem: <panel>}}``.

    A file that is not valid JSON is reported by :func:`check_navigation`
    (its entry holds ``{"__error__": message}``)."""
    root = Path(directory) if directory is not None else DATA_DIR
    out: dict = {"index": None, "panels": {}}
    try:
        out["index"] = json.loads((root / "index.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        out["index"] = {"__error__": f"{root / 'index.json'} not found"}
    except json.JSONDecodeError as exc:
        out["index"] = {"__error__": f"index.json is not valid JSON: {exc}"}
    panels_dir = root / "panels"
    for f in sorted(panels_dir.glob("*.json")) if panels_dir.is_dir() else []:
        try:
            out["panels"][f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            out["panels"][f.stem] = {"__error__": f"panels/{f.name} is not valid JSON: {exc}"}
    return out


# ------------------------------------------------------------------ check
def _text(v: Any) -> bool:
    return isinstance(v, str) and v.strip() != ""


class _Checker:
    def __init__(self, schema):
        self.schema = schema
        self.problems: list[str] = []
        self.preds: dict[str, tuple[str, Any]] = {}   # definition name -> (where, predicate)

    def err(self, msg: str) -> None:
        self.problems.append(msg)

    def pred(self, where: str, p: Any) -> None:
        if p is not None:
            self.preds[f"nav_check_{len(self.preds)}"] = (where, p)

    def node(self, where: str, d: dict, members: set, *, summary: bool) -> str | None:
        """Common checks of a section, page, panel or group; returns its id."""
        for k in sorted(set(d) - members):
            self.err(f"{where}: unknown member {k!r}")
        nid = d.get("id")
        if not (isinstance(nid, str) and _ID.match(nid)):
            self.err(f"{where}: id must be lower_snake_case")
            nid = None
        if not _text(d.get("title")):
            self.err(f"{where}: needs a title")
        if summary and not _text(d.get("summary")):
            self.err(f"{where}: needs a summary (one line of help)")
        return nid

    def unique(self, where: str, nid: str | None, seen: set, level: str) -> None:
        if nid is None:
            return
        if nid in seen:
            self.err(f"{where}: duplicate {level} id")
        seen.add(nid)


def check_navigation(data: dict, schema=None, table=None) -> list[str]:
    """Every problem of the navigation data against the schema (empty when valid)."""
    from . import predicates as P
    from .objects import TYPE_MODULES
    from .objects.boundary import KINDS
    if schema is None:
        from .schema import load_schema
        schema = load_schema()
    c = _Checker(schema)
    err = c.err

    index = data.get("index") if isinstance(data, dict) else None
    panels = data.get("panels") if isinstance(data, dict) else None
    if not isinstance(index, dict):
        return ["index: missing or not an object"]
    if "__error__" in index:
        return [f"index: {index['__error__']}"]
    if not isinstance(panels, dict):
        panels = {}
    for k in sorted(set(index) - _INDEX_MEMBERS):
        err(f"index: unknown member {k!r}")
    if index.get("format") != FORMAT:
        err(f"index: format must be {FORMAT!r}, got {index.get('format')!r}")
    if index.get("version") != VERSION:
        err(f"index: version must be {VERSION!r}, got {index.get('version')!r}")
    if index.get("su2_version") != getattr(schema, "su2_version", None):
        err(f"index: su2_version {index.get('su2_version')!r} does not match the schema "
            f"({getattr(schema, 'su2_version', None)!r})")

    sections = index.get("sections")
    if not isinstance(sections, list) or not sections:
        err("index: sections must be a non-empty list")
        sections = []
    section_ids: set[str] = set()
    page_ids: set[str] = set()
    used_by: dict[str, str] = {}             # panel id -> page id
    host: dict[str, dict] = {}               # panel id -> page data
    for si, s in enumerate(sections):
        if not isinstance(s, dict):
            err(f"section[{si}]: must be an object")
            continue
        sw = f"section {s.get('id')!r}"
        sid = c.node(sw, s, _SECTION_MEMBERS, summary=True)
        c.unique(sw, sid, section_ids, "section")
        pages = s.get("pages")
        if not isinstance(pages, list) or not pages:
            err(f"{sw}: empty section (pages must be a non-empty list)")
            continue
        for pi, pg in enumerate(pages):
            if not isinstance(pg, dict):
                err(f"{sw} page[{pi}]: must be an object")
                continue
            pw = f"page {pg.get('id')!r}"
            pid = c.node(pw, pg, _PAGE_MEMBERS, summary=True)
            c.unique(pw, pid, page_ids, "page")
            kind, obj = pg.get("kind"), pg.get("object")
            if kind not in PAGE_KINDS:
                err(f"{pw}: unknown page kind {kind!r} (one of {', '.join(PAGE_KINDS)})")
            elif kind == "object_list":
                if obj not in TYPE_MODULES:
                    err(f"{pw}: object_list page without a known object type (got {obj!r}; "
                        f"one of {', '.join(TYPE_MODULES)})")
            elif obj is not None:
                err(f"{pw}: only an object_list page names an object (got {obj!r})")
            c.pred(f"{pw}.applies_when", pg.get("applies_when"))
            _check_type_groups(c, pw, pg, kind, obj, KINDS)
            plist = pg.get("panels")
            if not isinstance(plist, list) or not plist:
                err(f"{pw}: empty page (panels must be a non-empty list)")
                continue
            for qid in plist:
                if not isinstance(qid, str):
                    err(f"{pw}: panel id {qid!r} must be a string")
                elif qid in used_by:
                    err(f"{pw}: panel {qid!r} is already used by page {used_by[qid]!r}")
                else:
                    used_by[qid] = pid or "?"
                    host[qid] = pg
                    if qid not in panels:
                        err(f"{pw}: panel {qid!r} has no panel file panels/{qid}.json")
            if kind == "object_list" and obj in TYPE_MODULES:
                editors = [q for q in plist if isinstance(q, str)
                           and isinstance(panels.get(q), dict)
                           and panels[q].get("kind") == "object_editor"
                           and panels[q].get("object") == obj]
                if not editors:
                    err(f"{pw}: an object_list page needs an object_editor panel of {obj}")
                elif not any(_cardinality(panels[q]) == "many" for q in editors):
                    err(f"{pw}: an object_list page needs an editor of cardinality 'many'; "
                        f"{obj} exists once per scope, so the page is a form")
    for stem in panels:
        if stem not in used_by:
            err(f"panel file panels/{stem}.json: not used by any page")

    placed: dict[str, str] = {}
    for stem, pn in panels.items():
        qw = f"panel {stem!r}"
        if not isinstance(pn, dict):
            err(f"{qw}: must be an object")
            continue
        if "__error__" in pn:
            err(f"{qw}: {pn['__error__']}")
            continue
        qid = c.node(qw, pn, _PANEL_MEMBERS, summary=True)
        if qid is not None and qid != stem:
            err(f"{qw}: id {qid!r} does not match the file name")
        page = host.get(stem, {})
        pkind, pobj = pn.get("kind"), None
        if pkind not in PANEL_KINDS:
            err(f"{qw}: unknown panel kind {pkind!r} (one of {', '.join(PANEL_KINDS)})")
        elif pkind == "object_editor":
            pobj = pn.get("object")
            if pobj not in TYPE_MODULES:
                err(f"{qw}: object_editor without a known object type (got {pobj!r})")
            card = pn.get("cardinality")
            if card is not None:
                if card not in CARDINALITIES:
                    err(f"{qw}: unknown cardinality {card!r} (one of {', '.join(CARDINALITIES)})")
                elif pobj in OBJECT_CARDINALITY and card != OBJECT_CARDINALITY[pobj]:
                    err(f"{qw}: cardinality {card!r} does not match {pobj} "
                        f"({OBJECT_CARDINALITY[pobj]!r} per scope)")
        else:
            if "object" in pn:
                err(f"{qw}: only an object_editor panel names an object")
            if "cardinality" in pn:
                err(f"{qw}: only an object_editor panel has a cardinality")
        if page.get("kind") == "list" and pkind != "dialog":
            err(f"{qw}: a panel of a list page must be a dialog (got {pkind!r})")
        c.pred(f"{qw}.applies_when", pn.get("applies_when"))
        groups = pn.get("groups")
        if not isinstance(groups, list) or not groups:
            err(f"{qw}: empty panel (groups must be a non-empty list)")
            continue
        group_ids: set[str] = set()
        for gi, g in enumerate(groups):
            if not isinstance(g, dict):
                err(f"{qw} group[{gi}]: must be an object")
                continue
            gw = f"{qw} group {g.get('id')!r}"
            gid = c.node(gw, g, _GROUP_MEMBERS, summary=False)
            c.unique(gw, gid, group_ids, "group")
            if g.get("kind") not in GROUP_KINDS:
                err(f"{gw}: unknown group kind {g.get('kind')!r} "
                    f"(one of {', '.join(GROUP_KINDS)})")
            c.pred(f"{gw}.applies_when", g.get("applies_when"))
            items = g.get("items")
            if not isinstance(items, list) or not items:
                err(f"{gw}: empty group (items must be a non-empty list)")
                continue
            for ii, it in enumerate(items):
                _check_item(c, f"{gw} item[{ii}]", it, placed, f"{stem}/{gid}", pkind, pobj)
            _check_see_also(c, gw, g.get("see_also"), stem, panels, host)
    for key in schema.keys():
        if key not in placed:
            err(f"key {key} of the schema is not placed")

    if c.preds:
        defs = dict(schema.definitions)
        defs.update({n: p for n, (_, p) in c.preds.items()})
        if table is None:
            from .options import load_options
            table = load_options()
        doc = {"format": P.FORMAT, "su2_version": table.su2_version, "definitions": defs,
               "groups": [{"axis": P.AXES[-1], "title": "navigation",
                           "keys": {"SOLVER": {"applies_when": {"true": []}}}}]}
        for e in P.validate_predicate_data(doc, table):
            m = re.match(r"definitions\.(nav_check_\d+)(.*)$", e)
            if m and m.group(1) in c.preds:
                err(f"{c.preds[m.group(1)][0]}{m.group(2)}")
            else:
                err(f"predicate: {e}")
    return c.problems


def _cardinality(pn: dict) -> str | None:
    """The cardinality of an object_editor panel's data: its own, else the object's."""
    if pn.get("kind") != "object_editor":
        return None
    return pn.get("cardinality") or OBJECT_CARDINALITY.get(pn.get("object"))


def _check_type_groups(c: _Checker, pw: str, pg: dict, kind, obj, kinds) -> None:
    tgs = pg.get("type_groups")
    wants = kind == "object_list" and obj == TYPE_GROUP_OBJECT
    if tgs is None:
        if wants:
            c.err(f"{pw}: the {TYPE_GROUP_OBJECT} page needs type_groups")
        return
    if not wants:
        c.err(f"{pw}: only the {TYPE_GROUP_OBJECT} object_list page has type_groups")
        return
    if not isinstance(tgs, list) or not tgs:
        c.err(f"{pw}: type_groups must be a non-empty list")
        return
    known = [k.name for k in kinds]
    seen: dict[str, str] = {}
    ids: set[str] = set()
    for ti, tg in enumerate(tgs):
        if not isinstance(tg, dict):
            c.err(f"{pw} type_group[{ti}]: must be an object")
            continue
        tw = f"{pw} type_group {tg.get('id')!r}"
        tid = c.node(tw, tg, _TYPE_GROUP_MEMBERS, summary=False)
        c.unique(tw, tid, ids, "type group")
        names = tg.get("kinds")
        if not isinstance(names, list) or not names:
            c.err(f"{tw}: empty type group (kinds must be a non-empty list)")
            continue
        for n in names:
            if n not in known:
                c.err(f"{tw}: unknown boundary kind {n!r}")
            elif n in seen:
                c.err(f"{tw}: boundary kind {n!r} listed twice (also in {seen[n]!r})")
            else:
                seen[n] = tid or "?"
    for n in known:
        if n not in seen:
            c.err(f"{pw}: boundary kind {n!r} is in no type group")


def _check_see_also(c: _Checker, gw: str, refs: Any, own: str, panels: dict,
                    host: dict) -> None:
    if refs is None:
        return
    if not isinstance(refs, list) or not refs:
        c.err(f"{gw}: see_also must be a non-empty list")
        return
    seen: set = set()
    for ri, r in enumerate(refs):
        rw = f"{gw} see_also[{ri}]"
        if not isinstance(r, dict):
            c.err(f"{rw}: must be an object")
            continue
        for k in sorted(set(r) - _SEE_ALSO_MEMBERS):
            c.err(f"{rw}: unknown member {k!r}")
        q, note = r.get("panel"), r.get("note")
        if not isinstance(q, str) or q not in panels:
            c.err(f"{rw}: unknown panel {q!r}")
        elif q == own:
            c.err(f"{rw}: points to its own panel {q!r}")
        elif host.get(q) is not None and host.get(q) is host.get(own):
            c.err(f"{rw}: panel {q!r} is on the same page; see_also points to another page")
        elif q in seen:
            c.err(f"{rw}: panel {q!r} listed twice")
        else:
            seen.add(q)
        if not _text(note) or note != note.strip() or len(note) > SEE_ALSO_NOTE_MAX:
            c.err(f"{rw}: note must be non-empty text of at most {SEE_ALSO_NOTE_MAX} "
                  f"characters without outer spaces")


def _check_unit(u: Any) -> bool:
    return u is None or (isinstance(u, dict) and set(u) == _UNIT_MEMBERS
                         and all(_text(u[m]) for m in _UNIT_MEMBERS))


def _component_name(x: Any) -> Any:
    return x.get("name") if isinstance(x, dict) else x


#: value types whose list a ``components`` member may describe without a fixed arity
_LIST_TYPES = ("double_list", "long_list", "int_list", "ushort_list", "short_list",
               "string_list", "enum_list", "dv_value")


def _check_components(c: _Checker, iw: str, key: str, sk, it: dict) -> None:
    """``components``: a list of names or ``{name, label, unit, integer?, min?,
    max?, at_most?, unit_when?}`` (the optional members are limits and a
    case-dependent unit a GUI shows; see :class:`Component`). Every
    component gets a label (explicit, or :data:`DEFAULT_COMPONENT_LABELS` for
    an axis name); a raw identifier or a placeholder is refused. The count
    equals the key's fixed arity; a list key without one needs nothing more
    (the components are its values in order) or a ``repeat``."""
    comps = it.get("components")
    rep = it.get("repeat")
    if comps is None:
        if rep is not None:
            c.err(f"{iw} ({key}): repeat given without components")
        return
    names = [_component_name(x) for x in comps] if isinstance(comps, list) else []
    if (not isinstance(comps, list) or not comps or not all(_text(n) for n in names)
            or len(set(names)) != len(names)):
        c.err(f"{iw} ({key}): components must be a list of unique names")
        return
    for x in comps:
        name = _component_name(x)
        if not _ID.match(name):
            c.err(f"{iw} ({key}): component name {name!r} is not an identifier")
        if isinstance(x, dict):
            for m in sorted(set(x) - _COMPONENT_MEMBERS):
                c.err(f"{iw} ({key}): component {name!r}: unknown member {m!r}")
            lab = x.get("label")
            if lab is None and name in DEFAULT_COMPONENT_LABELS:
                lab = DEFAULT_COMPONENT_LABELS[name]
            if not _text(lab) or lab != lab.strip():
                c.err(f"{iw} ({key}): component {name!r} needs a label")
            elif PLACEHOLDER_LABEL.match(lab) or ("_" in lab and " " not in lab):
                c.err(f"{iw} ({key}): component {name!r}: label {lab!r} is not readable")
            if "unit" in x and not _check_unit(x["unit"]):
                c.err(f"{iw} ({key}): component {name!r}: unit must be null or "
                      "{dimension, si, us}")
            if "integer" in x and not isinstance(x["integer"], bool):
                c.err(f"{iw} ({key}): component {name!r}: integer must be true or false")
            for m in ("min", "max"):
                if m in x and (isinstance(x[m], bool) or not isinstance(x[m], (int, float))):
                    c.err(f"{iw} ({key}): component {name!r}: {m} must be a number")
            if "at_most" in x and (x["at_most"] == name
                                   or x["at_most"] not in [_component_name(y) for y in comps]):
                c.err(f"{iw} ({key}): component {name!r}: at_most must name another component")
            if "unit_when" in x:
                uw = x["unit_when"]
                if not (isinstance(uw, list) and uw and all(
                        isinstance(r, dict) and set(r) == {"when", "unit"}
                        and _check_unit(r["unit"]) for r in uw)):
                    c.err(f"{iw} ({key}): component {name!r}: unit_when must be a "
                          "non-empty list of {when, unit}")
                else:
                    for i, r in enumerate(uw):
                        c.pred(f"{iw}.components.{name}.unit_when[{i}]", r["when"])
        elif name not in DEFAULT_COMPONENT_LABELS:
            c.err(f"{iw} ({key}): component {name!r} needs a label "
                  f"({{\"name\": {name!r}, \"label\": ...}})")
    if sk.arity:
        if rep is not None:
            c.err(f"{iw} ({key}): repeat given for a key of fixed arity {sk.arity}")
        if len(comps) != sk.arity:
            c.err(f"{iw} ({key}): {len(comps)} components for a key of arity {sk.arity}")
        return
    if sk.type not in _LIST_TYPES:
        c.err(f"{iw} ({key}): components given but the key has no fixed arity")
        return
    if rep is not None and rep != "free":
        per = rep.get("per") if isinstance(rep, dict) and set(rep) == {"per"} else None
        if not isinstance(per, str) or not c.schema.has(per):
            c.err(f"{iw} ({key}): repeat must be \"free\" or {{\"per\": KEY}} with a known key")


def _parts(it: dict, schema) -> tuple[Component, ...] | None:
    """The components of a checked item with label and unit (absent unit:
    the key's schema unit)."""
    comps = it.get("components")
    if not comps:
        return None
    sk_unit = schema.get(it["key"]).unit if schema is not None and schema.has(it["key"]) else None
    out = []
    for x in comps:
        d = x if isinstance(x, dict) else {"name": x}
        name = d["name"]
        label = d.get("label") or DEFAULT_COMPONENT_LABELS.get(name, name)
        unit = d["unit"] if "unit" in d else sk_unit
        out.append(Component(name, label, dict(unit) if unit else None,
                             bool(d.get("integer", False)), d.get("min"), d.get("max"),
                             d.get("at_most"),
                             tuple(json.loads(json.dumps(d["unit_when"])))
                             if "unit_when" in d else None))
    return tuple(out)


def _check_item(c: _Checker, iw: str, it: Any, placed: dict, where: str, pkind, pobj) -> None:
    schema = c.schema
    if not isinstance(it, dict):
        c.err(f"{iw}: must be an object")
        return
    for k in sorted(set(it) - _ITEM_MEMBERS):
        c.err(f"{iw}: unknown member {k!r}")
    key = it.get("key")
    if not isinstance(key, str) or not schema.has(key) or key != key.upper():
        c.err(f"{iw}: unknown key {key!r}")
        return
    if key in placed:
        c.err(f"{iw}: key {key} placed twice (also in {placed[key]})")
        return
    placed[key] = where
    sk = schema.get(key)
    w = it.get("widget")
    if w is not None and w not in WIDGET_KINDS:
        c.err(f"{iw} ({key}): unknown widget kind {w!r}")
    for member in ("label", "help"):
        if member in it and (not _text(it[member]) or it[member] != it[member].strip()):
            c.err(f"{iw} ({key}): {member} must be non-empty text without outer spaces")
    if "label" in it and _text(it["label"]) and PLACEHOLDER_LABEL.match(it["label"]):
        c.err(f"{iw} ({key}): label {it['label']!r} is a placeholder")
    _check_components(c, iw, key, sk, it)
    owner = (sk.owner or {}).get("object") if isinstance(sk.owner, dict) else None
    if owner is not None and (pkind != "object_editor" or pobj != owner):
        c.err(f"{iw} ({key}): owned by {owner}; it must sit in an object_editor panel "
              f"of {owner}")


# ------------------------------------------------------------------- load
def _build(data: dict, schema) -> Navigation:
    sections = []
    for s in data["index"]["sections"]:
        pages = []
        for pg in s["pages"]:
            panels = []
            for qid in pg["panels"]:
                pn = data["panels"][qid]
                groups = tuple(
                    Group(g["id"], g["title"], g["kind"], g.get("applies_when"),
                          tuple(Item(it["key"], it.get("widget"),
                                     tuple(_component_name(x) for x in it["components"])
                                     if it.get("components") else None,
                                     it.get("label"), it.get("help"), _parts(it, schema),
                                     it.get("repeat"))
                                for it in g["items"]), qid,
                          tuple(SeeAlso(r["panel"], r["note"]) for r in g.get("see_also") or ()))
                    for g in pn["groups"])
                panels.append(Panel(qid, pn["title"], pn["summary"], pn["kind"],
                                    pn.get("applies_when"), groups,
                                    pn.get("object") if pn["kind"] == "object_editor" else None,
                                    pg["id"], _cardinality(pn)))
            tgs = tuple(TypeGroup(t["id"], t["title"], tuple(t["kinds"]))
                        for t in pg.get("type_groups") or ())
            pages.append(Page(pg["id"], pg["title"], pg["summary"], pg["kind"],
                              pg.get("object"), pg.get("applies_when"), tuple(panels), tgs,
                              s["id"]))
        sections.append(Section(s["id"], s["title"], s["summary"], tuple(pages)))
    return Navigation(tuple(sections), schema)


def load_navigation_from(directory: str | Path, schema=None) -> Navigation:
    """Load and check the navigation data of a folder; raises :class:`NavigationError`."""
    if schema is None:
        from .schema import load_schema
        schema = load_schema()
    data = read_navigation_data(directory)
    problems = check_navigation(data, schema)
    if problems:
        raise NavigationError(problems)
    return _build(data, schema)


@lru_cache(maxsize=1)
def _load_default() -> Navigation:
    return load_navigation_from(DATA_DIR)


def load_navigation(schema=None) -> Navigation:
    """The shipped navigation tree, checked against the schema (cached for the
    default schema)."""
    if schema is None:
        return _load_default()
    return load_navigation_from(DATA_DIR, schema)


# ------------------------------------------------------------- visibility
def _lookup_and_objects(case, scope: str):
    from . import predicates as P
    parent = None
    if scope != MASTER:
        parent = P.lookup_from_document(case.document(MASTER), table=case.table)
    lookup = P.lookup_from_document(case.document(scope), table=case.table, parent=parent)
    objects = None
    fn = getattr(case, "_objects_for", None)   # the Case's guarded object lookup
    if callable(fn):
        objects = fn(scope)
    else:
        try:
            from .objects import ObjectLookup
            objects = ObjectLookup(case, scope)
        except Exception:  # noqa: BLE001 - objects are optional here
            objects = None
    return lookup, objects


def evaluate_condition(predicate: Any, case, scope: str = MASTER,
                       definitions: dict | None = None) -> bool | None:
    """A page, panel or group condition in a case scope: True, False or None (unknown).

    Uses the same lookup as the Case's key applicability (the scope's file,
    then the master file for a zone, then SU2's defaults) and the Case's
    ``object_exists`` lookup. ``None`` predicate: True."""
    if predicate is None:
        return True
    from . import predicates as P
    if definitions is None:
        from .schema import load_schema
        definitions = load_schema().definitions
    lookup, objects = _lookup_and_objects(case, scope)
    return P.evaluate(predicate, lookup, objects, definitions)


def condition_evaluator(case, scope: str = MASTER, definitions: dict | None = None):
    """A function ``predicate -> True | False | None`` for many conditions in one case
    scope; the lookup is built once (same rules as :func:`evaluate_condition`). Do not
    keep it across edits of the case."""
    from . import predicates as P
    if definitions is None:
        from .schema import load_schema
        definitions = load_schema().definitions
    lookup, objects = _lookup_and_objects(case, scope)

    def ev(predicate: Any) -> bool | None:
        if predicate is None:
            return True
        return P.evaluate(predicate, lookup, objects, definitions)
    return ev


def _visible(node, case, scope: str, definitions) -> bool:
    if node.applies_when is None or any(case.is_set(k, scope) for k in node.keys):
        return True
    return evaluate_condition(node.applies_when, case, scope, definitions) is not False


def page_visible(page: Page, case, scope: str = MASTER,
                 definitions: dict | None = None) -> bool:
    """True unless the page's condition is false and none of its keys has a value
    in the scope (a zone sees the master's values too)."""
    return _visible(page, case, scope, definitions)


def panel_visible(panel: Panel, case, scope: str = MASTER,
                  definitions: dict | None = None) -> bool:
    """True unless the panel's condition is false and none of its keys has a value
    in the scope. The page's own condition is not included."""
    return _visible(panel, case, scope, definitions)


def group_visible(group: Group, case, scope: str = MASTER,
                  definitions: dict | None = None) -> bool:
    """True unless the group's condition is false and none of its keys has a value
    in the scope. The panel's and page's conditions are not included."""
    return _visible(group, case, scope, definitions)


# --------------------------------------------------------- offered values
@dataclass(frozen=True)
class ValueStatus:
    """Whether a value of an enum key is offered in a case, and why not.

    ``kind``: ``offered``; ``not_applicable`` (its ``values_when`` predicate is
    false in the case); ``hidden`` (SU2 accepts it but the GUI does not offer
    it, ``values_hidden``); ``unknown`` (not one of the key's values, for
    example a value an older file holds). ``reason`` is None when offered."""
    value: str
    kind: str
    reason: str | None = None

    @property
    def offered(self) -> bool:
        return self.kind == "offered"


def _same_value(a: str, b: str) -> bool:
    return a.strip().upper() == b.strip().upper()


def _hidden_values(schema_key) -> dict[str, str]:
    out: dict[str, str] = {}
    for h in getattr(schema_key, "values_hidden", None) or ():
        if isinstance(h, dict) and isinstance(h.get("value"), str):
            out[h["value"].upper()] = str(h.get("reason") or "accepted by SU2 but not offered")
    return out


def _values_when(schema_key) -> dict[str, Any]:
    vw = getattr(schema_key, "values_when", None) or {}
    return {str(v).upper(): p for v, p in vw.items()} if isinstance(vw, dict) else {}


def _current_values(schema_key, case, scope: str, current) -> list[str]:
    """The value(s) the file holds (``current`` wins when given), as strings."""
    if current is None:
        try:
            v = case.get(schema_key.key, scope)
        except Exception:  # noqa: BLE001 - a key the case cannot read has no current value
            return []
        if not getattr(v, "is_set", False):
            return []
        current = v.value if v.value is not None else v.raw
    if isinstance(current, bool):
        return ["YES" if current else "NO"]
    if isinstance(current, str):
        text = current.strip()
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1]
        return [t for t in re.split(r"[\s,]+", text) if t]
    if isinstance(current, (list, tuple)):
        return [str(x) for x in current if str(x).strip()]
    return [str(current)]


def value_status(schema_key, value: str, case=None, scope: str = MASTER,
                 definitions: dict | None = None, _ev=None) -> ValueStatus:
    """Is ``value`` of the enum key offered in the case scope, and if not, why.

    Reads ``values_when`` and ``values_hidden`` from the schema key when it has
    them (``getattr``; a key without them offers every allowed value). A
    ``values_when`` predicate that is unknown in the case does not hide the
    value (plan §5.2). Without a case only the hidden and unknown checks apply."""
    allowed = [str(a) for a in (getattr(schema_key, "allowed_values", None) or ())]
    hidden = _hidden_values(schema_key)
    match = next((a for a in allowed if _same_value(a, value)), None)
    if match is None and value.strip().upper() in hidden:
        # a hidden value the schema has already dropped from its allowed values
        return ValueStatus(value.strip().upper(), "hidden", hidden[value.strip().upper()])
    if match is None:
        return ValueStatus(value, "unknown",
                           f"{value} is not one of the values of {schema_key.key} in SU2 "
                           f"{_SU2_VERSION_TEXT}")
    if match.upper() in hidden:
        return ValueStatus(match, "hidden", hidden[match.upper()])
    pred = _values_when(schema_key).get(match.upper())
    if pred is not None and case is not None:
        ev = _ev or condition_evaluator(case, scope, definitions)
        if ev(pred) is False:
            from . import predicates as P
            return ValueStatus(match, "not_applicable",
                               f"{match} does not apply here (needs {P.describe(pred)})")
    return ValueStatus(match, "offered")


_SU2_VERSION_TEXT = "v8.6.0"


def offered_values(schema_key, case, scope: str = MASTER, current=None,
                   definitions: dict | None = None) -> list[str]:
    """The values a combo box (or multi-select) offers for an enum key in a case scope.

    The schema's allowed values in their order, minus the ``values_hidden`` ones,
    minus those whose ``values_when`` predicate is false in the case. The value
    the file holds (or ``current`` when given) is always included, so the widget
    can show what the file says (lenient read); a held value that is not
    offered stays at its place in the allowed order, or comes last when it is
    not an allowed value at all. Use :func:`value_status` to flag it."""
    ev = condition_evaluator(case, scope, definitions) if case is not None else None
    allowed = [str(a) for a in (getattr(schema_key, "allowed_values", None) or ())]
    held = _current_values(schema_key, case, scope, current) if (
        case is not None or current is not None) else []
    held_up = {h.upper() for h in held}
    out = []
    for a in allowed:
        if a.upper() in held_up or value_status(schema_key, a, case, scope, definitions,
                                                _ev=ev).offered:
            out.append(a)
    known = {a.upper() for a in allowed}
    for h in held:
        if h.upper() not in known and h not in out:
            out.append(h)
    return out


__all__ = ["DATA_DIR", "FORMAT", "VERSION", "PAGE_KINDS", "PANEL_KINDS", "GROUP_KINDS",
           "WIDGET_KINDS", "TYPE_GROUP_OBJECT", "SEE_ALSO_NOTE_MAX", "CARDINALITIES",
           "OBJECT_CARDINALITY", "Item", "SeeAlso", "Group",
           "Panel", "TypeGroup", "Page", "Section", "Navigation", "NavigationError", "check_navigation",
           "read_navigation_data", "load_navigation", "load_navigation_from", "widget_for",
           "evaluate_condition", "condition_evaluator", "page_visible", "panel_visible",
           "group_visible", "ValueStatus", "value_status", "offered_values"]
