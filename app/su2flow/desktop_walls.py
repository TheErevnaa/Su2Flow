"""Per-marker wall treatment in the original Turbulence settings column."""
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox,QFormLayout,QLabel,QLineEdit
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from .boundary_names import shown
from .field_values import MarkerKindRecord
from .wall_functions import EQ,LOG,FEM,MIXED,fem_values,KEY,STANDARD,OFF,FIELDS,markers,parse,WallInputError


class WallFunctions(CollapsibleGroup):
    def __init__(self,case,parent):
        super().__init__('Wall functions','su2WallFunctions',parent)
        self.case=case
        self.form=QFormLayout(self.body())
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.rows=[]
        self.fem=case.get('SOLVER').value in ('FEM_LES','FEM_NAVIER_STOKES')
        self.details={}
        self.boxes={}
        existing=case.get(KEY).value or ()
        walls=markers(case)
        names={row.marker for row in existing}
        entries=[(r.marker,r) for r in existing]+[(n,None) for n in walls if n not in names]
        if not entries:
            label=QLabel('Assign a heat flux, isothermal or heat transfer wall on the Boundary Conditions page first.')
            label.setWordWrap(True)
            self.form.addRow(label)
        for name,row in entries:
            combo=QComboBox()
            combo.setAccessibleName(name+' wall treatment')
            combo.addItem('Unassigned',None)
            combo.addItem('No wall function',OFF)
            if not self.fem:
                combo.addItem('Standard',STANDARD)
            elif walls.get(name) in ('MARKER_HEATFLUX','MARKER_ISOTHERMAL'):
                combo.addItem('Equilibrium',EQ)
                combo.addItem('Logarithmic',LOG)
            if row:
                if combo.findData(row.kind)<0:
                    combo.addItem('Imported · '+row.kind,row.kind)
                combo.setCurrentIndex(combo.findData(row.kind))
            combo.setToolTip(walls.get(name,'Imported boundary. Check boundary assignment.'))
            self.form.addRow(name,combo)
            self.rows.append((name,combo,row))
            if self.fem:
                # CConfig.cpp 5353-5390 leaves it as typed, and SU2_CFD compares it with the mesh in feet
                exchange=f"Exchange distance ({'ft' if case.get('SYSTEM_MEASUREMENTS').value=='US' else 'mesh units'})"
                fields=self.details[combo]=[]
                for i,label in enumerate((exchange,'Stretching factor','Grid points')):
                    box=QLineEdit()
                    box.setAccessibleName(name+' '+label)
                    box.setToolTip(label+(' · 2 to 65534' if i==2 else ' · positive and finite'))
                    if row and row.kind in FEM:
                        box.setText(str(int(row.values[i]) if i==2 else float(row.values[i])))
                    self.form.addRow(label,box)
                    fields.append(box)
        for key,label in FIELDS.items():
            box=QLineEdit()
            box.setObjectName(key)
            box.setToolTip('SU2 name: '+key)
            self.boxes[key]=box
            self.form.addRow(label,box)
            self.fill(key,case.get(key).value)
        self.notice=QLabel()
        self.notice.setWordWrap(True)
        self.form.addRow(self.notice)
        self.problem=QLabel()
        self.problem.setWordWrap(True)
        self.problem.hide()
        self.form.addRow(self.problem)
        self.invalid=None
        self._methods={combo:combo.currentData() for combo in self.details}
        self._drafts={}
        for _,combo,_ in self.rows:
            combo.currentIndexChanged.connect(self.refresh)
        self.refresh()
        self.setCollapsed(not (self.standard() or self.fem or existing))

    def fill(self,key,value):
        self.boxes[key].setText('' if value is None else str(int(value) if key=='WALLMODEL_MAXITER' else float(value)))

    def standard(self):
        return any(box.currentData()==STANDARD for _,box,_ in self.rows)

    def refresh(self,*args):
        active=self.standard()
        kinds={combo.currentData() for _,combo,_ in self.rows}
        notes=[]
        if active and len(kinds)>1:
            notes.append(MIXED)
        if kinds.intersection(FEM) and not self.fem:
            notes.append('Imported FEM treatment. Choose Standard or No wall function for RANS.')
        if EQ in kinds:
            notes.append('Equilibrium requires a direct SU2 build with LAPACK or MKL.')
        if LOG in kinds:
            notes.append('The logarithmic model uses only distance. The solver requires all three entries.')
        self.notice.setText(shown(' '.join(notes)))
        self.notice.setVisible(bool(notes))
        for combo,boxes in self.details.items():
            method=combo.currentData()
            previous=self._methods[combo]
            if method!=previous:
                if previous in FEM:
                    self._drafts[combo,previous]=tuple(box.text() for box in boxes)
                self._methods[combo]=method
                # Preview refreshes on the combo signal, after the whole row is restored.
                for box,text in zip(boxes,self._drafts.get((combo,method),('','',''))):
                    with QSignalBlocker(box):
                        box.setText(text)
            for box in boxes:
                self.form.setRowVisible(box,method in FEM)
        for box in self.boxes.values():
            self.form.setRowVisible(box,active)

    def reset(self):
        if self.fem:
            for _,combo,row in self.rows:
                combo.setCurrentIndex(combo.findData(row.kind) if row else 0)
                for i,box in enumerate(self.details[combo]):
                    box.setText(str(float(row.values[i])) if row and row.values and i<2 else
                                str(int(row.values[i])) if row and row.values else '')
            self._drafts.clear()
        if self.standard():
            for key in FIELDS:
                self.fill(key,self.case.get(key).default)

    def values(self,rans):
        self.problem.hide()
        self.invalid=None
        try:
            return self._values(rans)
        except ValueError as exc:
            self.problem.setText(shown(exc))
            self.problem.show()
            raise

    def _values(self,rans):
        values={}
        records=[]
        seen=set()
        for name,combo,old in self.rows:
            kind=combo.currentData()
            if not kind:
                continue
            if name in seen:
                raise ValueError('Keep one wall treatment for '+name+'.')
            seen.add(name)
            if self.fem and kind in FEM:
                boxes=self.details[combo]
                try:
                    params=fem_values([box.text() for box in boxes],kind)
                except WallInputError as exc:
                    self.invalid=boxes[exc.index]
                    raise ValueError(f'{name} / {exc}') from exc
                records.append(MarkerKindRecord(name,kind,params))
                continue
            records.append(old if old and old.kind==kind else MarkerKindRecord(name,kind,()))
        if self.standard():
            if not rans:
                raise ValueError('Standard wall functions require RANS. Clear standard assignments under Wall functions.')
            if self.case.get('WALL_ROUGHNESS').value:
                raise ValueError('Standard wall functions conflict with WALL_ROUGHNESS. Review Boundaries.')
            for key,box in self.boxes.items():
                try:
                    values[key]=parse(key,box.text())
                except ValueError:
                    self.invalid=box
                    raise
        if records or self.case.get(KEY).value:
            values[KEY]=tuple(records)
        return values

