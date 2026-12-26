"""Supply selected SU2 samples to the original History and FFT editors."""
import json
from pathlib import Path
from tempfile import mkdtemp
import re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QFormLayout,QSpinBox,QComboBox,QLineEdit,
                                QLabel,QPushButton,QMessageBox)
from su2flow_ui.app import app
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.services.results import result_files
from .boundary_names import shown
from . import probes, probe_paths
from .desktop_series import times

def active_grid(window):
    import su2_results
    if not su2_results.active(window):
        raise ValueError('Load a result first.')
    return window.su2_blocks[su2_results.region(window)]['internalMesh'].dataSet

def element_samples(window,point,field):
    import su2_results
    from .dg_results import samples
    data=active_grid(window)
    rows=samples(data,point,field)
    return dict(point=point,field=field,coordinates=list(data.GetPoint(point)),
                zone=su2_results.region(window),time=times(window)['selected'],samples=rows)

def trace(window,point,field,element=None):
    import su2_results
    region=su2_results.region(window)
    frames=((key,window.su2_frames[key][region]['internalMesh'].dataSet)
            for key in times(window)['seconds'])
    moving=getattr(getattr(window,'su2_solution',None),'moving',False)
    data=probes.sample(frames,point,field,moving=moving,element=element)
    if moving:
        data['coordinates']=list(window.su2_blocks[region]['internalMesh'].dataSet.GetPoint(point))
    if region!=DEFAULT_REGION_NAME:
        data['zone']=region
    return data

def _location():
    from su2flow_ui.coredb.project import Project
    if not Project.loaded() or not result_files.has_case():
        raise ValueError('Open a project to use a probe.')
    return Project.instance().path, Path(result_files.case_root())

def save_trace(data):
    root=probe_paths.root(*_location())
    root.mkdir(parents=True,exist_ok=True)
    column=re.sub('[^A-Za-z0-9_]','_',data['field'])[:64] or 'scalar'
    if 'element' in data:
        column+=f"_e{data['element']}"
    zone=data.get('zone','')
    if zone and not re.fullmatch(r'zone[0-9]+',zone):
        raise ValueError('Invalid probe zone.')
    prefix=zone+'_' if zone else ''
    folder=Path(mkdtemp(prefix=f"SU2_{prefix}{column}_p{data['point']}_",dir=root))
    path=folder/'probe.dat'
    rows=[f'# Time\t{column}\n']
    rows.extend(f'{t:.17g}\t{v:.17g}\n' for t,v in zip(data['seconds'],data['values']))
    (folder/'probe.json').write_text(json.dumps(data,allow_nan=False,indent=2),encoding='utf8')
    path.write_text(''.join(rows),encoding='utf8')
    return path,column

def attach(editor,kind,data):
    path,column=save_trace(data)
    tab=editor.tab(kind)
    if kind=='time':
        tab._scan()
        for i in range(tab._tree.topLevelItemCount()):
            item=tab._tree.topLevelItem(i)
            if item.data(0,Qt.UserRole)==str(path):
                tab._tree.setCurrentItem(item)
                item.setSelected(True)
                break
        else:
            raise ValueError('Saved probe was not found by the History reader.')
    else:
        tab._file.setText(str(path))
        tab._column.setText(column)
        # QLineEdit.setText does not emit the textEdited signal used for autosave.
        editor._onEdited()
    app.window.appendConsole(f'Probe saved to {path}\n')
    return path

