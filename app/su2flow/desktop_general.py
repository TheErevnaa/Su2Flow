"""The General page: SU2 solver choices, and the read-only summary of the case."""
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox
from .boundary_names import shown

LABELS={'TD_CONDITIONS':'Thermodynamic state','REYNOLDS':'Reynolds number',
        'CONSTANT':'Constant','BOUSSINESQ':'Boussinesq','VARIABLE':'Variable','FLAMELET':'Flamelet',
        'DENSITY_INIT':'Initial density','OPERATING_PRESSURE':'Operating pressure',
        'INC_IDEAL_GAS':'Ideal gas','INC_IDEAL_GAS_POLY':'Ideal gas with polynomial heat capacity',
        'DENSITY_BASED':'Density-based','PRESSURE_BASED':'Pressure-based',
        'DIRECT':'Direct','CONTINUOUS_ADJOINT':'Continuous adjoint','DISCRETE_ADJOINT':'Discrete adjoint'}


def document():
    from su2flow_ui.app import app
    return getattr(app.window,'su2_document',None)


def bind(page):
    from .desktop_forces import Operating
    page.su2_operating=Operating(page)
    page.revert.clicked.connect(lambda:document().revert_pending())
    for box,key in [(page.su2_algorithm,'KIND_INCOMP_SYSTEM'),(page.su2_problem,'MATH_PROBLEM'),
                    (page.su2_scheme,'CONV_NUM_METHOD_FLOW')]:
        box.activated.connect(lambda _,b=box,k=key:commit(page,k,b.currentData()))
    page.su2_mach.textEdited.connect(lambda text:stage(page,'MACH_NUMBER',text))
    page.su2_mach.editingFinished.connect(lambda:finish_mach(page))
    from .field_errors import watch
    watch(page.su2_mach,'MACH_NUMBER · Freestream Mach number.')
    page._flowTypeCombo.currentIndexChanged.connect(lambda _:page.reload())
    page._flowTypeCombo.activated.connect(lambda _:store_choice(page))
    page._ui.transient_.toggled.connect(lambda _:page.reload())
    def choose_time(transient):                 # refresh() can reset the buttons before clicked arrives
        doc=document()
        if doc is not None and doc.bound is None:
            from .desktop_config import time_edits
            edits=time_edits(doc.session.case,transient)
            for key in list(edits)[1:]:
                stage(page,key,edits[key])
            commit(page,'TIME_DOMAIN',edits['TIME_DOMAIN'])
        elif doc is not None:
            store_choice(page)
    page._ui.steady.clicked.connect(lambda:choose_time(False))
    page._ui.transient_.clicked.connect(lambda:choose_time(True))


def store_choice(page):
    """Flow type and time mode go to the project and the case at once. Other pages read them there, and a page
    can be left without being saved (a Results row of the outline, Show steps)."""
    doc=document()
    if doc is None or doc.bound is None:
        return
    page.keep()
    problem=''
    try:
        doc.sync()                              # first, so that a refused box elsewhere does not hold the choice back
        doc.current()
    except (ValueError,ArithmeticError) as exc:
        problem=str(exc)
    doc.refresh()
    if problem:
        page._solverPreviewSummary.setText(shown(problem))


def stage(page,key,text):
    doc=document()
    old=doc.session.case.get(key)
    page.su2_parameters.stage('master',key,text,old.raw if old.is_set else '')


def finish_mach(page):
    doc=document()
    if ('master','MACH_NUMBER') in doc.pending:
        commit(page,'MACH_NUMBER',page.su2_mach.text())


def commit(page,key,text):
    doc=document()
    stage(page,key,text)
    try:
        doc.current()
        page.reload()
    except (ValueError,ArithmeticError) as exc:
        page._solverPreviewSummary.setText(shown(exc))
        if key=='MACH_NUMBER':
            page.su2_mach.selectAll()
            page.su2_mach.setToolTip('MACH_NUMBER · '+str(exc))


