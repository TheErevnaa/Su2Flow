"""Pages of the Optimization section: run and design history."""
from types import SimpleNamespace
import asyncio
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import (QAbstractItemView,QFormLayout,QGridLayout,QLabel,QPushButton,QSizePolicy,QTableWidget,
    QTableWidgetItem,QVBoxLayout,QWidget)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox,QHBoxLayout
from su2flow_ui.app import app
from .boundary_names import shown
from .task_page import TaskPage

WORKFLOWS=('optimization','adjoint','deformation')
STOP_TEXT=('Same as Stop now in Solution > Run. The solver ends its iteration and writes its files. This can take minutes. '
           'An optimization starts no further design and keeps the finished ones. The project is not saved.')
MOST_ERRORS=4


def line(text='',name=''):
    label=QLabel(text,wordWrap=True)
    label.setTextFormat(Qt.PlainText)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setMinimumWidth(0)
    if name:
        label.setObjectName(name)
    return label


def heading(text):
    label=QLabel(text)
    font=label.font()
    font.setBold(True)
    label.setFont(font)
    return label


class RunView(TaskPage):
    """A page that follows the open case and the active or last run. Job.update_progress calls show_run()."""
    revert=SimpleNamespace(setVisible=lambda on:None)       # Document.groups expects one. This page holds no edits.

    def build(self,layout):
        self.summary=line(name='optimizationSummary')
        layout.addWidget(self.summary)
        self.fill(layout)
        layout.addStretch(1)
        self.reload()

    @property
    def job(self):
        return getattr(app.window,'su2_job',None)

    @property
    def document(self):
        return getattr(app.window,'su2_document',None)

    def reload(self):
        """Document.refresh() calls this after each change of the case."""
        document=self.document
        if document is None:
            return
        if self not in document.groups:
            document.groups.append(self)
        from . import optimization_case
        text=optimization_case.of(document.session).summary
        self.summary.setText(shown(text))
        self.summary.setVisible(bool(text))
        self.show_case()
        self.show_run()

    def showEvent(self,event):
        super().showEvent(event)
        self.reload()

    def show_case(self):
        pass

    def show_run(self):
        pass


def first_workflow(session):
    """The workflow of the case. Only the start value: a workflow chosen on the page stays."""
    from .optimization_case import of
    kinds=of(session).kinds
    adjoint={'discrete_adjoint','continuous_adjoint'}.intersection(kinds)
    return 'adjoint' if adjoint and 'shape' not in kinds else 'optimization'


