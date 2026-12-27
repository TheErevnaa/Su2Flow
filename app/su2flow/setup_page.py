"""Buttons for the setup commands in the action rows of the SU2 pages."""
from PySide6.QtWidgets import (QCheckBox,QDialog,QDialogButtonBox,QFormLayout,QInputDialog,QLabel,QLineEdit,QComboBox,
    QMessageBox,QScrollArea,QVBoxLayout,QWidget)
from .boundary_names import shown
from . import setup_charts,setup_ops


def say(panel,text):
    panel.message.setText(shown(text))
    panel.message.show()


def action(fn):
    """Refuse a draft, sync the page like every command, and show errors in the page's message line."""
    def run(panel):
        doc=panel.document
        try:
            session=setup_ops.session_of(doc.window)
            doc.sync()
            fn(panel,doc.window,session,panel.scope.currentData() or 'master')
        except ValueError as exc:
            say(panel,str(exc))
            bar=getattr(doc.window,'statusBar',None)      # the fixed line at the bottom, always in sight
            if bar is not None:
                bar().showMessage(shown(str(exc)),8000)
    return run


def finish(panel,text):
    panel.document.loaded=True
    panel.document.refresh()
    say(panel,text)


def ask(panel,title,lines):
    return QMessageBox.question(panel,title,shown('\n'.join(lines)),QMessageBox.Ok|QMessageBox.Cancel,
                                QMessageBox.Cancel)==QMessageBox.Ok


@action
def zone(panel,window,session,scope):
    zones=session.zones()
    if len(zones)<2:
        raise ValueError('Copying needs a case with two or more zone configurations.')
    if scope not in zones:
        raise ValueError('Choose the source zone in the list above first.')
    others={name:ident for ident,name in zones.items() if ident!=scope}
    choice,ok=QInputDialog.getItem(panel,'Copy zone settings','Copy '+zones[scope]+' to',list(others),0,False)
    if not ok:
        return
    plan=setup_ops.zone_plan(session,scope,others[choice])
    if not plan['changes']:
        raise ValueError('Both zones already have the same settings.')
    lines=['Settings that change in '+choice+'. Materials and boundaries stay:','']
    lines+=[f"{r['key']}   {r['before'] or 'not set'} → {r['after'] or 'not set'}" for r in plan['changes']]
    if ask(panel,'Copy zone settings',lines+['','You can undo this with Ctrl+Z.']):
        setup_ops.zone_copy(session,scope,others[choice])
        finish(panel,'Zone settings copied to '+choice+'.')


class DuplicateDialog(QDialog):
    def __init__(self,parent,names):
        super().__init__(parent)
        self.setWindowTitle('Duplicate custom output')
        form=QFormLayout(self)
        self.source=QComboBox()
        self.source.addItems(names)
        form.addRow('Output',self.source)
        self.name=QLineEdit()
        self.name.setPlaceholderText('Next free name')
        form.addRow('New name',self.name)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


@action
def copy_output(panel,window,session,scope):
    records=session.case.get('CUSTOM_OUTPUTS',scope).value
    names=[r.name for r in records if r.type!='Macro'] if isinstance(records,(tuple,list)) else []
    if not names:
        raise ValueError('This configuration has no custom output to duplicate.')
    dialog=DuplicateDialog(panel,names)
    accepted=dialog.exec()==QDialog.Accepted
    source,name=dialog.source.currentText(),dialog.name.text().strip() or None
    dialog.deleteLater()
    if not accepted:
        return
    done=setup_ops.commands(window)['results.monitors.duplicate'](source,name,scope)
    finish(panel,done['source']+' copied to '+done['id']+'. '+' '.join(done['warnings']))


class ChartsDialog(QDialog):
    def __init__(self,parent,window):
        super().__init__(parent)
        self.setWindowTitle('Monitor charts')
        self.resize(320,420)
        outer=QVBoxLayout(self)
        outer.addWidget(QLabel('Choose the history charts and lines to show. The run writes the same data.',wordWrap=True))
        area,body=QScrollArea(),QWidget()
        column=QVBoxLayout(body)
        off=setup_charts.hidden(window)
        self.boxes=[]
        for item in setup_charts.choices(window):
            title,name=item
            box=QCheckBox(title if name is None else name)
            if name is not None:
                box.setStyleSheet('margin-left: 18px')
            box.setChecked(item not in off)
            box.toggled.connect(lambda on,b=box:setup_charts.set_show(window,b.text(),on))
            column.addWidget(box)
            self.boxes.append(box)
        column.addStretch()
        area.setWidget(body)
        area.setWidgetResizable(True)
        outer.addWidget(area)
        buttons=QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)


