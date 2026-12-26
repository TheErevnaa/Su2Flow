"""SU2Flow entry point using the original FoamFlow 1.1.7 application, window and page factory.

Left out of the 1.1.7 start on purpose: the MPI and OpenFOAM environment checks (they
reach the OpenFOAM distribution), analytics, the OpenFOAM data server and the early
graphics-processor check (it writes a Windows user setting and can restart the program).
"""
import asyncio
import logging
import os
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE / 'vendor'))
sys.path.insert(2, str(HERE.parent))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QTimer
import qasync
from app_properties import flowAppProperties
from su2flow_ui.app import app
from su2flow_ui.app_plug_in import AppPlugIn
from su2flow_ui.base.graphic.color_scheme import initializePresetColorSchemes
from su2flow_ui.view.main_window.start_window import StartWindowApp
from su2flow_ui.view.theming import themeManager
from su2flow_core import vtk_threads

class SU2FlowApp(StartWindowApp):
    async def _reportAlreadyRunning(self):
        from su2flow import open_window
        if open_window.passed_on():     # that window opened while this start was under way
            app.quit()
            return
        await super()._reportAlreadyRunning()


def set_up_vtk():
    """As the 1.1.7 base: one core stays free, and the line probe filter needs a controller."""
    from vtkmodules.vtkCommonCore import vtkSMPTools
    from vtkmodules.vtkParallelCore import vtkDummyController,vtkMultiProcessController
    from su2flow_core.process import getAvailablePhysicalCores
    tools=vtkSMPTools()
    tools.Initialize(max(1,getAvailablePhysicalCores()-1))
    tools.SetBackend('STDThread')
    vtkMultiProcessController.SetGlobalController(vtkDummyController())


