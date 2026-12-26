"""File and time assignments for a fixed multizone mesh."""
from decimal import Decimal
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialogButtonBox,QFileDialog,QHBoxLayout,
    QLabel,QLineEdit,QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout)
from .boundary_names import shown
from .desktop_zone_results import import_timeline,motion_option
from .import_dialog import ImportDialog,show
from .series import time_key

INDEXES='Result files (*.vtm *.pvd *.series *.dat *.vtk *.vtu *.pvtu *.szplt)'


class ZoneTimes(ImportDialog):
    def __init__(self,window):
        super().__init__(window)
        self.host=window
        self.geometry=window.su2_geometry
        self.names=list(window.su2_blocks)
        self.setWindowTitle('Result times')
        self.resize(900,400)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Choose one file per zone for each time. Frames load on demand within a memory budget.',wordWrap=True))
        self.moving=motion_option()
        layout.addWidget(self.moving)
        controls=QHBoxLayout()
        self.start=QLineEdit()
        self.step=QLineEdit()
        self.start.setPlaceholderText('First time (s)')
        self.step.setPlaceholderText('Interval (s)')
        controls.addWidget(self.start)
        controls.addWidget(self.step)
        for label,fn in [('Fill times',self.fill),('Add frame',self.add),('Remove frame',self.remove)]:
            button=QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(fn)
            controls.addWidget(button)
        layout.addLayout(controls)
        sources=QHBoxLayout()
        for label,fn,tip in [
                ('Add index files…',self.add_files,'Fill rows from .vtm, .pvd or .series files, or from the zone files '
                 'of one run. Set Interval to the time step when the files record no time.'),
                ('Join restarted runs…',self.join_runs,'Fill the rows from several runs. A restarted run replaces '
                 'the older frames from its first file onward.')]:
            button=QPushButton(label)
            button.setAutoDefault(False)
            button.setToolTip(tip)
            button.clicked.connect(fn)
            sources.addWidget(button)
        sources.addStretch()
        layout.addLayout(sources)
        self.table=QTableWidget(0,len(self.names)+1)
        self.table.setHorizontalHeaderLabels(['Time (s)',*self.names])
        self.table.horizontalHeader().setDefaultSectionSize(175)
        self.table.setColumnWidth(0,110)
        layout.addWidget(self.table)
        self.add()
        self.add()
        self.note=QLabel(wordWrap=True)
        self.note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.commit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add(self):
        row=self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row,0,QTableWidgetItem(''))
        for col,name in enumerate(self.names,1):
            button=QPushButton('Choose file…')
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False,b=button,n=name:self.choose(b,n))
            self.table.setCellWidget(row,col,button)
        self.table.setCurrentCell(row,0)

    def remove(self):
        if self.table.currentRow()>=0:
            self.table.removeRow(self.table.currentRow())

    def choose(self,button,name):
        from .desktop_series import start_folder
        col=self.names.index(name)+1
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row,col) is button:
                self.table.setCurrentCell(row,col)
                break
        path,_=QFileDialog.getOpenFileName(self,f'Solution for {name}',button.toolTip() or start_folder(self.host),
                                           'Result files (*.dat *.csv *.vtk *.vtu *.pvtu *.szplt)')
        if path:
            button.setText(Path(path).name)
            button.setToolTip(path)
            button.setProperty('path',path)
            from .run_times import suggested
            time=self.table.item(row,0)
            if not time.text().strip():
                time.setText(suggested(path))

    def place(self,rows):
        """Append rows [(time text, {zone index: path})]. Untouched rows are dropped."""
        for row in reversed(range(self.table.rowCount())):
            if not self.table.item(row,0).text().strip() and not any(
                    self.table.cellWidget(row,col).property('path') for col in range(1,len(self.names)+1)):
                self.table.removeRow(row)
        for stamp,paths in rows:
            self.add()
            row=self.table.rowCount()-1
            self.table.item(row,0).setText(stamp)
            for i,path in paths.items():
                button=self.table.cellWidget(row,i+1)
                button.setText(Path(path).name)
                button.setToolTip(str(path))
                button.setProperty('path',str(path))

    def add_files(self):
        from .desktop_series import start_folder
        paths,_=QFileDialog.getOpenFileNames(self,'Index or zone files',start_folder(self.host),INDEXES)
        if not paths:
            return
        try:
            from .run_times import interval
            from .series_index import SUFFIXES,rows
            if not self.step.text().strip() and not any(Path(p).suffix.lower() in SUFFIXES for p in paths):
                self.step.setText(interval(paths[0]))
            found=rows(paths,len(self.names),self.step.text().strip())
        except (ArithmeticError,OSError,ValueError) as exc:
            self.note.setText(shown(exc))
            return
        self.place(found)
        self.note.setText('Enter the missing times.' if not all(t for t,_ in found) else
                          'Check that the times of the .pvd or .series file are seconds.'
                          if any(p.lower().endswith(('.pvd','.series')) for p in paths) else '')

    def join_runs(self):
        from functools import partial
        from .desktop_restart_series import RestartedRuns
        from .restart_series import join_zones
        dialog=RestartedRuns(self,(),self.step.text().strip(),partial(join_zones,count=len(self.names)))
        if dialog.exec():
            self.place(dialog.joined.rows)
            self.note.setText('\n'.join(dialog.joined.notes))

    def fill(self):
        try:
            start=Decimal(time_key(self.start.text()))
            step=Decimal(time_key(self.step.text()))
            if step<=0:
                raise ValueError('Interval must be positive.')
            values=[time_key(start+i*step) for i in range(self.table.rowCount())]
            for row,value in enumerate(values):
                self.table.item(row,0).setText(value)
            self.note.clear()
        except (ArithmeticError,ValueError) as exc:
            self.note.setText(shown(exc))

    def commit(self):
        """Start the import. Returns its task."""
        self.note.clear()
        return self.begin(self.load,self.note.setText)

    async def load(self,stop):
        if self.host.su2_geometry is not self.geometry:
            raise ValueError('The mesh changed. Reopen the series dialog.')
        rows=[]
        for row in range(self.table.rowCount()):
            try:
                stamp=time_key(self.table.item(row,0).text())
            except ValueError as exc:
                raise ValueError(f'Row {row+1} · {exc}') from exc
            paths={}
            for col,name in enumerate(self.names,1):
                path=self.table.cellWidget(row,col).property('path')
                if not path:
                    raise ValueError(f'Row {row+1} · Choose a file for {name}.')
                paths[name]=path
            rows.append((stamp,paths))
        return await import_timeline(self.host,rows,moving=self.moving.isChecked(),stop=stop)


def browse(window):
    dialog=ZoneTimes(window)
    show(window,dialog)