class ProbeDialog(QDialog):
    def __init__(self,editor,kind):
        super().__init__(editor)
        self.editor=editor
        self.kind=kind
        self.setWindowTitle('Point probe')
        layout=QFormLayout(self)
        from .desktop_viewport import grid
        import su2_results
        self.grid=grid(app.window)
        self._running=self._closed=False
        self.finished.connect(lambda _:setattr(self,'_closed',True))
        self.region=su2_results.region(app.window)
        self.frames=getattr(app.window,'su2_frames',None)
        self.series=bool(times(app.window)['seconds'])
        from .dg_results import names
        self.dg=names(active_grid(app.window))
        if self.region!=DEFAULT_REGION_NAME:
            layout.addRow('Result zone',QLabel(self.region))
        self.point=QSpinBox()
        self.point.setRange(0,self.grid.GetNumberOfPoints()-1)
        self.field=QComboBox()
        choices=[a.text() for a in app.window.su2_fields.actions()[1:] if a.isEnabled()] if self.series else []
        self.field.addItems(list(dict.fromkeys(choices+self.dg)))
        self.field.setCurrentText(getattr(app.window,'su2_field',None) or 'Pressure')
        layout.addRow('Mesh point ID (from 0)',self.point)
        self.marker=None
        from .component_inputs import Components
        self.target=Components('XYZ'[:app.window.su2_geometry[1].zones[list(app.window.su2_blocks).index(self.region)].ndime])
        layout.addRow('Target',self.target)
        self.find=QPushButton('Find nearest mesh point')
        self.find.clicked.connect(self.locate)
        layout.addRow(self.find)
        self.distance=QLabel()
        self.distance.setWordWrap(True)
        layout.addRow(self.distance)
        self.target.changed.connect(self.distance.clear)
        self.coords=QLabel()
        layout.addRow('Coordinates',self.coords)
        self.point.valueChanged.connect(self.update_coords)
        self.update_coords()
        layout.addRow('Scalar',self.field)
        self.element=QComboBox()
        layout.addRow('Element ID · value',self.element)
        self.point.valueChanged.connect(self.update_elements)
        self.field.currentTextChanged.connect(self.update_elements)
        self.update_elements()
        if not self.series:
            close=QPushButton('Close')
            close.clicked.connect(self.accept)
            layout.addRow(close)
            return
        use=QPushButton('Save probe and use in '+('History' if kind=='time' else 'FFT'))
        use.clicked.connect(self.use)
        layout.addRow(use)
        self.scale=QLineEdit()
        self.scale.setPlaceholderText('Enter 1 only for data in Pa')
        self.reference=QLineEdit()
        self.reference.setPlaceholderText('Optional for dB')
        layout.addRow('Pa per pressure unit',self.scale)
        layout.addRow('Reference pressure (Pa)',self.reference)
        self.rms=QPushButton('Plot pressure RMS spectrum')
        self.rms.clicked.connect(self.plot)
        layout.addRow(self.rms)
        self.note=QLabel('Requires at least four evenly spaced samples.\nMean removed. No window applied.')
        layout.addRow(self.note)
        self.field.currentTextChanged.connect(self.sync)
        self.sync()

    def update_elements(self):
        field=self.field.currentText()
        self.element.clear()
        self.layout().setRowVisible(self.element,field in self.dg)
        if field in self.dg:
            rows=element_samples(app.window,self.point.value(),field)['samples']
            if len(rows)!=1:
                self.element.addItem('Choose element' if rows else 'No incident elements')
            for row in rows:
                self.element.addItem(f"{row['element']} · {row['value']:.12g}",row['element'])

    def sync(self):
        for w in (self.scale,self.reference,self.rms,self.note):
            self.layout().setRowVisible(w,self.field.currentText() in probes.PRESSURE_FIELDS)

    def locate(self):
        try:
            xyz=self.target.numbers()
            if len(xyz)==2 and app.window.su2_geometry[1].zones[list(app.window.su2_blocks).index(self.region)].ndime==2:
                xyz.append(0.)
        except ValueError as exc:
            QMessageBox.warning(self,self.windowTitle(),shown(exc))
            return

        def found(match):
            self.point.setValue(match['point'])
            low,high=self.grid.GetBounds()[::2],self.grid.GetBounds()[1::2]
            outside=any(not a<=x<=b for a,x,b in zip(low,xyz,high))
            self.distance.setText(f"Distance to mesh point  {match['distance']:.8g}"+
                                  ('\nThe target lies outside the mesh. The probe uses the nearest mesh point.' if outside else ''))

        def search():
            from .volume_service import run_here
            return run_here(self.grid,'su2.nearest',dict(point=xyz)).value
        self.calculate('Searching the nearest mesh point…',search,found)

    def calculate(self,text,work,show):
        """``show(work())`` with ``work`` on the VTK worker, a Cancel dialog and a stale check."""
        from .volume_service import Cancelled,launch,waiting,work as on_worker
        if self._running:
            return

        def failed(exc):
            if not isinstance(exc,Cancelled) and not self._closed:
                QMessageBox.warning(self,self.windowTitle(),shown(exc))

        async def make():
            try:
                with waiting(self,self.windowTitle(),text) as (cancel,progress):
                    closing=self.finished.connect(lambda _:cancel.set())
                    try:
                        value=await on_worker(app.window,work,progress=progress,cancel=cancel)
                    finally:
                        self.finished.disconnect(closing)
            finally:
                self._running=False
            if not self._closed:
                show(value)

        def inline():
            try:
                value=work()
            except Exception as exc:
                self._running=False
                return failed(exc)
            self._running=False
            try:
                show(value)
            except Exception as exc:
                failed(exc)
        self._running=True              # before the task starts, so a second click is ignored
        launch(make,inline,failed)

    def showEvent(self,event):
        super().showEvent(event)
        self.draw()

    def hideEvent(self,event):
        if self.marker is not None:
            view=app.window.renderingView()
            view.removeActor(self.marker)
            self.marker=None
            view.refresh()
        super().hideEvent(event)

    def draw(self):
        from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
        from vtkmodules.vtkFiltersSources import vtkPointSource
        view=app.window.renderingView()
        if self.marker is None:
            self.source=vtkPointSource()
            self.source.SetNumberOfPoints(1)
            self.source.SetRadius(0)
            mapper=vtkPolyDataMapper()
            mapper.SetInputConnection(self.source.GetOutputPort())
            self.marker=vtkActor()
            self.marker.SetMapper(mapper)
            self.marker.PickableOff()
            self.marker.GetProperty().SetColor(1.,.1,.7)
            self.marker.GetProperty().SetPointSize(13)
            self.marker.GetProperty().SetRenderPointsAsSpheres(True)
            from widgets.rendering.tool_marks import mark
            view.addActor(mark(self.marker))
        self.source.SetCenter(*self.grid.GetPoint(self.point.value()))
        view.refresh()

    def update_coords(self):
        self.distance.clear()
        if self.isVisible():
            self.draw()
        self.coords.setText(', '.join(f'{x:.8g}' for x in self.grid.GetPoint(self.point.value())))

    def current(self):
        return self.checked()()

    def sampler(self):
        """The time loop of the present choice. The boxes are read here, not on the worker."""
        from .volume_service import Frozen
        window,choice=Frozen(app.window),(self.point.value(),self.field.currentText(),self.element.currentData())
        return lambda:trace(window,*choice)

    def checked(self):
        import su2_results
        if (self.region!=su2_results.region(app.window) or
                self.frames is not getattr(app.window,'su2_frames',None)):
            raise ValueError('The active zone or timeline changed. Reopen the probe editor.')
        return self.sampler()

    def use(self):
        try:
            work=self.checked()
        except Exception as exc:
            QMessageBox.warning(self,self.windowTitle(),shown(exc))
            return

        def save(data):
            attach(self.editor,self.kind,data)
            self.accept()
        self.calculate('Reading the probe values…',work,save)

    def plot(self):
        try:
            if not self.scale.text().strip():
                raise ValueError('Specify the conversion to pascals first.')
            ref=self.reference.text().strip()
            scale,reference=float(self.scale.text()),float(ref) if ref else None
            work=self.checked()
        except Exception as exc:
            QMessageBox.warning(self,self.windowTitle(),shown(exc))
            return
        self.calculate('Reading the probe values…',work,lambda data:self.spectrum(data,scale,reference))

    def spectrum(self,data,scale,ref):
        import pandas as pd
        try:
            result=probes.pressure(data,scale,ref)
            columns=({f"dB re {result['reference_pa']:g} Pa":result['db']} if ref
                     else {'Pressure RMS (Pa)':result['rms_pa']})
            frame=pd.DataFrame(columns,index=pd.Index(result['frequency_hz'],name='Frequency (Hz)'),dtype=float)
            if frame.isna().all().all():
                raise ValueError('Zero pressure fluctuation has no finite dB level.')
            title=f"Pressure spectrum · point {result['point']}"
            if result.get('element') is not None:
                title+=f" · element {result['element']}"
            if result.get('zone') is not None:
                title+=f" · zone {result['zone']}"
            app.window.openPlotDock(title,frame,False)
            from .pressure_blocks import block_notes
            comparison, _ = block_notes(result)
            app.window.appendConsole(f"Point {result['point']} · fluctuation RMS {result['total_rms_pa']:.8g} Pa\n"
                                     + comparison + '\n')
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self,self.windowTitle(),shown(exc))

