"""Exercise the installed shell without an external case, solver or shared settings."""
import asyncio
import json
from pathlib import Path

MESH = """NDIME= 2
NELEM= 1
9 0 1 2 3 0
NPOIN= 4
0 0 0
1 0 1
1 1 2
0 1 3
NMARK= 1
MARKER_TAG= farfield
MARKER_ELEMS= 4
3 0 1
3 1 2
3 2 3
3 3 0
"""


async def verify(window, home, root):
    import imageio
    import imageio_ffmpeg
    import pypdf
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from app_properties import flowAppProperties
    import su2_mesh
    from .desktop_api import start, stop
    from .verify_document import client
    from su2flow_ui.view.results.plots.plots_page import PlotEditor
    from su2flow_ui.services.results.results_service import ResultsService

    if not imageio_ffmpeg.get_ffmpeg_version():
        raise RuntimeError('FFmpeg could not report a version.')
    icon = root/'branding'/'SU2Flow.png'
    if (Path(flowAppProperties.iconResource) != icon or QImage(str(icon)).isNull()
            or QApplication.windowIcon().isNull() or window.windowIcon().isNull()):
        raise RuntimeError("SU2Flow application icon did not load.")
    from su2flow_ui.view.setup.general.general_page import GeneralPage
    from .desktop_general import FIRST_STEP
    general = window.findChild(GeneralPage)
    if general is None or general._execFailed or FIRST_STEP not in general._solverPreviewSummary.text():
        raise RuntimeError('Fresh project did not offer solver selection: ' +
                           (general._solverPreviewSummary.text() if general else 'missing General page'))
    if window.su2_document.session.case.is_set('SOLVER'):
        raise RuntimeError('Fresh project unexpectedly selected a solver.')
    case = home/'case.cfg'
    mesh = home/'square.su2'
    mesh.write_text(MESH, encoding='ascii')
    case.write_text('SOLVER= EULER\nMACH_NUMBER= 0.5\nMESH_FILENAME= square.su2\n'
                    'MARKER_FAR= ( farfield )\n', encoding='ascii')
    window.su2_document.open(case)
    if window.su2_document.session.case.get('SOLVER').value != 'EULER':
        raise RuntimeError('Opening a configuration did not set its solver.')
    await su2_mesh.load(window, mesh)
    await ResultsService.instance().refresh_context()
    send, call = client(start(window))
    try:
        if (await asyncio.to_thread(send,'GET','catalogue',None,False))[0] != 401:
            raise RuntimeError("Unauthenticated catalogue request was accepted.")
        catalogue = await call('GET','catalogue')
        checks = await call('POST','ops/mesh.check',{})
        if len(checks)!=1 or checks[0]['cells']!=1 or checks[0]['points']!=4:
            raise RuntimeError("Installed mesh check returned unexpected geometry.")
        if 'MACH_NUMBER' not in catalogue['fields'] or 'results.fft' not in catalogue['operations']:
            raise RuntimeError("Desktop API catalogue is incomplete.")
        if not window.navigateToMenu('MENU_RESULTS_PLOTS'):
            raise RuntimeError("Plots page unavailable.")
        for _ in range(100):
            await asyncio.sleep(.1)
            page = next((w for w in window.findChildren(PlotEditor) if w.isVisibleTo(window)), None)
            if page:
                break
        if not page or len(page.su2_coordinates['p1'].fields) != 3:
            raise RuntimeError("Results plot controls did not load.")
        view = window.renderingView().view().renderer().GetRenderWindow()
        view.Render()
        if min(view.GetSize()) <= 0:
            raise RuntimeError("Viewport did not initialize.")
        print(json.dumps(dict(application=QApplication.applicationName(),
            fields=len(catalogue['fields']),operations=len(catalogue['operations']),
            points=checks[0]['points'],cells=checks[0]['cells'],viewport=view.GetSize(),
            plots=True,solver_run=False,blank_project=True,
            imageio=imageio.__version__,pypdf=pypdf.__version__)),flush=True)
    finally:
        stop(window)