class RunOptimizationPage(RunView):
    """Adjoint, deformation and optimization runs of the open case."""
    TITLE='Run Optimization'

    def fill(self,layout):
        self.package=self.session=None
        self.chosen=False
        self.place=QVBoxLayout()
        layout.addLayout(self.place)
        self.links=QWidget()
        links=QGridLayout(self.links)
        links.setContentsMargins(0,0,0,0)
        links.setColumnStretch(0,1)
        self.link_rows={}
        for row,(name,text,title,menu) in enumerate((
                ('deform','Settings of the mesh deformation run','Dynamic Mesh','MENU_SETUP_DYNAMIC_MESH'),
                ('output','Output Mesh File, the name of the new mesh','General','MENU_SETUP_GENERAL'))):
            label=line(text)
            button=QPushButton(title)
            button.setObjectName(name+'Link')
            button.setToolTip(f'Open Setup > {title}')
            button.clicked.connect(lambda _=False,menu=menu:app.window.navigateToMenu(menu))
            links.addWidget(label,row,0)
            links.addWidget(button,row,1)
            self.link_rows[name]=(label,button)
        layout.addWidget(self.links)
        self.missing=line(name='missingInputs')
        layout.addWidget(self.missing)
        layout.addWidget(heading('Active or last run'))
        self.state=QFormLayout()
        self.state.setVerticalSpacing(4)
        self.state.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.values={}
        for title in ('State','Workflow','Last report','Limits','Optimizer','Folder'):
            self.values[title]=line()
            self.values[title].setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
            self.state.addRow(title,self.values[title])
        layout.addLayout(self.state)
        self.stop=QPushButton('Stop now')
        self.stop.setObjectName('stopRun')
        self.stop.setToolTip(STOP_TEXT)
        self.stop.clicked.connect(self.stop_run)
        self.review=QPushButton('Review deformed mesh…')
        self.review.setObjectName('reviewDeformedMesh')
        self.review.setToolTip('Compare the mesh that the mesh deformation run wrote with the mesh of the case. Nothing changes before Replace mesh.')
        self.review.clicked.connect(self.review_mesh)
        layout.addWidget(self.stop)
        layout.addWidget(self.review)
        self.check=QTimer(self,singleShot=True,interval=300)
        self.check.timeout.connect(self.show_missing)

    def show_case(self):
        document=self.document
        if self.package is None or self.package.doc is not document:
            self._new_package(document)
        if document.session is not self.session:
            self.session,self.chosen=document.session,False
            self.package.report.clear()
        if not self.chosen:
            self.package.mode.blockSignals(True)
            self.package.choose(first_workflow(document.session))
            self.package.mode.blockSignals(False)
        self.package.follow_gradient()
        self.package.case_changed()
        self._follow_ranks()
        self._links()
        self.check.start()

    def _new_package(self,document):
        from .design_package import Package
        if self.package is not None:
            self.package.hide()
            self.package.deleteLater()
        self.package=Package(document,WORKFLOWS)
        self.package.layout().setContentsMargins(0,0,0,0)
        self.package.mode.activated.connect(self._choose)
        self.package.mode.currentIndexChanged.connect(self._mode)
        for box in (self.package.gradient,self.package.optimizer):
            box.currentTextChanged.connect(lambda _:self.check.start())
        self.ranks=self.package.ranks.value()
        self.place.addWidget(self.package)

    def _choose(self,*_):
        self.chosen=True

    def _mode(self,*_):
        self._links()
        self.check.start()

    def _links(self):
        self.links.setVisible(self.package.workflow() in ('deformation','optimization'))
        for widget in self.link_rows['output']:         # an optimization names the meshes of its designs itself
            widget.setVisible(self.package.workflow()=='deformation')

    def _follow_ranks(self):
        """The ranks of the project, unless another number was entered here."""
        from .run_control import project_ranks
        ranks=project_ranks()
        if self.package.ranks.value()==self.ranks:
            self.package.ranks.setValue(ranks)
            self.ranks=ranks

    def show_missing(self):
        """What the chosen workflow still needs. It reads the case and applies nothing."""
        if not self.isVisible():
            return
        lines=[]
        if self.document.pending:
            lines.append('Some edits are not applied yet. Review inputs applies them.')
        if getattr(app.window,'su2_geometry',None) is None:
            lines.append('No mesh is loaded.')
        try:
            from .desktop_zone_meshes import preflight
            errors=preflight(app.window,**self.package.params())['errors']
        except Exception as exc:
            errors=[str(exc)]
        from .design_package import plain_error
        lines+=[error if error.startswith('Add ') else 'Missing · '+error for error in map(plain_error,errors[:MOST_ERRORS])]
        if len(errors)>MOST_ERRORS:
            lines.append(f'{len(errors)-MOST_ERRORS} more. Choose Review inputs.')
        self.missing.setText(shown('\n'.join(lines)))
        self.missing.setVisible(bool(lines))

    def show_run(self):
        job=self.job
        if job is None or self.package is None:
            return
        from .desktop_batch import running
        batch=running(app.window)
        report=job.files.report if job.files else {}
        snapshot=job.progress.row()
        progress=' · '.join(v for v in snapshot[1:] if v!='—')
        optimizer=[f"{job.optimizer[key]} {key.replace('_',' ')}" for key in
                   ('iterations','function_evaluations','gradient_evaluations') if key in job.optimizer]
        if job.optimizer.get('termination'):
            optimizer.insert(0,job.optimizer['termination'])
        from .host_state import WORDS
        from .run_page import first_error
        state,why=job.phase,''
        found=first_error(job.tail) if job.phase in ('Failed','Interrupted') else None
        if found:                                   # as in Solution > Run
            state,why=f'{job.phase} · {found[0]}','\n'.join(found[1])
        values={'State':state+(' · batch of cases' if batch else ''),'Workflow':WORDS.get(report.get('mode',''),report.get('mode','')),
                'Last report':progress if job.active or report else '',
                'Limits':', '.join(job.limits)+' · convergence unverified' if job.limits else '',
                'Optimizer':' · '.join(optimizer),'Folder':job.folder.name if job.folder else ''}
        for title,text in values.items():
            label=self.values[title]
            text=shown(text)
            if label.text()!=text:
                label.setText(text)
            self.state.setRowVisible(label,bool(text))
        self.values['State'].setToolTip(shown(why))
        self.values['Folder'].setToolTip(str(job.folder or ''))
        self.stop.setEnabled(bool(job.can_stop if job.active else batch and not batch.stopping))
        self.stop.setText('Stopping…' if job.active and job.phase=='Stopping' else 'Stop now')
        busy=bool(job.active or batch)
        self.package.run.setEnabled(not busy)
        self.package.run.setToolTip('Another run is active.' if busy else '')
        self.review.setEnabled(not busy)

    def stop_run(self):
        """The command behind Stop in Solution > Run, also for a batch."""
        from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage
        ProcessInformationPage._cancelCalculationClicked(self)
        self.show_run()

    def review_mesh(self):
        from .desktop_run import review_deformed
        if getattr(self,'reviewing',None) is None or self.reviewing.done():
            self.reviewing=asyncio.ensure_future(review_deformed(app.window))


