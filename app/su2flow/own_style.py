"""Take a widget's own style sheet away so that the change shows."""


def setOwnStyle(widget, css: str) -> None:
    """``widget.setStyleSheet(css)`` that also works for an empty ``css``.

    When a panel around the widget has a style sheet of its own, as the docked
    pages have, Qt only drops the text of the sheet: a red frame stays on
    screen after the entry was corrected. Polishing the widget again removes it.
    """
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QWidget
    had = bool(widget.styleSheet()) if isinstance(widget, QWidget) else False
    widget.setStyleSheet(css)
    if css or not had:
        return
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    QApplication.sendEvent(widget, QEvent(QEvent.Type.StyleChange))
    widget.update()
