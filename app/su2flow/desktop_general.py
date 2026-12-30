"""The General page: SU2 solver choices, and the read-only summary of the case."""
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox
from .boundary_names import shown
from .operating import flow_type
from .optimization_pages import LinkLine

LABELS={'TD_CONDITIONS':'Thermodynamic state','REYNOLDS':'Reynolds number',
        'CONSTANT':'Constant','BOUSSINESQ':'Boussinesq','VARIABLE':'Variable','FLAMELET':'Flamelet',
        'DENSITY_INIT':'Initial density','OPERATING_PRESSURE':'Operating pressure',
        'INC_IDEAL_GAS':'Ideal gas','INC_IDEAL_GAS_POLY':'Ideal gas with polynomial heat capacity',
        'DENSITY_BASED':'Density-based','PRESSURE_BASED':'Pressure-based',
        'DIRECT':'Direct','CONTINUOUS_ADJOINT':'Continuous adjoint','DISCRETE_ADJOINT':'Discrete adjoint'}


FIRST_STEP = 'Choose the Flow Type first.'       # a new project; the installation test looks for it
LOAD_MESH = 'Load a mesh with File > Load mesh.'


def mesh_hint(message, window):
    """The first step of a project without a mesh: the 3D view is empty, so General says how to start."""
    import su2_results
    return message if su2_results.active(window) else message+'\n'+LOAD_MESH


def mesh_loaded(window):
    """The open page keeps its text while a mesh loads, so the first step is taken off here."""
    from su2flow_ui.view.setup.general.general_page import GeneralPage
    for page in window.findChildren(GeneralPage) if hasattr(window,'findChildren') else ():
        text=page._solverPreviewSummary.text()
        if text.endswith('\n'+LOAD_MESH):
            page._solverPreviewSummary.setText(mesh_hint(text[:-len(LOAD_MESH)-1],window))


def document():
    from su2flow_ui.app import app
    return getattr(app.window,'su2_document',None)


def bind(page):
    from .desktop_forces import Operating
    page.su2_operating=Operating(page)
    from . import physics_choice
    physics_choice.bind(page,document)
    for box,key in [(page.su2_algorithm,'KIND_INCOMP_SYSTEM'),(page.su2_problem,'MATH_PROBLEM'),
                    (page.su2_scheme,'CONV_NUM_METHOD_FLOW')]:
        box.activated.connect(lambda _,b=box,k=key:commit(page,k,b.currentData()))
    page.su2_mach.textEdited.connect(lambda text:stage(page,'MACH_NUMBER',text))
    page.su2_mach.editingFinished.connect(lambda:finish_mach(page))
    page.su2_mach_line=Links()                  # in place of the box while a far-field boundary has the number
    page.su2_mach_line.setObjectName('su2_link_MACH_NUMBER')
    page.su2_mach_line.linkActivated.connect(lambda target:follow(page.window(),target))
    page.su2_form.insertRow(page.su2_form.getWidgetPosition(page.su2_mach)[0]+1,page.su2_mach_line)
    from .field_errors import watch
    watch(page.su2_mach,'Freestream Mach number.\nSU2 name: MACH_NUMBER')
    def flow_changed(_):
        doc=document()
        if doc is None or doc.bound is not None:    # else reload() would reset the box before activated arrives
            page.reload()
    page._flowTypeCombo.currentIndexChanged.connect(flow_changed)
    page._flowTypeCombo.activated.connect(lambda index:choose_flow(page,index))
    page.flow_note.linkActivated.connect(lambda target:follow(page.window(),target))
    page.flow_choose.linkActivated.connect(lambda target:follow(page.window(),target))
    page.flow_defaults.clicked.connect(lambda:use_defaults(page))
    page.flow_keep.clicked.connect(lambda:keep_refused(page))
    from su2flow_ui.view.theming import themeManager
    themeManager.themeChanged.connect(page.recolor)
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


