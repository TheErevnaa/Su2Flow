"""Length labels of the Results forms: metres, or with SYSTEM_MEASUREMENTS= US feet and inches.

The mesh of a US case is in inches. SU2_CFD divides it by 12 and writes its results in feet (mesh_scale).
The boxes hold the coordinates on the canvas, which are inches until a result is loaded, so only the label changes.
"""
from functools import wraps
import importlib
import re

FORMS = {
    'reports.point_report_dialog': 'PointReportDialog', 'reports.force_report_dialog': 'ForceReportDialog',
    'reports.surface_report_dialog': 'SurfaceReportDialog', 'reports.volume_report_dialog': 'VolumeReportDialog',
    'scaffolds.disk_scaffold_dialog': 'DiskScaffoldDialog', 'scaffolds.line_scaffold_dialog': 'LineScaffoldDialog',
    'scaffolds.parallelogram_dialog': 'ParallelogramDialog', 'scaffolds.plane_scaffold_dialog': 'PlaneScaffoldDialog',
    'scaffolds.point_scaffold_dialog': 'PointScaffoldDialog', 'scaffolds.region_scaffold_dialog': 'RegionScaffoldDialog',
    'scaffolds.sphere_scaffold_dialog': 'SphereScaffoldDialog', 'plots.plots_page': 'PlotEditor',
    'workspace.surface_editor': 'SurfaceEditor',
}
LENGTH = re.compile(r'([(\[])(?:m|ft|in)([)\]])')
WORDS = dict(ft=('feet', 'foot'), **{'in': ('inches', 'inch')})


def us_lengths(window):
    """The run that wrote the result decides. Before a result is loaded the open case does."""
    from .run_units import Unknown, run_of
    try:
        case = run_of(window).case
    except Unknown:
        case = getattr(getattr(getattr(window, 'su2_document', None), 'session', None), 'case', None)
    return case is not None and case.get('SYSTEM_MEASUREMENTS').value == 'US'


def unit(window):
    """m, ft or in: the unit of the coordinates on the canvas."""
    if not us_lengths(window):
        return 'm'
    from .mesh_scale import shown_in_feet
    return 'in' if getattr(window, 'su2_geometry', None) and not shown_in_feet(window) else 'ft'


def text(value, length):
    return LENGTH.sub(rf'\g<1>{length}\g<2>', value)


def relabel(widget, length):
    """Set the length unit in every label, group title and list entry below ``widget``."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QGroupBox, QLabel, QLineEdit

    def change(read, write):
        old = read()
        new = text(old, length) if old else old
        if new != old:
            write(new)

    for item in widget.findChildren(QLabel):
        change(item.text, item.setText)
    for item in widget.findChildren(QGroupBox):
        change(item.title, item.setTitle)
    for item in widget.findChildren(QLineEdit):
        change(item.accessibleName, item.setAccessibleName)
        change(item.placeholderText, item.setPlaceholderText)
        change(item.toolTip, item.setToolTip)
    for item in widget.findChildren(QComboBox):
        for i in range(item.count()):
            change(lambda i=i: item.itemText(i), lambda new, i=i: item.setItemData(i, new, Qt.ItemDataRole.DisplayRole))


def _window():
    import su2_results
    from su2flow_ui.app import app
    return app.window if su2_results.active(app.window) else None


def _follow(cls):
    shown = cls.showEvent
    if getattr(shown, 'su2_lengths', False):
        return

    @wraps(shown)
    def show(self, event):
        shown(self, event)
        window = _window()
        if window is not None:
            relabel(self, unit(window))

    show.su2_lengths = True
    cls.showEvent = show


_us_section = ['']      # the unit last picked for lengths in feet or inches, beside the panel's own memory for metres


def _section(module):
    """The section panel keeps mesh coordinates and shows them in a chosen unit.

    With US units the stored numbers are feet or inches, so every shown unit is scaled from these."""
    panel, units = module.SectionPanel, module.LENGTH_UNITS
    if getattr(panel.__init__, 'su2_lengths', False):
        return
    start, choose, pick = panel.__init__, panel.setLengthUnit, panel._onUnitPicked

    @wraps(start)
    def init(self, *args, **kwargs):
        self._su2_base = None
        start(self, *args, **kwargs)
        window = _window()
        base = unit(window) if window is not None else 'm'
        if base != 'm':
            self._su2_base = base
            self._unitBox.setToolTip(self._unitBox.toolTip().replace('saved in meters', 'saved in '+WORDS[base][0]))
            self.setLengthUnit(_us_section[0] or base)

    @wraps(choose)
    def set_unit(self, name):
        choose(self, name)
        if self._su2_base:
            self._scale = units[name] / units[self._su2_base]
            self._refresh()

    @wraps(pick)
    def picked(self, index):
        if not self._su2_base:
            return pick(self, index)
        name = self._unitBox.currentData()
        if name and name != self._unit:
            _us_section[0] = name
            self.setLengthUnit(name)

    init.su2_lengths = True
    panel.__init__, panel.setLengthUnit, panel._onUnitPicked = init, set_unit, picked


def install():
    from su2flow_ui.base.graphic import stream_scale
    from su2flow_ui.view.results.workspace import section_panel
    _section(section_panel)
    for module, name in FORMS.items():
        _follow(getattr(importlib.import_module('su2flow_ui.view.results.' + module), name))
    if getattr(stream_scale.stepLabel, 'su2_lengths', False):
        return
    for name in ('stepLabel', 'maxLengthLabel', 'widthLabel', 'widthTip'):
        original = getattr(stream_scale, name)

        def label(*args, _original=original, **kwargs):
            value, window = _original(*args, **kwargs), _window()
            length = 'm' if window is None else unit(window)
            if length == 'm':
                return value
            many, one = WORDS[length]
            return text(value, length).replace('metres', many).replace('metre', one)

        label.su2_lengths = True
        setattr(stream_scale, name, wraps(original)(label))
