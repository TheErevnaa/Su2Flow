"""Route the original Times / Region selector to SU2's immutable frame blocks."""
from PySide6.QtCore import QSignalBlocker
import qasync
from su2flow_ui.app import app
from su2flow_ui.services.results_api.plots import REGION_KINDS
import su2_results
from .desktop_spatial import ready, grid, quantities, _dimension


def install_regions(pp, editor):
    cls = pp.PlotEditor
    case_regions = editor._caseRegions
    install = editor._installRegionRow
    refresh = cls.refreshFieldOptions
    load = cls.loadDefinition
    layout = editor._layout()
    scan_original = pp.WallTab._scanPatches.__wrapped__

    def markers(tab, selected):
        block = app.window.su2_blocks.get(selected)
        names = list(block['boundary']) if block is not None else []
        box = tab._patch
        text = box.currentText()
        with QSignalBlocker(box), QSignalBlocker(box.lineEdit()):
            box.clear()
            box.addItems(names)
            box.setCurrentIndex(box.findText(text))
            box.setEditText(text)
        return names

    @qasync.asyncSlot()
    async def scan(tab):
        if not ready(app.window):
            return await scan_original(tab)
        selected = getattr(tab, 'scanRegion', str)() or su2_results.region(app.window)
        names = markers(tab, selected)
        note = '' if names else tab.tr('No boundaries found in this zone.')
        getattr(tab, 'onScanned', tab._patch.lineEdit().setPlaceholderText)(note)

    def regions():
        if ready(app.window):
            blocks = app.window.su2_blocks
            return list(blocks) if len(blocks) > 1 else []
        return case_regions()

    def update(ed):
        window = app.window
        if not ready(window):
            return
        region = editor._currentRegion(ed)
        selected = region or su2_results.region(window)
        previous = getattr(ed, '_su2_plot_zone', None)
        uid = str(ed._uuid)
        ed._su2_plot_zone = (uid, selected)
        if previous and previous != (uid, selected) and ed.kind() in REGION_KINDS:
            ed._lastFrame = None
            ed.tab(ed.kind())._data = None
            layout.hideLarge(ed)
            ed._preview.setText(ed.tr('Press Plot to draw the plot here.'))
            if previous[0] == uid:
                editor._FRAME_CACHE.pop(uid, None)
        options = []
        if selected in window.su2_blocks:
            options = quantities(grid(window, region=selected))
            dim = _dimension(window, selected)
            ed._weight.setItemText(ed._weight.findData('vol'), 'Cell area' if dim == 2 else 'Cell volume')
            ed._weight.setToolTip('SU2 cell values use the arithmetic mean of the vertex values.')
        loading = ed._loading
        ed._loading = True
        try:
            markers(ed.tab('wall'), selected)
            ed._series.setOptions(options)
            ed._scatter.setOptions(options)
        finally:
            ed._loading = loading

    def row(ed):
        install(ed)
        ed._regionCombo.currentIndexChanged.connect(lambda *_: update(ed))

    def fields(ed):
        if not ready(app.window):
            return refresh(ed)
        editor._refreshRegions(ed)
        ed._regionCombo.setItemText(0, ed.tr('Follow viewport'))
        update(ed)
        if ed._uuid is None and not ed._loading:
            # The result may load after the page. Stored plots keep every value.
            layout.fillDefaults(ed)

    def restore(ed, definition):
        load(ed, definition)
        if ready(app.window):
            fields(ed)

    editor._caseRegions = regions
    editor._installRegionRow = row
    pp.WallTab._scanPatches = scan
    cls.refreshFieldOptions = fields
    cls.loadDefinition = restore