def browse(editor,kind):
    from .dg_results import names
    import su2_results
    if not times(app.window)['seconds'] and not (su2_results.active(app.window) and names(active_grid(app.window))):
        QMessageBox.information(editor,'Probe','Use File → Load time series first.')
        return
    ProbeDialog(editor,kind).exec()

def _install_save_as():
    import asyncio
    from functools import wraps
    from su2flow_ui.base.plot.plot_definition import PlotDefinitionManager
    from su2flow_ui.case_io.file_system import FileSystem
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade

    original=WorkflowAPIFacade.save_as
    @wraps(original)
    async def save_as(self,src,dst,regions):
        refs=probe_paths.references(PlotDefinitionManager.plots())
        if not refs:
            return await original(self,src,dst,regions)
        project,case=_location()
        if Path(src)!=project or case!=project/FileSystem.CASE_DIRECTORY_NAME:
            raise ValueError("Save the plots from the active project's main case.")

        # Keep dependency copying inside the native save worker's rollback boundary.
        missing=[]
        class PlotFiles(FileSystem):
            @classmethod
            def _copyCaseForSaveAs(cls,sourcePath,projectPath,regions):
                super()._copyCaseForSaveAs(sourcePath,projectPath,regions)
                missing.extend(probe_paths.copy_pairs(refs,sourcePath,projectPath,cls.CASE_DIRECTORY_NAME))

        await asyncio.to_thread(PlotFiles.saveAs,src,dst,regions)
        for ref in missing:
            app.window.appendConsole(f'Missing probe files for {ref}. Reattach this probe in the saved plot.\n')
    WorkflowAPIFacade.save_as=save_as

