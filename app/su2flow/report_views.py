"""Draw the ticked SU2 field images for the case report as the Images page does.

FoamFlow 1.1.7 draws each ticked graphic when the report is built, with a camera
reset that fits everything on screen. For an SU2 field that is the far field, so
the camera of the view is kept instead.
"""
from dataclasses import replace
from functools import wraps


def install():
    from su2flow_ui.view.results.reports import case_report_views as views
    draw = views.drawViews
    if getattr(draw, 'su2_camera', False):
        return

    @wraps(draw)
    async def drawn(provider, items, folder, progress=None, exportFn=None):
        from su2flow_ui.app import app
        from su2flow_ui.base.render import image_export
        from .desktop_images import centred
        export = exportFn or image_export.export

        def capture(spec, source):
            if not hasattr(provider, '_su2_before'):
                return export(spec, source)
            with centred(app.window):
                return export(replace(spec, asSeen=True), source)
        return await draw(provider, items, folder, progress, capture)

    drawn.su2_camera = True
    views.drawViews = drawn
