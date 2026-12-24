"""Structured annotations for the existing Scenes Tools form and document API."""
from copy import deepcopy
from functools import wraps
import hashlib
import json
from .boundary_names import shown

KINDS = ("texts", "arrows")
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")


def validate(kind, rows):
    if kind not in KINDS or not isinstance(rows, list):
        raise ValueError("Supply an ordered annotation list.")
    for index, row in enumerate(rows, 1):
        prefix = f"{kind} row {index}"
        if not isinstance(row, dict) or not isinstance(row.get("text", ""), str):
            raise ValueError(f"{prefix} needs a text label.")
        if kind == "arrows":
            if set(row) - {"text", "from", "to"}:
                raise ValueError(f"{prefix} contains an unknown option.")
            for key in ("from", "to"):
                pair = row.get(key)
                if not isinstance(pair,list) or len(pair)!=2 or any(
                        type(v) not in (int,float) or not 0 <= v <= 1 for v in pair):
                    raise ValueError(f"{prefix} needs {key} X and Y from 0 to 1.")
        else:
            if set(row) - {"text","corner","size","x","y","at"} or not row.get("text","").strip():
                raise ValueError(f"{prefix} needs text and valid placement options.")
            if type(row.get("size")) is not int or not 1 <= row["size"] <= 500:
                raise ValueError(f"{prefix} needs a whole size from 1 to 500.")
            if "corner" in row:
                if row["corner"] not in CORNERS or {"x","y","at"} & set(row):
                    raise ValueError(f"{prefix} needs one corner or one position.")
            elif "at" in row:
                # FoamFlow 1.1.7 stores a clicked place as fractions of the view.
                pair = row["at"]
                if ("x" in row or "y" in row or not isinstance(pair,list) or len(pair)!=2
                        or any(type(v) not in (int,float) or not 0 <= v <= 1 for v in pair)):
                    raise ValueError(f"{prefix} needs at X and Y from 0 to 1 and no other position.")
            elif any(type(row.get(k)) not in (int,float) or not 0 <= row[k] <= 20480
                     for k in ("x","y")):
                raise ValueError(f"{prefix} needs X and Y from 0 to 20480 pixels.")


def _context(window):
    import su2_results
    from su2flow_ui.commands.shell import host
    from su2flow_ui.view.results.graphics import scene_tools as st
    provider = host.attached("results_scenes")
    page = provider.page() if provider is not None else None
    if (page is None or page.window() is not window or not page.isVisibleTo(window)
            or page.currentTab() != "tools" or not su2_results.active(window)):
        raise ValueError("Open Results → Scenes → Tools with an SU2 mesh.")
    view = page._quietView()
    graphic = getattr(view, "_graphic", None)
    if graphic is None or getattr(window,"su2_surface_view",None):
        raise ValueError("Display a graphic outside a temporary design preview.")
    return page, view, graphic, st.annotationData(graphic)


def state(window):
    _, _, graphic, data = _context(window)
    value = dict(graphic_id=str(graphic.uuid), **{k: data.get(k, []) for k in KINDS})
    value["etag"] = hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return value


def update(window, graphic_id, if_match, kind, rows):
    from su2flow_ui.view.results.graphics import scene_tools as st
    validate(kind, rows)
    previous = state(window)
    if graphic_id != previous["graphic_id"] or if_match != previous["etag"]:
        raise ValueError("The displayed graphic or its annotations changed. Reload before editing.")
    page, view, graphic, data = _context(window)
    if page._macroPlaying or getattr(page, "_su2ExportBusy", False):
        raise ValueError("Wait for scene playback or export to finish.")
    if rows != previous[kind]:
        st.setAnnotationData(view, dict(data, **{kind:deepcopy(rows)}))
        page.syncTools()
    return state(window)


def commands(window):
    from functools import partial
    return {"results.scenes.annotations":partial(state,window),
            "results.scenes.annotations.set":partial(update,window)}


def describe():
    pair = dict(type="array", minItems=2, maxItems=2, items=dict(type="number",minimum=0,maximum=1))
    pixel = dict(type="number",minimum=0,maximum=20480)
    text = dict(type="string",minLength=1)
    size = dict(type="integer",minimum=1,maximum=500)
    def item(required, **properties):
        return dict(type="object",required=required.split(),properties=properties,additionalProperties=False)
    variants=[item("from to", **{"from":pair,"to":pair,"text":dict(type="string")}),
              item("text size corner",text=text,size=size,corner=dict(type="string",enum=list(CORNERS))),
              item("text size x y",text=text,size=size,x=pixel,y=pixel),
              item("text size at",text=text,size=size,at=pair)]
    return dict(graphic_id=dict(type="string",nullable=False),
                if_match=dict(type="string",nullable=False,description="Current results.scenes.annotations etag."),
                kind=dict(type="string",nullable=False,choices=list(KINDS)),
                rows=dict(type="array",nullable=False,schema=dict(items=dict(oneOf=variants)),
                          description="Replace only the selected kind. Use normalized from and to pairs for arrows. Text uses a corner, a pixel position or an at pair of view fractions from the bottom left. An empty list clears this kind."))


def _edit(page, kind):
    from PySide6.QtWidgets import QMessageBox
    from .scene_annotation_editor import Editor
    try:
        current = state(page.window())
    except ValueError as error:
        QMessageBox.warning(page, page.tr("Annotations"), shown(error))
        return
    def commit(rows):
        update(page.window(), current["graphic_id"], current["etag"], kind, rows)
    Editor(page, kind, current[kind], commit).exec()


def install():
    from PySide6.QtWidgets import QPushButton
    from su2flow_ui.view.results.workspace import scene_callouts as calls
    original, sync = calls.install, calls.sync
    if getattr(original,"_su2Structured",False):
        return

    @wraps(original)
    def controls(page, form):
        original(page, form)
        page._su2AnnotationButtons = {}
        for kind, field, tip, message in (
                ("texts", page._annText, "annFormat", "Place text in a corner or at a pixel position."),
                ("arrows", page._arrowText, "arrowFormat", "Tail and head use viewport fractions from 0 to 1.")):
            button = QPushButton(page.tr("Edit…"))
            button.setAutoDefault(False)
            button.setObjectName("su2.scene."+kind)
            button.clicked.connect(lambda checked=False,k=kind:_edit(page,k))
            row, role = form.getWidgetPosition(field)
            form.takeAt(form.indexOf(field))
            field.hide()
            form.setWidget(row,role,button)
            form.labelForField(button).setBuddy(button)
            help_text=page._toolButtons[tip]
            help_text.setText(page.tr(message))
            form.labelForField(help_text).setText(page.tr("Placement" if kind=="texts" else "Coordinates"))
            page._su2AnnotationButtons[kind] = button

    @wraps(sync)
    def restore(page, data):
        notes = getattr(page,"_notes",None)
        if notes is not None:
            notes._size.setRange(1,500)   # a saved size over 96 must survive an edit of its text
        sync(page,data)
        if not hasattr(page,"_su2AnnotationButtons"):
            return
        for kind,button in page._su2AnnotationButtons.items():
            count = len(data.get(kind) or [])
            button.setText(page.tr("Edit ({0})…").format(count) if count else
                           page.tr("Add text…" if kind=="texts" else "Add arrow…"))

    controls._su2Structured=True
    # FoamFlow 1.1.7 keeps the exact stored rows (scene_notes.noteTexts and noteArrows),
    # so the payload is no longer wrapped here.
    calls.install, calls.sync = controls, restore
