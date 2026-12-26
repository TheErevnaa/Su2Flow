"""Every field of the loaded SU2 result, for the original graphics field lists.

The lists come from the arrays of the loaded result: point values, cell values and
vectors. An array keeps its SU2 name. The arrays in ``CLASSIC`` keep the field object
that saved graphics already use. Without a result the lists hold these fields only.
"""
from functools import wraps
import re
import sys

from . import vortex
from .prepared_volume import SAME

#: name of the drawn array -> SU2 array it is made from
SOURCE = {"U": "Velocity", "p": "Pressure", "Q": "Q_Criterion", **SAME}
DRAWN = {array: name for name, array in SOURCE.items()}
HIDDEN = {"PointID", "SU2_Point_ID", "Normals"}     # row numbers and geometry, no solution
_SPECIES = re.compile(r"(Species|Density|Mass_Fraction|MassFrac)_\d+$")


def _classic():
    from su2flow_ui.base import field as f
    return {"Velocity": f.VELOCITY, "Pressure": f.PRESSURE, "Temperature": f.TEMPERATURE,
            "Density": f.DENSITY, "Mach": f.MACH_NUMBER, "Y_Plus": f.WALL_Y_PLUS,
            "Turb_Kin_Energy": f.TURBULENT_KINETIC_ENERGY, "Omega": f.SPECIFIC_DISSIPATION_RATE,
            "Q_Criterion": f.Q}


def window():
    import su2_results
    from su2flow_ui.app import app
    return app.window if su2_results.active(app.window) else None


def loaded(w):
    return getattr(w, "su2_solution", None) is not None


def grids(w, region=""):
    """Volumes of the frame on screen. An unknown or empty region means every zone."""
    blocks = getattr(w, "su2_blocks", None) or {}
    names = [region] if region and region in blocks else list(blocks)
    return [blocks[name]["internalMesh"].dataSet for name in names]


def _arrays(data, planar):
    from .result_expressions import is_expression
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)        # None for text
        name = array.GetName() if array is not None else None
        if (not name or name in HIDDEN or name.startswith("vtk") or is_expression(array)
                or not (array.GetNumberOfComponents() in (1, 3) or planar(array))):
            continue
        yield name, array.GetNumberOfComponents() > 1


def arrays(meshes):
    """name -> (vector, 'point' or 'cell'), in file order. Point values come first."""
    from .surface_fields import planar
    found = {}
    for place in ("point", "cell"):
        for mesh in meshes:
            data = mesh.GetPointData() if place == "point" else mesh.GetCellData()
            for name, vector in _arrays(data, planar):
                found.setdefault(name, (vector, place))
    return found


def _quality():
    from su2flow_ui.case_io.solver_field import MESH_QUALITY_FIELDS
    return {field.fileName: field for field in MESH_QUALITY_FIELDS}


def field_for(name, vector, place="point"):
    """The field object of one SU2 array."""
    from su2flow_ui.base.constants import FieldType
    from .surface_fields import PointField
    if place == "cell" and not vector and name in _quality():
        return _quality()[name]
    known = _classic().get(name)
    if known is not None and place == "point" and vector == (known.type == FieldType.VECTOR):
        return known
    return PointField(name, FieldType.VECTOR if vector else FieldType.SCALAR)


def computed(w):
    """The vortex measures that the loaded dimension allows, made from Velocity when they are drawn."""
    from su2flow_ui.base.constants import FieldCategory
    from su2flow_ui.base.field import getFieldInstance
    from .desktop_volume import dimension
    kept = vortex.allowed(dimension(w))
    return [getFieldInstance(FieldCategory.COLLATERAL.value, code)
            for code, name in vortex.ARRAYS.items() if name in kept]


def flowing(meshes):
    """A mesh with the Velocity of a flow. The structural solver writes one too, beside the stress."""
    from .graphic_vectors import has_velocity
    return any("Von_Mises_Stress" not in found and has_velocity(found)
               for found in (arrays([mesh]) for mesh in meshes))


def _made_velocity():
    """The Velocity field, listed by where it comes from. Saved graphics keep the same field."""
    from su2flow_ui.base.field import VELOCITY
    from .graphic_vectors import MADE_LABEL

    class MadeVelocity(type(VELOCITY)):
        text = property(lambda self: MADE_LABEL)

    return MadeVelocity(VELOCITY.codeName, VELOCITY.type)


def fields(w, region="", coordinate=False):
    """The fields a graphic can show. Their arrays keep the SU2 names; the lists show words."""
    from su2flow_ui.base.field import COORDINATE, Q, VELOCITY
    if not loaded(w):
        out = list(_classic().values()) + [f for name, f in _quality().items() if name in _made(w)]
    else:
        found = arrays(grids(w, region))
        out = [field_for(name, *kind) for name, kind in found.items()]
        if VELOCITY not in out and "Velocity_x" in found and "Velocity_y" in found:
            out.append(VELOCITY)
        elif VELOCITY not in out:
            from .graphic_vectors import has_velocity
            if has_velocity(found):
                out.append(_made_velocity())        # computed from Momentum and Density
        flow = VELOCITY in out and flowing(grids(w, region))     # vortices mean nothing for a solid
        if Q not in out and flow:
            out.append(Q)       # computed from Velocity when it is drawn
        more = computed(w) if flow else []
        first = [out[out.index(f)] for f in _classic().values() if f in out] + more
        out = first + [f for f in out if f not in first]
    return out + ([COORDINATE] if coordinate else [])


