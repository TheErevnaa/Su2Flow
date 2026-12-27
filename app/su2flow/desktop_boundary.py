"""The SU2 forms of the Boundary Conditions page."""
from PySide6.QtCore import Qt,QTimer,Signal
from PySide6.QtWidgets import (QAbstractItemView,QComboBox,QDialog,QDialogButtonBox,QFormLayout,
    QFrame,QGroupBox,QLabel,QLineEdit,QListWidget,QListWidgetItem,QMessageBox,
    QScrollArea,QVBoxLayout,QWidget)
from su2flow_ui.app import app
from su2flow_ui.view.widgets.combo_items import setComboItemEnabled
from su2flow_ui.view.widgets.layout_sizing import FormColumns,grow_window,place_window
from core.su2model.objects.boundary import KIND_BY_NAME
from .boundary_names import shown
from . import boundary_form as form,boundary_layout,inlet_profile,page_hints,type_menu
from .boundary_support import COMPRESSIBLE,DG,NEMO
from .box_need import BOX_WIDTH
from .field_errors import corrections,mark
from .list_fields import turbulence_parts
from .flame_labels import INACTIVE,REASON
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

    The name stands at the left of its box, see boundary_layout. ``condition`` gives the groups. ``key`` and ``dimension`` select the tooltips. ``changed`` tells that the text of a refused box was edited."""
    changed=Signal()

    def __init__(self,cells,values=(),key='',dimension=None,condition=None):
        super().__init__()
        self.limit=lambda value:''                 # a further rule of the window for one number
        self.cells=list(cells)
        self.hints=[page_hints.box_hint(key,label,dimension) for label,_,_ in self.cells]
        self.fields=[]
        skipped=[]                              # a box that is not used takes no row
        for i,(label,kind,options) in enumerate(self.cells):
            value=str(values[i]) if i<len(values) else page_hints.blank(key,label,dimension)
            hidden=form.not_used(label)
            unused=hidden or INACTIVE in label
            if kind=='enum':
                if unused and not value:
                    value='FLUX'                # a wall value that SU2 does not use, see flame_labels
                field=SettingCombo('',of(key))
                field.addItems(list(options))
                field.setPlaceholderText('Select…')
                if value and field.findText(value)<0:
                    field.addItem(value)
                field.setCurrentIndex(field.findText(value) if value else -1)
                field.currentIndexChanged.connect(lambda _,i=i:self.touched(i))
                field.setEnabled(not unused)
            else:
                field=QLineEdit(value or ('0' if unused else ''))
                field.setEnabled(not unused)
                field.textChanged.connect(lambda _,i=i:self.touched(i))
            field.setAccessibleName(label)
            if kind!='enum':
                field.setMinimumWidth(BOX_WIDTH)
                field.setProperty('su2_help',self.hints[i])
            field.setToolTip(self.hints[i])
            self.fields.append(field)
            if hidden:                          # its number stays in the record
                field.setParent(self)
                field.hide()
                skipped.append(i)
        self.names=boundary_layout.build(self,condition,[label for label,_,_ in self.cells],self.fields,self.hints,skipped)
        if any(INACTIVE in label for label,_,_ in self.cells):
            self.layout().addWidget(QLabel(REASON,wordWrap=True))

    def touched(self,i):
        """The user edits a box. The line at a number box is asked again by field_errors.mark."""
        if not isinstance(self.fields[i],QLineEdit):
            self.fields[i].setToolTip(self.hints[i])
        self.changed.emit()

    def texts(self):
        return [f.currentText() if isinstance(f,QComboBox) else f.text() for f in self.fields]

    def record(self):
        """The texts to store. A number that is not used and is not one stays out of the way as 0."""
        texts=self.texts()
        for i,(label,kind,_) in enumerate(self.cells):
            if form.not_used(label) and kind!='enum' and self.problem(self.fields[i]):
                texts[i]='0'
        return texts

    def problem(self,field):
        """What is wrong with the entry of one box, or ''."""
        i=self.fields.index(field)
        try:
            found=form.convert([self.cells[i]],[self.texts()[i]])
        except ValueError as exc:
            return str(exc)
        return self.limit(found[0]) if self.cells[i][1]=='float' else ''

    def values(self):
        """All values. Every wrong box is marked, and the error names the first one."""
        found=['' if form.not_used(cell[0]) else self.problem(field) for field,cell in zip(self.fields,self.cells)]
        for field,text in zip(self.fields,found):
            self.refuse(field,text)
        self.wrong=[field for field,text in zip(self.fields,found) if text]
        if self.wrong:
            raise ValueError(next(filter(None,found)))
        return form.convert(self.cells,self.record())

    def refuse(self,field,text):
        if isinstance(field,QLineEdit):
            mark([field],[str(text)],self.problem)
        else:
            field.setToolTip(str(text) or self.hints[self.fields.index(field)])


class BoundaryDialog(QDialog):
    def __init__(self,parent,document,scope,marker,markers,kind=None,everywhere=(),partners=None):
        super().__init__(parent)
        self.find_partners,self.found_partners=partners,None        # see offer_partners
        self.document,self.session=document,document.session
        self.marker,self.markers,self.everywhere,self.home=marker,markers,everywhere,scope
        self.scope,self.current=form.condition(self.session,scope,marker)
        pair=(self.current or {}).get('kind') in form.INTERFACES
        if pair:
            self.scope=scope        # the pair sits in Master, another condition goes to the zone
        self.setWindowTitle('Boundary condition · '+marker)
        self.setMinimumWidth(460)
        outer=QVBoxLayout(self)
        area=QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        body=QWidget()
        self.column=QVBoxLayout(body)
        self.lines=FormColumns.of(body,['M'*60],lambda:self.width()-30)        # all boxes start on one line, the same for every condition
        area.setWidget(body)
        outer.addWidget(area)
        if pair and scope!='master':
            self.column.addWidget(QLabel('This pair is set for the whole case. Another condition goes to '
                                         'the list that this zone uses.',
                                         wordWrap=True))
        if self.scope!=scope:
            self.column.addWidget(QLabel('Set for the whole case. Changes apply to every zone that uses its '
                                         'list. A list that this zone has of its own changes only here.',
                                         wordWrap=True))
        old=(self.current or {}).get('kind')
        top=QFormLayout()
        self.kind=QComboBox()
        self.kind.setObjectName('su2_boundary_kind')
        self.kind.addItem('No condition set',None)
        for item in form.kinds(self.session,self.scope,old):
            self.kind.addItem(item.label,item.name)
        if old and old not in KIND_BY_NAME:
            self.kind.addItem(old.replace('_',' ').capitalize(),old)
        choice=0 if kind==type_menu.NONE else self.kind.findData(kind) if kind else -1
        self.kind.setCurrentIndex(choice if choice>=0 else max(0,self.kind.findData(old)))
        top.addRow('Condition',self.kind)
        self.column.addLayout(top)
        self.below=self.column.count()          # the rows of the condition stand below its name, also with a note above
        self.holder=None
        self.notice=QLabel(wordWrap=True)
        self.notice.hide()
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
        self.resize(560,self.sizeHint().height())

    def remember(self):
        if self.shown and self.values is not None:
            self.drafts[self.shown]=dict(
                values=self.values.texts(),type=self.type.currentText() if self.type else '',
                partner=self.partner.currentText() if self.partner else '',
                disk=self.disk.texts() if self.disk else None,source=self.source.texts() if self.source else None,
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
        self.column.insertWidget(self.below,self.holder)
        column=QVBoxLayout(self.holder)
        column.setContentsMargins(0,0,0,0)
        head=QWidget()                          # partner, type and the kind of a disk
        rows=QFormLayout(head)
        rows.setContentsMargins(0,0,0,0)
        column.addWidget(head)
        self.values=self.partner=self.partner_note=self.type=self.disk=self.source=None
        self.optional=[]
        spec=KIND_BY_NAME.get(kind)
        draft=self.drafts.get(kind,{})
        self.warn()
        if spec is None:
            return
        self.key=spec.key
        self.index,values=form.row(self.session,self.scope,spec.key,self.marker)
        values=values[2 if spec.partner else 1:]
        if kind=='actuator_disk' and 'ACTDISK_TYPE' in self.session.active[self.scope]:
            from .desktop_disk import DiskKind
            self.disk=DiskKind(self.session,self.scope,rows,draft.get('disk'))
            self.disk.changed.connect(self.place)
            self.disk.changed.connect(self.disk_groups)
            self.disk.changed.connect(self.error.hide)
            self.disk.changed.connect(self.warn)
        if kind in inlet_profile.KINDS and inlet_profile.USE in self.session.active[self.home]:
            self.source=inlet_profile.ProfileSource(self.session,self.scope,rows,draft.get('source'))
            self.source.changed.connect(self.from_file)
            self.source.changed.connect(self.error.hide)
        if spec.partner:
            self.partner=QComboBox()
            self.partner.setObjectName('su2_boundary_partner')
            self.offer_partners(kind)
            partner=(self.current or {}).get('partner') if (self.current or {}).get('kind')==kind else None
            partner=draft.get('partner') or partner
            if partner and self.partner.findText(partner)<0:
                self.partner.addItem(partner)
            self.partner.setPlaceholderText('Select…')
            self.partner.setCurrentIndex(self.partner.findText(partner) if partner else -1)
            self.partner.currentIndexChanged.connect(self.warn)
            self.partner.currentIndexChanged.connect(self.error.hide)
            rows.addRow('Partner boundary',self.partner)
            self.partner_note=QLabel(wordWrap=True)
            self.partner_note.setObjectName('su2_partner_note')
            rows.addRow(self.partner_note)
            self.warn()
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
        column.addLayout(self.slot)
        self.place(source=draft.get('values',values))
        for name,key,title in form.extras(self.session,self.home,kind):
            index,record=form.row(self.session,self.home,key,self.marker)
            fixed=name=='inlet_turbulent'           # always there, in use when it has a number
            box=inlet_profile.Turbulence(boundary_layout.TITLES[name]) if fixed else QGroupBox(boundary_layout.TITLES.get(name,title))
            if not fixed:
                box.setCheckable(True)
                box.setChecked(bool(record))
                box.setToolTip('Check the box to set these values for this boundary.')
            QVBoxLayout(box)
            entry=dict(title=title,field=name,key=key,index=index,box=box,had=bool(record),editor=None)
            if name in draft.get('optional',{}):
                checked,texts=draft['optional'][name]
                if not fixed:
                    box.setChecked(checked)
                record=(self.marker,'',*texts) if key in form.PAIRED else (self.marker,*texts)
            record,dropped=self.other_model(entry,record)
            self.fill(entry,record)
            if fixed:
                box.grey(entry['editor'],self.session.case,self.home)
            if dropped:
                box.layout().addWidget(QLabel(dropped,wordWrap=True,objectName='su2_other_model_values'))
            box.toggled.connect(lambda on,entry=entry:self.unused(entry,on))
            column.addWidget(box)
            self.optional.append(entry)
        said=inlet_profile.no_model(self.session.case,self.home,kind)
        if said:
            column.addWidget(QLabel(said,wordWrap=True,objectName='su2_no_turbulence'))
        self.disk_groups()
        self.from_file()
        QTimer.singleShot(0,self,lambda:grow_window(self))      # rows of another condition

    def other_model(self,entry,record):
        """Turbulence numbers that were typed for another model. They would be read with another meaning."""
        parts=turbulence_parts(self.session.case,self.home)
        if entry['field']!='inlet_turbulent' or not parts or not record or len(record)-1==len(parts):
            return record,''
        values=' and '.join(map(str,record[1:]))
        model=str(self.session.case.get('KIND_TURB_MODEL',self.home).value)
        model=of('KIND_TURB_MODEL').get(model,model)
        take=f'{len(parts)} value'+('s' if len(parts)>1 else '')
        return (record[0],),(f'The case holds {values} for this boundary. The turbulence model {model} takes {take}, so '
                             'these numbers are not shown. OK removes them. Enter new ones, or leave the boxes empty.')

    def from_file(self):
        """SU2 does not read the turbulence of a boundary while a file gives the inlets. The record stays."""
        for entry in self.optional:
            if self.source is not None and entry['field']=='inlet_turbulent':
                entry['box'].setVisible(not self.source.on())

    def disk_groups(self):
        """The two groups of a blade element disk. They belong to that kind only, which needs both."""
        for entry in self.optional:
            if self.disk is not None and entry['field'] in form.DISK:
                entry['box'].setVisible(self.disk.kind()=='BLADE_ELEMENT')

    def offer_partners(self,kind):
        """An interface joins two zones: only boundaries of other zones, those that touch this one first."""
        if kind not in form.INTERFACES or self.find_partners is None:
            offered=self.everywhere if kind in form.INTERFACES and self.everywhere else self.markers
            self.partner.addItems([m for m in offered if m!=self.marker])
            return
        if self.found_partners is None:         # measured once for each window
            self.found_partners=self.find_partners()
        near,far=self.found_partners
        for name,gap in near:
            self.partner.addItem(name)
            self.partner.setItemData(self.partner.count()-1,f'Touches {self.marker}. The mean gap is {gap:.3g} in mesh units.',Qt.ToolTipRole)
        if far:
            self.partner.addItem('Not touching')
            setComboItemEnabled(self.partner,self.partner.count()-1,False)
            self.partner.addItems(far)

    def unused(self,entry,on):
        """A group that is switched off asks for nothing."""
        self.error.hide()
        if not on:
            for field in entry['editor'].fields:
                entry['editor'].refuse(field,'')

    def read(self,editor):
        """The values of one group of boxes. All wrong boxes are collected, so that OK names every one."""
        try:
            return editor.values()
        except ValueError:
            self.wrong+=editor.wrong
            return None

    def correct(self,boxes):
        """Go to the first wrong box. The reason stands below each box, the number of them beside OK."""
        from .keep_place import area_of,show
        show(area_of(boxes[0]),boxes[0])
        boxes[0].setFocus()
        self.error.setText(corrections(len(boxes)))
        self.error.show()

    def warn(self,*_):
        """Say what a change removes or leaves behind before OK."""
        kind=self.kind.currentData()
        partner=self.partner.currentText() if self.partner else None
        lost=form.consequences(self.session,self.scope,self.marker,kind,partner)
        if self.partner is not None:
            held=form.partner_condition(self.session,self.scope,self.marker,kind,partner) if partner else None
            theirs=[name for name in lost if name.endswith(' on '+partner)] if held else []
            lost=[name for name in lost if name not in theirs]
            say=held[0]+('' if held[1] else ' OK replaces this condition'+(
                ' and removes '+', '.join(theirs[1:]) if theirs[1:] else '')+'. You can undo it.') if held else ''
            if not self.partner.count():
                say='The mesh has no other boundary to join.'
            self.partner_note.setText(shown(say))
            self.partner_note.setVisible(bool(say))
        text=['This change also removes: '+', '.join(lost)+'. You can undo it with Ctrl+Z.'] if lost else []
        text+=form.order(self.session,self.scope,self.marker,kind,partner)
        text+=form.notes(self.session,self.scope,self.marker,kind,partner,True)
        if self.marker in map(str,self.session.case.get('MARKER_PYTHON_CUSTOM',self.scope).value or ()):
            text.append(f'{self.marker} is in the list “Boundary Values from a Python Script”. A Python program sets its values during the run. '
                        'Change this list under More settings on this page, under Boundaries with extra functions.')
        text+=self.other_disks()
        self.notice.setText(shown('\n'.join(text)))
        self.notice.setVisible(bool(text))

    def other_disks(self):
        """The kind holds for all disks, and the numbers of the others take its meaning."""
        if self.disk is None:
            return []
        case=self.session.case
        stored=str(case.get('ACTDISK_TYPE',self.scope).value)
        if self.disk.kind()==stored:
            return []
        others=[' and '.join(names) for row in case.get('MARKER_ACTDISK',self.scope).value or ()
                if self.marker not in (names:=list(map(str,form.names_of(row))))]
        if not others:
            return []
        return [f'The kind changes for every actuator disk. The numbers of the disk {"; ".join(others)} stay as typed and '
                'will be read with the new meaning. Open each of these disks and check its values.']

    def place(self,*_,source=None):
        """Captions and units follow the selected type. Numbers stay as typed."""
        texts=source if source is not None else (self.values.texts() if self.values else ())
        if self.values is not None:
            self.slot.removeWidget(self.values)
            self.values.hide()
            self.values.deleteLater()
        prefix=(self.marker,'') if KIND_BY_NAME[self.shown].partner else (self.marker,)
        cells=form.boxes(self.session,self.scope,self.key,self.index,(*prefix,*texts),
                         self.type.currentText() if self.type else self.disk.kind() if self.disk else None)
        self.values=Boxes(cells,texts,key=self.key,dimension=self.session.case.mesh_dimension(self.scope),condition=self.shown)
        self.values.limit=self.pressure_limit
        self.values.changed.connect(self.error.hide)
        if not cells and not (self.partner or self.type or self.disk or form.extras(self.session,self.home,self.shown)):
            self.values.layout().addWidget(QLabel('This condition needs no values.',objectName='su2_no_values'))
        self.slot.addWidget(self.values)
        for field in self.values.fields:
            if isinstance(field,QComboBox):
                field.activated.connect(lambda _:QTimer.singleShot(0,self,self.place))

    def pressure_limit(self,value):
        """The back pressure of a compressible solver is absolute. The incompressible one is a gauge pressure."""
        solver=self.session.case.get('SOLVER',self.scope).value
        if self.shown!='outlet' or solver not in (*COMPRESSIBLE,*NEMO,*DG) or value>0:
            return ''
        return ('The back pressure is an absolute pressure and must be above 0. '
                'Standard air at sea level is 101325 Pa (2116.2 lbf/ft²).')

    def fill(self,entry,record):
        skip=2 if entry['key'] in form.PAIRED else 1
        cells=form.boxes(self.session,self.home,entry['key'],entry['index'],tuple(record))
        texts=tuple(record[skip:])
        if entry['editor'] is not None:
            entry['editor'].hide()
            entry['editor'].deleteLater()
        entry['editor']=Boxes(cells,texts,entry['key'])
        entry['editor'].changed.connect(self.error.hide)
        entry['box'].layout().addWidget(entry['editor'])
        for field in entry['editor'].fields:
            if isinstance(field,QComboBox):
                def changed(_,entry=entry):
                    head=(self.marker,'') if entry['key'] in form.PAIRED else (self.marker,)
                    self.fill(entry,(*head,*entry['editor'].texts()))
                field.activated.connect(lambda i,run=changed:QTimer.singleShot(0,self,lambda:run(i)))

    def count_values(self):
        """An empty box of a flame or species row says how many values the model takes, as the check before a run does."""
        from .species_inlets import INLETS,WALLS,count_text
        for e in self.optional:
            if e['key'] not in (INLETS,WALLS) or not e['box'].isChecked():
                continue
            numbers=[f for f in e['editor'].fields if isinstance(f,QLineEdit)]
            empty=[f for f in numbers if not f.text().strip()]
            for field in empty:
                e['editor'].refuse(field,count_text(e['key'],self.marker,len(numbers),len(numbers)-len(empty)))

    def may_replace(self,kind,partner):
        """Ask before the partner loses a condition of its own."""
        held=form.partner_condition(self.session,self.scope,self.marker,kind,partner)
        return held is None or held[1] or QMessageBox.question(
            self,self.windowTitle(),held[0]+' Replace it?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

    def save(self):
        self.error.hide()
        self.wrong=[]
        try:
            kind=self.kind.currentData()
            values,optional={},{}
            if kind in KIND_BY_NAME:
                values=self.read(self.values)
                shown_groups=[e for e in self.optional if not e['box'].isHidden()]      # a hidden one keeps its record
                extra={e['field']:self.read(e['editor']) for e in shown_groups if e['box'].isChecked()}
                if self.disk is not None:
                    self.wrong+=self.disk.wrong()
                if self.source is not None:
                    self.wrong+=self.source.wrong()
                if self.wrong:
                    self.count_values()
                    self.correct(self.wrong)
                    return
                values=form.named(kind,values)
                if self.partner is not None:
                    if not self.partner.currentText():
                        raise ValueError('Choose the partner boundary.')
                    values['partner']=self.partner.currentText()
                if self.type is not None:
                    if not self.type.currentText():
                        raise ValueError('Choose the type for this boundary.')
                    values[self.type_field]=self.type.currentText()
                if self.disk is not None and self.disk.kind()=='BLADE_ELEMENT':
                    missing=[e['title'] for e in shown_groups if e['field'] in form.DISK and not e['box'].isChecked()]
                    if missing:
                        raise ValueError('Blade element method also needs '+' and '.join(missing)+'.')
                for entry in shown_groups:
                    if entry['box'].isChecked():
                        optional[entry['field']]=form.companion(entry['field'],extra[entry['field']])
                    elif entry['had']:
                        optional[entry['field']]=None
            if self.partner is not None and not self.may_replace(kind,values['partner']):
                return
            form.apply(self.session,self.home if kind in form.INTERFACES else self.scope,self.marker,kind,values,
                       optional,None,home=self.home,linked=True,
                       settings=(self.disk or self.source).settings() if self.disk or self.source else ())
        except Exception as exc:
            place=getattr(exc,'place',None)
            if place is not None and self.values is not None and getattr(exc,'key','')==self.key:
                place+=self.values.cells[0][1]=='enum'         # the type stands before the numbers
                if place<len(self.values.fields):
                    self.values.refuse(self.values.fields[place],exc)
                    self.correct([self.values.fields[place]])
                    return
            editor=next((e['editor'] for e in self.optional if e['key']==getattr(exc,'key','') and e['box'].isChecked()),None)
            if place is not None and editor is not None and place<len(editor.fields):
                editor.refuse(editor.fields[place],exc)
                self.correct([editor.fields[place]])
                return
            self.error.setText(shown(exc))
            self.error.show()
            return
        self.document.refresh()
        self.accept()


class CopyDialog(QDialog):
    def __init__(self,parent,document,scope,marker,markers):
        super().__init__(parent)
        self.document,self.scope,self.marker=document,scope,marker
        self.setWindowTitle('Copy boundary condition · '+marker)
        layout=QVBoxLayout(self)
        refused=form.copy_refusal(document.session,scope,marker)
        layout.addWidget(QLabel(shown(refused) if refused else
                                'Replace the condition on the checked boundaries with '+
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
        box.button(QDialogButtonBox.Ok).setEnabled(not refused)
        self.list.setEnabled(not refused)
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
                text.append(f'{row[0]}: also removes '+', '.join(row[1])+'. You can undo it with Ctrl+Z.' if row[1] else '')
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
        row=QVBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        self.message=QLabel(wordWrap=True)
        row.addWidget(self.message)
        from .optimization_pages import LinkLine
        self.uses=LinkLine()                    # forces and averages are chosen on the page Monitors
        self.uses.setObjectName('su2_uses_link')
        self.uses.linkActivated.connect(lambda _:page.window().navigateToMenu('MENU_SOLUTION_MONITORS'))
        self.uses.hide()
        row.addWidget(self.uses)
        from .page_footer import footer_of
        self.revert=footer_of(page,document).revert
        document.groups.append(self)

    def reload(self,*_):
        self.uses.setVisible(active())
        if not active():
            self.message.setText('Load a mesh to assign boundary conditions here.')
            return
        from .boundary_uses import hint
        self.uses.setText(hint(self.document.session,self.document.session.case.scopes()))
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
            if text=='No condition set':
                missing.append(item.bcname())
            if item.hasWidget():
                item.widget()._showType()
        from .structural_check import missing_text
        self.message.setText(shown(missing_text(self.document.session.case,missing) if missing else
                             'Every boundary has a boundary condition.'))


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


def open_form(page,item=None,kind=None,copying=False,choose=False,at=None):
    item=item or selected(page)
    if item is None:
        return
    if not active():
        QMessageBox.information(page,'Boundary condition','Load a mesh first.')
        return
    document=app.window.su2_document
    if document.pending:
        QMessageBox.information(page,'Boundary condition',
                                'Apply or revert your changes before you change a boundary condition.')
        return
    try:
        scope=scope_of(item.rname)
    except ValueError as exc:
        QMessageBox.information(page,'Boundary condition',shown(exc))
        return
    if choose:                                  # the type first, then the window with its boxes
        type_menu.show(page,document.session,scope,item.bcname(),lambda name:open_form(page,item,name),at)
        return
    markers=[i.bcname() for i in page._boundaries.values() if i.rname==item.rname]
    if copying:
        page.su2_dialog=CopyDialog(page,document,scope,item.bcname(),markers)
    else:
        everywhere=list(dict.fromkeys(i.bcname() for i in page._boundaries.values()))
        from .interface_partners import partners
        page.su2_dialog=BoundaryDialog(page,document,scope,item.bcname(),markers,kind,everywhere,
                                       lambda:partners(app.window.su2_geometry[1].zones,item.rname,item.bcname()))
    place_window(page.su2_dialog,page)
    page.su2_dialog.finished.connect(page.su2_dialog.deleteLater)      # a closed window does not stay in memory
    page.su2_dialog.open()
    if choose:
        page.su2_dialog.kind.setFocus()
