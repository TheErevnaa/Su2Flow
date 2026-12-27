"""Bind the original desktop controls to the pinned generator without rebuilding pages."""
import os
from PySide6.QtWidgets import QMessageBox, QLabel
from su2flow_ui.coredb.turbulence_model_db import TurbulenceModelsDB
from su2flow_ui.view.main_window.main_window import MainWindow
from su2flow_ui.view.main_window.menu.dict_preview_dialog import DictPreviewDialog as Preview
from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage
from su2flow.model import Session

def draft(compressible, transient, turbulence):
    models={'inviscid':('EULER','NONE'), 'laminar':('NAVIER_STOKES','NONE'),
            'SpalartAllmaras':('RANS','SA'), 'kOmegaSST':('RANS','SST')}
    if turbulence not in models:
        raise ValueError(f'{turbulence} has no verified mapping. No draft was generated.')
    solver,model=models[turbulence]
    session=Session()
    from su2flow.operating import note_start,start_edits
    solver=('' if compressible else 'INC_')+solver
    start=start_edits(session.case,solver)
    session.apply_fields([dict(key=k,value=v,raw=True) for k,v in (
        ('SOLVER',solver),
        ('KIND_TURB_MODEL',model),('TIME_DOMAIN','YES' if transient else 'NO'),
        *((('TIME_MARCHING','DUAL_TIME_STEPPING-2ND_ORDER'),) if transient else ()))]+start)
    note_start(session.case,start)
    return session

def selected_model():
    model=TurbulenceModelsDB.getModel().value
    key=model if model in ('laminar','inviscid') else TurbulenceModelsDB.getModelKey()
    if key=='laminar' and model!='laminar':
        raise ValueError(f'Cannot identify a verified equivalent for {model}.')
    return key

def current():
    from su2flow_ui.app import app
    return app.window.su2_document.current()

def action(fn):
    def run(owner,*_):
        try:
            fn(owner,current())
        except Exception as error:
            QMessageBox.warning(owner,'Case settings',str(error))
    return run

@action
def preview(owner,session):
    owner._dialog=Preview(owner,session)
    owner._dialog.open()

@action
def validate(owner,session):
    from su2flow_ui.app import app
    from su2flow import check_list
    check_list.show(app.window,session)

def generate(owner,*_):
    from su2flow_ui.app import app
    app.window.su2_document.save_dialog()

def offline(owner,*_):
    from su2flow.desktop_run import PLATFORM
    job=owner.su2_job
    QMessageBox.information(owner,'SU2 8.6.0',f'{PLATFORM} · {job.phase}\n{job.folder or "No job started in this session."}')

def status(owner):
    owner.statusBar().clearMessage()
    from su2flow.desktop_run import PLATFORM
    if getattr(owner,'su2_run_label',None) is not None:
        owner._statusWidgets.install(owner.statusBar())
        return
    label=owner.su2_run_label=QLabel(f'● SU2 8.6.0 · {PLATFORM} · {owner.su2_job.phase}')
    label.setProperty('tone','warning')
    label.mousePressEvent=lambda _:offline(owner)
    owner.statusBar().insertPermanentWidget(0,label)
    owner._statusWidgets.install(owner.statusBar())
    owner._statusWidgets.hideSolverText()       # this label already names the state of the solver

def install():
    from su2flow import modal_tasks
    modal_tasks.install()
    from importlib.util import find_spec
    if find_spec('su2flow_ui.view.widgets.xyz_boxes'):    # FoamFlow 1.1.7
        from su2flow import paste_guard
        paste_guard.install()
    import su2_mesh
    su2_mesh.install(MainWindow)
    from su2flow import desktop_transform
    desktop_transform.install(MainWindow)
    import su2_results
    su2_results.install(MainWindow)
    from su2flow import desktop_project_commands
    desktop_project_commands.install()
    # The SU2 data server stays off: it needs FoamFlow 1.1.7 and prepared graphics fields.
    # See verification/migration-22/view117/registration.md.
    from su2flow import desktop_config,desktop_fields
    desktop_config.install(MainWindow)
    desktop_fields.install(MainWindow)
    from su2flow import desktop_api
    desktop_api.install(MainWindow)
    from su2flow import desktop_design
    desktop_design.install(MainWindow)
    from su2flow import desktop_quality
    desktop_quality.install()
    from su2flow import desktop_quality_fields
    desktop_quality_fields.install(MainWindow)
    from su2flow import desktop_project
    desktop_project.install(MainWindow)
    from su2flow import desktop_probes
    desktop_probes.install()
    from su2flow import probe_legend
    probe_legend.install()
    from su2flow import print_pdf
    print_pdf.install()
    from su2flow import branding_shell
    branding_shell.install()
    from su2flow import help_dependencies
    help_dependencies.install()
    from su2flow import plot_experiment
    plot_experiment.install()
    from su2flow import desktop_fft
    desktop_fft.install()
    from su2flow import plot_coordinates
    plot_coordinates.install()
    from su2flow import plot_times
    plot_times.install()
    from su2flow import plot_statistics
    plot_statistics.install()
    from su2flow import plot_curve
    plot_curve.install()
    from su2flow import desktop_spatial
    desktop_spatial.install()
    from su2flow import desktop_handoff
    desktop_handoff.install(MainWindow)
    MainWindow._refreshSolverEnvStatus=status
    MainWindow._openDictPreview=preview
    MainWindow._validateCase=validate
    ProcessInformationPage._generateConfigClicked=generate
    ProcessInformationPage._validateConfigClicked=validate
    from su2flow import desktop_run
    desktop_run.install(MainWindow)
    from su2flow import save_notice
    save_notice.install(MainWindow)
    from su2flow import run_control
    run_control.install(MainWindow)
    from su2flow import desktop_batch
    desktop_batch.install(MainWindow)
    from su2flow import desktop_tables
    desktop_tables.install(MainWindow)
    from su2flow import desktop_surface_files
    desktop_surface_files.install(MainWindow)
    from su2flow import history_fft
    history_fft.install()
    from su2flow import setup_page
    setup_page.install(MainWindow)
    from su2flow import desktop_viewport
    desktop_viewport.install()
    from su2flow import block_draw
    block_draw.install()
    from su2flow import desktop_case_report
    desktop_case_report.install()
    from su2flow import desktop_quantities
    desktop_quantities.install()
    from su2flow import quantity_annotations
    quantity_annotations.install()
    from su2flow import desktop_mesh_graphic
    desktop_mesh_graphic.install()
    from su2flow import desktop_render
    desktop_render.install()
    from su2flow import graphics_choices
    graphics_choices.install()
    from su2flow import result_expressions_field,result_expressions_page
    result_expressions_field.install(MainWindow)
    result_expressions_page.install()
    from su2flow import pressure_level
    pressure_level.install(MainWindow)
    # Off by default. SU2FLOW_DATA_PROCESS=1 reads volumes in a separate process.
    if os.environ.get('SU2FLOW_DATA_PROCESS')=='1':
        from su2flow import data_service_window
        data_service_window.install(MainWindow)