def install():
    from su2flow_ui.base.plot.plot_definition import PlotDefinition
    from su2flow_ui.case_io.file_system import FileSystem
    from su2flow_ui.view.results.plots.plots_page import PlotEditor
    import su2_results
    has_mesh=result_files.has_poly_mesh
    listed=result_files.times
    def mesh():
        return su2_results.active(app.window) or has_mesh()
    def listed_times():
        if su2_results.active(app.window):
            return times(app.window)['seconds'] or (['0'] if app.window.su2_solution else [])
        return listed()
    result_files.has_poly_mesh=mesh
    result_files.times=listed_times
    calculated=FileSystem.hasCalculationResults
    def probe_folder(path):
        return path.name.startswith('SU2_') and (path/'probe.json').is_file() and (path/'probe.dat').is_file()
    def calculation(cls):
        if not calculated():
            return False
        entries=list(cls._postProcessingPath.iterdir())
        return not entries or not all(probe_folder(p) for p in entries)
    FileSystem.hasCalculationResults=classmethod(calculation)

    from dataclasses import replace
    from su2flow_ui.case_io import post_file_reader
    from su2flow_ui.services.results_api.plots import PlotsAPI
    from su2flow_ui.view.results.plots import plots_page
    parse=PlotDefinition.fromElement
    serialize=PlotDefinition.toElement
    reader=post_file_reader.readOutputSeries
    case_path=PlotsAPI._case_path
    def xml(plot):
        return serialize(replace(plot,options=probe_paths.options(plot.kind,plot.options)))
    def definition(element):
        plot=parse(element)
        if plot.kind in ('history','fft'):
            plot.options=probe_paths.options(plot.kind,plot.options,case=result_files.post_processing_root().parent)
        return plot
    def read(path):
        if probe_paths.relative(path) is not None:
            path=probe_paths.checked(path,*_location())
        return reader(path)
    def resolve(root,text):
        if probe_paths.relative(text) is None:
            return case_path(root,text)
        project,case=_location()
        if Path(root)!=case:
            raise ValueError('The probe belongs to a different case.')
        return probe_paths.checked(text,project,case)
    PlotDefinition.toElement=xml
    PlotDefinition.fromElement=staticmethod(definition)
    post_file_reader.readOutputSeries=plots_page.readOutputSeries=read
    PlotsAPI._case_path=staticmethod(resolve)
    _install_save_as()
    init=PlotEditor.__init__
    def setup(editor,*args,**kwargs):
        init(editor,*args,**kwargs)
        for kind in ('time','fft'):
            tab=editor.tab(kind)
            button=QPushButton('Point probe…')
            button.setObjectName('su2.probe.'+kind)
            button.clicked.connect(lambda checked=False,k=kind:browse(editor,k))
            if kind=='time':
                tab.layout().itemAt(0).layout().addWidget(button)
            else:
                tab.layout().addWidget(button)
    PlotEditor.__init__=setup
    from . import plot_histories
    plot_histories.install()
