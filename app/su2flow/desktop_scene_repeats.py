"""Structured mirror and periodic scene repeats in the original desktop controls."""
from functools import wraps
import hashlib
import json
import math
import re
from .own_style import setOwnStyle

READ = "results.scenes.repeats"
WRITE = READ + ".set"
VECTORS = {
    "origin": ("mirrorOrigin", "Origin", (0, 0, 0)),
    "normal": ("mirrorNormal", "Normal", (0, 1, 0)),
    "axis": ("axis", "Axis", (0, 0, 1)),
    "axis_origin": ("axisOrigin", "Axis origin", (0, 0, 0)),
}


def _finite(v):
    try:
        return type(v) in (int, float) and math.isfinite(v)
    except OverflowError:
        return False


def _validate(settings):
    if not isinstance(settings, dict) or not settings or settings.keys() - VECTORS.keys() - {"mirror", "copies", "angle"}:
        raise ValueError("Supply mirror, origin, normal, copies, axis, axis_origin or angle.")
    if "mirror" in settings and type(settings["mirror"]) is not bool:
        raise ValueError("Supply a boolean for mirror.")
    if "copies" in settings and (type(settings["copies"]) is not int or not 0 <= settings["copies"] <= 360):
        raise ValueError("Supply 0 through 360 copies. Zero disables periodic repeats.")
    if "angle" in settings:
        value = settings["angle"]
        if not _finite(value) or not 0 <= value <= 360 or value != round(value, 2):
            raise ValueError("Supply an angle from 0 to 360 degrees with at most two decimals.")
    for key in settings.keys() & VECTORS.keys():
        value = settings[key]
        if not isinstance(value, list) or len(value) != 3 or not all(map(_finite, value)):
            raise ValueError(f"Supply three finite numbers in XYZ order for {key}.")
        if key in ("normal", "axis") and not any(value):
            raise ValueError(f"Choose a nonzero {key} direction.")


def _state(graphic):
    from su2flow_ui.base.graphic import props_xml as P
    props = graphic.renderOptions
    settings = {key: list(P.getFloats(props, "repeats." + name, default))
                for key, (name, _, default) in VECTORS.items()}
    settings.update(mirror=P.getBool(props, "repeats.mirror"), copies=P.getInt(props, "repeats.count", 0),
                    angle=P.getFloat(props, "repeats.angle", 60.))
    _validate(settings)
    payload = json.dumps(settings, sort_keys=True, allow_nan=False).encode()
    return dict(graphic_id=str(graphic.uuid), etag=hashlib.sha256(payload).hexdigest(), settings=settings)


def _apply(view, settings):
    from su2flow_ui.view.results.graphics import scene_tools as st
    _validate(settings)
    graphic = view._graphic
    props = graphic.renderOptions
    before = dict(props)
    _bind_primary(view, graphic)
    for key, value in settings.items():
        if key in VECTORS:
            st.P.setFloats(props, "repeats." + VECTORS[key][0], value)
        elif key == "mirror":
            props["repeats.mirror"] = "true" if value else "false"
        elif key == "copies":
            props["repeats.count"] = str(value)
        else:
            props["repeats.angle"] = str(float(value))
    try:
        st.applyRepeatOptions(graphic, view._sceneManager)
        st._persist(graphic)
    except Exception:
        props.clear()
        props.update(before)
        st.applyRepeatOptions(graphic, view._sceneManager)
        raise
    st._refreshView(view)


