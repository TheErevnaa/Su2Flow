"""The start card, on screen before the large part of the program loads.

main.py calls begin() first. desktop.main() takes the same application and card. Only Qt, the theme
tokens and the drawing of the card are imported here, which takes about a quarter of a second.
"""
TITLE = 'SU2Flow'
card = None


def application(argv):
    """The QApplication, made once, with the settings that must come before it."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from . import app_identity
    if QApplication.instance() is not None:
        return QApplication.instance()
    app_identity.set_taskbar_identity()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qt = QApplication(argv)
    qt.setQuitOnLastWindowClosed(False)
    qt.setApplicationName('SU2Flow')
    return qt


def begin(argv):
    """Show the card. A failure here never stops the start."""
    global card
    qt = application(argv)
    try:
        from app_properties import flowAppProperties, release
        from su2flow_ui.view import splash
        qt.setWindowIcon(flowAppProperties.icon())
        card = splash.createSplash(qt, TITLE, 'Version '+release(), qt.windowIcon())
        step('Loading the program', .05)
    except Exception:
        import logging
        logging.getLogger(__name__).warning('Start card not shown', exc_info=True)
    return qt


def step(text, part=None):
    """The progress line of the card, and how much of the start is done (0 to 1)."""
    if card is not None:
        card.step(text, part)
