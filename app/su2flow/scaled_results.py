"""How a field of a scaled run is shown: one answer (unit, factor, note) for the legend, probe, plots and reports.

A run that SU2 solved in scaled numbers is shown in real units. The project switch shows the stored numbers
instead. Nothing stored is changed: the caller multiplies what it shows by ``factor``. Never import Qt here.
"""
from dataclasses import dataclass

from . import run_references, run_units
from .run_units import SCALED, RunCase, Unknown

SWITCH = "/referenceValues/showScaledResults"
TEXT = "Show scaled results as stored"
TIP = ("The solver can solve in scaled numbers. SU2Flow then shows results in real units. "
       "Tick this to see the stored numbers. It changes only how results are shown, never the case.")
UNKNOWN = "The run does not state the reference value, so the stored number is shown."


@dataclass(frozen=True)
class Shown:
    unit: str = ""
    factor: float = 1.0     # shown value = stored value x factor
    note: str = ""
    scale: float | None = None      # real value per stored value, also while the stored numbers are shown
    stored: str = ""        # what the stored number is, for boxes that hold stored numbers


class _Real(RunCase):
    """The same run without its scaling, to ask for the unit of the real value."""

    def get(self, key, scope=None):
        class Mode:
            value = "DIMENSIONAL"
        return Mode if key in ("REF_DIMENSIONALIZATION", "INC_NONDIM") else super().get(key, scope)


def real_case(run):
    return _Real(run.case.source, run.case.scope)


def raw():
    """The project switch. False when it is not set or no project is open."""
    try:
        from su2flow_ui.coredb import coredb
        db = coredb.CoreDB()
        return bool(db.exists(SWITCH)) and str(db.getValue(SWITCH)).lower() == "true"
    except Exception:  # no project
        return False


def set_raw(value):
    """Write the switch. An older project does not have it yet."""
    from su2flow_ui.coredb import coredb
    db = coredb.CoreDB()
    if db.exists(SWITCH):
        db.setValue(SWITCH, "true" if value else "false")
    elif value:
        db.addElementFromString(SWITCH.rpartition("/")[0],
                                f'<showScaledResults xmlns="{coredb.nsmap[""]}">true</showScaledResults>')


def dimension(window):
    try:
        return max(zone.ndime for zone in window.su2_geometry[1].zones)
    except (AttributeError, IndexError, TypeError, ValueError):
        return 3


def reason_of(run):
    key = run_units.mode_key(str(run.case.value("SOLVER")))
    return f"The run used scaled numbers ({key}={run.case.value(key)})."


def answer(run, ndim, unit):
    """The same for a unit that is already known, for example of a flow through a surface."""
    factor, why = run_references.factor(run, ndim, unit), reason_of(run)
    if factor is None:
        return Shown("scaled", 1.0, f"{why} {UNKNOWN}", None, "scaled")
    stored = f"scaled, 1 = {factor:.6g} {unit}"
    if raw():
        return Shown(stored, 1.0, f"{why} The stored numbers are shown: 1 = {factor:.6g} {unit}.", factor, stored)
    return Shown(unit, factor, f"{why} Shown in real units: 1 = {factor:.6g} {unit}.", factor, stored)


def of_run(run, ndim, name):
    """Shown for one field of a scaled run. ``Unknown`` when SU2 gives the field no unit."""
    return answer(run, ndim, run_units.field_unit(real_case(run), name))


def shown(window, name, region=None):
    unit, reason = run_units.unit_of(window, name, region)
    if unit or not reason.startswith("Nondimensional"):
        return Shown(unit, 1.0, reason, 1.0 if unit else None, unit)
    try:
        return of_run(run_units.run_of(window, region), dimension(window), name)
    except Unknown as exc:
        return Shown(note=str(exc))


def shared(window, name, region=""):
    """Where the zone may be unknown. Zones that need different factors give the stored numbers without a unit."""
    if region:
        return shown(window, name, region)
    unit, reason = run_units.shared_unit(window, name)
    if unit or not (reason.startswith("Nondimensional") or "do not share" in reason):
        return Shown(unit, 1.0, reason, 1.0 if unit else None, unit)
    found = {shown(window, name, zone) for zone in run_units.holding(window, name)} or {shown(window, name)}
    if len({(item.unit, round(item.factor, 12)) for item in found}) > 1:
        return Shown(note=reason if "do not share" in reason else "No unit: the zones of this result do not share one.")
    return found.pop()


def is_scaled(window, region=None):
    try:
        return run_units.system(run_units.run_of(window, region).case) == SCALED
    except Unknown:
        return False