def _active(window):
    from su2flow_ui.commands.shell import host
    from su2flow_ui.view.results.graphics import scene_tools as st
    from .desktop_scene_tools import _require_idle
    import su2_results
    provider = host.attached("results_scenes")
    if provider is None or not su2_results.active(window):
        raise ValueError("Open Results → Scenes with a loaded SU2 mesh.")
    try:
        page = provider.page()
    except Exception as exc:
        raise ValueError("Open the current project's Scenes page.") from exc
    if page.window() is not window or not page.isVisibleTo(window):
        raise ValueError("Open the current project's Scenes page.")
    view = page._quietView()
    if getattr(view, "_graphic", None) is None or getattr(window, "su2_surface_view", None):
        raise ValueError("Show the target graphic outside a temporary preview.")
    from PySide6.QtWidgets import QApplication
    if any(isinstance(widget, st.RepeatsDialog) and widget.isVisible()
           and widget._graphic is view._graphic for widget in QApplication.topLevelWidgets()):
        raise ValueError("Finish editing the open repeats dialog first.")
    if getattr(page, "_su2_repeat_error", False) or "repeats" in page._pending or page._macroPlaying or getattr(page, "_su2ExportBusy", False):
        raise ValueError("Finish pending scene edits or playback first.")
    _require_idle(page, st.runSweep)
    return page, view


def commands(window):
    def read():
        _, view = _active(window)
        return _state(view._graphic)

    def write(graphic_id, etag, settings):
        page, view = _active(window)
        previous = _state(view._graphic)
        if graphic_id != previous["graphic_id"] or etag != previous["etag"]:
            raise ValueError("The graphic or repeat settings changed. Read the current repeats first.")
        _validate(settings)
        _apply(view, settings)
        page.syncTools()
        return _state(view._graphic)
    return {READ: read, WRITE: write}


def describe(op, parameters):
    if op != WRITE:
        return {}
    vector = dict(type="array", minItems=3, maxItems=3, items={"type": "number"})
    properties = {key: dict(vector, description=("Nonzero XYZ direction." if key in ("normal", "axis")
                   else "XYZ in mesh coordinates.")) for key in VECTORS}
    properties.update(mirror={"type":"boolean"}, copies=dict(type="integer", minimum=0, maximum=360),
                      angle=dict(type="number", minimum=0, maximum=360, multipleOf=.01))
    specs = {
        "graphic_id": dict(type="string", description="Current graphic ID from " + READ),
        "etag": dict(type="string", description="Current repeat settings digest from " + READ),
        "settings": dict(type="object", description="Patch the displayed graphic. Zero copies disables periodic repeats. Angle in degrees.",
                         schema=dict(minProperties=1, additionalProperties=False, properties=properties)),
    }
    return {key:dict(specs[key], nullable=False) for key in parameters if key in specs}


def _bind_primary(view, graphic):
    """The default single viewport skips the original layout restoration."""
    if (getattr(view, "_graphic", None) is graphic and getattr(view, "_controls", None)
            and not view._sceneManager._primaryViewportActors):
        view._syncViewports()


def _install_restore():
    from su2flow_ui.view.results.graphics.graphic_view import VisualReportView
    from su2flow_ui.base.render.scene import RepeatConfig
    restore = VisualReportView.restoreSceneItems
    clear = VisualReportView._clearGraphicSceneItems
    if getattr(restore, "_su2_repeat", False):
        return

    @wraps(restore)
    def load(view):
        props = view._graphic.renderOptions
        if not props.get("viewports.layout") and ("repeats.mirror" in props or "repeats.count" in props):
            _bind_primary(view, view._graphic)
        return restore(view)

    @wraps(clear)
    def reset(view):
        manager = view._sceneManager
        if manager._repeatActors or manager._repeatConfig.mirrorPlanes or manager._repeatConfig.periodicCount:
            manager.setRepeats(RepeatConfig())
        manager._primaryViewportActors.clear()
        return clear(view)

    load._su2_repeat = True
    VisualReportView.restoreSceneItems = load
    VisualReportView._clearGraphicSceneItems = reset


def install():
    _install_restore()
    _install_dialog()
    _install_inline()


