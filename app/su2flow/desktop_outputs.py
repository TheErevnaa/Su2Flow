"""Custom output records in the original settings panel."""
from PySide6.QtWidgets import QHBoxLayout,QPushButton,QComboBox,QLabel
from core.su2model.codecs.raw_expression import MARKER_TYPES
from .boundary_names import shown
from .desktop_lists import ListEditor
from .custom_outputs import preview


def mesh_context(window,scope):
    from .output_targets import targets
    geometry=getattr(window,'su2_geometry',None)
    if not geometry:
        return {}
    return targets(window.su2_document.session.case,scope,geometry[1],getattr(window,'su2_raw_mesh',None))


def apply_outputs(window,session,fields):
    from .output_targets import check_edits
    geometry=getattr(window,'su2_geometry',None)
    if not geometry:
        return session.apply_fields(fields)
    return session.apply_checked_fields(fields,lambda case:check_edits(
        case,fields,geometry[1],getattr(window,'su2_raw_mesh',None)))


class OutputEditor(ListEditor):
    wide=(2,)                           # one full-width expression, then paired targets
    vector_name='Mesh coordinates'

    def __init__(self,session,key,scope,source,window):
        self.context={}
        self.binding_error=''
        try:
            self.context=mesh_context(window,scope)
        except ValueError as exc:
            self.binding_error=str(exc)
        from .output_symbols import contexts
        self.profiles=contexts(session.case,scope,self.context.get('dimension'))
        self.actions=[]
        super().__init__(session,key,scope,source)
        for step in (1,-1):
            button=QPushButton()
            self.actions.append(button)
            button.clicked.connect(lambda _,n=step:self.resize_targets(n))
        bar=QHBoxLayout()
        for button in self.actions:
            bar.addWidget(button)
        self.layout().insertLayout(2,bar)
        self.layout().addWidget(QLabel('Select history columns separately in Solution > Monitors > Values in the History File.',wordWrap=True))
        self.show_row(self.index)
        self.validate()

    def show_row(self,index):
        super().show_row(index)
        for button in self.actions:
            button.hide()
        if index<0:
            return
        for field in self.fields:
            field.setMinimumHeight(field.sizeHint().height())
        op=self.rows[index][1]
        from .expressions import function_help
        help_lines=['Function uses history values. Probe and surface expressions can use flow primitives.',
                    function_help(),'Use pow(x, 2) for powers and ($name) to group a macro.']
        for profile in self.profiles:
            names=', '.join(profile['primitives']) or 'History functions only'
            help_lines.append(profile['scope']+' / '+profile['solver']+'\n'+names)
        self.fields[2].setToolTip('\n'.join(help_lines))
        for n,button in zip((1,-1),self.actions):
            if op in MARKER_TYPES:
                button.setText('Add boundary' if n==1 else 'Remove last')
                button.setEnabled(n==1 or len(self.fields)>4)
                button.show()
            elif op=='Probe' and len(self.fields)!=3+self.context.get('dimension',0):
                button.setText('Add Z' if n==1 else 'Remove Z')
                button.setVisible(len(self.fields)==(5 if n==1 else 6))

    def append(self):
        if any(not p['primitives'] and not p['adjoint'] for p in self.profiles):
            self.rows.append(('','Function',''))
        else:
            self.rows.append(('','Probe','')+('',)*self.context.get('dimension',2))
        self.reset(len(self.rows)-1)
        self.fields[0].setFocus()
        self.changed.emit(self.draft())
        self.validate()

    def resize_targets(self,n):
        i=self.index
        self.rows[i]=self.rows[i]+('',) if n==1 else self.rows[i][:-1]
        self.show_row(i)
        if n==1:
            self.fields[-1].setFocus()
        self.changed.emit(self.draft())
        self.validate()

    def edited(self,*_):
        i=self.index
        old=self.rows[i]
        row=tuple(f.currentText() if isinstance(f,QComboBox) else f.text() for f in self.fields)
        self.rows[i]=row
        if row[1]!=old[1]:
            def family(op):
                return 'surface' if op in MARKER_TYPES else op
            self.cached[i,family(old[1])]=old[3:]
            size=self.context.get('dimension',2) if row[1]=='Probe' else int(row[1] in MARKER_TYPES)
            self.rows[i]=row[:3]+self.cached.get((i,family(row[1])),('',)*size)
            self.show_row(i)
        self.choose.setItemText(i,self.title(i))
        self.changed.emit(self.draft())
        self.validate()

    def validate(self):
        try:
            _,warnings=preview(self.session.case.table.get(self.key),self.rows,profiles=self.profiles,**self.context)
            message=self.binding_error or ' '.join(warnings)
        except ValueError as exc:
            message=str(exc)
        self.error.setText(shown(message))
        self.error.setVisible(bool(message))
