"""Component fields for the existing Case Tools FFD record dialog."""
import re
from PySide6.QtWidgets import QWidget,QLabel,QComboBox,QLineEdit,QGridLayout,QPushButton
from core.su2model.objects.design import box_orientation_ok,box_layout


class ComponentError(ValueError):
    def __init__(self,field,message):
        super().__init__(message)
        self.field=field


class BoxFields(QWidget):
    def __init__(self,old,numeric,system,spatial=False,unit='m',boundaries=(),points=None,preferred=()):
        """``spatial``: the mesh is 3D, so a new box starts as 3D. ``points(name)`` gives the points of a boundary.
        ``preferred``: design and wall boundaries, the best first. The first one in the mesh is chosen at the start."""
        super().__init__()
        self.points_of=points
        self.numeric=numeric
        self.system=system
        layout=QGridLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.dimension=QComboBox()
        self.dimension.setAccessibleName('Layout')
        self.dimension.addItems(['2D','3D'])
        layout.addWidget(QLabel('Layout'),0,0)
        layout.addWidget(self.dimension,0,1,1,3)
        coords=old.get('coords') or []
        self.surplus=len(coords)>24
        degree=old.get('degree') or []
        self.axes=[]
        self.rows=[]
        self.points=[]
        self.degrees=[]
        for j,name in enumerate('XYZ'):
            head=QLabel(f'{name} ({unit})' if system in (None,'CARTESIAN') else name)
            layout.addWidget(head,1,j+1)
            self.axes.append(head)
            layout.setColumnStretch(j+1,1)
        for i in range(8):
            label=QLabel(f'Corner {i+1}')
            layout.addWidget(label,i+2,0)
            self.rows.append(label)
            for j,name in enumerate('XYZ'):
                box=QLineEdit()
                box.setAccessibleName(f'Corner {i+1} {name}')
                box.setObjectName(f'ffd.c{i+1}_{name.lower()}')
                if coords:
                    box.setText(str(coords[3*i+j]))
                layout.addWidget(box,i+2,j+1)
                self.points.append(box)
        layout.addWidget(QLabel('Degree'),11,0)
        for j,name in enumerate('IJK'):
            head=QLabel(name)
            layout.addWidget(head,10,j+1)
            self.axes.append(head)
            box=QLineEdit()
            box.setAccessibleName('Degree '+name)
            box.setObjectName('ffd.degree_'+name.lower())
            if degree:
                box.setText(str(degree[j]))
            layout.addWidget(box,11,j+1)
            self.degrees.append(box)
        self.note=QLabel(wordWrap=True)
        layout.addWidget(self.note,12,0,1,4)
        self.boundary=None
        if boundaries and points is not None:
            self.boundary=QComboBox()
            self.boundary.setObjectName('ffd.boundary')
            self.boundary.addItems(boundaries)
            self.boundary.setCurrentIndex(next((boundaries.index(n) for n in preferred if n in boundaries),-1))
            self.boundary.setPlaceholderText('Choose a boundary')
            self.margin=QLineEdit('0')
            self.margin.setObjectName('ffd.margin')
            self.margin.setAccessibleName(f'Margin ({unit})')
            self.fill_button=QPushButton('Fill corners')
            self.fill_button.setAutoDefault(False)
            self.fill_button.clicked.connect(self.fill_around)
            for row,(label,widget) in enumerate((('Around the boundary',self.boundary),(f'Margin ({unit})',self.margin)),13):
                layout.addWidget(QLabel(label,wordWrap=True),row,0)
                layout.addWidget(widget,row,1,1,3)
            layout.addWidget(self.fill_button,15,1,1,3)
            self.boundary.currentIndexChanged.connect(self.suggest_margin)
            self.suggest_margin()
        for box in self.points+self.degrees:
            box.textChanged.connect(self.hint)
        # Keep all fields visible if an imported planar record carries Z or K.
        if (spatial and not coords) or coords and (any(coords[2:24:3]) or any(coords[12:24]) or (degree and degree[2])):
            self.dimension.setCurrentIndex(1)
        self.dimension.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def suggest_margin(self,*_):
        """A small distance for the chosen boundary, 5 % of its length, unless a margin was typed."""
        if self.margin.isModified() or self.boundary.currentIndex()<0:
            return
        try:
            points=self.points_of(self.boundary.currentText())
            size=max(max(p[d] for p in points)-min(p[d] for p in points) for d in range(3))
        except ValueError:
            return
        if size>0:
            self.margin.setText(f'{0.05*size:.2g}')

    def fill_around(self):
        from .ffd_preview import around
        if not self.boundary.currentText():
            self.note.setText('Choose a boundary.')
            self.note.show()
            return
        if not self.numeric(self.margin.text()):
            self.note.setText('Enter one finite number for the margin.')
            self.note.show()
            return
        try:
            coords=around(self.points_of(self.boundary.currentText()),float(self.margin.text()),
                          self.dimension.currentIndex()==0)
        except ValueError as exc:
            self.note.setText(str(exc))
            self.note.show()
            return
        for i,box in enumerate(self.points):
            if i<len(coords) and box not in (self.unused() if self.dimension.currentIndex()==0 else ()):
                box.setText(f'{coords[i]:.10g}')

    def unused(self):
        return [b for i,b in enumerate(self.points) if i>=12 or i%3==2]+[self.degrees[2]]

    def refresh(self):
        spatial=self.dimension.currentIndex()==1
        self.layout().setColumnStretch(3,int(spatial))
        for i,label in enumerate(self.rows):
            label.setVisible(spatial or i<4)
        for i,head in enumerate(self.axes):
            head.setVisible(spatial or i%3!=2)
        for box in self.unused():
            box.setVisible(spatial)
        self.hint()

    def values(self):
        planar=self.dimension.currentIndex()==0
        unused=self.unused() if planar else []
        for box in unused:
            if box.text().strip() and (not self.numeric(box.text()) or float(box.text())!=0):
                raise ComponentError(self.dimension,'Switch back to 3D and clear '+box.accessibleName()+
                                     ' and any other unused values before saving in 2D.')
        coords=[]
        degree=[]
        for box in self.points:
            if box in unused:
                coords.append(0.0)
            elif self.numeric(box.text()):
                coords.append(float(box.text()))
            else:
                raise ComponentError(box,'Enter one finite number for '+box.accessibleName()+'.')
        for box in self.degrees:
            if box in unused:
                degree.append(0)
            elif re.fullmatch('0*[1-9][0-9]*',box.text().strip()):
                degree.append(int(box.text()))
            else:
                raise ComponentError(box,box.accessibleName()+' needs a whole number of 1 or more.')
        return dict(coords=coords,degree=degree)

    def hint(self):
        try:
            coords=self.values()['coords']
        except ValueError as error:
            text=str(error)
            if not text.startswith('Switch back'):
                text='Enter one coordinate per box and a whole number for each degree.'
        else:
            text=''
            if self.dimension.currentIndex()==1 and box_layout(coords)=='2d':
                text='The solver reads this box as 2D because corners 5 through 8 are zero.'
            elif self.system in (None,'CARTESIAN') and not box_orientation_ok(coords):
                text='Check corner order. The mesh deformation run expects the first four corners counterclockwise with the normal pointing into the box.'
        if self.surplus:
            text=(text+' The configuration has more than 24 coordinates here. The solver does not read the others, and saving '
                  'a change removes them.').strip()
        self.note.setText(text)
        self.note.setVisible(bool(text))