def _install_dialog():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFormLayout, QSizePolicy, QWidget
    from su2flow_ui.view.results.graphics.scene_tools import RepeatsDialog
    from .component_inputs import Components
    from su2flow_ui.view.widgets.xyz_boxes import rowWidget
    init = RepeatsDialog.__init__
    apply = RepeatsDialog.applyRepeats
    if getattr(init, "_su2_repeat", False):
        return

    class Coordinates(Components):
        """Keep all three boxes visible and reflow long values into labeled rows."""
        def showEvent(self, event):
            super().showEvent(event)
            self.fit()

        def resizeEvent(self, event):
            super().resizeEvent(event)
            self.fit()

        def fit(self):
            if getattr(self, "_stacked", False):
                return
            required = max(box.fontMetrics().horizontalAdvance(box.text()) + 24 for box in self.fields)
            if self.width() < 3 * required + 8:
                self._stacked = True
                for index, (box, caption) in enumerate(zip(self.fields, self.captions)):
                    caption.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)       # beside its box here
                    self.grid.addWidget(caption, index, 0)
                    self.grid.addWidget(box, index, 1)
                self.grid.setColumnStretch(0, 0)
                self.grid.setColumnStretch(2, 0)

    @wraps(init)
    def build(dialog, *args, **kwargs):
        init(dialog, *args, **kwargs)
        order = [dialog._mirrorOn]
        for key, (name, title, _) in VECTORS.items():
            old = getattr(dialog, "_" + name)
            row = rowWidget(old)        # the shell already put its own boxes in the form
            form = row.parentWidget().layout()
            group = Coordinates("XYZ")
            group.setObjectName(name)
            group.setFocusProxy(group.fields[0])
            group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            group.grid.setHorizontalSpacing(4)
            values = old.text().split(",", 2)
            values += [""] * (3 - len(values))
            group.fill(values)
            if key == "axis":
                order.extend([dialog._count, dialog._angle])
            for axis, box in zip("XYZ", group.fields):
                box.setMinimumWidth(58)
                box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                box.setObjectName(name + "." + axis.lower())
                box.setAccessibleName(dialog.tr(title) + " " + axis)
                order.append(box)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            visible = form.isRowVisible(row)
            form.replaceWidget(row, group)
            label = form.labelForField(group)
            if label is not None:
                label.setBuddy(group.fields[0])
            row.hide()
            row.setParent(None)
            row.deleteLater()
            setattr(dialog, "_" + name, group)
            form.setRowVisible(group, visible)
            group.changed.connect(group.fit)
            group.changed.connect(lambda: validate(dialog, False))
        for before, after in zip(order, order[1:]):
            QWidget.setTabOrder(before, after)

    def validate(dialog, focus=True):
        values, errors = {}, []
        for key, (name, title, _) in VECTORS.items():
            group = getattr(dialog, "_" + name)
            vector = []
            for box in group.fields:
                text = box.text().strip()
                valid = bool(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text)
                             and math.isfinite(float(text)))
                hint = "" if valid else f"Enter one finite number for {box.accessibleName()}."
                if valid:
                    vector.append(float(text))
                else:
                    if focus and not errors:
                        box.setFocus()
                    errors.append(hint)
                box.setToolTip(hint or box.accessibleName())
                box.setAccessibleDescription(hint)
                setOwnStyle(box, "border: 2px solid #d32f2f;" if hint else "")
            if len(vector) != 3:
                continue
            if key in ("normal", "axis") and not any(vector):
                hint = f"{title} needs a nonzero direction."
                if focus and not errors:
                    group.fields[0].setFocus()
                for box in group.fields:
                    box.setAccessibleDescription(hint)
                    box.setToolTip(hint)
                    box.setStyleSheet("border: 2px solid #d32f2f;")
                errors.append(hint)
            else:
                values["repeats." + name] = tuple(vector)
        dialog._error.setText("\n".join(errors))
        dialog._error.setVisible(bool(errors))
        return values, errors

    @wraps(apply)
    def commit(dialog):
        if not validate(dialog)[1]:
            _bind_primary(dialog.parentWidget(), dialog._graphic)
            return apply(dialog)

    build._su2_repeat = True
    RepeatsDialog.__init__ = build
    RepeatsDialog._readVectors = validate
    RepeatsDialog.applyRepeats = commit


