"""Fit unabridged Results tabs within the existing Graphic Editor."""

from PySide6.QtCore import QEvent, QObject, QTimer


class _TabSpacing(QObject):
    # Horizontal padding in classic/resources/theme/base.qss.tmpl.
    _NORMAL = 12
    _MINIMUM = 2

    def __init__(self, tabs):
        super().__init__(tabs)
        self.tabs = tabs
        self.bar = tabs.tabBar()
        self.padding = self._NORMAL
        self.original = self.bar.styleSheet()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.fit)
        self.tabs.installEventFilter(self)
        self.bar.installEventFilter(self)

    def eventFilter(self, obj, event):
        if (
            event.type()
            in (
                QEvent.Resize,
                QEvent.Show,
                QEvent.LayoutRequest,
                QEvent.StyleChange,
                QEvent.FontChange,
                QEvent.LanguageChange,
            )
            and not self.timer.isActive()
        ):
            self.timer.start(0)
        return False

    def fit(self):
        count = self.bar.count()
        if not count or not self.tabs.isVisible():
            return
        sides = count * 2
        available = self.tabs.contentsRect().width()
        # sizeHint includes the current padding even when the tab bar scrolls.
        spare = available - self.bar.sizeHint().width()
        padding = min(self._NORMAL, max(self._MINIMUM, self.padding + spare // sides))
        # At exactly 1 px overflow Qt 6.9 positions the last tab underneath
        # its arrows. Keep the native scroll range outside that boundary.
        if spare + sides * (self.padding - self._MINIMUM) == -1:
            padding = self._MINIMUM + 1
        if padding == self.padding:
            return
        self.padding = padding
        style = self.original
        if padding < self._NORMAL:
            style += (
                f"\nQTabBar::tab {{ padding-left: {padding}px; "
                f"padding-right: {padding}px; }}"
            )
        self.bar.setStyleSheet(style)


def bind(editor):
    tabs = editor._tabs
    if not hasattr(tabs, "su2_spacing"):
        tabs.su2_spacing = _TabSpacing(tabs)
    tabs.su2_spacing.timer.start(0)
