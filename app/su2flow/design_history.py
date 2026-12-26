"""Controls scoped to SU2 project history within the existing Run tables page."""
import json
import math
from pathlib import Path
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtWidgets import (QPushButton,QCheckBox,QComboBox,QHBoxLayout,QLabel,QWidget,QStyle,QStyleOptionComboBox,
                                QDialog,QVBoxLayout,QTableWidget,QTableWidgetItem,QDialogButtonBox)
from .boundary_names import shown
from .run_tables import compare, evaluation_ids, design_bounds, read, termination, termination_note, solver_status


def latest_design_run(window):
    """The folder of the active or last run when that is an optimization, else the newest one of the project with a history."""
    from su2flow_ui.coredb.project import Project
    job=window.su2_job
    if job.folder and job.files and job.files.report.get('mode')=='optimization':
        return Path(job.folder)
    base=Path(Project.instance().path)/'SU2Runs' if Project.loaded() and Project.instance().path else None
    if base is None or not base.is_dir():
        return None
    found=[]
    for folder in base.iterdir():
        path=folder/'history_project.csv'
        try:
            if not folder.is_symlink() and path.is_file() and not path.is_symlink():
                found.append((path.stat().st_mtime_ns,folder))
        except OSError:
            continue
    return next((folder for _,folder in sorted(found,reverse=True) if _manifest(folder).get('mode')=='optimization'),None)


def _manifest(root):
    path=Path(root)/'manifest.json'
    try:
        data=json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() and not path.is_symlink() else {}
    except (OSError,ValueError,RecursionError):
        return {}
    return data if isinstance(data,dict) else {}


def _verdict(check,accuracy):
    """True, False or None. SLSQP takes a constraint as met within its accuracy. An equality needs that accuracy to fail."""
    if check['met'] or check['met'] is None:
        return check['met']
    signed=(check.get('slsqp') or {}).get('signed')
    if accuracy is not None and signed is not None and check['slsqp']['active']:
        return abs(signed)<=accuracy
    return None if check['op'] in ('=','==') else False


def designs(root):
    """The designs of history_project.csv in short: number, objectives and one word for all constraints."""
    data=read(root,'history_project.csv')
    manifest=_manifest(root)
    targets=manifest.get('targets')
    listed=targets.get('objectives') if isinstance(targets,dict) else None
    fields=list(dict.fromkeys(o['field'] for o in listed or () if isinstance(o,dict) and isinstance(o.get('field'),str)))
    declared,limits=manifest.get('constraints'),design_bounds(root)
    known=isinstance(declared,list) and len(declared)==len(limits)
    slsqp=manifest.get('slsqp')
    accuracy=slsqp.get('accuracy') if isinstance(slsqp,dict) else None
    if type(accuracy) not in (int,float) or not math.isfinite(accuracy) or accuracy<0:
        accuracy=None
    rows=[]
    ids=evaluation_ids(data)
    for at,number in enumerate(ids):
        checks=compare(data,number,number,limits)['constraints']
        results=[_verdict(c,accuracy) for c in checks]
        word=('not met' if False in results else 'unknown' if not known or None in results else 'met' if results else 'none')
        detail=[f"{c['field']} {c['op']} {c['bound']:.10g} · "+('no value' if c['value'] is None else f"{c['value']:.10g}")
                +' · '+{True:'met',False:'not met',None:'unknown'}[r]+(' within the SLSQP accuracy' if r and not c['met'] else '')
                for c,r in zip(checks,results)]
        if not known:
            detail.append('The run did not record all of its constraints.')
        values=[float(data[f][at]) if f in data and math.isfinite(data[f][at]) else None for f in fields]
        each=[dict(field=c['field'],op=c['op'],bound=float(c['bound']),value=c['value'],met=r) for c,r in zip(checks,results)]
        more={name:float(data[name][at]) if math.isfinite(data[name][at]) else None for name in _ALSO
              if name in data and name not in fields and name not in [c['field'] for c in checks]}
        rows.append(dict(number=number,values=values,constraints=word,detail='\n'.join(detail) or 'The run has no constraints.',
                         checks=each,more=more))
    return dict(objectives=fields,designs=rows)


