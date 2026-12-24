"""The SU2 forms of the Boundary Conditions page."""
from PySide6.QtCore import Qt,QTimer,Signal
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QComboBox,QDialog,QDialogButtonBox,QFormLayout,
    QFrame,QGridLayout,QGroupBox,QHBoxLayout,QLabel,QLineEdit,QListWidget,QListWidgetItem,QMessageBox,
    QPushButton,QScrollArea,QVBoxLayout,QWidget)
from su2flow_ui.app import app
from core.su2model.objects.boundary import KIND_BY_NAME
from .boundary_names import shown
from . import boundary_form as form,page_hints
from .own_style import setOwnStyle
from .plain_names import of
from .setting_combo import SettingCombo


def active():
    import su2_results
    window=app.window
    return su2_results.active(window) and getattr(window,'su2_document',None) is not None


def scope_of(region):
    window=app.window
    zones=window.su2_geometry[1].zones
    return form.scope_for(window.su2_document.session.case,[z.zone_id for z in zones],region)


def caption(region,marker):
    """What the marker list shows under a marker's name."""
    if not active():
        return ''
    try:
        return form.caption(app.window.su2_document.session,scope_of(region),marker)
    except ValueError:
        return 'Zone not linked'


def line(region,marker):
    """The second line of a marker in the list and its tooltip: the caption and the values."""
    text=caption(region,marker)
    if not text or text=='Zone not linked':
        return text,text
    session,scope=app.window.su2_document.session,scope_of(region)
    return page_hints.marker_line(session,scope,marker,text),page_hints.marker_tip(session,scope,marker,text)


def region_title(region):
    if not active():
        return region
    return page_hints.region_title(app.window.su2_document.session.case,app.window.su2_geometry[1].zones,region)


