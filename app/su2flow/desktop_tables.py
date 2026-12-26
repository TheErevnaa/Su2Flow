"""Browse solver and optimization tables in the design and Results workflows."""
from pathlib import Path
import math
from su2flow.late_imports import pd
from PySide6.QtCore import QAbstractTableModel,Qt,QModelIndex
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QComboBox,QPushButton,
    QFileDialog,QTableView,QLabel,QDialog,QMessageBox,QStyle,QStyleOptionComboBox,QStylePainter)
from su2flow_ui.app import app
from . import run_table_view
from .boundary_names import shown
from . import run_tables

class NumericTable(QAbstractTableModel):
    def __init__(self,data):
        super().__init__()
        self.columns=list(data)
        self.arrays=list(data.values())
        components=getattr(data,'ffd_components',None)
        self.components=components if components and len(components)==self.rowCount() else None

    def _ffd_tip(self,row):
        entry=self.components[row]
        if not entry['indices']:
            parameters='  '.join(map(str,entry.get('parameters',())))
            return (f"Row {row+1} · {entry['label']} · VARIABLE {entry['variable']}\n"
                    f"Parameters  {parameters}\nDesign scale  {entry['scale']}\n"
                    "Raw gradient projection values from the CSV. No additional scaling applied.")
        location=' · '.join(f'{axis} = {index}' for axis,index in zip('ijk',entry['indices']))
        direction='  '.join(str(value) for value in entry['direction'])
        return (f"Row {row+1} · {entry['label']} · VARIABLE {entry['variable']}\n"
                f"FFD box {entry['box']} · {location}\n"
                f"Direction  {direction}\nDesign scale  {entry['scale']}\n"
                "Raw gradient projection values from the CSV. No additional scaling applied.")

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() or not self.arrays else len(self.arrays[0])

    def data(self,index,role=Qt.DisplayRole):
        if role==Qt.DisplayRole and index.isValid():
            value=self.arrays[index.column()][index.row()]
            return run_table_view.short(value)
        if role==Qt.ToolTipRole and not self.components and index.isValid():
            value=self.arrays[index.column()][index.row()]
            return repr(float(value))
        if role==Qt.ToolTipRole and self.components and index.isValid():
            value=self.arrays[index.column()][index.row()]
            return f'{self.columns[index.column()]} = {value}\n'+self._ffd_tip(index.row())

    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if role in (Qt.DisplayRole,Qt.ToolTipRole):
            if orientation==Qt.Vertical and self.components and 0<=section<len(self.components):
                if role==Qt.ToolTipRole:
                    return self._ffd_tip(section)
                return f"{section+1} · {self.components[section]['label']}"
            return self.columns[section] if orientation==Qt.Horizontal else str(section+1)

class TableSelector(QComboBox):
    """Keep the full result path in the model and the filename in view."""
    def __init__(self):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)

    def paintEvent(self,event):
        opt=QStyleOptionComboBox()
        self.initStyleOption(opt)
        rect=self.style().subControlRect(QStyle.CC_ComboBox,opt,QStyle.SC_ComboBoxEditField,self)
        width=max(1,rect.width()-6)
        text=opt.currentText
        if opt.fontMetrics.horizontalAdvance(text)<=width:
            return super().paintEvent(event)
        # Prefer to shorten only the parent path, keeping the extension intact.
        folder,sep,name=text.rpartition('/')
        room=width-opt.fontMetrics.horizontalAdvance(sep+name)
        if sep and room>=opt.fontMetrics.horizontalAdvance('…'):
            opt.currentText=opt.fontMetrics.elidedText(folder,Qt.ElideMiddle,room)+sep+name
        else:
            opt.currentText=opt.fontMetrics.elidedText(name,Qt.ElideMiddle,width)
        painter=QStylePainter(self)
        try:
            painter.drawComplexControl(QStyle.CC_ComboBox,opt)
            painter.drawControl(QStyle.CE_ComboBoxLabel,opt)
        finally:
            painter.end()