def charts(panel):
    dialog=ChartsDialog(panel,panel.document.window)
    dialog.exec()
    dialog.deleteLater()


def foammesh_values(window):
    """(text, key, value) of every reference value the loaded FoamMesh file carries."""
    from .mesh_setup import fmt,scalar,vector
    info=getattr(window,'su2_handoff',None)
    if not info:
        return []
    setup=info['manifest'].get('setup') or {}
    body=(setup.get('domain') or {}).get('body') or {}
    found=[]
    for name,key,label in (('extentAlongFlow','REF_LENGTH','Body length along the flow'),
                           ('projectedArea','REF_AREA','Projected area of the body')):
        if body.get(name) is not None and scalar(body[name],name)>0:
            found.append((label,key,fmt(body[name])))
    if body.get('centre') is not None:
        for axis,value in zip('XYZ',vector(body['centre'])):
            found.append(('Body centre '+axis,'REF_ORIGIN_MOMENT_'+axis,fmt(value)))
    for part in setup.get('rotatingParts') or []:
        if (part.get('check') or {}).get('status')=='failed':
            continue
        if part.get('diameter') is not None and scalar(part['diameter'],'diameter')>0:
            found.append(('Diameter of '+str(part.get('name') or 'the rotating part'),'REF_LENGTH',fmt(part['diameter'])))
    return found


def foammesh(panel):
    doc=panel.document
    case=doc.session.case
    scope=panel.scope.currentData() or 'master'
    try:
        offers={f'{label}: {value} → {key}':(key,value) for label,key,value in foammesh_values(doc.window)}
    except ValueError as exc:
        return say(panel,str(exc))
    if not offers:
        return say(panel,'The FoamMesh file carries no reference value.')
    if case.get('SYSTEM_MEASUREMENTS',scope).value=='US':
        return say(panel,'The FoamMesh values are metric. Enter US values directly.')
    choice,ok=QInputDialog.getItem(panel,'FoamMesh values','Value to use',list(offers),0,False)
    if ok:
        key,value=offers[choice]
        old=case.get(key,scope)
        panel.stage(scope,key,value,old.raw if old.is_set else '')
        panel.reload()


COPY_TIP='Copy the settings of this zone to another. Materials and boundaries are not copied.'
ONE_ZONE='There is one zone only: copying needs a case with two or more zone configurations.'

ACTIONS={
    'reference_values':(('Use FoamMesh Value…','foamMeshReference',foammesh,
                         'Take a length, area or moment centre from the loaded FoamMesh file'),),
    'zone_conditions':(('Copy to Zone…','copyZone',zone,COPY_TIP),),
    'monitors':(('Duplicate Output…','duplicateOutput',copy_output,'Copy one user-defined output under a new name'),
                ('Charts…','monitorCharts',charts,'Show or hide the monitor charts')),
}


def copy_state(button,panel):
    """Grey with the reason while there is nothing to copy to. The button stays in sight."""
    try:
        several=len(panel.document.session.zones())>1
    except ValueError:
        several=False
    button.setEnabled(several)
    button.setToolTip(COPY_TIP if several else ONE_ZONE)
    return True


def install(cls):
    from . import desktop_native
    setup_charts.install(cls)
    original=desktop_native.buttons
    if getattr(original,'su2_setup',False):
        return

    def buttons(panel,page,ident):
        original(panel,page,ident)
        for title,name,run,tip in ACTIONS.get(ident,()):
            button=panel.add_action(title,name,lambda _=False,r=run:r(panel),tip)
            if name=='foamMeshReference':       # only a FoamMesh import has values to offer
                panel.optional.append((button,lambda:bool(getattr(panel.document.window,'su2_handoff',None))))
            if name=='copyZone' and hasattr(panel,'optional'):
                panel.optional.append((button,lambda b=button:copy_state(b,panel)))
                copy_state(button,panel)
    buttons.su2_setup=True
    desktop_native.buttons=buttons