def _made(w):
    from .desktop_quality_fields import names
    try:
        return names(w)
    except ValueError:      # quality fields exist for one zone only
        return []


def missing(w, field, region=""):
    """Why ``field`` cannot be drawn from the loaded result, else ''."""
    from su2flow_ui.base.field import COORDINATE, ExpressionField
    if field is None or field == COORDINATE or isinstance(field, ExpressionField) or not loaded(w):
        return ""       # an expression has its own check
    if field in fields(w, region):
        return ""
    from .pressure_level import FIELD, why
    if getattr(field, 'name', field.text) == FIELD and why(w, region):
        return why(w, region)
    from .run_volumes import left_out
    names, note = left_out(w, region)
    if getattr(field, 'name', field.text) in names:
        return note
    where = f" in {region}" if region and region in (getattr(w, "su2_blocks", None) or {}) else ""
    from su2flow_ui.base.field import VELOCITY
    if field == VELOCITY:
        from .graphic_vectors import MISSING
        return MISSING
    return (f"{field.text} is not in the loaded result{where}. Load a result that has it, "
            "or choose another field.")


def drawn(name):
    """The array a graphic reads for an SU2 output name. Names in use before stay valid."""
    return DRAWN.get(name, name)


def cell_fields(reading=None):
    """SU2 arrays whose cell means a stored graphic, or the one being read, may show."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from .surface_fields import PointField
    try:
        used = [g.field for g in GraphicsDB().getVisualReports().values()]
    except Exception:       # no project
        used = []
    return tuple(sorted({f.name for f in [*used, reading] if isinstance(f, PointField)}))


# ---------------------------------------------------------------------- install
def _lists():
    from su2flow_ui.base.graphic import graphic_fields
    from su2flow_ui.view.results.graphics import field_picker, graphic_dialog
    offered, group, by_region = graphic_fields.graphicFields, field_picker.groupOf, graphic_dialog.regionFields

    def _all(w, region, coordinate, expressions):
        return fields(w, region, coordinate) + (graphic_fields.expressionFields() if expressions else [])

    @wraps(offered)
    def graphic_list(includeCoordinate=True, includeExpressions=True, available=None):
        w = window()
        if w is None:
            return offered(includeCoordinate, includeExpressions, available)
        return _all(w, "", includeCoordinate, includeExpressions)

    @wraps(by_region)
    def region_list(region):
        w = window()
        return by_region(region) if w is None else _all(w, region or "", True, True)

    @wraps(group)
    def group_of(field):
        name = getattr(field, "name", "")
        return "specie" if isinstance(name, str) and _SPECIES.match(name) else group(field)

    graphic_fields.graphicFields = graphic_dialog._graphicFields = graphic_list
    graphic_dialog.regionFields = region_list
    field_picker.groupOf = group_of


def _records():
    """A saved graphic opens with the field it was made with, whatever is loaded."""
    from su2flow_ui.base import field as base
    from .surface_fields import _decode
    restore = base.getFieldInstance

    @wraps(restore)
    def from_record(category, code):
        return _decode(category, code) or restore(category, code)
    base.getFieldInstance = from_record
    for name, module in list(sys.modules.items()):      # modules that bound the name at import
        if name.startswith("su2flow_ui.") and vars(module).get("getFieldInstance") is restore:
            module.getFieldInstance = from_record


def _keep(combo, field, tip):
    """Select ``field``. One the loaded result does not have is added and marked."""
    for i in range(combo.count()):
        if combo.itemData(i) == field:
            combo.setCurrentIndex(i)
            return
    from PySide6.QtCore import Qt
    combo.addItem(combo.tr("{0} (not in this result)").format(field.text), field)
    combo.setItemData(combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
    combo.setCurrentIndex(combo.count() - 1)


def _dialog():
    from su2flow_ui.base.constants import FieldType
    from su2flow_ui.base.graphic.graphic_kind import kindOf
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.view.results.graphics import field_picker, graphic_dialog as base
    Dialog = base.GraphicDialog
    from . import desktop_volume
    start, valid, build = Dialog.__init__, Dialog._valid, Dialog._build

    @wraps(start)
    def init(dialog, parent, graphic, times):
        start(dialog, parent, graphic, times)
        w = window()
        if w is None:
            return
        combo, region = dialog._ui.field, getattr(graphic, "region", "") or ""
        if graphic.uuid in GraphicsDB().getVisualReports():
            _keep(combo, graphic.field, missing(w, graphic.field, region))
            if graphic.vectorField is not None and kindOf(graphic) in ("vectors", "pathlines"):
                _keep(dialog._ui.vectorField, graphic.vectorField, missing(w, graphic.vectorField, region))
        elif combo.currentData() is None:       # a new graphic starts with a field of this result
            combo.setCurrentIndex(field_picker.firstField(combo))
        current = combo.currentData()
        dialog._ui.fieldComponent.setEnabled(current is not None and current.type == FieldType.VECTOR)

    @wraps(valid)
    async def checked(dialog):
        w = window()
        if w is not None:
            chosen, graphic = [dialog._ui.field.currentData()], dialog._graphic
            if kindOf(graphic) in ("vectors", "pathlines"):
                chosen.append(dialog._ui.vectorField.currentData())
            for field in chosen:
                problem = missing(w, field, getattr(graphic, "region", "") or "")
                if problem:
                    await base.AsyncMessageBox().critical(dialog, dialog.tr("Field"), problem)
                    return False
        return await valid(dialog)

    @wraps(build)
    async def built(dialog, field, *args, **kwargs):
        token = desktop_volume.READING.set(field)
        try:
            return await build(dialog, field, *args, **kwargs)
        finally:
            desktop_volume.READING.reset(token)
    Dialog.__init__, Dialog._valid, Dialog._build = init, checked, built


def _reading():
    """Cell means for the shown field, and a message when the result does not have it."""
    from su2flow_ui.base.graphic import graphic as g
    from su2flow_ui.view.results.graphics import graphic_dialog, results_notice
    from su2flow_ui.volume_ops import _case_volume
    from . import desktop_volume
    read, block_at = g.readGraphicMesh, _case_volume.caseTimeBlock

    @wraps(block_at)
    async def block(*args, **kwargs):
        made = await block_at(*args, **kwargs)
        return made if window() is None else await desktop_volume.cell_values(made)

    @wraps(read)
    async def mesh(graphic, time=None, scaffolds=None):
        w = window()
        if w is None:
            return await read(graphic, time, scaffolds)
        field = desktop_volume.READING.get() or graphic.field     # the editor reads for its choice
        problem = missing(w, field, getattr(graphic, "region", "") or "")
        if problem:
            results_notice.tellOnce(f"{graphic.name}: {problem}")
        name = vortex.ARRAYS.get(getattr(field, "codeName", ""))
        if name and not problem:
            await desktop_volume.require(w, graphic.time if time is None else time, name)
        token = desktop_volume.READING.set(field)
        try:
            await desktop_volume.serve_cells(w)
            return await read(graphic, time, scaffolds)
        finally:
            desktop_volume.READING.reset(token)

    _case_volume.caseTimeBlock = block
    g.readGraphicMesh = mesh
    if getattr(graphic_dialog, "readGraphicMesh", None) is read:
        graphic_dialog.readGraphicMesh = mesh


def _legend():
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from su2flow_ui.view.results.graphics import display_control, field_picker, vector_colour
    Control = display_control.DisplayControl
    title = Control._legendFieldTitle

    @wraps(title)
    def named(control, solver_name):
        w = window()
        for field in fields(w) if w is not None else ():
            if getSolverFieldName(field) == solver_name:
                unit = field_picker.defaultUnitOf(control._graphic.time)(field)
                return vector_colour.titleWithAutoUnit(field.text, field.text, unit)
        return title(control, solver_name)
    Control._legendFieldTitle = named


def _api():
    """The graphics API takes the SU2 output name, for example Mach or Y_Plus."""
    from su2flow_ui.services.results_api import graphics
    model = graphics._model_field

    @wraps(model)
    def by_name(ref, path):
        w = window()
        if w is None or ref.source == "expression":
            return model(ref, path)
        known = {name: field for field, name, _ in graphics._available_fields()}
        found = known.get(drawn(ref.name))
        if found is None:
            from .pressure_level import FIELD, why
            reason = why(w) if ref.name == FIELD else ""
            raise graphics.FieldUnavailableError(
                reason or f"{ref.name} is not in the loaded result.", field=ref.name, source=ref.source, path=path,
                available=sorted(SOURCE.get(name, name) for name in known if name != "coord"))
        return found
    graphics._model_field = by_name


def _probe():
    """Probe texts and value tables name the SU2 arrays. A copy made for drawing is not listed twice."""
    from dataclasses import replace
    from su2flow_ui.view.results.graphics import interactor_styles, viewport_dialogs
    fill, text = viewport_dialogs._fillTable, interactor_styles.ProbeResult.text

    @wraps(fill)
    def table(widget, rows):
        kept = {}
        for row in rows if window() is not None else ():
            if row.name in HIDDEN or row.name == "coord":       # not in the file; the header has the place
                continue
            row = replace(row, name=SOURCE.get(row.name, row.name))
            kept.setdefault((row.name, row.where), row)
        return fill(widget, list(kept.values()) or rows)

    @wraps(text)
    def label(result):
        if window() is not None:
            result = replace(result, arrayName=SOURCE.get(result.arrayName, result.arrayName))
        return text(result)
    viewport_dialogs._fillTable, interactor_styles.ProbeResult.text = table, label


def install():
    from su2flow_ui.base.graphic import graphic_fields
    if getattr(graphic_fields, "_su2_result_fields", False):
        return
    graphic_fields._su2_result_fields = True
    _records()
    _lists()
    _dialog()
    _reading()
    _legend()
    _probe()
    _api()