class Links(LinkLine):
    """A line with one or more links. Tab goes from link to link and then on. Qt alone can keep the key at the last one."""
    at=0

    def setText(self,text):
        if text!=self.text():                   # a new text takes the mark from the link
            super().setText(text)

    def focusInEvent(self,event):
        self.at=0
        super().focusInEvent(event)

    def focusNextPrevChild(self,forward):
        if not self.hasSelectedText():          # no focus event comes while the window is not the active one
            super().focusNextPrevChild(True)
        step=self.at+(1 if forward else -1)
        if 0<=step<self.text().count('<a '):
            self.at=step
            return super().focusNextPrevChild(forward)
        self.at=0
        return self.parentWidget().focusNextPrevChild(forward)


def link(target,text):
    from html import escape
    from su2flow_ui.view.theming import status_colors
    return f'<a href="{escape(target)}" style="color:{status_colors.accent()}">{escape(text)}</a>'


def follow(window,target):
    """Go to the page of a link: 'general', 'models', 'farfield/master' or a setting with its zone such as 'master/SOLVER'."""
    if target=='general':
        if window.navigateToMenu('MENU_SETUP_GENERAL'):
            from su2flow_ui.view.setup.general.general_page import GeneralPage
            for page in window.findChildren(GeneralPage):
                page._flowTypeCombo.setFocus()
        return
    if target=='models':
        window.navigateToMenu('MENU_SETUP_MODELS')
        return
    if target.startswith('farfield/'):
        from .far_field import open_window
        open_window(window,target.partition('/')[2])
        return
    from .optimization_pages import open_key
    scope,_,key=target.partition('/')
    if not open_key(window,key,scope) and key.startswith('MARKER_'):
        window.navigateToMenu('MENU_SETUP_BOUNDARY_CONDITIONS')


def choose_flow(page,index):
    """The first choice of a new case. With an open solver or turbulence model the shell has no model to follow."""
    doc=document()
    if doc is None:
        return
    if doc.bound is not None:
        store_choice(page)
        return
    problem=''
    try:
        doc.choose_flow(page._flowTypeCombo.itemData(index)=='compressible')
        doc.current()
    except (ValueError,ArithmeticError) as exc:
        problem=str(exc)
    doc.refresh()
    if problem:
        page._solverPreviewSummary.setText(shown(problem))


def use_defaults(page):
    doc=document()
    try:
        doc.current()
        doc.use_defaults()
    except (ValueError,ArithmeticError) as exc:
        page._solverPreviewSummary.setText(shown(exc))


def keep_refused(page):
    document().flow_review=None
    page.reload()


def name_of(session,key):
    from .boundary_names import label
    if key.startswith('MARKER_'):
        return label(key)
    return 'Flow scheme' if key=='CONV_NUM_METHOD_FLOW' else session.schema.get(key).label or key


