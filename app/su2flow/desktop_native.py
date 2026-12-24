"""The SU2 rows of the setup pages, grouped by task (see native_pages), and the buttons below them."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QApplication,QComboBox,QFormLayout,QFrame,QGroupBox,
    QMessageBox,QPushButton,QScrollArea,QVBoxLayout,QWidget)
from core.su2model.navigation import group_visible,page_visible,panel_visible
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.widgets.flow_layout import FlowLayout
from .boundary_names import shown as plain_text
from .desktop_fields import FieldRows,apply_button
from .field_errors import counted
from .guided_geometry import show_row
from .keep_place import HeldButton,HeldLine
from .native_pages import PAGES


def valid(widget):
    from shiboken6 import isValid
    return widget is not None and isValid(widget)


def location(nav):
    return {entry.key:(page,panel,group) for section in nav.sections for page in section.pages
            for panel in page.panels for group in panel.groups for entry in group.items}


def mirror(source):
    """Show a draft in the other rows for the same key, without moving the focus."""
    document=source.document
    timer=getattr(document,'su2_mirror',None)
    if timer is None:
        timer=document.su2_mirror=QTimer()
        timer.setSingleShot(True)
        timer.setInterval(350)
        def update():
            focus=QApplication.focusWidget()
            for group in list(document.groups):
                if (valid(group) and group is not document.su2_mirror_source and group.isVisible()
                        and not (focus is not None and group.isAncestorOf(focus))):
                    group.reload()
        timer.timeout.connect(update)
    document.su2_mirror_source=source
    timer.start()


class NativePanel(FieldRows,QWidget):
    def __init__(self,page,document,ident):
        super().__init__(page)
        self.setObjectName('su2_native_'+ident)
        self.page,self.document,self.ident=page,document,ident
        self.places=location(document.session.nav)
        self.column=QVBoxLayout(self)
        self.column.setContentsMargins(0,0,0,0)
        self.scope=QComboBox()
        self.scope.setAccessibleName('Configuration or zone')
        self.scope.activated.connect(self.change_scope)
        self.column.addWidget(self.scope)
        self.message=HeldLine()
        self.message.hide()
        self.column.addWidget(self.message)
        self.revert=HeldButton('Revert pending edits…')
        self.revert.clicked.connect(document.revert_pending)
        self.revert.hide()
        self.column.addWidget(self.revert)
        self.container=None
        self.stale=True
        self.actions=FlowLayout()       # a button that does not fit starts a new line
        self.column.addLayout(self.actions)
        self.optional=[]        # (button, test): shown while the test holds
        document.groups.append(self)

    def showEvent(self,event):
        super().showEvent(event)
        if self.stale:
            QTimer.singleShot(0,self,self.reload)

    def change_scope(self,*_):
        group=getattr(self.page,'su2_parameters',None)
        if valid(group) and group.isExpanded():
            index=group.scope.findData(self.scope.currentData())
            if index>=0:
                group.scope.setCurrentIndex(index)
                group.reload()
        self.reload()

    def follow(self,*_):
        group=self.page.su2_parameters
        index=self.scope.findData(group.scope.currentData())
        if index>=0 and index!=self.scope.currentIndex():
            self.scope.setCurrentIndex(index)
            self.reload()

    def sections(self,scope):
        """Titles with the keys to show and whether each one acts in this case."""
        doc,session=self.document,self.document.session
        nav=session.nav
        from .motion_inputs import page_keys
        extra,idle=page_keys(session.case,scope)
        result=[]
        for title,keys in PAGES[self.ident]:
            rows=[]
            for key in keys:
                if key not in self.places or not show_row(session.case,scope,key,doc.pending):
                    continue
                active=key in session.active[scope] and all(
                    test(node,session.case,scope,nav.definitions) for test,node in
                    zip((page_visible,panel_visible,group_visible),self.places[key])) or key in extra
                active=active and key not in idle
                if active or session.case.is_set(key,scope) or (scope,key) in doc.pending:
                    rows.append((key,active))
            if rows:
                result.append((title,rows))
        return result

    def reload(self,*_):
        if not self.isVisible():
            self.stale=True
            return
        self.stale=False
        for button,test in self.optional:
            button.setVisible(test())
        doc,session=self.document,self.document.session
        if self.container is not None:
            self.column.removeWidget(self.container)
            self.container.hide()
            self.container.deleteLater()
        self.container=body=QWidget()
        self.column.insertWidget(self.column.indexOf(self.revert)+1,body)
        layout=QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        self.revert.setVisible(bool(doc.pending))
        self.message.setText(counted(doc.pending))
        self.message.setVisible(bool(doc.pending))
        try:
            doc.sync()
        except ValueError as exc:
            self.message.setText(plain_text(exc))
            self.message.show()
            return
        old=self.scope.currentData()
        self.scope.clear()
        self.scope.addItem('Master','master')
        for ident,name in session.zones().items():
            self.scope.addItem(name,ident)
        self.scope.setCurrentIndex(max(0,self.scope.findData(old)))
        self.scope.setVisible(self.scope.count()>1)
        scope=self.scope.currentData()
        sections=self.sections(scope)
        for title,rows in sections:
            box=QGroupBox(title)
            form=QFormLayout(box)
            form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            layout.addWidget(box)
            for key,active in rows:
                self.field(form,key,scope,active)
        if not sections:
            unset=session.case.get('SOLVER',scope).value in (None,'NONE')
            self.message.setText('Choose a solver in General → SU2 settings to see applicable options.' if unset
                                 else 'No SU2 settings on this page act in the current case.')
            self.message.show()
        else:
            layout.addWidget(apply_button(self))

    def add_action(self,title,name,callback,tip):
        button=QPushButton(title)
        button.setObjectName('su2_native_'+name)
        button.setToolTip(tip)
        button.clicked.connect(callback)
        self.actions.addWidget(button)
        return button

    def reveal(self,key):
        """Open the full settings group at one key. False when the case has no row for it."""
        group=self.page.su2_parameters
        group.setCollapsed(False)
        index=group.scope.findData(self.scope.currentData())
        if index>=0 and index!=group.scope.currentIndex():
            group.scope.setCurrentIndex(index)
            group.reload()
        target=group.container.findChild(QWidget,'su2_'+key) if group.container is not None else None
        if target is None:
            self.message.setText(plain_text(key+' does not act with the current solver and models.'))
            self.message.show()
            return False
        area=None
        node=target.parentWidget()
        while node is not None:
            if isinstance(node,CollapsibleGroup):
                node.setCollapsed(False)
            elif isinstance(node,QScrollArea):
                area=node
                break
            node=node.parentWidget()
        from .keep_place import show
        target.setFocus()
        if area is not None:
            show(area,target)
        return True

    def reset(self):
        doc=self.document
        if doc.pending:
            self.message.setText('Apply or revert pending edits before resetting this page.')
            self.message.show()
            return
        scope=self.scope.currentData()
        case=doc.session.case
        shown={key for _,keys in PAGES[self.ident] for key in keys}
        keys=[key for key,(page,_,_) in self.places.items()
              if (page.id==self.ident or key in shown) and key!='CONFIG_LIST' and case.is_set(key,scope)]
        if not keys:
            self.message.setText('This page already uses the SU2 defaults.')
            self.message.show()
            return
        if QMessageBox.question(self,'Reset to SU2 defaults',
                plain_text('Remove these settings from '+self.scope.currentText()+'? You can undo this.\n\n'+'\n'.join(keys)),
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        def change(draft):
            for key in keys:
                draft.unset(key,scope)
        try:
            doc.session.edit('reset '+self.ident,change)
            doc.refresh()
        except ValueError as exc:
            self.message.setText(plain_text(exc))
            self.message.show()


def buttons(panel,page,ident):
    if ident=='numerical_conditions':
        from .setup_ops import editor_key
        def opened(editor):
            panel.reveal(editor_key(panel.document.session.case,panel.scope.currentData(),editor))
        for title,name,editor in (('Advanced','advanced','advanced'),('Linear Solvers','linearSolvers','linear_solvers'),
                                  ('Scheme Overrides','schemes','scheme_overrides'),
                                  ('Relaxation Overrides','relaxation','relaxation_overrides')):
            panel.add_action(title,name,lambda _=False,e=editor:opened(e),
                             'Open these settings of the current solver in SU2 settings')
        panel.add_action('Reset to Defaults','reset',lambda _=False:panel.reset(),
                         'Remove this page\'s SU2 settings after confirmation')


def attach(page,document,ident):
    if ident=='boundary_conditions':
        from .desktop_boundary import attach as attach_boundary
        attach_boundary(page,document)
        return
    if ident not in PAGES:
        return
    layout=page.layout()
    panel=getattr(page,'su2_native',None)
    if valid(panel) and panel.document is not document:
        panel.setParent(None)
        panel.deleteLater()
        panel=None
    if not valid(panel):
        page.su2_native=panel=NativePanel(page,document,ident)
        settings=getattr(page,'su2_parameters',None)
        if valid(settings):
            settings.scope.activated.connect(panel.follow)
        at=1
        if layout.count()>1:
            second=layout.itemAt(1).widget()
            if isinstance(second,QFrame) and second.frameShape()==QFrame.Shape.HLine:
                at=2
        layout.insertWidget(at,panel)
        buttons(panel,page,ident)
    if layout.itemAt(layout.count()-1).spacerItem() is None:
        layout.addStretch()
    panel.reload()
