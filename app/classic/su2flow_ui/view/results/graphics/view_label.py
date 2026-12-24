"""The small readouts laid over the 3D view. They take their colours again when the theme changes."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from su2flow_ui.view.theming import themeManager


class ViewLabel(QLabel):
    def __init__(self, parent, name, text, box):
        super().__init__(parent)
        self._text, self._box = text, box
        self.setObjectName(name)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._restyle()
        themeManager.themeChanged.connect(self._restyle)   # bound: dies with the label
        self.hide()

    def _restyle(self, *_):
        from su2flow_ui.view.results.graphics.interactor_styles import _chromeColor
        self.setStyleSheet('QLabel#%s{font-family:Consolas,monospace;%sbackground:%s;border:1px solid %s;color:%s;}' % (
            self.objectName().replace('.', '\\.'), self._box, _chromeColor('bg.elevated', 'palette(window)'),
            _chromeColor('border', 'palette(mid)'), _chromeColor(self._text, 'palette(window-text)')))