def show_review(page,doc,unset):
    """Below Flow Type: why there is nothing to choose, or what the new solver refuses."""
    from html import escape
    from .plain_names import name
    session=doc.session
    solver=session.case.get('SOLVER').value
    text=''
    if not unset and flow_type(session.case) is None:
        used='several zones' if solver=='MULTIPHYSICS' else name('SOLVER',solver)
        text=(f'This case uses {escape(used)}, so it has no flow type. '
              +link('master/SOLVER','Change the solver under More settings'))
    elif doc.bound is None and not unset:
        text='No turbulence model is chosen. '+link('models','Choose SA or SST in Models → Viscous model')
    page.flow_note.setText(text)
    page.flow_note.setToolTip('SU2 name: SOLVER = '+str(solver) if text else '')
    page.flow_note.setVisible(bool(text))
    rows,choose=doc.open_review()
    zones=session.zones()
    def place(scope,key):
        return (zones.get(scope,scope)+' · ' if scope!='master' else '')+name_of(session,key)
    from su2flow_ui.view.main_window.navigator_view import MenuItem
    values=doc.review_values()
    closed=(page.window()._navigatorView._menu[MenuItem.MENU_SETUP_BOUNDARY_CONDITIONS.value].isDisabled()
            if choose or values else False)
    kind='compressible' if flow_type(session.case) else 'incompressible'
    lines=[f'The solver refuses these settings for {kind} flow:'] if rows else []
    for scope,key,value,new in rows:
        default=session.case.get(key,scope).default
        default=new or {True:'YES',False:'NO'}.get(default,str(default))
        lines.append(f'• {place(scope,key)}: {name(key,value)} → {name(key,default)}')
    page.flow_refused.setText('\n'.join(lines))
    page.flow_refused.setToolTip('\n'.join('SU2 name: '+key for _,key,_,_ in rows))
    page.flow_refused.setVisible(bool(rows))
    page.flow_defaults.setVisible(bool(rows))
    def pointer(scope,key):
        if key.startswith('MARKER_') and closed:
            return place(scope,key)+' (load the mesh first)'
        return link(scope+'/'+key,place(scope,key))
    notes=[]
    if choose:
        notes.append(f'Choose again for {kind} flow: '+', '.join(pointer(scope,key) for scope,key,_ in choose))
    if values:
        pressure='gauge' if kind=='incompressible' else 'absolute'
        notes.append(f'Check these values. In {kind} flow a pressure is {pressure} and an inlet can hold other '
                     'quantities: '+', '.join(pointer(scope,key)+' ('+escape(', '.join(names))+')'
                                             for scope,key,names in values))
    page.flow_choose.setText('<br>'.join(notes))
    page.flow_choose.setVisible(bool(notes))
    page.flow_keep.setVisible(bool(rows or notes))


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
            page.su2_mach.setToolTip(str(exc)+'\nSU2 name: MACH_NUMBER')


def populate(box,values,current,enabled,reason,retained=False,key=''):
    from .plain_names import name
    from .quantity_choices import mark
    with QSignalBlocker(box):
        items=list(dict.fromkeys([*values,current] if current else values))
        if [box.itemData(i) for i in range(box.count())]!=items:
            box.clear()
            for value in items:
                box.addItem(LABELS.get(value) or name(key,value),value)
        for i,value in enumerate(items):
            mark(box,i,reason if retained and value==current else '')
        from .value_help import explain
        explain(box,key)
        box.setPlaceholderText('Select…' if not current else '')
        box.setCurrentIndex(box.findData(current) if current else -1)
        box.setEnabled(enabled)
        box.setToolTip(reason)


FLOW_TIP=('Compressible or incompressible flow.\nFor heat conduction choose Heat in a solid and for structural '
          'mechanics Structure, under Physics.')