def _install_inline():
    from su2flow_ui.view.results.workspace.scenes_page import ScenesPage
    make = ScenesPage._vector
    if getattr(make, "_su2_repeat", False):
        return

    from su2flow_ui.view.results.graphics import scene_tools as st
    from PySide6.QtWidgets import QBoxLayout, QSizePolicy
    from PySide6.QtCore import QObject, QEvent
    sync, load = ScenesPage.syncTools, ScenesPage._setVector

    class FitRow(QObject):
        def eventFilter(self, holder, event):
            if event.type() == QEvent.Type.Resize:
                row = holder.layout()
                needed = sum(s.minimumSizeHint().width() for s in holder.spins) + 2 * row.spacing()
                row.setDirection(QBoxLayout.Direction.TopToBottom if holder.width() < needed
                                 else QBoxLayout.Direction.LeftToRight)
            return False

    def remember(spin):
        spin._exact = spin.value()
        spin.setToolTip(f"{spin.accessibleName()} = {spin._exact}")

    @wraps(make)
    def vector(page, key, default):
        holder = make(page, key, default)
        title = "Origin" if key == "mirrorOrigin" else "Normal"
        for axis, spin in zip("XYZ", holder.spins):
            spin.setPrefix(axis + " ")
            spin.setAccessibleName(title + " " + axis)
            spin.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            spin.setMinimumWidth(85)
            spin.valueChanged.connect(lambda _, s=spin: remember(s))
        holder.installEventFilter(FitRow(holder))
        return holder

    def load_exact(holder, values):
        load(holder, values)
        for spin, value in zip(holder.spins, values):
            spin._exact = float(value)
            spin.setToolTip(f"{spin.accessibleName()} = {spin._exact}")

    def axis_caption(page, custom):
        row = page._axisButtons["X"].parentWidget()
        label = page._repeatsForm.labelForField(row)
        if label:
            label.setText(page.tr("Custom axis") if custom else page.tr("Axis"))

    def normal_error(page, invalid):
        page._su2_repeat_error = invalid
        for spin in page._mirrorNormal.spins:
            setOwnStyle(spin, "border: 2px solid #d32f2f;" if invalid else "")
            spin.setToolTip("Normal needs a nonzero direction." if invalid
                            else f"{spin.accessibleName()} = {getattr(spin, '_exact', spin.value())}")

    @wraps(sync)
    def refresh(page):
        sync(page)
        graphic = getattr(page._quietView(), "_graphic", None)
        if graphic is None:
            return
        axis = st.P.getFloats(graphic.renderOptions, "repeats.axis", (0, 0, 1))
        custom = tuple(axis) not in st.AXIS_VECTORS.values()
        axis_caption(page, custom)
        if custom:
            group = page._axisButtons["X"].group()
            group.setExclusive(False)
            for button in page._axisButtons.values():
                button.setChecked(False)
            group.setExclusive(True)
        normal_error(page, False)

    def write(page):
        page._updateToolVisibility()
        view = page._quietView()
        if page._syncing or getattr(view, "_graphic", None) is None:
            return
        settings = dict(mirror=page._mirror.isChecked(),
                        origin=[getattr(s, "_exact", s.value()) for s in page._mirrorOrigin.spins],
                        normal=[getattr(s, "_exact", s.value()) for s in page._mirrorNormal.spins],
                        copies=page._copies.value() if page._periodic.isChecked() else 0,
                        angle=page._angle.value())
        normal_error(page, not any(settings["normal"]))
        if page._su2_repeat_error:
            if settings["mirror"]:
                return
            # Keep the zero-normal draft in the original boxes while mirror is off.
            settings.pop("normal")
        for key, button in page._axisButtons.items():
            if button.isChecked():
                settings["axis"] = list(st.AXIS_VECTORS[key])
                axis_caption(page, False)
                break
        _apply(view, settings)


    vector._su2_repeat = True
    ScenesPage._vector = vector
    ScenesPage._setVector = staticmethod(load_exact)
    ScenesPage.syncTools = refresh
    ScenesPage._writeRepeats = write