_ALSO=('LIFT','DRAG','AOA')          # shown beside the goal and the constraints when the history has them


def surface_table(root,number):
    """The surface values of one design, as a path inside the run folder."""
    folder=Path('DESIGNS')/f'DSN_{int(number):03d}'/'DIRECT'
    found=sorted(p.name for p in (Path(root)/folder).glob('surface*.csv') if p.is_file())
    if not found:
        raise ValueError(f'Design {number} has no surface result in {folder.as_posix()}.')
    return (folder/('surface_flow.csv' if 'surface_flow.csv' in found else found[0])).as_posix()


def surface_field(data):
    """The quantity to colour a design surface with."""
    for name in ('Pressure_Coefficient','Pressure','Temperature','VonMises_Stress'):
        if name in data:
            return name
    other=[name for name in data if name not in ('PointID','Global_Index','x','y','z')]
    if not other:
        raise ValueError('The surface table holds no quantity.')
    return other[0]


class Comparison(QAbstractTableModel):
    keys=('field','baseline','target','change','percent')

    def __init__(self,report):
        super().__init__()
        self.report=report
        self.limits={}
        self.limit_notes={}
        self.unavailable={}
        self.scaled={}
        self.scale_notes={}
        for c in report['constraints']:
            verdict={True:'met',False:'outside',None:'unknown'}[c['met']]
            self.limits.setdefault(c['field'],[]).append(f"{c['op']} {c['bound']:.10g} · {verdict}")
            self.limit_notes.setdefault(c['field'],[]).append(f"{c['op']} {c['bound']} · {verdict}")
            if c.get('unavailable'):
                self.unavailable[c['field']]=c['unavailable']
            info=c.get('slsqp')
            if info is not None:
                number=info['signed']
                if not info['active']:
                    value='Inactive'
                else:
                    delta='unknown' if number is None else f'{number:+.8g}'
                    value=f"{info['effective_op']} {c['bound']:.10g} · {info['kind']} {delta}"
                self.scaled.setdefault(c['field'],[]).append(value)
                self.scale_notes.setdefault(c['field'],[]).append(
                    f"{value} · multiplier {info['multiplier']}"
                    + (f" · full {info['kind']} {number}" if number is not None and info['active'] else ''))
        # Keep missing fields near the other constraints, outside the numeric API rows.
        rows=report['rows']
        missing=[dict.fromkeys(self.keys) | dict(field=field)
                 for field,reason in self.unavailable.items() if reason=='missing_column']
        self.display_rows=rows[:1]+sorted(rows[1:]+missing,key=lambda row: row['field'] not in self.limits)
        self.display_rows.extend(report.get('design_variables',{}).get('rows',[]))
        self.headers=('Quantity',f"Baseline {report['baseline']}",f"Evaluation {report['target']}",
                      'Change','Change (%)','Raw bound')

        if self.scaled:
            self.headers+=('SLSQP before tolerance',)

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.display_rows)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if role==Qt.DisplayRole:
            return self.headers[section] if orientation==Qt.Horizontal else str(section+1)

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():
            return
        if role==Qt.TextAlignmentRole and index.column():
            return Qt.AlignRight|Qt.AlignVCenter
        if role in (Qt.DisplayRole,Qt.ToolTipRole):
            row=self.display_rows[index.row()]
            if index.column()==6:
                records=self.scaled if role==Qt.DisplayRole else self.scale_notes
                return ' / '.join(records.get(row['field'],[]))
            if index.column()==5:
                records=self.limits if role==Qt.DisplayRole else self.limit_notes
                return ' / '.join(records.get(row['field'],[]))
            reason=self.unavailable.get(row['field'])
            if index.column()==2 and reason:
                if reason=='missing_column':
                    return 'Missing column' if role==Qt.DisplayRole else 'No column in history_project.csv for this constraint.'
                return 'Nonfinite' if role==Qt.DisplayRole else 'The selected evaluation has no finite measurement.'
            value=row[self.keys[index.column()]]
            if not index.column():
                return value
            return '—' if value is None else (str(value) if role==Qt.ToolTipRole else f'{value:.8g}')


