"""Compact ordered entries for the native SU2 settings forms."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QPushButton,
                               QComboBox,QLineEdit,QLabel)
from .boundary_names import shown as plain_text
from .box_captions import BoxGrid
from .list_fields import ListDraft,columns,turbulence_parts



class ListEditor(QWidget):
    changed=Signal(object)
    accepted=Signal()
    wide=()                             # boxes that take a whole row
    vector_name=''                      # title of X, Y and Z where their labels name nothing else

    def __init__(self,session,key,scope,source):
        super().__init__()
        self.session,self.key,self.scope=session,key,scope
        spec=session.case.table.get(key)
        draft=source if isinstance(source,ListDraft) else ListDraft.read(spec,source)
        if key == 'USER_SOURCE_NAMES':
            from .list_fields import source_pairs
            draft = ListDraft(source_pairs(draft.rows))
        self.rows=list(draft.rows)
        self.fields=[]
        self.index=-1
        self.cached=dict(draft.alternatives)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.choose=QComboBox()
        self.choose.setMinimumContentsLength(3)
        self.choose.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.choose.setAccessibleName(key+' entry')
        self.choose.activated.connect(self.picked)
        layout.addWidget(self.choose)        # as wide as the other boxes of the page, with its buttons below
        bar=QHBoxLayout()
        bar.setSpacing(4)
        layout.addLayout(bar)
        self.add=QPushButton('Add')
        self.remove=QPushButton('Remove')
        for button,slot in ((self.add,self.append),(self.remove,self.drop)):
            bar.addWidget(button)
            button.clicked.connect(slot)
            button.setVisible(key!='CONFIG_LIST')
        bar.addStretch()
        self.moves={}
        if key=='MARKER_ANALYZE':       # SU2 takes the pressure drop as the second boundary minus the first
            order=QHBoxLayout()
            layout.addLayout(order)
            for title,step in (('Up',-1),('Down',1)):
                button=self.moves[step]=QPushButton(title)
                button.setToolTip('Move this boundary '+title.lower()+' in the list.')
                button.clicked.connect(lambda _,n=step:self.move(n))
                order.addWidget(button)
            order.addStretch()
            self.order=QLabel(wordWrap=True)
            self.order.setObjectName('su2_pressure_drop_order')
            layout.addWidget(self.order)
        self.grid=BoxGrid(wide=self.wide,vector_name=self.vector_name)
        layout.addLayout(self.grid)
        self.value_actions={}
        self.resized=set()                  # rows whose number of values the user has set with the two buttons
        if key=='OBJECTIVE_FUNCTION':
            from .inverse_heat import NOTICE
            self.inverse_warning=QLabel(NOTICE,wordWrap=True)
            self.inverse_warning.setObjectName('su2_inverse_heat_warning')
            layout.addWidget(self.inverse_warning)
        self.name_note=QLabel(wordWrap=True)          # a typed name that is not in the list
        self.name_note.setObjectName('su2_'+key+'_name_note')
        self.name_note.hide()
        self.known={}
        layout.addWidget(self.name_note)
        if key in ('HISTORY_OUTPUT','SCREEN_OUTPUT'):
            self.output_warning=QLabel(wordWrap=True)
            self.output_warning.setObjectName('su2_'+key+'_warning')
            layout.addWidget(self.output_warning)
        self.flamelet=False
        if key in ('MARKER_INLET_SPECIES','MARKER_WALL_SPECIES'):
            from .flame_labels import guidance
            self.flamelet=session.case.get('KIND_SCALAR_MODEL',scope).value=='FLAMELET'
            hint=guidance(session.case,scope,key)
            if hint:
                from .desktop_flame_labels import ScalarCaption
                note=ScalarCaption(hint)
                note.setObjectName('su2_'+key+'_guidance')
                layout.addWidget(note)
        if key in ('MARKER_INLET_SPECIES','MARKER_WALL_SPECIES','MARKER_INLET_TURBULENT'):
            controls=QHBoxLayout()
            layout.addLayout(controls)
            for title,step in [('Add value',1),('Remove last',-1)]:
                action=QPushButton(title)
                self.value_actions[step]=action
                action.clicked.connect(lambda _,n=step:self.resize_row(n))
                controls.addWidget(action)
        self.error=QLabel(wordWrap=True)
        self.error.hide()
        layout.addWidget(self.error)
        self.reset(0)
        if isinstance(source,ListDraft):
            self.validate()

    def move(self,step):
        """Swap the entry with its neighbour."""
        to=self.index+step
        if self.index<0 or not 0<=to<len(self.rows):
            return
        self.rows[self.index],self.rows[to]=self.rows[to],self.rows[self.index]
        self.reset(to)
        self.changed.emit(self.draft())
        self.validate()

    def update_order(self):
        if not self.moves:
            return
        names=[r[0] if r and r[0] else 'New' for r in self.rows]
        text=', '.join(f'{i+1} {name}' for i,name in enumerate(names))
        if len(names)>1:
            text+=f'. Pressure drop = {names[1]} minus {names[0]}'
        self.order.setText(plain_text(text))
        self.order.setVisible(bool(names))
        for step,button in self.moves.items():
            button.setEnabled(0<=self.index+step<len(self.rows) and self.index>=0)

    def title(self,index):
        values=self.rows[index]
        if self.key == 'USER_SOURCE_NAMES':
            names = self.session.case.get('USER_SCALAR_NAMES', self.scope).value or ()
            name = names[index] if index < len(names) else 'Scalar'
            return f'{index+1} · {name}'
        shown = values[0]
        if self.session.case.table.get(self.key).codec in ('enum_list', 'aligned_list'):
            from .plain_names import of          # the closed box names an option as its list does
            shown = of(self.key).get(shown, shown)
        return f"{index+1} · {shown or 'New'}"

    def update_output_warning(self):
        if self.key in ('HISTORY_OUTPUT','SCREEN_OUTPUT'):
            from .output_choices import chart_axis,overlaps,suggestions
            available=suggestions(self.session.case,self.scope,self.key)
            names=[r[0] for r in self.rows if r]
            notes=overlaps(self.key,names,available)+chart_axis(self.session.case,self.scope,self.key,names)
            self.output_warning.setText(plain_text(' '.join(notes)))
            self.output_warning.setVisible(bool(notes))

    def reset(self,index):
        self.update_output_warning()
        self.choose.clear()
        from .page_hints import default_text
        self.empty=default_text(self.session.case,self.scope,self.key)
        self.choose.setPlaceholderText('Default' if self.empty else 'None')
        self.choose.addItems([self.title(i) for i in range(len(self.rows))])
        from . import boundary_offer
        boundary_offer.fill(self)            # an empty list offers the boundaries of the mesh
        self.remove.setEnabled(bool(self.rows))
        self.show_row(min(index,len(self.rows)-1))

    def picked(self,index):
        from . import boundary_offer
        if not boundary_offer.picked(self,index):
            self.show_row(index)

    def showEvent(self,event):
        self.fit_choice()
        super().showEvent(event)

    def fit_choice(self):
        """A name that is longer than the box has its full text in the hint."""
        self.choose.setToolTip(self.choose.currentText() or self.empty)

    def show_row(self,index):
        self.choose.setCurrentIndex(index)
        self.fit_choice()
        self.index=index
        self.update_order()
        self.grid.clear()
        self.fields=[]
        self.labels=[]
        if self.key=='OBJECTIVE_FUNCTION':
            self.update_inverse_warning()
        if self.key=='MARKER_INLET_TURBULENT':
            parts=turbulence_parts(self.session.case,self.scope)
            for step,action in self.value_actions.items():
                if not parts:
                    action.setEnabled(True)
                    action.setToolTip('')
                    continue
                extra=index>=0 and len(self.rows[index])>len(parts)+1
                action.setEnabled(step<0 and extra)
                action.setToolTip('Required for this model: '+', '.join(parts)+'.')
        if index<0:
            return
        row=self.rows[index]
        if self.key in ('MARKER_INLET_SPECIES','MARKER_WALL_SPECIES') and index not in self.resized:
            # A row with too few values gets empty boxes. It stays as it is until the user types.
            row=(*row,*('',)*(len(columns(self.session,self.key,self.scope,index,row))-len(row)))
        definitions=columns(self.session,self.key,self.scope,index,row,self.rows)
        for j,(label,kind,options) in enumerate(definitions):
            value=row[j] if j<len(row) else ''
            wall_method=self.key=='MARKER_WALL_FUNCTIONS' and j==1
            if kind=='enum':
                from .plain_names import of
                from .setting_combo import SettingCombo
                blocked=''
                if wall_method and value and value not in options:
                    from .wall_functions import reason
                    blocked=reason(self.session.case,self.scope,value)
                field=SettingCombo(label+('\n'+blocked if blocked else ''),of(self.key))
                # Allow the longest supported word to fit a native grid cell.
                field._cap=140
                field.setMinimumContentsLength(6)
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                from .page_hints import short_first
                field.addItems(short_first(options))
                if value and field.findText(value)<0:
                    field.addItem(value)
                field.setCurrentIndex(field.findText(value) if value else -1)
                if blocked:
                    field.retain(value,blocked)
                field.setPlaceholderText('Choose')
                field.currentIndexChanged.connect(self.edited)
            else:
                field=QLineEdit(value)
                from .output_choices import OUTPUT_KEYS
                from .page_hints import MARKER_BOXES,mesh_markers
                from .name_picker import MONITORED,monitored
                if self.key in OUTPUT_KEYS:
                    self.output_menu(field)
                elif self.key in MONITORED:
                    self.name_menu(field,monitored(self.session.case,self.scope,self.key),'Choose monitored fields')
                elif label in MARKER_BOXES:
                    names=mesh_markers(self.session,self.scope if j==0 else 'master')
                    self.name_menu(field,dict.fromkeys(names,''),'Choose a boundary of the mesh')
                    if names:
                        field.setPlaceholderText('Choose or type a boundary')
                field.setProperty('su2_checked',True)       # validate asks again on every edit
                field.textEdited.connect(self.edited)
                field.textChanged.connect(self.update_name_note)
                field.returnPressed.connect(self.accepted.emit)
            field.setObjectName(f'su2_{self.key}_{index}_{j}')
            field.setAccessibleName(label)
            if kind!='enum':
                field.setToolTip(label)
            self.fields.append(field)
        self.place(definitions)
        self.update_name_note()

    def update_name_note(self,*_):
        from .name_picker import unknown
        notes=[unknown(field.text(),self.known.get(field,{})) for field in self.fields if isinstance(field,QLineEdit)]
        self.name_note.setText(plain_text(' '.join(filter(None,notes))))
        self.name_note.setVisible(any(notes))

    def add_names(self,names):
        """A new entry for each further name chosen in the list window."""
        here=self.index
        self.rows+=[(name,) for name in names if (name,) not in self.rows]
        self.reset(here)
        self.changed.emit(self.draft())

    def place(self,definitions):
        self.grid.place(self.fields,[self.caption(label) for label,_,_ in definitions[:len(self.fields)]])
        self.labels=self.grid.captions

    def output_menu(self,field):
        from .output_choices import named,suggestions
        label=self.key.split('_')[0].lower()
        offered=suggestions(self.session.case,self.scope,self.key)
        if self.key!='VOLUME_OUTPUT':
            offered=named(self.session.case,self.scope,offered)
        self.name_menu(field,offered,
                       f'Suggest a {label} output field or group')

    def name_menu(self,field,choices,title):
        """An arrow in the box that opens the list window with the names of this case. Typing stays possible."""
        from .name_picker import offer
        self.known[field]=choices
        # Several names can only become several entries where an entry is one box.
        single=len(columns(self.session,self.key,self.scope,len(self.rows),()))==1
        offer(field,choices,title,more=self.add_names if single else None)

    def caption(self, label):
        return label.removesuffix(' source') if self.key == 'USER_SOURCE_NAMES' else label

    def update_inverse_warning(self):
        from .inverse_heat import OBJECTIVE
        self.inverse_warning.setVisible(any(row and row[0]==OBJECTIVE for row in self.rows))

    def draft(self):
        return ListDraft(tuple(self.rows),tuple(self.cached.items()))

    def validate(self):
        from .field_errors import plain
        self.update_output_warning()
        self.update_order()
        first=self.mark_fields()
        try:
            self.draft().filled(self.session.case.table.get(self.key)).serialize(self.session,self.key,self.scope)
            text=''
        except ValueError as exc:
            text=plain(exc)
        self.error.setText('' if first else text)       # a wrong box has its own line
        self.error.setVisible(bool(self.error.text()))

    def mark_fields(self):
        from .field_errors import mark,problem
        if self.index<0:
            return ''
        cells=columns(self.session,self.key,self.scope,self.index,self.rows[self.index],self.rows)
        boxes,messages=[],[]
        for field,(label,kind,_) in zip(self.fields,cells):
            if not isinstance(field,QLineEdit):
                continue
            text=field.text()
            boxes.append(field)
            if kind in ('float','integer'):
                messages.append(problem(label,text,integer=kind=='integer'))
            elif self.key!='CUSTOM_OUTPUTS' and (any(c in text for c in ',;()') or len(text.split())>1):
                messages.append(f'This box takes one value, {label}. Use Add for each further entry.')
            else:
                messages.append('')
        return mark(boxes,messages)

    def resize_row(self,step):
        i=self.index
        if i<0 or not self.value_actions[step].isEnabled():
            return
        width=2 if self.key=='MARKER_WALL_SPECIES' else 1
        if step<0 and len(self.fields)<=width+1:
            return
        row=self.draft_row()
        self.rows[i]=row+('',)*width if step>0 else row[:-width]
        self.resized.add(i)
        self.show_row(i)
        self.changed.emit(self.draft())
        self.validate()

    def draft_row(self):
        return tuple(f.currentText() if isinstance(f,QComboBox) else f.text() for f in self.fields)

    def edited(self,*args):
        i=self.index
        old=self.rows[i]
        self.rows[i]=self.draft_row()
        if self.key=='OBJECTIVE_FUNCTION':
            self.update_inverse_warning()
        if self.key=='MARKER_WALL_FUNCTIONS' and self.rows[i][1]!=old[1]:
            self.cached[i,old[1]]=old[2:]
            head=self.rows[i][:2]
            count=len(columns(self.session,self.key,self.scope,i,head))-2
            self.rows[i]=head+self.cached.get((i,head[1]),('',)*count)
            self.show_row(i)
        self.choose.setItemText(i,self.title(i))
        self.choose.setToolTip(self.title(i))
        definitions=columns(self.session,self.key,self.scope,i,self.rows[i],self.rows)
        self.place(definitions)
        for j,(field,(label,_,_)) in enumerate(zip(self.fields,definitions)):
            field.setAccessibleName(label)
            if not (self.key=='MARKER_WALL_FUNCTIONS' and j==1):
                field.setToolTip(label)
        self.changed.emit(self.draft())
        self.validate()

    def append(self):
        if self.key=='HISTORY_OUTPUT' and not self.rows:
            # A list of its own replaces the SU2 default. Keep what the charts read.
            from .page_hints import defaults
            self.rows=[(name,) for name in defaults(self.session.case,self.scope,self.key) or ('ITER','RMS_RES')
                       if name in ('ITER','RMS_RES','RESIDUALS') or name.startswith('BGS_RES[')]
        width=len(columns(self.session,self.key,self.scope,len(self.rows),()))
        self.rows.append(('',)*width)
        self.reset(len(self.rows)-1)
        self.fields[0].setFocus()
        self.changed.emit(self.draft())

    def drop(self):
        if self.index>=0:
            self.rows.pop(self.index)
            self.resized={i-(i>self.index) for i in self.resized if i!=self.index}
            self.cached={(i-(i>self.index),k):v for (i,k),v in self.cached.items() if i!=self.index}
            self.reset(self.index)
            self.changed.emit(self.draft())
            self.validate()