def populate(box,values,current,enabled,reason,retained=False,key=''):
    from .quantity_choices import mark
    with QSignalBlocker(box):
        items=list(dict.fromkeys([*values,current] if current else values))
        if [box.itemData(i) for i in range(box.count())]!=items:
            box.clear()
            for value in items:
                box.addItem(LABELS.get(value,value),value)
        for i,value in enumerate(items):
            mark(box,i,reason if retained and value==current else '')
        from .value_help import explain
        explain(box,key)
        box.setPlaceholderText('Select…' if not current else '')
        box.setCurrentIndex(box.findData(current) if current else -1)
        box.setEnabled(enabled)
        box.setToolTip(reason)


FLOW_TIP=('Compressible or incompressible flow.\nFor heat conduction choose HEAT_EQUATION and for structural mechanics '
          'ELASTICITY, under SU2 settings → Solver → Solver Type.')


def show_flow_type(page,unset):
    """Without a solver no flow type is chosen. It follows from the solver, so there is nothing to pick yet."""
    from su2flow_ui.coredb.general_db import GeneralDB
    box=page._flowTypeCombo
    box.setEnabled(not unset)
    box.setPlaceholderText('Not chosen')
    box.setToolTip(FLOW_TIP)
    if unset or box.currentIndex()<0:
        with QSignalBlocker(box):
            box.setCurrentIndex(-1 if unset else box.findData('compressible' if GeneralDB.isCompressible() else 'incompressible'))


FAMILY={'HEAT_EQUATION':'heat transfer','ELASTICITY':'structural','MULTIPHYSICS':'multiphysics'}


def preview(page):
    """Fill the page and its summary from the open configuration."""
    doc=document()
    if doc is None:
        return
    if page not in doc.groups:                  # Document.refresh() then reloads the page
        doc.groups.append(page)
    from su2_adapter import selected_model
    from .desktop_config import MODELS
    from .desktop_run import PLATFORM
    case=doc.session.case
    solver=case.get('SOLVER').value
    unset=doc.bound is None and solver in (None,'NONE')
    show_flow_type(page,unset)
    compressible=page._flowTypeCombo.currentData()=='compressible'
    mode='transient' if page._ui.transient_.isChecked() else 'steady'
    advanced=doc.bound is None and not unset
    page._execFailed=False
    turbulence='—'
    family='compressible' if compressible else 'incompressible'
    if unset:
        solver='Choose a solver'
        family='—'
        message=('Choose a solver under SU2 settings to keep this configuration.'
                 if doc.loaded or case.modified else
                 'Choose a solver under SU2 settings or File → New SU2 configuration…')
        message+='\nSolver Type HEAT_EQUATION is heat conduction, ELASTICITY is structural mechanics.'
    elif advanced:
        mode='transient' if case.get('TIME_DOMAIN').value else 'steady'
        family=FAMILY.get(solver,'incompressible' if solver.startswith('INC_') else 'compressible')
        message=f'{solver} · {mode} · Edit in SU2 settings'
        if solver in ('RANS','INC_RANS','FEM_LES'):
            key='KIND_SGS_MODEL' if solver=='FEM_LES' else 'KIND_TURB_MODEL'
            turbulence=str(case.get(key).value or '—')
            if not doc.session.field(key)['selection']['selectable']:
                message=f'{solver} · Choose {key} in Models → SU2 settings.'
    else:
        try:
            solver,turbulence=MODELS[selected_model()]
            solver=('' if compressible else 'INC_')+solver
            message=' · '.join([solver,mode]+([turbulence] if turbulence!='NONE' else []))
        except (KeyError,ValueError):
            solver='—'
            message='The saved turbulence model has no SU2 equivalent. Choose one in Models → Turbulence.'
            page._execFailed=True
    page.revert.setVisible(bool(doc.pending))
    refresh(page,doc,advanced,compressible)
    fluid=case.get('FLUID_MODEL').value if solver not in ('HEAT_EQUATION','ELASTICITY','MULTIPHYSICS') else None
    zones=', '.join(doc.session.zones().values()) or 'single zone'
    for name,text in dict(execution='SU2 8.6.0 · '+PLATFORM,solver=solver,application='SU2_CFD',family=family,
                          time='—' if unset else mode,
                          algorithm='—' if unset or advanced else page.su2_algorithm.currentText(),
                          problem='—' if unset else page.su2_problem.currentText(),
                          zones=zones+(f' · {fluid}' if fluid and not unset else ''),turbulence=turbulence).items():
        page._readouts[name].setText(text)
    page._readouts['execution'].setStyleSheet(page._readoutStyle())
    page._solverPreviewSummary.setText(shown(message))