class History(QWidget):
    def __init__(self,page):
        super().__init__()
        self.page=page
        self.follow=True
        self.stamp=None
        self.source=None
        self.live=False
        self.model=None
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        self.enabled=QCheckBox('Compare evaluations')
        row.addWidget(self.enabled)
        self.baseline=QComboBox()
        self.target=QComboBox()
        for title,box in [('Baseline',self.baseline),('Compare with',self.target)]:
            row.addWidget(QLabel(title))
            row.addWidget(box,1)
            box.currentIndexChanged.connect(self.update_table)
        self.convergence=QPushButton('Solver convergence…')
        self.convergence.clicked.connect(self.open_convergence)
        row.addWidget(self.convergence)
        self.enabled.toggled.connect(self.update_table)
        self.timer=QTimer(self)
        self.timer.setInterval(1200)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.hide()

    def open_convergence(self):
        self.summary=SolverSummary(self,self.page.root)
        self.summary.open()

    def poll(self):
        page=self.page
        job=page.window.su2_job
        if not self.follow or not page.isVisible():
            return
        if not job.active and not self.live:
            return
        self.live=job.active
        if not job.folder or not job.files or job.files.report['mode']!='optimization':
            return
        path=job.folder/'history_project.csv'
        try:
            if path.is_symlink() or not path.is_file():
                return
            info=path.stat()
            stamp=(path,info.st_size,info.st_mtime_ns)
            if (self.stamp==stamp and job.active) or not info.st_size:
                return
            if page.root==job.folder and page.files.currentText() not in ('','history_project.csv'):
                return
            if page.save_spectrum.isEnabled():
                return
            # SU2 rewrites the CSV as evaluations complete. Ignore partial snapshots.
            from core.result_data import columns
            data=columns(path)
            ids=evaluation_ids(data)
            if self.source==path and len(ids)<self.baseline.count():
                return
            current=path.stat()
            if (current.st_size,current.st_mtime_ns)!=stamp[1:]:
                return
        except (OSError,ValueError):
            return
        x,y=page.x.currentText(),page.y.currentText()
        if not job.active or page.root!=job.folder or page.files.currentText()!='history_project.csv':
            same=page.root==job.folder and page.files.currentText()=='history_project.csv'
            page.latest()
            if same:
                page.x.setCurrentText(x)
                page.y.setCurrentText(y)
        else:
            page.read('history_project.csv',data)
            page.x.setCurrentText(x)
            page.y.setCurrentText(y)
        self.stamp=stamp

    def configure(self,name):
        page=self.page
        self.hide()
        if name!='history_project.csv':
            return
        ids=evaluation_ids(page.data)
        path=page.root/name
        same=self.source==path
        self.source=path
        if not same:
            self.enabled.blockSignals(True)
            self.enabled.setChecked(False)
            self.enabled.blockSignals(False)
        for box in (self.baseline,self.target):
            selected=box.currentText() if same else ''
            box.blockSignals(True)
            box.clear()
            # The default combo caches its first run's minimum width. Later
            # evaluations can have more digits, even in the same live run.
            metrics=box.fontMetrics()
            widest=0
            if box is self.target:
                box.addItem('Latest',None)
                widest=metrics.horizontalAdvance('Latest')
            for value in ids:
                text=str(value)
                box.addItem(text,value)
                widest=max(widest,metrics.horizontalAdvance(text))
            option=QStyleOptionComboBox()
            box.initStyleOption(option)
            area=box.style().subControlRect(QStyle.CC_ComboBox,option,QStyle.SC_ComboBoxEditField,box)
            box.setMinimumWidth(widest+option.rect.width()-area.width()+6)
            if selected:
                box.setCurrentText(selected)
            box.blockSignals(False)
        self.show()
        self.update_table()

    def update_table(self,*_):
        page=self.page
        from .run_tables import comparison_context
        report=None
        if self.enabled.isChecked():
            report=compare(page.data,self.baseline.currentData(),self.target.currentData(),design_bounds(page.root))
            comparison_context(page.root,report)
        optimizer=report['optimizer'] if report else termination(page.root)
        status=report['solver_status'] if report else solver_status(page.root)
        note=termination_note(optimizer)
        prefix=status['message']+' '+('Optimizer · '+note+' · ' if note else '')
        if not self.enabled.isChecked():
            page.table.setModel(page.model)
            count=len(page.data['EVALUATION'])
            page.note.setText(prefix+f"{count} design evaluation{'s' if count!=1 else ''} · Plot uses the history below.")
            return
        self.model=Comparison(report)
        page.table.setModel(self.model)
        page.table.resizeColumnsToContents()
        for i,width in enumerate((140,100,100,100,100)):
            page.table.setColumnWidth(i,max(width,page.table.columnWidth(i)))
        unknown=sum(c['met'] is None for c in report['constraints'])
        outside=sum(c['met'] is False for c in report['constraints'])
        status=(f'{outside} outside bounds · {unknown} unknown' if report['constraints'] else 'No saved response constraints')
        if self.model.scaled:
            status='Raw bounds · '+status+' · Positive margin is inside. Equality residual targets zero.'
        else:
            status+=' · Raw values only, before optimizer tolerances.'
        page.note.setText(prefix+status+' Percentages use the absolute baseline. '+report['design_variables']['message'])
        page.table.setColumnWidth(5,max(150,page.table.columnWidth(5)))




