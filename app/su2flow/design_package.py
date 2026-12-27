"""Workflow, launch options, review and solver package of one SU2 job."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QComboBox,QFileDialog,QFormLayout,QHBoxLayout,QLabel,QPlainTextEdit,
    QPushButton,QSizePolicy,QSpinBox,QVBoxLayout,QWidget)
from .boundary_names import shown
from . import input_folder
from .staging import GRADIENTS,OPTIMIZERS,MODES,default_gradient,gradient_check,method_guidance

def plain_error(error):
    """A refusal of the run check in the words of the window."""
    from .setup_check import EXPLICIT
    return EXPLICIT.sub('Choose a value. The solver has no usable default here.',error).replace('master / ','Whole case / ',1)


def project_folder():
    from su2flow_ui.coredb.project import Project
    return Project.instance().path if Project.loaded() else None


class StartFrom(QComboBox):
    """The direct run of an adjoint run. The list is read when it opens and with each review."""
    def __init__(self,read):
        super().__init__()
        self.read=read
        self.names([])

    def names(self,runs):
        kept=self.currentData()
        self.clear()
        self.addItem('Newest direct run that fits',None)
        for name in runs:
            self.addItem(name,name)
        self.addItem('Files in the case input folder','input_folder')
        if kept and self.findData(kept)<0:
            self.addItem(kept,kept)
        self.setCurrentIndex(max(0,self.findData(kept)))

    def showPopup(self):
        self.names(self.read())
        super().showPopup()


class Package(QWidget):
    def __init__(self,doc,modes=MODES):
        super().__init__()
        from .host_state import WORDS
        self.doc=doc
        self.reviewed=None
        self.primal={}
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.mode=QComboBox()
        for name in modes:
            self.mode.addItem(WORDS[name],name)
        self.ranks=QSpinBox()
        self.ranks.setRange(1,100000)
        from .run_control import project_ranks
        self.ranks.setValue(project_ranks())
        from .plain_names import of
        from .setting_combo import SettingCombo
        self.gradient=SettingCombo('',of('MATH_PROBLEM','GRADIENT_METHOD'))
        self.gradient.addItems(GRADIENTS)
        self.followed=self.stored_gradient()
        self.gradient.setCurrentText(self.followed)
        self.optimizer=QComboBox()
        self.optimizer.addItems(OPTIMIZERS)
        self.mode.currentIndexChanged.connect(lambda _:self.options(self.workflow()))
        from .component_inputs import ExtraFiles
        self.extras=ExtraFiles()
        self.launcher=QComboBox()
        self.launcher.addItems(['Automatic','mpirun','mpiexec'])
        self.launcher.setToolTip('Automatic uses mpirun, then mpiexec. The run stops if the chosen one is not installed.')
        self.threads=QSpinBox()
        self.threads.setRange(0,1024)
        self.threads.setSpecialValueText('Default')
        self.threads.setToolTip('More than one thread needs a build with OpenMP. The run stops otherwise.')
        self.oversubscribe=QCheckBox('Allow more ranks than cores')
        self.oversubscribe.setToolTip('Open MPI refuses more ranks than cores without this.')
        self.start=StartFrom(self.direct_runs)
        self.start.setToolTip('The solution of this direct run is copied into the new run folder.')
        self.pick=QPushButton('Choose file…')
        self.pick.setToolTip('Take one solution file from another place.')
        self.pick.clicked.connect(self.choose_file)
        form.addRow('Starts from',self.start)
        form.addRow('',self.pick)
        for label,field in [('Workflow',self.mode),('MPI ranks',self.ranks),('MPI launcher',self.launcher),
                            ('',self.oversubscribe),('Threads per rank',self.threads),('Gradient',self.gradient),
                            ('Optimizer',self.optimizer)]:
            form.addRow(label,field)
        form.addRow(QLabel('Additional files'))
        form.addRow(self.extras)
        for field in (self.mode,self.start,self.launcher,self.gradient,self.optimizer):
            field.setMinimumContentsLength(10)
            field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            field.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.form=form
        self.ranks.valueChanged.connect(self.rank_options)
        self.rank_options()
        self.guidance=QLabel(wordWrap=True)
        self.guidance.setTextFormat(Qt.PlainText)
        layout.addWidget(self.guidance)
        for field in (self.gradient,self.optimizer):
            field.currentTextChanged.connect(lambda _:self.options(self.workflow()))
        self.options(self.workflow())
        self.report=QPlainTextEdit(readOnly=True,placeholderText='Review inputs lists the files, settings and problems of this run.')
        self.report.setMinimumHeight(2*self.report.fontMetrics().lineSpacing()+18)
        layout.setSpacing(4)
        form.setVerticalSpacing(5)
        layout.addWidget(self.report)
        self.run=QPushButton('Run locally')
        self.run.clicked.connect(self.launch)
        row=QHBoxLayout()
        package=QPushButton('Create solver package…')
        package.clicked.connect(self.export)
        self.check=review=QPushButton('Review inputs')
        review.clicked.connect(self.review)
        row.addWidget(review)
        row.addWidget(package)
        layout.addLayout(row)
        layout.addWidget(self.run)

    def workflow(self):
        return self.mode.currentData()

    def choose(self,name):
        index=self.mode.findData(name)
        if index<0:
            raise ValueError(f'Unknown workflow {name}')
        self.mode.setCurrentIndex(index)

    def launch(self):
        if not self.review():
            return
        from .desktop_run import invoke
        initial=Path(self.doc.session.case.path).resolve().parent if self.doc.session.case.path else ''
        geometry=getattr(self.doc.window,'su2_geometry',None)
        if geometry and geometry[2].is_file():
            initial=geometry[2].parent
        root=QFileDialog.getExistingDirectory(self,'Case input folder',str(input_folder.initial(self.doc.window,initial)))
        if root and invoke(self,source=root,chosen=True,**self.reviewed_params()):
            self.report.appendPlainText('Run started. Follow the project console.')

    def options(self,mode):
        for field in (self.gradient,self.optimizer):
            self.form.setRowVisible(field,mode=='optimization')
        for field in (self.start,self.pick):
            self.form.setRowVisible(field,mode=='adjoint')
        self.guidance.setVisible(mode in ('optimization','deformation','adjoint'))
        if mode=='adjoint':
            self.guidance.setText('An adjoint run starts from a finished direct run. SU2Flow takes the adjoint build of '
                                  'the solver for a discrete adjoint. '
                                  'SU2Flow copies the solution of the newest direct run with the same mesh and solver. '
                                  'Review inputs names it.')
        elif mode=='deformation':
            self.guidance.setText('The mesh deformation run writes a separate mesh. Check Deformation Value and Line Search Relaxation Factor. Set Output Mesh File to a new .su2 file. Review the result in Optimization > Run Optimization.')
        else:
            gradient=self.gradient.currentText()
            text=method_guidance(self.optimizer.currentText(),gradient)
            if mode=='optimization' and self.optimizer.currentText()!='POWELL' and gradient_check(self.doc.session.case,gradient):
                text+=' Check the gradient of this case first. Review inputs shows our test results.'
            self.guidance.setText(shown(text))
        if hasattr(self,'report'):
            self.report.clear()

    def rank_options(self,*_):
        for field in (self.launcher,self.oversubscribe):
            self.form.setRowVisible(field,self.ranks.value()>1)

    def stored_gradient(self):
        case=self.doc.session.case
        return case.get('GRADIENT_METHOD').raw or default_gradient(case)

    def follow_gradient(self):
        """Take a new GRADIENT_METHOD, unless another gradient was chosen here."""
        stored=self.stored_gradient()
        if stored!=self.followed:
            if self.gradient.currentText()==self.followed:
                self.gradient.setCurrentText(stored)
            self.followed=stored

    def case_changed(self):
        """A review of an earlier state of the case goes away."""
        if self.reviewed is not None and self.reviewed!=self.doc.session.preview():
            self.reviewed=None
            self.report.clear()

    def params(self):
        values=dict(mode=self.workflow(),ranks=self.ranks.value(),gradient=self.gradient.currentText(),
                    optimizer=self.optimizer.currentText(),extras=self.extras.values())
        if self.workflow()=='adjoint' and self.start.currentData():
            values['start_from']=self.start.currentData()
        return values

    def direct_runs(self):
        from .desktop_zone_meshes import preflight
        try:
            return preflight(self.doc.window,**dict(self.params(),start_from=None)).get('primal',{}).get('choices',[])
        except (ValueError,OSError):
            return []

    def choose_file(self):
        path,_=QFileDialog.getOpenFileName(self,'Solution of the direct run',str(input_folder.initial(self.doc.window,Path.home())),
                                           'Result files (*.dat *.csv)')
        if path:
            self.start.addItem(path,path)
            self.start.setCurrentIndex(self.start.count()-1)

    def reviewed_params(self):
        """The run that the review has named, also when a newer one ends in between."""
        values=self.launch_params()
        if self.primal and self.primal.get('run'):
            values['start_from']=self.primal['run']
        return values

    def launch_params(self):
        options={}
        if self.threads.value():
            options['threads']=self.threads.value()
        if self.ranks.value()>1:
            if self.launcher.currentIndex():
                options['launcher']=self.launcher.currentText()
            if self.oversubscribe.isChecked():
                options['oversubscribe']=True
        return dict(self.params(),launch=options)

    def review(self):
        try:
            from .desktop_zone_meshes import preflight
            self.doc.current()
            self.follow_gradient()
            if self.workflow()=='optimization':
                self.options('optimization')
            report=preflight(self.doc.window,**self.params())
            self.primal=primal=report.get('primal',{})
            self.start.names(primal.get('choices',[]))
            lines=['WSL or native Linux · SU2 8.6.0 · offline review',' '.join(report['argv']),'','Required inputs']
            embedded={item['filename']:item['zone'] for item in report.get('zone_files',[])}
            lines.extend(f'{name} · embedded {embedded[name]}' if name in embedded else name
                         for name in report['inputs'])
            if primal.get('run'):
                lines[1:1]=[f"Starts from run {primal['run']}"]
            if report['errors']:
                lines[1:1]=['Error · '+plain_error(e) for e in report['errors']]
            if 'targets' in report:
                from .design_targets import review_lines
                lines.extend(review_lines(report['targets']))
            if settings:=report.get('slsqp'):
                lines.extend(['','SLSQP after scaling',f"Lower bound   {settings['lower']:.12g}",
                              f"Upper bound   {settings['upper']:.12g}",
                              f"Requested accuracy   {settings['accuracy']:.12g}",''])
            folder=input_folder.folder(self.doc.window)
            absent=[name for name,reasons in report['inputs'].items() if folder is not None and name not in embedded
                    and name not in primal.get('files',{}) and
                    'master mesh' not in reasons and not input_folder.has(folder,name)
                    and not input_folder.candidates(self.doc.session.case,name,folder)]
            if absent:
                lines.extend(['',f"Missing in {folder} · {', '.join(absent)}",''])
            lines.extend('Warning · '+w for w in report['warnings'])
            exact={' '.join(report['argv']),*report['inputs']}       # the command and the file names are what runs
            self.report.setPlainText('\n'.join(line if line in exact else shown(line) for line in lines))
            return not report['errors']
        except Exception as exc:
            self.report.setPlainText(shown(exc))
            return False
        finally:
            self.reviewed=self.doc.session.preview()

    def export(self):
        if not self.review():
            return
        initial=Path(self.doc.session.case.path).resolve().parent if self.doc.session.case.path else ''
        window=self.doc.window
        if getattr(window,'su2_handoff',None) and getattr(window,'su2_geometry',None):
            initial=window.su2_geometry[2].parent
        root=QFileDialog.getExistingDirectory(self,'Case input folder',str(input_folder.initial(window,initial)))
        if not root:
            return
        path,_=QFileDialog.getSaveFileName(self,'New solver package','su2-case.zip','Zip (*.zip)')
        if path:
            try:
                from .desktop_transform import solver_mesh
                from .staging import export
                export(self.doc.session,path,root,active_mesh=solver_mesh(window,self.doc.session.case,root,True),
                       project=project_folder(),**self.reviewed_params())
                input_folder.remember(self.doc.session.case,root,chosen=True)
                self.report.appendPlainText('\nCreated '+path)
            except FileNotFoundError as exc:
                try:
                    name=Path(exc.filename).relative_to(Path(root).resolve()).as_posix()
                except (TypeError,ValueError):
                    name=''
                self.report.appendPlainText(shown(f'Missing case input {name}. Looked in {root}. No package was created.'
                                            if name not in ('','.') else str(exc)))
            except Exception as exc:
                self.report.appendPlainText(shown(exc))