class DesignHistoryPage(RunView):
    """The designs of the active or last optimization in short. The numbers and plots are in SU2 run tables."""
    TITLE='Design History'

    def fill(self,layout):
        self.root=self.stamp=self.filled=None
        self.note=line(name='designHistoryNote')
        layout.addWidget(self.note)
        self.table=QTableWidget(0,3)
        self.table.setObjectName('designHistoryTable')
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.cellClicked.connect(self.load_design)
        layout.addWidget(self.table)
        self.loaded=line(name='designHistoryResult')
        layout.addWidget(self.loaded)
        self.series={}
        row=QHBoxLayout()
        self.what=QComboBox()
        self.what.setObjectName('designHistoryPlotWhat')
        self.what.setAccessibleName('Quantity to plot')
        self.what.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.what.setMinimumContentsLength(8)
        row.addWidget(self.what,1)
        self.plot=QPushButton('Plot')
        self.plot.setObjectName('designHistoryPlot')
        self.plot.setToolTip('Draw this quantity, with its limit, over the design number.')
        self.plot.clicked.connect(self.plot_history)
        row.addWidget(self.plot)
        layout.addLayout(row)
        self.open=QPushButton('Open run tables…')
        self.open.setObjectName('openRunTables')
        self.open.setToolTip('All columns of history_project.csv, a comparison of two designs, solver convergence and plots.')
        self.open.clicked.connect(self.open_tables)
        layout.addWidget(self.open)

    def show_run(self):
        """Read the file again only when it has changed."""
        if self.job is None or not self.isVisible():
            return
        from .design_history import designs,latest_design_run
        self.root=root=latest_design_run(app.window)
        path=root/'history_project.csv' if root else None
        try:
            info=path.stat() if path else None
            stamp=(root,info and (info.st_mtime_ns,info.st_size))
        except OSError:
            stamp=(root,None)
        if stamp==self.stamp:
            return
        self.stamp=stamp
        if root is None:
            self.empty('No design history in this project. Start an optimization in Optimization > Run Optimization.')
        elif stamp[1] is None:
            self.empty(f'Run {root.name}. No design has finished yet.')
        else:
            try:
                self.fill_table(root,designs(root))
                self.filled=root
            except Exception as exc:
                text=str(exc)
                if text=='No results found':        # the header only, or nothing yet
                    self.empty(f'Run {root.name}. No design has finished yet.')
                elif text.startswith(('Row ','Incomplete history')) and self.filled==root:
                    return                          # a row is being written: the last table stays
                else:
                    self.empty(f'Run {root.name}. The design history cannot be read: {exc}')

    def empty(self,text):
        self.filled=None
        self.note.setText(shown(text))
        self.table.hide()
        self.open.hide()
        for widget in (self.what,self.plot,self.loaded):
            widget.hide()

    def fill_table(self,root,report):
        names=report['objectives'] or ['Objective']
        said=[f"Run {root.name} · {len(report['designs'])} design{'s'*(len(report['designs'])!=1)}"]
        if not report['objectives']:
            said.append('This run did not record its objective. The run tables show every column.')
        self.note.setText(shown('\n'.join(said)))
        from . import target_names
        from su2flow_ui.view.theming import status_colors
        designs=report['designs']
        first=designs[0] if designs else dict(checks=[],more={})
        limits=[f"{target_names.target(c['field'])} {c['op']} {c['bound']:.6g}" for c in first['checks']]
        more=list(first['more'])
        self.table.setColumnCount(len(names)+2+len(limits)+len(more))
        self.table.setHorizontalHeaderLabels(['Design',*map(target_names.target,names),'Constraints',*limits,
                                              *({'AOA':'Angle of attack'}.get(n,target_names.target(n)) for n in more)])
        self.table.setRowCount(len(designs))
        self.numbers=[design['number'] for design in designs]
        def number(value):
            return '—' if value is None else f'{value:.6g}'
        for row,design in enumerate(designs):
            values=['unknown' if v is None else f'{v:.8g}' for v in design['values']] or ['unknown']
            for column,text in enumerate([str(design['number']),*values,design['constraints']]):
                item=QTableWidgetItem(text)
                item.setToolTip(shown(design['detail']) if column==len(names)+1 else text)
                if column<=len(names):
                    item.setTextAlignment(Qt.AlignRight|Qt.AlignVCenter)
                self.table.setItem(row,column,item)
            for column,check in enumerate(design['checks'],len(names)+2):
                text=f"{number(check['value'])} ({check['op']} {check['bound']:.6g})"
                if check['met'] is False:
                    text+=' not met'
                item=QTableWidgetItem(text)
                item.setToolTip(text)
                if check['met'] is False:
                    item.setForeground(QColor(status_colors.token('status.danger.text')))
                elif check['met']:
                    item.setForeground(QColor(status_colors.token('status.success.text')))
                self.table.setItem(row,column,item)
            for column,name in enumerate(more,len(names)+2+len(limits)):
                item=QTableWidgetItem(number(design['more'].get(name)))
                item.setTextAlignment(Qt.AlignRight|Qt.AlignVCenter)
                self.table.setItem(row,column,item)
        # What can be drawn over the design number: each goal, each constraint with its limit, and the rest.
        self.series={}
        for place,name in enumerate(names):
            self.series[f'Goal · {target_names.target(name)}']={name:[d['values'][place] if d['values'] else None for d in designs]}
        for place,title in enumerate(limits):
            self.series[f'Constraint · {title}']={'Value':[d['checks'][place]['value'] for d in designs],
                                                  'Limit':[d['checks'][place]['bound'] for d in designs]}
        for name in more:
            title={'AOA':'Angle of attack'}.get(name,target_names.target(name))
            self.series[title]={title:[d['more'].get(name) for d in designs]}
        chosen=self.what.currentText()
        self.what.clear()
        self.what.addItems(list(self.series))
        if chosen in self.series:
            self.what.setCurrentText(chosen)
        for widget in (self.what,self.plot):
            widget.setVisible(bool(self.series))
        from su2flow_ui.view.solution.panel_fit import fitTable
        fitTable(self.table,rows=8,hscroll=self.table.columnCount()>3)
        self.table.show()
        self.open.show()

    def plot_history(self):
        import pandas as pd
        title=self.what.currentText()
        if title not in self.series:
            return
        frame=pd.DataFrame(self.series[title],index=pd.Index(self.numbers,name='Design'),dtype=float)
        chart=app.window.openPlotDock(title,frame,False).chart()
        chart.applyStyle(dict(chart.chartStyle(),xLabel='Design',yLabel=title.split(' · ',1)[-1]))

    def load_design(self,row,_column=0):
        """The surface of the clicked design on its own mesh. View > Restore project view brings the case back."""
        from .design_history import surface_field,surface_table
        from .desktop_sensitivity import show
        from .run_tables import read
        number=self.numbers[row]
        try:
            table=surface_table(self.root,number)
            field=surface_field(read(self.root,table))
            show(app.window,self.root,table,field)
            text=f'Design {number}: {field} on its surface. View > Restore project view returns to the case.'
        except Exception as exc:
            text=f'Design {number} cannot be shown: {exc}'
        self.loaded.setText(shown(text))
        self.loaded.show()

    def open_tables(self):
        from .desktop_tables import browse
        browse(app.window,self.root)