def refresh(page,doc,advanced,compressible):
    page.su2_operating.refresh(doc,advanced,compressible)
    session=doc.session
    case=session.case
    def value(key):
        field=case.get(key)
        return doc.pending.get(('master',key),field.value if field.value is not None else field.raw)
    if doc.bound is None and doc.loaded:         # the shell has no matching model, so show the case
        transient=str(value('TIME_DOMAIN')).upper() in ('YES','TRUE')
        with QSignalBlocker(page._ui.steady),QSignalBlocker(page._ui.transient_):
            (page._ui.transient_ if transient else page._ui.steady).setChecked(True)
    problem=value('MATH_PROBLEM')
    enabled=not advanced and not compressible
    page.su2_form.setRowVisible(page._flowTypeCombo,not advanced)
    page.su2_form.setRowVisible(page.su2_algorithm,not advanced)
    algorithm=value('KIND_INCOMP_SYSTEM') if enabled else 'DENSITY_BASED'
    options=session.options('KIND_INCOMP_SYSTEM') if enabled else [algorithm]
    if problem!='DIRECT':
        options=[v for v in options if v!='PRESSURE_BASED']
    populate(page.su2_algorithm,options,algorithm,enabled,
             'KIND_INCOMP_SYSTEM · Incompressible flow formulation.' if enabled else
             'Compressible SU2 flow uses the density-based formulation.',key='KIND_INCOMP_SYSTEM')
    pressure=algorithm=='PRESSURE_BASED'
    populate(page.su2_problem,session.options('MATH_PROBLEM'),problem,not pressure,
             'Pressure-based incompressible flow requires Direct.' if pressure else
             'MATH_PROBLEM · Choose the direct or adjoint equations.')
    # Keep a path back to Direct when an imported configuration is incompatible.
    if pressure and problem!='DIRECT':
        populate(page.su2_problem,['DIRECT'],problem,True,'Select Direct or change the incompressible formulation.')
    scheme=value('CONV_NUM_METHOD_FLOW')
    from core.su2model.navigation import offered_values
    choices=offered_values(session.schema.get('CONV_NUM_METHOD_FLOW'),case,current=[],
                           definitions=session.nav.definitions) if enabled else []
    incompatible=enabled and bool(scheme) and scheme not in choices
    page.su2_form.setRowVisible(page.su2_scheme,incompatible)
    if incompatible:
        box=page.su2_scheme
        with QSignalBlocker(box):
            if [box.itemData(i) for i in range(box.count())]!=choices:
                box.clear()
                for v in choices:
                    box.addItem(v,v)
                from .value_help import explain
                explain(box,'CONV_NUM_METHOD_FLOW')
            box.setPlaceholderText(str(scheme)+' (incompatible)')
            box.setCurrentIndex(-1)
            box.setToolTip('CONV_NUM_METHOD_FLOW · Select a compatible scheme before running.')
    page.su2_form.setRowVisible(page.su2_mach,compressible and not advanced)
    mach=case.get('MACH_NUMBER')
    text=doc.pending.get(('master','MACH_NUMBER'),mach.raw if mach.is_set else '')
    if text!=page.su2_mach.text():
        page.su2_mach.setText(text)
    if ('master','MACH_NUMBER') not in doc.pending:
        page.su2_mach.setToolTip('MACH_NUMBER · Freestream Mach number.')
    page.su2_mach.setPlaceholderText('Default '+str(float(mach.value)) if not mach.is_set else '')