class Boxes(QWidget):
    """One captioned box for each value of a record, in SU2 order.

    ``heading`` is the title around the boxes. A single box does not repeat it: the title then has the unit.
    ``key`` and ``dimension`` select the tooltips. ``changed`` tells that the text of a refused box was edited."""
    changed=Signal()

    def __init__(self,cells,values=(),heading=None,key='',dimension=None):
        super().__init__()
        self.cells=list(cells)
        self.hints=[page_hints.box_hint(key,label,dimension) for label,_,_ in self.cells]
        self.fields=[]
        grid=QGridLayout(self)
        grid.setContentsMargins(0,0,0,0)
        for i,(label,kind,options) in enumerate(self.cells):
            value=str(values[i]) if i<len(values) else page_hints.blank(key,label,dimension)
            if kind=='enum':
                field=SettingCombo('',of(key))
                field._cap=140                  # three boxes stand side by side
                field.addItems(list(options))
                field.setPlaceholderText('Select…')
                if value and field.findText(value)<0:
                    field.addItem(value)
                field.setCurrentIndex(field.findText(value) if value else -1)
                field.currentIndexChanged.connect(lambda _,i=i:self.touched(i))
            else:
                unused=label.startswith(form.NOT_USED)
                field=QLineEdit(value or ('0' if unused else ''))
                field.setEnabled(not unused)
                field.textChanged.connect(lambda _,i=i:self.touched(i))
            field.setAccessibleName(label)
            if kind!='enum':
                field.setMinimumWidth(35)
            field.setToolTip(self.hints[i])
            title=QLabel(label,wordWrap=True)
            title.setToolTip(self.hints[i])
            title.setBuddy(field)
            title.setHidden(self.repeats(heading))
            grid.addWidget(field,2*(i//3),i%3)
            grid.addWidget(title,2*(i//3)+1,i%3,Qt.AlignTop)
            grid.setColumnStretch(i%3,1)
            self.fields.append(field)

    def touched(self,i):
        """The user edits a box: its old message no longer applies."""
        field=self.fields[i]
        if isinstance(field,QLineEdit):
            setOwnStyle(field,'')
        field.setToolTip(self.hints[i])
        self.changed.emit()

    def repeats(self,heading):
        """The one caption is the heading again, with or without a unit."""
        if heading is None or len(self.cells)!=1:
            return False
        label=self.cells[0][0]
        return label==heading or label.startswith(heading+' (')

    def texts(self):
        return [f.currentText() if isinstance(f,QComboBox) else f.text() for f in self.fields]

    def values(self):
        result=[]
        for cell,field,text in zip(self.cells,self.fields,self.texts()):
            try:
                result+=form.convert([cell],[text])
            except ValueError as exc:
                self.refuse(field,exc)
                raise
        return result

    def refuse(self,field,exc):
        if isinstance(field,QLineEdit):
            field.setStyleSheet('border: 1px solid #d9534f')
        field.setToolTip(str(exc))
        field.setFocus()


class BoundaryDialog(QDialog):
    def __init__(self,parent,document,scope,marker,markers,kind=None,everywhere=(),python=False):
        super().__init__(parent)
        self.document,self.session=document,document.session
        self.marker,self.markers,self.everywhere,self.home=marker,markers,everywhere,scope
        self.python=python
        self.scope,self.current=form.condition(self.session,scope,marker)
        pair=(self.current or {}).get('kind') in form.INTERFACES
        if pair:
            self.scope=scope        # the pair sits in Master, another condition goes to the zone
        self.setWindowTitle('SU2 boundary condition · '+marker)
        self.setMinimumWidth(460)
        outer=QVBoxLayout(self)
        area=QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        body=QWidget()
        self.column=QVBoxLayout(body)
        area.setWidget(body)
        outer.addWidget(area)
        if pair and scope!='master':
            self.column.addWidget(QLabel('This pair is set in the Master configuration. Another condition goes to '
                                         'the list that this zone uses.',
                                         wordWrap=True))
        if self.scope!=scope:
            self.column.addWidget(QLabel('Set in the Master configuration. Changes apply to every zone that uses its '
                                         'list. A list that this zone has of its own changes only here.',
                                         wordWrap=True))
        old=(self.current or {}).get('kind')
        top=QFormLayout()
        self.kind=QComboBox()
        self.kind.setObjectName('su2_boundary_kind')
        self.kind.addItem('No SU2 condition',None)
        for item in form.kinds(self.session,self.scope,old):
            self.kind.addItem(item.label,item.name)
        if old and old not in KIND_BY_NAME:
            self.kind.addItem(old.replace('_',' ').capitalize(),old)
        choice=self.kind.findData(kind) if kind else -1
        self.kind.setCurrentIndex(choice if choice>=0 else max(0,self.kind.findData(old)))
        top.addRow('Condition',self.kind)
        self.column.addLayout(top)
        self.holder=None
        self.notice=QLabel(wordWrap=True)
        self.notice.hide()
        self.roles={}
        group=QGroupBox('Use this boundary for')
        line=QHBoxLayout(group)
        held=(self.current or {}).get('roles',())
        for name,title in form.ROLES:
            box=self.roles[name]=QCheckBox(title)
            box.setChecked(name in held)
            line.addWidget(box)
        self.column.addWidget(group)
        self.column.addWidget(self.notice)
        self.column.addStretch()
        self.error=QLabel(wordWrap=True)
        self.error.hide()
        outer.addWidget(self.error)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)
        self.drafts={}
        self.shown=None
        self.kind.currentIndexChanged.connect(self.build)
        self.build()
        self.resize(560,560)

    def remember(self):
        if self.shown and self.values is not None:
            self.drafts[self.shown]=dict(
                values=self.values.texts(),type=self.type.currentText() if self.type else '',
                partner=self.partner.currentText() if self.partner else '',
                optional={e['field']:(e['box'].isChecked(),e['editor'].texts()) for e in self.optional})

    def build(self,*_):
        """Entries stay in memory when the condition or its type changes."""
        self.remember()
        self.error.hide()
        if self.holder is not None:
            self.column.removeWidget(self.holder)
            self.holder.hide()
            self.holder.deleteLater()
        kind=self.kind.currentData()
        self.shown=kind
        self.holder=QWidget()
        self.column.insertWidget(1,self.holder)
        rows=QFormLayout(self.holder)
        rows.setContentsMargins(0,0,0,0)
        rows.setRowWrapPolicy(QFormLayout.WrapAllRows)
        self.values=self.partner=self.type=None
        self.optional=[]
        spec=KIND_BY_NAME.get(kind)
        draft=self.drafts.get(kind,{})
        self.warn()
        if spec is None:
            return
        self.key=spec.key
        self.index,values=form.row(self.session,self.scope,spec.key,self.marker)
        values=values[2 if spec.partner else 1:]
        if spec.partner:
            self.partner=QComboBox()
            offered=self.everywhere if kind in form.INTERFACES and self.everywhere else self.markers
            self.partner.addItems([m for m in offered if m!=self.marker])
            partner=(self.current or {}).get('partner') if (self.current or {}).get('kind')==kind else None
            partner=draft.get('partner') or partner
            if partner and self.partner.findText(partner)<0:
                self.partner.addItem(partner)
            self.partner.setPlaceholderText('Select…')
            self.partner.setCurrentIndex(self.partner.findText(partner) if partner else -1)
            self.partner.currentIndexChanged.connect(self.warn)
            self.partner.currentIndexChanged.connect(self.error.hide)
            self.warn()
            rows.addRow('Partner boundary',self.partner)
        choice=form.aligned(self.session,self.scope,kind)
        if choice:
            field,key,options=choice
            self.type=SettingCombo('',of(key))
            self.type.addItems(options)
            self.type.setObjectName('su2_boundary_type')
            old=draft.get('type') or (self.current or {}).get(field)
            if old and self.type.findText(old)<0:
                self.type.addItem(old)
            self.type.setPlaceholderText('Select…')
            self.type.setCurrentIndex(self.type.findText(old) if old else -1)
            self.type_field=field
            self.type.currentIndexChanged.connect(self.place)
            self.type.currentIndexChanged.connect(self.error.hide)
            rows.addRow('Type',self.type)
        self.slot=QVBoxLayout()
        rows.addRow(self.slot)
        self.place(source=draft.get('values',values))
        for name,key,title in form.extras(self.session,self.home,kind):
            index,record=form.row(self.session,self.home,key,self.marker)
            box=QGroupBox(title)
            box.setCheckable(True)
            box.setChecked(bool(record))
            box.setToolTip('Check the box to set these values for this boundary.')
            QVBoxLayout(box)
            entry=dict(title=title,field=name,key=key,index=index,box=box,had=bool(record),editor=None)
            if name in draft.get('optional',{}):
                checked,texts=draft['optional'][name]
                box.setChecked(checked)
                record=(self.marker,'',*texts) if key in form.PAIRED else (self.marker,*texts)
            self.fill(entry,record)
            rows.addRow(box)
            self.optional.append(entry)

    def warn(self,*_):
        """Say what a change removes or leaves behind before OK."""
        kind=self.kind.currentData()
        partner=self.partner.currentText() if self.partner else None
        lost=form.consequences(self.session,self.scope,self.marker,kind,partner)
        text=['This change also removes: '+', '.join(lost)+'. You can undo it.'] if lost else []
        text+=form.order(self.session,self.scope,self.marker,kind,partner)
        text+=form.notes(self.session,self.scope,self.marker,kind)
        if self.python:
            listed=self.marker in map(str,self.session.case.get('MARKER_PYTHON_CUSTOM',self.scope).value or ())
            text.append((f'{self.marker} is in the list “Python Custom Boundary”. A Python program sets its values during the run. ' if listed
                         else f'{self.marker} is not in the list “Python Custom Boundary”. ')+
                        'Change this list in SU2 settings on this page, under Boundary Roles.')
        self.notice.setText(shown('\n'.join(text)))
        self.notice.setVisible(bool(text))

    def place(self,*_,source=None):
        """Captions and units follow the selected type. Numbers stay as typed."""
        texts=source if source is not None else (self.values.texts() if self.values else ())
        if self.values is not None:
            self.slot.removeWidget(self.values)
            self.values.hide()
            self.values.deleteLater()
        prefix=(self.marker,'') if KIND_BY_NAME[self.shown].partner else (self.marker,)
        cells=form.boxes(self.session,self.scope,self.key,self.index,(*prefix,*texts),
                         self.type.currentText() if self.type else None)
        self.values=Boxes(cells,texts,key=self.key,dimension=self.session.case.mesh_dimension(self.scope))
        self.values.changed.connect(self.error.hide)
        self.slot.addWidget(self.values)
        for field in self.values.fields:
            if isinstance(field,QComboBox):
                field.activated.connect(lambda _:QTimer.singleShot(0,self,self.place))

    def fill(self,entry,record):
        skip=2 if entry['key'] in form.PAIRED else 1
        cells=form.boxes(self.session,self.home,entry['key'],entry['index'],tuple(record))
        texts=tuple(record[skip:])
        if entry['editor'] is not None:
            entry['editor'].hide()
            entry['editor'].deleteLater()
        entry['editor']=Boxes(cells,texts,entry['title'],entry['key'])
        entry['editor'].changed.connect(self.error.hide)
        entry['box'].setTitle(cells[0][0] if entry['editor'].repeats(entry['title']) else entry['title'])
        entry['box'].layout().addWidget(entry['editor'])
        for field in entry['editor'].fields:
            if isinstance(field,QComboBox):
                def changed(_,entry=entry):
                    head=(self.marker,'') if entry['key'] in form.PAIRED else (self.marker,)
                    self.fill(entry,(*head,*entry['editor'].texts()))
                field.activated.connect(lambda i,run=changed:QTimer.singleShot(0,self,lambda:run(i)))

    def save(self):
        self.error.hide()
        try:
            kind=self.kind.currentData()
            values,optional={},{}
            if kind in KIND_BY_NAME:
                values=form.named(kind,self.values.values())
                if self.partner is not None:
                    if not self.partner.currentText():
                        raise ValueError('Choose the partner boundary.')
                    values['partner']=self.partner.currentText()
                if self.type is not None:
                    if not self.type.currentText():
                        raise ValueError('Choose the type for this boundary.')
                    values[self.type_field]=self.type.currentText()
                for entry in self.optional:
                    if entry['box'].isChecked():
                        optional[entry['field']]=form.companion(entry['field'],entry['editor'].values())
                    elif entry['had']:
                        optional[entry['field']]=None
            roles=[name for name,box in self.roles.items() if box.isChecked()]
            form.apply(self.session,self.home if kind in form.INTERFACES else self.scope,self.marker,kind,values,
                       optional,roles,home=self.home)
        except Exception as exc:
            place=getattr(exc,'place',None)
            if place is not None and self.values is not None and getattr(exc,'key','')==self.key:
                place+=self.values.cells[0][1]=='enum'         # the type stands before the numbers
                if place<len(self.values.fields):
                    self.values.refuse(self.values.fields[place],exc)
            self.error.setText(shown(exc))
            self.error.show()
            return
        self.document.refresh()
        self.accept()


class CopyDialog(QDialog):
    def __init__(self,parent,document,scope,marker,markers):
        super().__init__(parent)
        self.document,self.scope,self.marker=document,scope,marker
        self.setWindowTitle('Copy SU2 condition · '+marker)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Replace the condition on the checked boundaries with '+
                                form.caption(document.session,scope,marker)+'.'+
                                (' The list has the boundaries of this zone. Another zone has its own configuration.'
                                 if document.session.case.zone_scopes() else ''),wordWrap=True))
        self.list=QListWidget()
        self.list.setSelectionMode(QAbstractItemView.NoSelection)
        for name in markers:
            if name==marker:
                continue
            item=QListWidgetItem(name+' · '+form.caption(document.session,scope,name),self.list)
            item.setData(Qt.UserRole,name)
            item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
        layout.addWidget(self.list)
        self.notice=QLabel(wordWrap=True)
        self.notice.hide()
        layout.addWidget(self.notice)
        self.list.itemChanged.connect(self.warn)
        self.error=QLabel(wordWrap=True)
        self.error.hide()
        layout.addWidget(self.error)
        box=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText('Copy')
        box.accepted.connect(self.save)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def targets(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState()==Qt.Checked]

    def warn(self,*_):
        """Name everything a copy takes away, apart from the condition itself."""
        self.error.hide()
        session,text=self.document.session,[]
        try:
            for row in form.copy_losses(session,self.scope,self.marker,self.targets()):
                text.append(f'{row[0]}: also removes '+', '.join(row[1])+'. You can undo it.' if row[1] else '')
                text+=row[2]
        except ValueError as exc:
            text=[str(exc)]
        text=[t for t in text if t]
        self.notice.setText(shown('\n'.join(text)))
        self.notice.setVisible(bool(text))

    def save(self):
        targets=self.targets()
        try:
            form.copy(self.document.session,self.scope,self.marker,targets)
        except Exception as exc:
            self.error.setText(shown(exc))
            self.error.show()
            return
        self.document.refresh()
        self.accept()


class Summary(QWidget):
    """Status line above the tree. The document refreshes it with the other SU2 groups."""
    def __init__(self,page,document):
        super().__init__(page)
        self.setObjectName('su2_boundary_summary')
        self.page,self.document=page,document
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        self.message=QLabel(wordWrap=True)
        row.addWidget(self.message,1)
        self.revert=QPushButton('Revert pending edits…')
        self.revert.clicked.connect(document.revert_pending)
        self.revert.hide()
        row.addWidget(self.revert)
        document.groups.append(self)

    def reload(self,*_):
        self.revert.setVisible(bool(self.document.pending))
        if not active():
            self.message.setText('Load an SU2 mesh to assign SU2 conditions here.')
            return
        missing=[]
        tree=self.page._ui.boundaries
        for i in range(tree.topLevelItemCount()):
            group=tree.topLevelItem(i)
            if tree.topLevelItemCount()>1 and group.childCount():
                group.setText(0,region_title(group.child(0).rname))
                group.setToolTip(0,group.text(0))
        for item in self.page._boundaries.values():
            try:
                text=form.caption(self.document.session,scope_of(item.rname),item.bcname())
            except ValueError as exc:
                self.message.setText(shown(exc))
                return
            if text=='No SU2 condition':
                missing.append(item.bcname())
            if item.hasWidget():
                item.widget()._showType()
        from .structural_check import missing_text
        self.message.setText(shown(missing_text(self.document.session.case,missing) if missing else
                             'Every boundary has an SU2 condition.'))


def attach(page,document):
    summary=getattr(page,'su2_summary',None)
    from .desktop_native import valid
    if valid(summary) and summary.document is not document:
        summary.setParent(None)
        summary.deleteLater()
        summary=None
    if not valid(summary):
        page.su2_summary=summary=Summary(page,document)
        page.layout().insertWidget(2,summary)
    summary.reload()
    page._updateEditEnabled()


def selected(page):
    tree=page._ui.boundaries
    item=tree.currentItem()
    return item if item is not None and tree.indexOfTopLevelItem(item)==-1 else None


def open_form(page,item=None,kind=None,copying=False,choose=False,python=False):
    item=item or selected(page)
    if item is None:
        return
    if not active():
        QMessageBox.information(page,'SU2 boundary condition','Load an SU2 mesh first.')
        return
    document=app.window.su2_document
    if document.pending:
        QMessageBox.information(page,'SU2 boundary condition',
                                'Apply or revert pending SU2 edits before changing a boundary condition.')
        return
    try:
        scope=scope_of(item.rname)
    except ValueError as exc:
        QMessageBox.information(page,'SU2 boundary condition',shown(exc))
        return
    markers=[i.bcname() for i in page._boundaries.values() if i.rname==item.rname]
    if copying:
        page.su2_dialog=CopyDialog(page,document,scope,item.bcname(),markers)
    else:
        everywhere=list(dict.fromkeys(i.bcname() for i in page._boundaries.values()))
        page.su2_dialog=BoundaryDialog(page,document,scope,item.bcname(),markers,kind,everywhere,python)
    page.su2_dialog.open()
    if choose:
        page.su2_dialog.kind.setFocus()