class SolverSummary(QDialog):
    def __init__(self,parent,root):
        import asyncio
        super().__init__(parent)
        self.setWindowTitle('SU2Flow · Solver convergence')
        self.resize(860,440)
        self.setAttribute(Qt.WA_DeleteOnClose)
        layout=QVBoxLayout(self)
        self.note=QLabel('Reading console.log…',wordWrap=True)
        self.note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.note)
        self.table=QTableWidget(0,8)
        self.table.setHorizontalHeaderLabels(['Design','Solve','Outcome','Field','Value','Criterion','Met','Log line'])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.table)
        layout.addWidget(QLabel('One row per reported criterion. Solver convergence and optimizer termination are evaluated separately.',wordWrap=True))
        buttons=QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.task=asyncio.create_task(self.load(root))

    async def load(self,root):
        import asyncio
        from shiboken6 import isValid
        from .solver_convergence import read
        try:
            data=await asyncio.to_thread(read,root)
        except (OSError,ValueError) as exc:
            if isValid(self):
                self.note.setText(shown(exc))
            return
        if not isValid(self):
            return
        self.report=data
        self.note.setText(f"{len(data['solves'])} solver reports   ·   {data['converged']} converged   ·   "
                          f"{data['limited']} reached a limit   ·   {data['unreported']} unreported")
        for solve in data['solves']:
            for field in solve['criteria'] or [{}]:
                row=self.table.rowCount()
                self.table.insertRow(row)
                stage=' · '.join(filter(None,(solve['stage'],solve.get('objective'))))
                values=[solve['design'],stage,solve['outcome'],field.get('field'),
                        field.get('value'),field.get('criterion'),{True:'Yes',False:'No',None:'—'}[field.get('met')],
                        str(solve['line'])]
                for col,text in enumerate(values):
                    item=QTableWidgetItem(text or '—')
                    item.setToolTip(solve.get('message','No final solver summary in the log.'))
                    self.table.setItem(row,col,item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)