def main():
    if '--check-install' in sys.argv:
        if sys.argv[1:] != ['--check-install']:
            raise ValueError('Use --check-install on its own.')
        sys.argv.append('--verify')
    from su2flow_ui.local_api import launch
    from su2flow import classic_listener
    classic_listener.install()
    if '--verify' not in sys.argv:
        launch.takeLaunchFlags(sys.argv)
    from su2flow import app_identity,early_start,resource_meters_su2,show_steps_su2,wsl_guard
    app_identity.install_error_reports()
    # Before anything of the base can start a process.
    wsl_guard.install()
    qt=early_start.application(sys.argv)     # main.py made it already, with the start card
    if '--verify' not in sys.argv:
        from su2flow_ui.legacy_names import adopt_window_settings
        adopt_window_settings()
    qt.setWindowIcon(flowAppProperties.icon())
    early_start.step('Loading settings and materials',.35)
    from su2flow.closing_loop import ClosingLoop
    loop=ClosingLoop(qt)
    asyncio.set_event_loop(loop)
    if '--verify' in sys.argv:
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        test_home=TemporaryDirectory()
        with patch.object(Path,'home',return_value=Path(test_home.name)):
            app.setupApplication(flowAppProperties)
    else:
        app.setupApplication(flowAppProperties)
        from su2flow_ui.core_utils import diagnostics
        from su2flow_ui.coredb.app_settings import AppSettings
        from su2flow import host_tab
        host_tab.begin(AppSettings.settingsPath()/'logs')     # nothing outside the tab of a host
        diagnostics.install(AppSettings.settingsPath()/'logs')
        diagnostics.attach_loop(loop)
        from su2flow import open_window
        from su2flow.open_here import arrivals
        open_window.serve(AppSettings,arrivals.second_start,arrivals.case)
    os.environ['LC_NUMERIC']='C'
    set_up_vtk()
    from su2flow_ui.view.widgets import number_guard,wheel_guard
    wheel_guard.install(qt)
    number_guard.install(qt)
    from su2flow import box_hints
    box_hints.install()
    app.setPlug(AppPlugIn())
    app.qApplication=qt
    themeManager.initialize(qt)
    initializePresetColorSchemes()
    early_start.step('Preparing the pages',.45)
    import su2_adapter
    su2_adapter.install()
    app_identity.install()
    resource_meters_su2.install()
    show_steps_su2.install()
    from su2flow import tab_sequence
    from su2flow_ui.view.main_window.main_window import MainWindow
    tab_sequence.install(MainWindow)
    if '--verify' not in sys.argv:
        early_start.step('Opening the main window',.6)
        # After every adapter: the thread imports command modules that adapters patch.
        try:
            from su2flow_ui.services import startup_warm
            startup_warm.start()
        except Exception:
            logging.getLogger(__name__).debug('Start-up warm-up not started',exc_info=True)
    if '--verify' in sys.argv:
        import faulthandler
        from su2flow.checks import watchdog
        faulthandler.enable()
        watchdog.start(480 if '--run-bounded' in sys.argv or '--verify-aliases' in sys.argv else int(os.environ.get('SU2FLOW_VERIFY_SECONDS',300)))
        from PySide6.QtWidgets import QMessageBox
        unexpected=[]
        def report_modal():
            for box in qt.topLevelWidgets():
                if isinstance(box,QMessageBox) and box.isVisible() and not box.property('expectedByCheck'):
                    if ('--verify-temp-reopen' in sys.argv and box.windowTitle()=='Recover unsaved project'
                            and box.button(QMessageBox.Yes)):
                        assert 'SU2Flow closed' in box.text() and 'discards' in box.text()
                        print('Accepted temporary project recovery',flush=True)
                        box.button(QMessageBox.Yes).click()
                        continue
                    if ('--verify-recovery' in sys.argv and box.windowTitle()=='Open project'
                            and 'Restore them?' in box.text() and box.button(QMessageBox.Yes)):
                        import os
                        scratch=Path(os.environ['SU2FLOW_RECOVERY_TEST'])
                        assert project==scratch/'Recovery.su2flow'
                        restore='--keep-saved' not in sys.argv
                        print('Recovery choice', 'Restore' if restore else 'Open saved version',flush=True)
                        box.button(QMessageBox.Yes if restore else QMessageBox.No).click()
                        continue
                    unexpected.append(box.text())
                    print('Unexpected message',box.windowTitle(),box.text(),box.informativeText())
                    box.reject()
        monitor=QTimer(qt)
        monitor.timeout.connect(report_modal)
        monitor.start(100)
        create=app.plug.createMainWindow
        def hidden():
            window=create()
            window.setAttribute(Qt.WA_DontShowOnScreen)
            return window
        app.plug.createMainWindow=hidden
    controller=SU2FlowApp()
    handoff=next((Path(s).resolve() for s in sys.argv[1:] if Path(s).suffix.lower() in ('.foammesh','.foamesh')),None)
    project=next((Path(s).resolve() for s in sys.argv[1:] if Path(s).suffix.lower()=='.su2flow'),None)
    async def start():
        vtk_threads.vtkThreadLock=asyncio.Lock()
        if project and not handoff:
            from su2flow_ui.coredb.app_settings import AppSettings
            from filelock import Timeout
            try:
                controller._applicationLock=AppSettings.acquireLock(5)
            except Timeout:
                await controller._reportAlreadyRunning()
                return
            await controller.start(project)
        elif '--verify' in sys.argv and '--verify-temp-reopen' in sys.argv:
            import os
            from su2flow_ui.coredb import temp_project
            if temp_project.tempRoot().resolve()!=Path(os.environ['SU2FLOW_RECOVERY_TEST']).resolve():
                raise ValueError('Expected isolated test folder.')
            await controller.start()
        elif '--verify' in sys.argv or handoff:
            await controller._createTempProject()
        else:
            await controller.start()
        if '--verify' not in sys.argv:
            from su2flow_ui.services import startup_warm
            QTimer.singleShot(4000,startup_warm.start_late)
        if '--verify' in sys.argv:
            app.window.showNormal()
            app.window.resize(1600,960)
        await asyncio.sleep(1)
        if '--verify' in sys.argv and ('--check-install' in sys.argv or '--verify-projects' in sys.argv or any(k.startswith('--verify-check=') for k in sys.argv) or '--verify-run-start' in sys.argv or '--verify-fft' in sys.argv or '--verify-quantities' in sys.argv or '--verify-aliases' in sys.argv or '--verify-convergence' in sys.argv or '--verify-temp' in sys.argv or '--verify-recovery' in sys.argv or '--verify-cold' in sys.argv or '--verify-deformation' in sys.argv or '--verify-femwalls' in sys.argv or '--verify-walls' in sys.argv or '--verify-transition' in sys.argv or '--verify-turbulence' in sys.argv or '--verify-radiation' in sys.argv or '--verify-energy' in sys.argv or '--verify-forces' in sys.argv or '--verify-general' in sys.argv or '--verify-cgns' in sys.argv or '--verify-inlet' in sys.argv or '--verify-thermal' in sys.argv or '--verify-zone-results' in sys.argv or '--verify-zone-series' in sys.argv or '--verify-zone-meshes' in sys.argv or '--verify-moving' in sys.argv):
            if '--check-install' in sys.argv:
                from su2flow.verify_distribution import verify
            elif any(k.startswith('--verify-check=') for k in sys.argv):
                from importlib import import_module
                name=next(k.split('=',1)[1] for k in sys.argv if k.startswith('--verify-check='))
                if not name.isidentifier():
                    raise SystemExit('Unknown check')
                verify=import_module('su2flow.checks.'+name).verify
            elif '--verify-run-start' in sys.argv:
                from su2flow.verify_run_start import verify
            elif '--verify-projects' in sys.argv:
                from su2flow.verify_projects import verify
            elif '--verify-fft' in sys.argv:
                from su2flow.verify_fft import verify
            elif '--verify-quantities' in sys.argv:
                from su2flow.verify_quantities import verify
            elif '--verify-aliases' in sys.argv:
                from su2flow.verify_aliases import verify
            elif '--verify-convergence' in sys.argv:
                from su2flow.verify_convergence import verify
            elif '--verify-temp' in sys.argv:
                from su2flow.verify_temp import verify
            elif '--verify-recovery' in sys.argv:
                from su2flow.verify_recovery import verify
            elif '--verify-cold' in sys.argv:
                from su2flow.verify_cold import verify
            elif '--verify-deformation' in sys.argv:
                from su2flow.verify_deformation import verify
            elif '--verify-femwalls' in sys.argv:
                from su2flow.verify_femwalls import verify
            elif '--verify-walls' in sys.argv:
                from su2flow.verify_walls import verify
            elif '--verify-transition' in sys.argv:
                from su2flow.verify_transition import verify
            elif '--verify-turbulence' in sys.argv:
                from su2flow.verify_turbulence import verify
            elif '--verify-radiation' in sys.argv:
                from su2flow.verify_radiation import verify
            elif '--verify-energy' in sys.argv:
                from su2flow.verify_energy import verify
            elif '--verify-forces' in sys.argv:
                from su2flow.verify_forces import verify
            elif '--verify-general' in sys.argv:
                from su2flow.verify_general import verify
            elif '--verify-cgns' in sys.argv:
                from su2flow.verify_cgns import verify
            elif '--verify-inlet' in sys.argv:
                from su2flow.verify_inlet import verify
            elif '--verify-thermal' in sys.argv:
                from su2flow.verify_thermal import verify
            elif '--verify-moving' in sys.argv:
                from su2flow.verify_moving import verify
            elif '--verify-zone-meshes' in sys.argv:
                from su2flow.verify_zone_meshes import verify
            elif '--verify-zone-series' in sys.argv:
                from su2flow.verify_zone_series import verify
            else:
                from su2flow.verify_zone_results import verify
            from unittest.mock import patch
            from su2flow_ui.view.main_window import main_window
            await verify(app.window,Path(test_home.name),HERE.parents[1])
            async def discard_zone_test(*args,**kwargs):
                return QMessageBox.Discard
            with patch.object(main_window,'_closeQuestion',lambda w:discard_zone_test),patch.object(app,'quit'):
                assert await app.window._asyncCloseSteps()
            await asyncio.sleep(.25)
            controller._applicationLock.release()
            test_home.cleanup()
            watchdog.stop()
            assert not unexpected,unexpected
            print('Installation check and shutdown passed' if '--check-install' in sys.argv else 'Zone verification and shutdown passed')
            return
        if handoff:
            from su2flow import desktop_handoff
            if '--verify' not in sys.argv:
                await desktop_handoff.open_file(app.window,handoff)
                return
            from unittest.mock import patch
            from su2flow.verify_handoff import verify
            await verify(app.window,handoff,Path(test_home.name),HERE.parents[1])
            if '--verify-wing' in sys.argv:
                from su2flow.verify_wing import verify as verify_wing
                await verify_wing(app.window,sys.argv[sys.argv.index('--verify-wing')+1],HERE.parents[1]/'verification/wing')
            if '--verify-replacement' in sys.argv:
                from su2flow.verify_replace import verify as verify_replacement
                await verify_replacement(app.window,HERE.parents[1])
            if '--verify-viewport' in sys.argv:
                from su2flow.verify_viewport import verify as verify_viewport
                await verify_viewport(app.window,HERE.parents[1])
            if '--verify-local-run' in sys.argv:
                from su2flow.verify_run import verify as verify_run
                await verify_run(app.window,HERE.parents[1])
            from su2flow_ui.view.main_window import main_window
            async def discard_test_project(*args,**kwargs):
                return QMessageBox.Discard
            with patch.object(main_window,'_closeQuestion',lambda w:discard_test_project),patch.object(app,'quit'):
                assert await app.window._asyncCloseSteps()
            await asyncio.sleep(.25)
            controller._applicationLock.release()
            test_home.cleanup()
            watchdog.stop()
            assert not unexpected,unexpected
            print('FoamMesh verification and shutdown passed')
            return
        if '--verify' in sys.argv:
            window=app.window
            from su2flow_ui.view.setup.general.general_page import GeneralPage
            page=window.findChild(GeneralPage)
            assert 'Case settings as text' in page._solverPreview._title
            print(page._solverPreviewSummary.text())
            print('Active model',su2_adapter.TurbulenceModelsDB.getModel())
            for compressible in (True,False):
                for transient in (True,False):
                    for model in ('laminar','inviscid','kOmegaSST','SpalartAllmaras'):
                        session=su2_adapter.draft(compressible,transient,model)
                        assert session.case.get('TIME_DOMAIN','master').raw==('YES' if transient else 'NO')
            session.apply_fields([dict(key=k,value=v,raw=True) for k,v in
                                  [('VISCOSITY_MODEL','CONSTANT_VISCOSITY'),('MU_CONSTANT','1.8E-5'),('CONV_NUM_METHOD_FLOW','FDS')]])
            test=su2_adapter.Preview(window,session)
            assert 'SOLVER' in test._onDiskEditor.toPlainText()
            print(test._onDiskEditor.toPlainText()[:240])
            print(type(window),window.size(),flush=True)
            assert window.grab().save(str(HERE.parents[1]/'classic-check.png'))
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as folder:
                cfg=Path(folder)/'draft.cfg'
                session.save(cfg)
                assert cfg.read_text(encoding='utf8')==test._onDiskEditor.toPlainText()
            import su2_mesh
            case=HERE.parents[2]/'Tutorials_KNO_DB_1/compressible_flow/Unsteady_NACA0012'
            if '--verify-physics' in sys.argv:
                from su2flow.verify_physics import verify as verify_physics
                verify_physics(window)
            from su2flow.verify_document import verify
            await verify(window,case)
            print(await su2_mesh.load(window,case/'unsteady_naca0012_mesh.su2'))
            import su2_results
            for n in (497,498,499):
                data=await su2_results.load(window,case/f'restart_flow_{n:05d}.dat')
                async with su2_results.CaseReader() as reader:
                    await reader.update()
                    # Planar vectors are padded to XYZ on a shallow copy. Everything else is shared.
                    shown=reader.getOutput().GetBlock(0)
                    assert shown.GetPoints() is data.GetPoints() and shown.GetNumberOfCells()==data.GetNumberOfCells()
                    assert shown.GetPointData().GetArray('Pressure') is data.GetPointData().GetArray('Pressure')
                    print(n,data.GetNumberOfCells(),data.GetPointData().GetNumberOfArrays())
            from tempfile import TemporaryDirectory
            from vtk import vtkXMLUnstructuredGridWriter, vtkUnstructuredGridWriter
            with TemporaryDirectory() as folder:
                for ext,writer in [('vtk',vtkUnstructuredGridWriter()),('vtu',vtkXMLUnstructuredGridWriter())]:
                    volume=Path(folder)/('airfoil.'+ext)
                    writer.SetFileName(str(volume))
                    writer.SetInputData(data)
                    if ext=='vtk':
                        writer.SetFileTypeToBinary()
                    assert writer.Write()
                    imported=await su2_results.load(window,volume)
                    assert imported.GetPointData().GetNumberOfArrays()==data.GetPointData().GetNumberOfArrays()
                    for name in ('Pressure','Mach'):
                        assert imported.GetPointData().GetArray(name).GetRange()==data.GetPointData().GetArray(name).GetRange()
                    print(ext,'airfoil desktop volume import passed')
            from su2flow.desktop_series import load_series,times
            from su2flow_ui.services.results.results_service import ResultsService
            # Explicit synthetic test times, independent of tutorial iteration labels.
            rows=[(str(n-497),case/f'restart_flow_{n:05d}.dat') for n in (497,498,499)]
            load_series(window,rows[::-1])
            ctx=await ResultsService.instance().refresh_context()
            assert ctx.times()==['0','1','2'] and not ctx.fieldless_values(),ctx
            ranges=[]
            async with su2_results.CaseReader() as reader:
                assert reader.timeValues()==[0.,1.,2.]
                for t in ctx.times():
                    await reader.readResolved(ctx.resolve(t,'region0'))
                    field=reader.getOutput().GetBlock(0).GetPointData().GetArray('Pressure')
                    ranges.append(field.GetRange())
            assert len(set(ranges))==3,ranges
            print('Results reader verified distinct pressure ranges',ranges)
            from su2flow.verify_quality_fields import verify as verify_cell_fields
            await verify_cell_fields(window,HERE.parents[1])
            from su2flow.verify_document import verify_api
            await verify_api(window)
            from su2flow.verify_document import verify_quality
            await verify_quality(window)
            await asyncio.sleep(.4)
            from su2flow_ui.view.results.workspace.images_page import ExportSettings,buildSpec,ViewSource,_defaultExport
            def capture(rw,filename):
                assert rw is not None
                path=HERE.parents[1]/filename
                settings=ExportSettings(aa=1)
                from dataclasses import replace
                spec=buildSpec(settings,str(path),rw.GetSize())
                _defaultExport(replace(spec,asSeen=True),ViewSource(rw))
                assert path.stat().st_size>100
                print(filename,path.stat().st_size)
            capture(window.renderingView()._view.renderer().GetRenderWindow(),'classic-mesh.png')
            for name in ('SCAFFOLDS','GRAPHICS','PLOTS','REPORTS','SCENES','ANIMATIONS','IMAGES'):
                from su2flow_ui.view.main_window.navigator_view import MenuItem
                item=window._navigatorView._menu[MenuItem['MENU_RESULTS_'+name].value]
                assert not item.isDisabled()
                assert window.navigateToMenu('MENU_RESULTS_'+name)
                target='SURFACES' if name=='SCAFFOLDS' else name
                for attempt in range(60):
                    await asyncio.sleep(.1)
                    current=window._ui.formView.currentWidget()
                    category=getattr(current,'activeCategory',lambda:None)()
                    if getattr(category,'name','')==target:
                        break
                else:
                    raise AssertionError((target,category))
                await asyncio.sleep(.25)
                assert window._ui.navigatorView.currentItem() is item
                print(name,window._ui.formView.currentWidget())
                if name=='PLOTS':
                    from su2flow.verify_probes import verify_probes
                    await verify_probes(window,current,HERE.parents[1])
                if name=='ANIMATIONS':
                    from su2flow_ui.view.results.workspace.animations_page import AnimationsPage,AnimationRecipe
                    page=next(p for p in window.findChildren(AnimationsPage) if p.isVisibleTo(window))
                    su2_results.show_field(window,'Pressure')
                    backend=page._backend
                    assert backend.times()==[0.,1.,2.]
                    recipe=AnimationRecipe()
                    plan=[0,1,2]
                    pending=backend.begin(recipe,plan)
                    if pending is not None:
                        await pending
                    try:
                        for i in plan:
                            pending=backend.prepareFrame(recipe,i,plan)
                            if pending is not None:
                                await pending
                            backend.beforeCapture(recipe,i,plan)
                            assert times(window)['selected']==str(i)
                            assert window.su2_props[0].GetMapper().GetInput().GetPointData().GetArray('Pressure').GetRange()==ranges[i]
                            assert window.su2_blocks['region0']['internalMesh'].dataSet.GetPointData().GetArray('Pressure').GetRange()==ranges[i]
                    finally:
                        backend.end()
                    assert times(window)['selected']=='1'
                    print('Animations backend verified three frames and restored selection')
                    renderer=window.renderingView()._view.renderer()
                    cam=renderer.GetActiveCamera()
                    cam.SetFocalPoint(.5,0,0)
                    cam.SetPosition(.5,0,5)
                    cam.SetViewUp(0,1,0)
                    cam.ParallelProjectionOn()
                    cam.SetWindowCenter(0,0)
                    cam.SetParallelScale(.66)
                    renderer.ResetCameraClippingRange()
                    print('Animations shared render window',backend.renderWindow()==renderer.GetRenderWindow())
                    output=Path(test_home.name)/'frames'
                    output.mkdir()
                    recipe=page.newRecipe('time',persist=False,fmt='png',stamp=False)
                    recipe.folder=str(output)
                    page._loadForm(recipe)
                    assert page.framePlan()==plan,page.framePlan()
                    assert output in page.outputPath().parents,page.outputPath()
                    for run in (page.preview,page.render):
                        job=run()
                        assert job is not None and job.total()==3
                        failures=[]
                        job.failed.connect(failures.append)
                        for _ in range(200):
                            if job._done:
                                break
                            await asyncio.sleep(.05)
                        assert job._done and not failures,failures
                        assert times(window)['selected']=='1'
                    pngs=list(output.rglob('*.png'))
                    assert len(pngs)==3,pngs
                    for i,png in enumerate(sorted(pngs)):
                        (HERE.parents[1]/f'animation-{i}.png').write_bytes(png.read_bytes())
                        print('Frame',png.name,png.stat().st_size)
                    distinct=len({p.read_bytes() for p in pngs})
                    if distinct!=3:
                        unexpected.append(f'Expected three distinct frames, got {distinct}')
                    print('Animations preview and PNG count',distinct)
                    page.deleteRecipe(recipe,confirm=False)
            from su2flow_ui.view.results.workspace.images_page import ImagesPage
            for attempt in range(50):
                if any(p.isVisibleTo(window) for p in window.findChildren(ImagesPage)):
                    break
                await asyncio.sleep(.1)
            images=next(p for p in window.findChildren(ImagesPage) if p.isVisibleTo(window))
            names=[a.text() for a in window.su2_fields.actions()[1:] if a.isEnabled()]
            print('Available scalars',names)
            key='Pressure' if 'Pressure' in names else names[0]
            su2_results.show_field(window,key)
            rw=images._provider._renderWindow()
            cam=window.renderingView()._view.renderer().GetActiveCamera()
            cam.SetFocalPoint(.5,0,0)
            cam.SetPosition(.5,0,5)
            cam.SetViewUp(0,1,0)
            cam.ParallelProjectionOn()
            cam.SetWindowCenter(0,0)
            cam.SetParallelScale(.66)
            window.renderingView()._view.renderer().ResetCameraClippingRange()
            rw.Render()
            capture(rw,'classic-export.png')
            assert window.grab().save(str(HERE.parents[1]/'classic-images.png'))
            from su2flow.verify_images import verify,verify_saved
            saved_image=await verify(window,images)
            from su2flow import verify_case_report
            await verify_case_report.verify(window,saved_image)
            # Exercise native teardown in the temporary verification project only.
            from su2flow_ui.view.main_window import main_window
            from unittest.mock import patch
            assert window._project.isTempProject
            from su2flow.project_store import configs
            expected=configs(window.su2_document.current().case)
            dest=Path(test_home.name)/'saved'
            import logging
            diagnostic=logging.StreamHandler()
            diagnostic.setLevel(logging.ERROR)
            main_window.logger.addHandler(diagnostic)
            old=window.su2_snapshot
            assert await window._project.promoteToSaved(dest),window._project.lastSaveError
            await asyncio.sleep(4)
            assert window.su2_snapshot is not old and su2_results.active(window)
            assert window.su2_field==key and window.su2_props
            assert window._project.fileDB().su2_display==key
            assert times(window)==dict(seconds=['0','1','2'],selected='1')
            window.su2_times.actions()[0].trigger()
            assert times(window)['selected']=='0'
            assert window.su2_blocks['region0']['internalMesh'].dataSet.GetPointData().GetArray('Pressure').GetRange()==ranges[0]
            from su2flow_ui.base.plot.plot_definition import PlotDefinitionManager
            saved_probe=next(p for p in PlotDefinitionManager.plots() if p.name=='Test probe')
            saved_path=Path(saved_probe.options['paths'])
            assert saved_path.is_file() and dest in saved_path.parents,saved_path
            print('Saved probe plot reopened inside the new project')
            verify_saved(window,saved_image)
            await verify_case_report.check_api(window,saved_image)
            print('Series restored and View time selection passed')
            assert window.su2_blocks['region0']['internalMesh'].dataSet.GetCellData().HasArray('aspectRatio')
            print('Restored generated mesh-quality fields after Save As')
            from su2flow_ui.base.region.regions_cache import regionCache
            assert len(regionCache._boundaries)==len(window.su2_geometry[1].zones[0].markers)
            assert configs(window.su2_document.current().case)==expected
            assert window._project.path==dest
            print('Embedded project restored',key)
            assert await window._project.fileDB().saveInBackground()
            async def discard_test_project(*args,**kwargs):
                return QMessageBox.Discard
            with patch.object(main_window,'_closeQuestion',lambda w:discard_test_project), patch.object(app,'quit'):
                assert await window._asyncCloseSteps()
            await asyncio.sleep(.25)
            controller._applicationLock.release()
            test_home.cleanup()
            watchdog.stop()
            assert not unexpected,unexpected
            print('Native verification and shutdown passed')
    with loop:
        if '--verify' not in sys.argv:
            # One loop for the start and the work: Qt sends aboutToQuit at the end of each loop,
            # and the 3D view gives its context back then.
            def begun():
                if app.window is not None:
                    launch.startAfterWindow()
                    arrivals.begin()
            try:
                loop.run_from(start(),begun)
            finally:
                launch.switch(False)
            return
        try:
            loop.run_until_complete(start())
        except BaseException:
            if '--verify' in sys.argv:
                from su2flow_ui.coredb.project import Project
                async def close_failed_check():
                    from su2flow_ui.view.main_window import main_window
                    async def discard_check(*args,**kwargs):
                        return QMessageBox.Discard
                    window=app.window
                    if Project.loaded() and window is not None:
                        job=getattr(window,'su2_job',None)
                        if job and job.active:
                            job.stop()
                            await asyncio.wait_for(asyncio.shield(job.task),30)
                        with patch.object(main_window,'_closeQuestion',lambda w:discard_check),patch.object(app,'quit'):
                            await window._asyncCloseSteps()
                        await asyncio.sleep(.25)
                try:
                    loop.run_until_complete(close_failed_check())
                except Exception:
                    # Preserve the verification failure even if Qt is already closing.
                    import traceback
                    traceback.print_exc()
                if Project.loaded():
                    loop.run_until_complete(Project.close())
                if controller._applicationLock:
                    controller._applicationLock.release()
                test_home.cleanup()
            raise

if __name__=='__main__':
    main()