def show_flow_type(page,unset):
    """The first choice of a case, so the box is always active. Without a solver nothing is chosen yet."""
    from su2flow_ui.coredb.general_db import GeneralDB
    box=page._flowTypeCombo
    doc=document()
    held=flow_type(doc.session.case) if doc.bound is None else None     # a RANS case without a model
    box.setPlaceholderText('Not chosen')
    box.setToolTip(FLOW_TIP)
    if unset or held is not None or box.currentIndex()<0:
        compressible=GeneralDB.isCompressible() if held is None else held
        with QSignalBlocker(box):
            box.setCurrentIndex(-1 if unset else box.findData('compressible' if compressible else 'incompressible'))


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
    from . import physics_choice
    physics_choice.show(page,case)
    compressible=page._flowTypeCombo.currentData()=='compressible'
    mode='transient' if page._ui.transient_.isChecked() else 'steady'
    advanced=doc.bound is None and not unset
    page._execFailed=False
    turbulence='—'
    family='compressible' if compressible else 'incompressible'
    if unset:
        solver='Choose a flow type'
        family='—'
        message=(FIRST_STEP+' Models has the turbulence model and the energy equation.\n'
                 'Physics above also has Heat in a solid, which is heat conduction, and Structure.')
    elif advanced:
        mode='transient' if case.get('TIME_DOMAIN').value else 'steady'
        family=FAMILY.get(solver,'incompressible' if solver.startswith('INC_') else 'compressible')
        message=f'{solver} · {mode} · Edit under More settings'
        if solver in ('RANS','INC_RANS','FEM_LES'):
            key='KIND_SGS_MODEL' if solver=='FEM_LES' else 'KIND_TURB_MODEL'
            turbulence=str(case.get(key).value or '—')
            if not doc.session.field(key)['selection']['selectable']:
                message=(f'{solver} · Choose SA or SST in Models → Viscous model.' if solver!='FEM_LES' else
                         f'{solver} · Choose {key} in Models → More settings.')
    else:
        try:
            solver,turbulence=MODELS[selected_model()]
            solver=('' if compressible else 'INC_')+solver
            message=' · '.join([solver,mode]+([turbulence] if turbulence!='NONE' else []))
        except (KeyError,ValueError):
            solver='—'
            message='The saved turbulence model has no equivalent. Choose one in Models → Viscous model.'
            page._execFailed=True
    refresh(page,doc,advanced,compressible)
    show_review(page,doc,unset)
    fluid=case.get('FLUID_MODEL').value if solver not in ('HEAT_EQUATION','ELASTICITY','MULTIPHYSICS') else None
    zones=', '.join(doc.session.zones().values()) or 'single zone'
    for name,text in dict(execution='SU2 8.6.0 · '+PLATFORM,solver=solver,application='SU2_CFD',family=family,
                          time='—' if unset else mode,
                          algorithm='—' if unset or advanced else page.su2_algorithm.currentText(),
                          problem='—' if unset else page.su2_problem.currentText(),
                          zones=zones+(f' · {fluid}' if fluid and not unset else ''),turbulence=turbulence).items():
        page._readouts[name].setText(text)
    page._readouts['execution'].setStyleSheet(page._readoutStyle())
    from su2flow_ui.app import app
    page._solverPreviewSummary.setText(mesh_hint(shown(message),app.window))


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
    page.su2_form.setRowVisible(page._flowTypeCombo,not advanced or flow_type(case) is not None)
    page.su2_form.setRowVisible(page.su2_algorithm,not advanced)
    algorithm=value('KIND_INCOMP_SYSTEM') if enabled else 'DENSITY_BASED'
    options=session.options('KIND_INCOMP_SYSTEM') if enabled else [algorithm]
    if problem!='DIRECT':
        options=[v for v in options if v!='PRESSURE_BASED']
    populate(page.su2_algorithm,options,algorithm,enabled,
             'Incompressible flow formulation.\nSU2 name: KIND_INCOMP_SYSTEM' if enabled else
             'Compressible flow uses the density-based formulation.',key='KIND_INCOMP_SYSTEM')
    pressure=algorithm=='PRESSURE_BASED'
    populate(page.su2_problem,session.options('MATH_PROBLEM'),problem,not pressure,
             'Pressure-based incompressible flow requires Direct.' if pressure else
             'Choose the flow solution or the adjoint equations.\nSU2 name: MATH_PROBLEM')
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
            box.setToolTip('Select a compatible scheme before running.\nSU2 name: CONV_NUM_METHOD_FLOW')
    from .far_field import summary
    there='' if advanced or not compressible else summary(doc,['MACH_NUMBER'])
    page.su2_mach_line.setText(there)
    page.su2_form.setRowVisible(page.su2_mach_line,bool(there))
    page.su2_form.setRowVisible(page.su2_mach,compressible and not advanced and not there)
    mach=case.get('MACH_NUMBER')
    text=doc.pending.get(('master','MACH_NUMBER'),mach.raw if mach.is_set else '')
    if text!=page.su2_mach.text():
        page.su2_mach.setText(text)
    if ('master','MACH_NUMBER') not in doc.pending:
        page.su2_mach.setToolTip('Freestream Mach number.\nSU2 name: MACH_NUMBER')
    page.su2_mach.setPlaceholderText('Default '+str(float(mach.value)) if not mach.is_set else '')

