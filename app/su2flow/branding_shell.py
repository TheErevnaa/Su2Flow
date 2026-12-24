"""Retain the classic About dialog while using the SU2Flow client identity."""

from functools import wraps
from html import escape


def install_graphics_messages():
    from su2flow_ui.base.render import gl_check

    def branded(original):
        @wraps(original)
        def message(info):
            # Retain the diagnosis, including version and probe stage.
            diagnosis = original(info).partition("\n\n")[0]
            if not diagnosis:
                return ""
            return (diagnosis + "\n\n"
                    "Check the graphics driver and the display connection. "
                    "In a remote session or virtual machine, check that 3D acceleration is available. "
                    "On Linux, use an active graphical display with OpenGL support.")

        message._su2flow_identity = True
        return message

    for cls in (gl_check.GLInfo, gl_check.GateResult):
        if not getattr(cls.userMessage, "_su2flow_identity", False):
            cls.userMessage = branded(cls.userMessage)


def install():
    install_graphics_messages()
    from app_properties import flowAppProperties, release
    from su2flow_ui.view.main_window.main_window import MainWindow
    from su2flow_ui.view.main_window.menu.help.about_dialog import AboutDialog

    original = AboutDialog.__init__
    if getattr(original, "_su2flow_identity", False):
        return

    def show_logo(dialog):
        # Both theme callbacks must keep the colors of the approved application icon.
        dialog._ui.logo.setPixmap(dialog._logoSource)

    @wraps(original)
    def about(dialog, parent):
        original(dialog, parent)
        dialog.setWindowTitle("About SU2Flow")
        description = dialog._ui.description
        # The first paragraph carries the reference product's version. Keep the
        # original developer, attribution and trademark paragraphs verbatim.
        first, end, credits = description.text().partition("</p>")
        if not end or "<font" not in first:
            credits = description.text()
        description.setText(
            f'<p><b><font size="4">SU2Flow {escape(release())}</font></b></p>'
            '<p>Solver target · SU2 8.6.0</p>' + credits
        )
        dialog.adjustSize()

    about._su2flow_identity = True
    AboutDialog._tintLogo = show_logo
    AboutDialog.__init__ = about
    MainWindow._codeBuildStamp = staticmethod(lambda: flowAppProperties.version)
