"""The numbers a user typed on a graphic (colour range, contour levels, legend labels) are in one unit, marked in
the project: REAL (as shown) or STORED (the numbers SU2 stored). Older projects have another mark or none. Their
numbers were typed while the stored numbers were shown."""
from functools import wraps
import math

from . import contour_values, scaled_results

KEY = "units.rangeUnit"     # field_units.RANGE_UNIT_KEY
REAL, STORED = "real", "stored"


def _active():
    from .desktop_volume import _active as active
    return active()


def kind():
    return STORED if scaled_results.raw() else REAL


def mark_new(options):
    """A new graphic starts in the unit shown now."""
    if KEY not in options and _active() is not None:
        options[KEY] = kind()


def mark_saved(options):
    options.setdefault(KEY, STORED)
    return options


def _mark(graphic):
    return REAL if graphic.renderOptions.get(KEY) == REAL else STORED


def _factor(graphic, target, name=None):
    """What turns the typed numbers into ``target``. None while the run is not known."""
    if _mark(graphic) == target:
        return 1.0
    from su2flow_ui.base.units.field_units import _graphicFieldName
    scale = scaled_results.shown(_active(), name or _graphicFieldName(graphic), graphic.renderOptions.get("region")).scale
    return None if scale is None else scale if target == REAL else 1.0 / scale


def _lists(graphic, factor):
    """Contour levels, legend labels and the value in the middle of the colours."""
    try:
        if centre := float(graphic.renderOptions.get("colormap.center") or 0):
            graphic.renderOptions["colormap.center"] = f"{centre * factor:.10g}"
    except (TypeError, ValueError):
        pass
    places = [(graphic.renderOptions, "colormap.ticks", "ticks")]
    places += [(item.properties, "contour.levels", "explicit_levels")
               for item in (getattr(graphic, "displayItems", None) or {}).values()]
    for options, key, sort in places:
        try:
            values = contour_values.decode(sort, options.get(key))
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue        # malformed text stays for its editor to report
        if values:
            options[key] = contour_values.encode(sort, [float(f"{value * factor:.10g}") for value in values])


def convert(graphic, name=None):
    """Bring the typed numbers into the unit shown now. True when one changed."""
    if not isinstance(getattr(graphic, "renderOptions", None), dict):
        return False
    target = kind()
    if _mark(graphic) == target:
        return False
    factor = _factor(graphic, target, name)
    if factor is None:
        return False
    if factor != 1.0:
        try:
            low, high = float(graphic.customRangeMin) * factor, float(graphic.customRangeMax) * factor
            if (low or high) and math.isfinite(low) and math.isfinite(high):
                graphic.customRangeMin, graphic.customRangeMax = f"{low:.10g}", f"{high:.10g}"
        except (TypeError, ValueError):
            pass
        _lists(graphic, factor)
    graphic.renderOptions[KEY] = target
    return factor != 1.0


def install(units):
    """The four functions of field_units that know the unit of a typed range."""
    from su2flow_ui.base.graphic import graphics_db
    saved, shown, stamp, display = (units.convertSavedRange, units.shownRangeUnit, units.stampRangeUnit,
                                    units.graphicDisplay)
    if getattr(saved, "su2_ranges", False):
        return

    @wraps(saved)
    def converted(graphic, case=None, fieldName=None):
        return saved(graphic, case, fieldName) if _active() is None else convert(graphic, fieldName)

    @wraps(shown)
    def current(case=None):
        return shown(case) if _active() is None else kind()

    @wraps(stamp)
    def stamped(graphic, case=None):
        if _active() is None or not isinstance(getattr(graphic, "renderOptions", None), dict):
            return stamp(graphic, case)
        factor = _factor(graphic, kind())       # the range was just typed, the other numbers were not
        if factor not in (None, 1.0):
            _lists(graphic, factor)
        graphic.renderOptions[KEY] = kind()

    @wraps(display)
    def of_graphic(graphic, case=None):
        if _active() is not None:
            convert(graphic)
        return display(graphic, case)

    converted.su2_ranges = True
    units.convertSavedRange = graphics_db.convertSavedRange = converted
    units.shownRangeUnit, units.stampRangeUnit, units.graphicDisplay = current, stamped, of_graphic
