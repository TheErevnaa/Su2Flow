"""Energy form of the Models page: INC_ENERGY_EQUATION of the active SU2 document."""
from PySide6.QtWidgets import QDialog,QLabel
from su2flow_ui.base.model.model import Models
from su2flow_ui.view.setup.models.energy_dialog_ui import Ui_EnergyDialog
from su2flow_ui.view.widgets.fit_height import fitHeight
from .boundary_names import shown
from .operating import FLOW,energy
from .silent_heat import texts
from .zone_status import by_zone

KEY='INC_ENERGY_EQUATION'


def document():
    from su2flow_ui.app import app
    return getattr(app.window,'su2_document',None)


def snapshot(doc):
    case=doc.session.case
    enabled,reason=energy(case)
    return (doc.session,case.get('SOLVER').value,enabled,reason,case.get(KEY).value)


def status():
    doc=document()
    if doc is None:
        return '—'
    if doc.session.case.zone_scopes():
        return by_zone(doc.session.case,lambda scope:zone_state(doc.session.case,scope))
    _,solver,enabled,reason,raw=snapshot(doc)
    if solver=='INC_EULER' and raw:
        return 'Review energy setting'
    if solver=='ELASTICITY':
        return 'Off'
    if solver in (None,'NONE'):
        return 'Choose the Flow Type first'
    if enabled is None:
        return 'Solver settings'
    return ('Include' if enabled else 'Off')+(' (automatic)' if reason else '')


def zone_state(case,scope):
    enabled,_=energy(case,scope)
    if case.get('SOLVER',scope).value=='ELASTICITY':
        return 'Off'
    return 'Include' if enabled or case.get('SOLVER',scope).value=='HEAT_EQUATION' else 'Off' if enabled is not None else 'Not set'


def way(solver):
    """(target, text) of the link to the page that decides about the energy, or None when this form or SU2 does."""
    if solver in FLOW or solver=='HEAT_EQUATION':
        return None
    if solver=='MULTIPHYSICS':
        return 'master/'+KEY,'Open More settings of Models'
    if solver in (None,'NONE'):
        return 'general','Open General'
    return 'master/SOLVER','Open the solver in General'


class EnergyDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        ui=self._ui=Ui_EnergyDialog()
        ui.setupUi(self)
        from .desktop_general import Links
        self.note=QLabel(self)
        self.note.setWordWrap(True)
        self.go=Links()
        self.go.hide()
        self.go.linkActivated.connect(self.follow)
        self.setMinimumWidth(300)
        ui.verticalLayout_2.insertWidget(1,self.note)
        ui.verticalLayout_2.insertWidget(2,self.go)
        self.silent=QLabel(self)
        self.silent.setObjectName('su2_energy_silent')
        self.silent.setWordWrap(True)
        self.silent.hide()
        ui.verticalLayout_2.insertWidget(3,self.silent)
        ui.verticalLayout_2.insertStretch(4,1)       # the free height goes below the text
        fitHeight(self)
        doc=document()
        try:
            doc.current()
        except ValueError as exc:
            self.original=None
            self.note.setText(shown(exc))
            ui.groupBox.setEnabled(False)
            ui.groupBox.setToolTip(str(exc))
            return
        self.original=snapshot(doc)
        _,solver,enabled,reason,raw=self.original
        self.repair=solver=='INC_EULER' and raw
        if self.repair:
            reason+=' Choose OK to change INC_ENERGY_EQUATION to NO.'
        self.note.setText(shown(reason or 'Solve for temperature in incompressible flow.'))
        from .desktop_general import link
        target=way(solver)
        if target:
            self.go.setText(link(*target))
            self.go.show()
        if enabled is not None:
            (ui.include if enabled else ui.notInclude).setChecked(True)
        ui.groupBox.setEnabled(not reason)
        ui.groupBox.setToolTip('INC_ENERGY_EQUATION'+(' · '+reason if reason else ''))
        ui.include.toggled.connect(self.tell_silent)
        self.tell_silent()

    def tell_silent(self,*_):
        """Name the boundaries whose temperature or heat does nothing with the present choice."""
        case=document().session.case
        fixed=self.original[3]
        said=[] if case.zone_scopes() else texts(case,on=self.original[2] if fixed else self._ui.include.isChecked())
        self.silent.setText('\n'.join(text for _,text in said))
        self.silent.setVisible(bool(said))
        fitHeight(self)

    def follow(self,target):
        from .desktop_general import follow
        window=document().window
        self.reject()
        follow(window,target)

    def accept(self):
        if self.original is None:
            return
        doc=document()
        if doc.pending or snapshot(doc)!=self.original:
            self.note.setText('Settings changed. Cancel and reopen Energy to review the current values.')
            return
        value=self._ui.include.isChecked()
        if self.repair or (not self.original[3] and value!=self.original[2]):
            try:
                doc.session.set_field(KEY,value)
            except ValueError as exc:
                self.note.setText(shown(exc))
                return
            doc.refresh()
        super().accept()


def bind(page):
    item=page.su2_energy=page._items[Models.ENERGY]
    item.dialogClass=EnergyDialog
    item._load=status
    item.load()