class Tables(QWidget):
    def __init__(self,window,root=None):
        super().__init__()
        self.window=window
        layout=QVBoxLayout(self)
        controls=QHBoxLayout()
        self.files=TableSelector()
        self.files.currentTextChanged.connect(self.read)
        controls.addWidget(self.files,1)
        for title,fn in [('Latest run',self.latest),('Open folder…',self.choose),('Refresh',self.refresh)]:
            button=QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(fn)
            controls.addWidget(button)
        self.stations=QPushButton('Station profile')
        self.stations.setAutoDefault(False)
        self.stations.setCheckable(True)
        self.stations.clicked.connect(self.profile)
        controls.addWidget(self.stations)
        self.scale=QComboBox()
        for title,value in [('Full range',100),('Absolute P95',95),('Absolute P90',90)]:
            self.scale.addItem(title,value)
        self.scale.setToolTip('Percentiles saturate extreme colors only. Signed gradients use a symmetric range.')
        controls.addWidget(self.scale)
        self.surface=QPushButton('Show surface')
        self.surface.setAutoDefault(False)
        self.surface.setToolTip('Preview the Y field on its design mesh. Restore the project from View.')
        self.surface.clicked.connect(self.preview)
        controls.addWidget(self.surface)
        layout.addLayout(controls)
        self.baseline=QComboBox()
        self.baseline.setAccessibleName('Station comparison baseline')
        self.baseline.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.baseline.activated.connect(lambda _:self.profile(True))
        layout.addWidget(self.baseline)
        from .design_history import History
        self.history=History(self)
        layout.addWidget(self.history)
        self.note=QLabel(wordWrap=True)
        self.note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.note)
        self.table=QTableView()
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table)
        row=QHBoxLayout()
        self.x=QComboBox()
        self.y=QComboBox()
        self.y.currentIndexChanged.connect(self.spectrum_note)
        for title,box in [('X',self.x),('Y',self.y)]:
            row.addWidget(QLabel(title))
            row.addWidget(box,1)
        self.draw=QPushButton('Plot')
        self.draw.setAutoDefault(False)
        self.draw.clicked.connect(self.plot)
        self.acoustic=QPushButton('Acoustics…')
        self.acoustic.clicked.connect(self.analyze)
        self.save_spectrum=QPushButton('Export spectrum…')
        self.save_spectrum.clicked.connect(self.export_spectrum)
        for button in (self.acoustic,self.save_spectrum):
            button.setAutoDefault(False)
            row.addWidget(button)
        row.addWidget(self.draw)
        layout.addLayout(row)
        if root is None or root==window.su2_job.folder:
            self.latest()
        else:
            self.history.follow=False
            self.root=Path(root)
            self.refresh()

    def latest(self):
        self.history.follow=True
        self.history.live=self.window.su2_job.active
        self.root=self.window.su2_job.folder
        self.refresh()

    def choose(self):
        root=QFileDialog.getExistingDirectory(self,'Results folder',str(self.root or ''))
        if root:
            self.history.follow=False
            self.root=Path(root)
            self.refresh()

    def refresh(self):
        previous=self.files.currentText()
        self.files.blockSignals(True)
        self.files.clear()
        try:
            self.files.addItems(run_tables.tables(self.root))
            if previous and self.files.findText(previous)>=0:
                self.files.setCurrentText(previous)
            elif self.files.findText('history_project.csv')>=0:
                self.files.setCurrentText('history_project.csv')
        finally:
            self.files.blockSignals(False)
        self.read(self.files.currentText())

    def read(self,name,data=None):
        self.files.setToolTip(self.files.currentText())
        self._welch_summary=None
        self.note.setToolTip('')
        self.history.hide()
        self.baseline.hide()
        self.baseline.clear()
        self.stations.hide()
        self.stations.setChecked(False)
        self.surface.hide()
        self.scale.hide()
        self.x.clear()
        self.y.clear()
        self.draw.setEnabled(False)
        self.table.setModel(None)
        self.data={}
        self.source={}
        self.acoustic.setEnabled(False)
        self.acoustic.setToolTip('')
        self.save_spectrum.setEnabled(False)
        if not name:
            self.note.setText('Choose a run folder with CSV files or a multizone console.log.')
            return
        try:
            if data is None:
                data=run_tables.read(self.root,name)
            self.source=self.data=data
            from .acoustics import history_options
            _,_,reason=history_options(name,data,self.root)
            self.acoustic.setEnabled(not reason)
            self.acoustic.setToolTip(reason)
            self.model=NumericTable(data)
            self.table.setModel(self.model)
            run_table_view.share_width(self.table)
            self.note.setText(run_tables.summary(data))
            self.x.addItems(list(data))
            self.y.addItems(list(data))
            if isinstance(data,run_tables.equivalent_area.Profile):
                self.y.addItems([run_tables.equivalent_area.OVERLAY,data.delta])
            self.x.setCurrentText('EVALUATION' if 'EVALUATION' in data else 'Inner_Iter')
            self.y.setCurrentIndex(min(1,len(data)-1))
            if isinstance(data,run_tables.turbo_profiles.Profile):
                self.y.setCurrentText(data.default_y)
            for key in ('GRADIENT','DRAG','Surface_Sensitivity','CD'):
                if key in data:
                    self.y.setCurrentText(key)
                    break
            if name.startswith(run_tables.zone_history.TITLE) and not name.endswith('.csv'):
                axes=run_tables.zone_history.AXES
                self.x.setCurrentText('Screen_Row' if 'Time_Iter' in data else 'Outer_Iter')
                self.y.setCurrentText(next((key for key in data if key not in axes),'Outer_Iter'))
                self.note.setText(run_tables.summary(data)+' · Console precision. Labels may be shortened by the solver. Column numbers distinguish repeated labels.')
            if self.x.currentText() in ('Inner_Iter','Outer_Iter','Screen_Row','Time_Iter') or 'Inner_Iter' in data:
                if self.x.currentText()!='EVALUATION':
                    self.x.setCurrentText(run_table_view.start_axis(data,self.x.currentText()))
            elif not run_table_view._varies(data[self.x.currentText()]):
                self.x.setCurrentText(run_table_view.start_axis(data))
            self.draw.setEnabled(len(data)>1)
            self.history.configure(name)
            self.stations.setVisible(run_tables.station_candidate(data))
            from .sensitivity import fields
            available=bool(fields(data)) and 'x' in data and 'y' in data
            if available and self.y.currentText() not in fields(data):
                self.y.setCurrentText('Pressure' if 'Pressure' in fields(data) else fields(data)[0])
            self.lattice=False
            if ('GRADIENT' in data and 'VARIABLE' in data) or 'DESIGN_VARIABLE' in data:
                from .ffd_results import preview_fields,settings,solver_config
                try:
                    kinds,_,_=settings(solver_config(self.root,name))
                    self.lattice=bool(kinds) and (
                        all(k=='FFD_CONTROL_POINT' for k in kinds) or
                        (all(k=='FFD_CONTROL_POINT_2D' for k in kinds) and bool(preview_fields(data))))
                except (ValueError,KeyError,OSError):
                    pass
            self.surface.setText('Show FFD points' if self.lattice else 'Show surface')
            self.surface.setToolTip(
                'Preview only the points in the selected group. Restore the project from View.'
                if self.lattice else 'Preview the Y field on its design mesh. Restore the project from View.')
            available=available or self.lattice
            self.surface.setVisible(available)
            self.scale.setVisible(available)
        except Exception as exc:
            self.note.setText(shown(exc))

    def profile(self,checked):
        import numpy as np
        name=self.files.currentText()
        if not checked:
            self.read(name)
            return
        try:
            if not self.baseline.count():
                self.baseline.addItem('Station profile · no baseline',None)
                for index in range(self.files.count()):
                    candidate=self.files.itemText(index)
                    if candidate!=name and Path(candidate).name==Path(name).name:
                        self.baseline.addItem('Compare with '+candidate,candidate)
                self.baseline.setVisible(self.baseline.count()>1)
            report=run_tables.station_profile(self.root,name,self.baseline.currentData())
            columns=report['columns']
            order=list(columns)
            if 'baseline' in report:
                metrics=[k for k in columns if 'BASE_'+k in columns]
                if 'THICKNESS' in metrics:
                    metrics.insert(0,metrics.pop(metrics.index('THICKNESS')))
                order=['STATION','LOCATION']
                for key in metrics:
                    order.extend([key,'BASE_'+key,'DELTA_'+key])
            self.data={k:np.asarray(columns[k],dtype=float) for k in order}
            self.model=NumericTable(self.data)
            self.table.setModel(self.model)
            self.table.resizeColumnsToContents()
            for box in (self.x,self.y):
                box.clear()
                box.addItems(list(self.data))
            self.x.setCurrentText('LOCATION' if 'LOCATION' in self.data else 'STATION')
            self.y.setCurrentText('THICKNESS' if 'THICKNESS' in self.data else
                                  next(k for k in self.data if k not in ('STATION','LOCATION')))
            axis='Configured station locations' if 'LOCATION' in self.data else 'Station IDs only'
            suffix='BASE shows the baseline. DELTA is current minus baseline.' if 'baseline' in report else 'Toggle Station profile to restore the original table.'
            self.note.setText(f"{report['rows']} sections · {axis} · {suffix}")
            self.draw.setEnabled(True)
        except Exception as exc:
            self.read(name)
            self.note.setText(shown(exc))

    def preview(self):
        from .desktop_sensitivity import show
        from PySide6.QtWidgets import QInputDialog
        def choose(markers):
            choice,ok=QInputDialog.getItem(self,'Design surface','Boundary',
                                           ['All matching boundaries',*markers],0,False)
            return (choice if choice in markers else None),ok
        try:
            if self.lattice:
                from .ffd_results import preview_fields
                from .desktop_sensitivity import ffd
                field=self.y.currentText()
                options=preview_fields(self.data) if field=='GRADIENT' else ()
                if len(options)>1:
                    choices={key.removeprefix('GRADIENT_').capitalize():key for key in options}
                    axis,ok=QInputDialog.getItem(self,'Show FFD points',
                        'Signed gradient component\nOnly points in this group will appear.',
                        list(choices),0,False)
                    if not ok:
                        return
                    field=choices[axis]
                elif options:
                    field=options[0]
                report=ffd(self.window,self.root,self.files.currentText(),self.scale.currentData(),field=field)
            else:
                report=show(self.window,self.root,self.files.currentText(),self.y.currentText(),
                            self.scale.currentData(),choose=choose)
            if report is None:
                return
            self.window.appendConsole(f"Surface preview · {report['table']} · {report['points']} points. Use View → Restore project view to return.\n")
            dialog=QWidget.window(self)
            if isinstance(dialog,QDialog):
                dialog.close()
        except Exception as exc:
            self.note.setText(shown(exc))

    def analyze(self):
        from .desktop_acoustics import AcousticDialog
        dialog=AcousticDialog(self)
        if dialog.exec():
            self.display_spectrum(dialog.result_data)

    def display_spectrum(self,result):
        from .acoustic_plot import choices
        singles,groups=choices(result)
        self._welch_summary=None
        self.history.hide()
        self.baseline.hide()
        self.baseline.clear()
        self.stations.hide()
        self.stations.setChecked(False)
        self.surface.hide()
        self.scale.hide()
        self.data=result['columns']
        self.model=NumericTable(self.data)
        self.table.setModel(self.model)
        self.table.resizeColumnsToContents()
        for box in (self.x,self.y):
            box.clear()
            box.addItems(list(self.data))
        for i,key in enumerate(self.data):
            if key in singles:
                self.y.setItemData(i,singles[key])
        for key,group in groups.items():
            self.y.addItem(key,group)
        self.y.setCurrentIndex(1)
        self.draw.setEnabled(True)
        self.save_spectrum.setEnabled(True)
        self._welch_summary=result['summary']
        self.spectrum_note()

    def spectrum_note(self):
        summary=self._welch_summary
        if not summary:
            return
        labels=[f"{summary['samples']} samples at {summary['sample_rate_hz']:g} Hz",
                f"Bin spacing {summary['frequency_resolution_hz']:g} Hz",
                f"Reference {summary['reference_pressure_pa']:g} Pa"]
        if units:=summary.get('pressure_units'):
            labels.append(f"Scale {units['pa_per_unit']:g} Pa/unit · {units['note']}")
        signals=summary['signals']
        if len(signals)>2:
            labels.append(f'{len(signals)} probes')
            # choices() verifies three interleaved quantities per signal.
            # Use position because SU2 normalizes colliding header names.
            index=self.y.currentIndex()-1
            if 0<=index<3*len(signals):
                name=list(signals)[index//3]
                signals={name:signals[name]}
                blocks=summary.get('pressure_blocks',{})
                summary=dict(summary,pressure_blocks={name:blocks[name]} if name in blocks else {})
            else:
                signals={}
                summary=dict(summary,pressure_blocks={})
                labels.append('Select one probe on Y for pressure levels and block statistics. '
                              'These spectra cannot establish stationarity or far-field sound.')
        for name,stats in signals.items():
            labels.append(f"{name}  OASPL {stats['oaspl_db']:.3f} dB, peak {stats['dominant_frequency_hz']:g} Hz")
        from .pressure_blocks import block_notes
        comparison, details = block_notes(summary)
        self.note.setToolTip(details)
        self.note.setText(' · '.join(labels)+' · Refresh to restore history'
                          + ('\n' + comparison if comparison else ''))

    def export_spectrum(self):
        from .acoustics import export,source_path
        summary=self._welch_summary if self.y.itemData(1) else None
        formats='CSV (*.csv);;Spectrum with units (*.json)' if summary else 'CSV (*.csv)'
        path,choice=QFileDialog.getSaveFileName(self,'Export spectrum','acoustic_spectrum.csv',formats)
        if path:
            try:
                target=Path(path)
                source=source_path(self.root,self.files.currentText())
                if target.resolve()==source or (target.exists() and target.samefile(source)):
                    raise ValueError('Choose a different file to preserve the source history.')
                if summary and (choice.endswith('(*.json)') or target.suffix.lower()=='.json'):
                    import json
                    if target.suffix.lower()!='.json':
                        raise ValueError('Choose a .json filename for a spectrum with units.')
                    target.write_text(json.dumps(dict(summary=summary,columns=self.data),indent=2,allow_nan=False)+'\n',
                                      encoding='utf8')
                else:
                    export(target,self.data)
            except Exception as exc:
                QMessageBox.warning(self,'Export spectrum',shown(exc))

    def plot(self):
        dock=self._plot()
        if dock is not None:
            run_table_view.show_chart(self.window,dock)
        return dock

    def _plot(self):
        try:
            x,y=self.x.currentText(),self.y.currentText()
            acoustic=self.y.currentData()
            profile=isinstance(self.data,run_tables.equivalent_area.Profile)
            if profile and y==run_tables.equivalent_area.OVERLAY:
                if x!=self.data.axis:
                    raise ValueError('Select the reported height on X to compare equivalent areas.')
                series={k:self.data[k] for k in (self.data.actual,self.data.target)}
            elif profile and y==self.data.delta:
                series={y:self.data.difference}
            elif acoustic:
                from .acoustic_plot import legend_corner,plot_series
                series=plot_series(self.data,acoustic,x)
            else:
                series={y:self.data[y]}
            constraint=isinstance(self.data,run_tables.constraint_history.History)
            if constraint and x=='EVALUATION' and y=='VALUE':
                series['BOUND']=self.data['BOUND']
            inverse=isinstance(self.data,run_tables.inverse_pressure.Comparison)
            if inverse and x=='Arc_length' and y=='Cp':
                series['Target_Cp']=self.data['Target_Cp']
            if self.stations.isChecked() and self.baseline.currentData() and 'BASE_'+y in self.data:
                series['BASE_'+y]=self.data['BASE_'+y]
            frame=pd.DataFrame(series,index=pd.Index(self.data[x],name=x))
            title=f'{self.files.currentText()} · {y}'
            if profile and y in (run_tables.equivalent_area.OVERLAY,self.data.delta):
                dock=self.window.openPlotDock(title,frame,False)
                chart=dock.chart()
                label=self.data.actual if len(series)>1 else y
                chart.applyStyle(dict(chart.chartStyle(),xLabel=x,yLabel=label))
                return dock
            if acoustic:
                title+=f" · {acoustic['sampling']}"
                dock=self.window.openPlotDock(title,frame,False)
                chart=dock.chart()
                chart.applyStyle(dict(chart.chartStyle(),xLabel=x,yLabel=acoustic["axis"]))
                if len(series)>1:
                    chart.setLegend(position=legend_corner(series))
                return dock
            if inverse:
                title=f"{self.data.metadata['marker']} · "+("Computed and target Cp" if len(series)>1 else y)
                dock=self.window.openPlotDock(title,frame,False)
                chart=dock.chart()
                chart.applyStyle(dict(chart.chartStyle(),xLabel=x,yLabel=y))
                if len(series)>1:
                    chart.setLegend(position='bottom-left')
                return dock
            if constraint:
                dock=self.window.openPlotDock(title,frame,False)
                chart=dock.chart()
                label=self.data.metadata['field'] if y=='VALUE' else y
                chart.applyStyle(dict(chart.chartStyle(),xLabel=x,yLabel=label))
                return dock
            if isinstance(self.data,run_tables.hicks_gradients.Profile):
                meta=self.data.metadata
                design=Path(meta['source']).parent.parent.name
                field='gradient' if y==meta['y'] else y
                title=f"{meta['objective']} · {meta['side']} {field} · {design or meta['marker']}"
                dock=self.window.openPlotDock(title,frame,False)
                chart=dock.chart()
                chart.applyStyle(dict(chart.chartStyle(),xLabel=x,yLabel=y))
                return dock
            return self.window.openPlotDock(title,frame,False)
        except Exception as exc:
            QMessageBox.warning(self,'Plot',shown(exc))

def browse(window,root=None):
    """The run tables of the latest run, or of the run folder ``root``."""
    dialog=QDialog(window)
    dialog.setWindowTitle('Run tables')
    dialog.resize(840,540)
    layout=QVBoxLayout(dialog)
    layout.addWidget(Tables(window,root))
    window._dialog=dialog
    dialog.show()

def install(cls):
    from su2flow_ui.view.results.plots.plots_page import PlotEditor
    init=cls.__init__
    def setup(window):
        init(window)
        window._ui.menuCaseTools.addAction('Run tables…',lambda:browse(window))
    cls.__init__=setup
    editor_init=PlotEditor.__init__
    def editor_setup(editor,*args,**kwargs):
        editor_init(editor,*args,**kwargs)
        button=QPushButton('Run tables…')
        button.clicked.connect(lambda:browse(app.window))
        editor.tab('time').layout().itemAt(0).layout().addWidget(button)
    PlotEditor.__init__=editor_setup
