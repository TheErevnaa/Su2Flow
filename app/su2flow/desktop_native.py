"""The SU2 rows of the setup pages, grouped by task (see native_pages), and the buttons below them."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QApplication,QComboBox,QDialog,QDialogButtonBox,QFormLayout,QFrame,QGroupBox,
    QLabel,QPlainTextEdit,QPushButton,QVBoxLayout,QWidget)
from core.su2model.navigation import group_visible,page_visible,panel_visible
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.widgets.flow_layout import FlowLayout
from su2flow_ui.view.widgets.layout_sizing import FormColumns
from .boundary_names import shown as plain_text
from .message_names import place_of
from .desktop_fields import FieldRows
from .guided_geometry import show_row
from .value_names import unit_text
from .native_pages import FOLDED,PAGES,WINDOWS,window_of


WINDOW_BUTTONS={
    'numerical_conditions':(('Advanced','advanced','advanced'),('Linear Solvers','linearSolvers','linear_solvers'),
                            ('Scheme Overrides','schemes','scheme_overrides'),
                            ('Relaxation Overrides','relaxation','relaxation_overrides')),
    'dynamic_mesh':(('Motion Definition','motionDefinition','motion_definition'),)}


def valid(widget):
    from shiboken6 import isValid
    return widget is not None and isValid(widget)


def ask_reset(parent,question,lines):
    """Yes or No to ``question``. The settings are listed in a box that scrolls, so the buttons stay on screen."""
    dialog=QDialog(parent)
    dialog.setWindowTitle('Reset to defaults')
    column=QVBoxLayout(dialog)
    column.addWidget(QLabel(question,wordWrap=True))
    names=QPlainTextEdit('\n'.join(lines),readOnly=True,objectName='su2_reset_names')
    names.setLineWrapMode(QPlainTextEdit.NoWrap)
    names.setMinimumWidth(440)
    names.setFixedHeight(min(240,(len(lines)+2)*names.fontMetrics().lineSpacing()))
    column.addWidget(names)
    buttons=QDialogButtonBox(QDialogButtonBox.Yes|QDialogButtonBox.No)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    column.addWidget(buttons)
    no=buttons.button(QDialogButtonBox.No)          # Enter must not reset anything
    no.setDefault(True)
    no.setFocus()
    try:
        return dialog.exec()==QDialog.Accepted
    finally:
        dialog.deleteLater()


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
            from .page_footer import PageFooter
            focus=QApplication.focusWidget()
            for group in list(document.groups):
                if isinstance(group,PageFooter):
                    continue            # it knows the draft already, and its line may hold the answer of Apply
                if (valid(group) and group is not document.su2_mirror_source and group.isVisible()
                        and not (focus is not None and group.isAncestorOf(focus))):
                    group.reload()
        timer.timeout.connect(update)
    document.su2_mirror_source=source
    timer.start()


def sections(document,places,scope,groups):
    """Titles with the keys to show and whether each one acts in this case."""
    session=document.session
    nav=session.nav
    from .motion_inputs import page_keys
    from .desktop_material_page import idle as unread
    from .page_order import calculated
    from .far_field import elsewhere
    there=elsewhere(document,scope)             # the window of a far-field boundary has them, see home_links
    extra,idle=page_keys(session.case,scope)
    idle=set(idle)|calculated(session.case,scope)
    result=[]
    for title,keys in groups:
        rows=[]
        for key in keys:
            if key not in places or key in there or not show_row(session.case,scope,key,document.pending):
                continue
            active=key in session.active[scope] and all(
                test(node,session.case,scope,nav.definitions) for test,node in
                zip((page_visible,panel_visible,group_visible),places[key])) or key in extra
            active=active and key not in idle and not unread(session.case,key,scope)
            if active or session.case.is_set(key,scope) or (scope,key) in document.pending:
                rows.append((key,active))
        if rows:
            result.append((title,rows))
    return result


class NativePanel(FieldRows,QWidget):
    NOTHING='No settings on this page act in the current case.'

    def __init__(self,page,document,ident):
        super().__init__(page)
        self.setObjectName('su2_native_'+ident)
        self.page,self.document,self.ident=page,document,ident
        self.places=location(document.session.nav)
        self.column=QVBoxLayout(self)
        self.column.setContentsMargins(0,0,0,0)
        self.scope=QComboBox()
        self.scope.setAccessibleName('Configuration or zone')
        self.scope.setObjectName('NativePanel.scope')     # keeps its hint when the page holds it, above the monitors
        self.scope.activated.connect(self.change_scope)
        self.column.addWidget(self.scope)
        self.container=None
        self.unfolded=set()     # groups that the user opened. They stay open when the rows are built again
        self.stale=True
        self.actions=FlowLayout()       # a button that does not fit starts a new line
        self.column.addLayout(self.actions)
        self.footing(page)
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

    def groups(self):
        return PAGES[self.ident]

    def sections(self,scope,groups=None):
        """Titles with the keys to show and whether each one acts in this case."""
        return sections(self.document,self.places,scope,groups or self.groups())

    def reload(self,*_):
        if not self.isVisible():
            self.stale=True
            return
        self.build()

    def build(self):
        self.stale=False
        for button,test in self.optional:
            button.setVisible(test())
        doc,session=self.document,self.document.session
        old_body=self.container
        self.container=body=QWidget()
        self.swap(old_body,body)
        self.note('')
        try:
            doc.sync()
        except ValueError as exc:
            self.fill(body,[],None)
            self.note(plain_text(exc),str(exc))         # the hint keeps the SU2 names
            return
        old=self.scope.currentData()
        self.scope.clear()
        self.scope.addItem('Whole case','master')
        for ident,name in session.zones().items():
            self.scope.addItem(name,ident)
        self.scope.setCurrentIndex(max(0,self.scope.findData(old)))
        self.scope.setVisible(self.scope.count()>1)
        scope=self.scope.currentData()
        sections=self.sections(scope)
        self.fill(body,sections,scope)
        from .home_links import add as add_links
        if not add_links(self,body,scope) and not sections:
            unset=session.case.get('SOLVER',scope).value in (None,'NONE')
            zoned=scope=='master' and any(self.sections(zone) for zone in session.zones())
            self.note('Choose the Flow Type on the General page first.' if unset else
                      'Choose a zone above to see its settings.' if zoned else self.NOTHING)
        self.button_states()

    def button_states(self):
        """Off with a reason where a press could do nothing."""
        from .button_state import state
        for button,reason in getattr(self,'states',()):
            state(button,reason(self))

    def no_window(self,name):
        scope=self.scope.currentData() or 'master'
        if any(rows for _,rows in self.sections(scope,WINDOWS[name][2])):
            return ''
        return 'These settings do not act with the current solver and models.'

    def swap(self,old,body):
        if old is not None:
            self.column.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.column.insertWidget(self.column.indexOf(self.scope)+1,body)     # below the choice of the zone, if it is here

    def fill(self,body,sections,scope):
        layout=QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        for title,rows in sections:
            if self.ident in FOLDED and title not in FOLDED[self.ident]:
                layout.addWidget(self.folded(title,rows,scope))
            else:
                box=QGroupBox(title)
                self.rows(box,rows,scope)
                layout.addWidget(box)
        FormColumns.again(self,self.names(scope))

    def names(self,scope):
        """The names of all rows that this panel can show, so a choice that adds a row moves no box."""
        if scope is None:
            return ()
        from .generator_overlay import label_unit
        nav=self.document.session.nav
        found=[]
        for _,keys in self.groups():
            for key in keys:
                if key in self.places:
                    unit=label_unit(self.document.session,scope,key)
                    found.append((nav.item(key).label or key)+(f' ({unit_text(unit)})' if unit else ''))
        return found

    def rows(self,box,rows,scope):
        form=QFormLayout(box)
        if rows[0][0]=='RESTART_SOL':
            from .start_from import rows as start_rows
            start_rows(self,form,rows,scope)
            return form
        for key,active in rows:
            if key=='MARKER_PLOTTING':
                from .surface_files import row as surface_files
                surface_files(self,form,scope)
                continue
            self.field(form,key,scope,active)
        return form

    def folded(self,title,rows,scope):
        """A group that the user opens. A group with an edit that waits is open until the edit is applied."""
        group=CollapsibleGroup(title,'su2_group_'+rows[0][0])
        fields=QWidget()
        self.rows(fields,rows,scope).setContentsMargins(0,0,0,0)
        group.setBodyWidget(fields)
        group.setCollapsed(title not in self.unfolded and not any((scope,key) in self.document.pending for key,_ in rows))
        group._toggle.toggled.connect(lambda on:(self.unfolded.add if on else self.unfolded.discard)(title))
        return group

    def add_action(self,title,name,callback,tip):
        button=QPushButton(title)
        button.setObjectName('su2_native_'+name)
        button.setToolTip(tip)
        button.clicked.connect(callback)
        self.actions.addWidget(button)
        return button

    def reveal(self,key):
        """Open the settings window that has this key, at its row. False when the case has no row for it."""
        name=window_of(self.ident,key)
        if name is not None:
            from .settings_window import show
            if show(self,name,key) is not None:
                return True
        from .start_from import hidden
        scope=self.scope.currentData() or 'master'
        if self.ident=='initialization' and key in hidden(self,scope):
            self.message.setText('Choose “An earlier result” at Start From to see this setting.')
        else:
            self.message.setText(plain_text((place_of(key) or key)+' does not act with the current solver and models.'))
        self.message.show()
        return False

    def open_window(self,name):
        from .settings_window import show
        if show(self,name) is None:
            self.message.setText('These settings do not act with the current solver and models.')
            self.message.show()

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
            self.message.setText('This page already uses the defaults.')
            self.message.show()
            return
        question=plain_text('Remove these settings from '+self.scope.currentText()+'? You can undo this with Ctrl+Z.')
        if not ask_reset(self,question,[place_of(key) or plain_text(key) for key in keys]):
            return
        def change(draft):
            for key in keys:
                draft.unset(key,scope)
        try:
            doc.session.edit('reset '+self.ident,change)
            doc.refresh()
        except ValueError as exc:
            self.message.setText(plain_text(exc))
            self.message.setToolTip(str(exc))
            self.message.show()


def buttons(panel,page,ident):
    for title,name,window in WINDOW_BUTTONS.get(ident,()):
        button=panel.add_action(title,name,lambda _=False,w=window:panel.open_window(w),
                                'Open these settings of the current solver in a window of their own')
        panel.states=[*getattr(panel,'states',()),(button,lambda p,w=window:p.no_window(w))]
    if ident=='numerical_conditions':
        panel.add_action('Reset to Defaults','reset',lambda _=False:panel.reset(),
                         'Remove the settings of this page after confirmation')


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
        from .settings_window import close_all
        close_all(page)
        if ident=='monitors':
            panel.scope.deleteLater()       # it stands on the page itself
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
        listed=getattr(page,'_ui',None) if ident=='monitors' else None
        if listed:                              # the list with its buttons comes first and takes the free height
            at=layout.indexOf(listed.widget)+2
            layout.setStretchFactor(listed.list,1)
            listed.list.setMinimumHeight(156)
        layout.insertWidget(at,panel)
        if listed:                              # the choice of the zone stands at the top, as on the other pages
            layout.insertWidget(layout.indexOf(listed.widget)-1,panel.scope)
        buttons(panel,page,ident)
    if not (ident=='monitors' and hasattr(page,'_ui')) and layout.itemAt(layout.count()-1).spacerItem() is None:
        layout.addStretch()
    panel.reload()
