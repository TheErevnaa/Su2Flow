"""Physical-coordinate postprocessing of an SU2 mesh or solution."""
import math
import numpy as np


def vector(values):
    v=np.asarray(values,dtype=float)
    if v.shape!=(3,) or not np.isfinite(v).all():
        raise ValueError('Expected three finite coordinates')
    return v


def array(data,field):
    location,_,name=field.partition('/')
    if location not in ('point','cell') or not name:
        raise ValueError('Select a point or cell field')
    attrs=data.GetPointData() if location=='point' else data.GetCellData()
    arr=attrs.GetArray(name)
    if arr is None:
        raise ValueError('Field unavailable on this dataset')
    return arr


def filter_data(data,kind='none',origin=None,normal=None,field=None,value=None,invert=False):
    import vtk
    if data is None:
        raise ValueError('Open a mesh or solution first')
    if kind=='none':
        return data
    if kind in ('slice','clip'):
        plane=vtk.vtkPlane()
        direction=vector(normal)
        length=np.linalg.norm(direction)
        if not length or not math.isfinite(length):
            raise ValueError('Supply a nonzero plane normal')
        plane.SetNormal(*(direction/length))
        plane.SetOrigin(*vector(origin))
        if kind=='slice':
            op=vtk.vtkCutter()
            op.SetCutFunction(plane)
        else:
            op=vtk.vtkClipDataSet()
            op.SetClipFunction(plane)
            op.SetInsideOut(bool(invert))
    elif kind=='threshold':
        arr=array(data,field or '')
        if arr.GetNumberOfComponents()!=1 or len(value)!=2 or not np.isfinite(value).all() or value[1]<value[0]:
            raise ValueError('Choose a scalar and a finite lower and upper threshold')
        op=vtk.vtkThreshold()
        association=vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS if field.startswith('point/') else vtk.vtkDataObject.FIELD_ASSOCIATION_CELLS
        op.SetInputArrayToProcess(0,0,0,association,arr.GetName())
        op.SetThresholdFunction(vtk.vtkThreshold.THRESHOLD_BETWEEN)
        op.SetLowerThreshold(float(value[0]))
        op.SetUpperThreshold(float(value[1]))
        op.SetInvert(bool(invert))
        op.SetAllScalars(True)
    elif kind=='contour':
        arr=array(data,field or '')
        if not field.startswith('point/') or arr.GetNumberOfComponents()!=1:
            raise ValueError('Contour requires a scalar point field')
        if not math.isfinite(float(value)):
            raise ValueError('Supply a finite contour value')
        op=vtk.vtkContourFilter()
        op.SetInputArrayToProcess(0,0,0,vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS,arr.GetName())
        op.SetValue(0,float(value))
    else:
        raise ValueError('Expected slice, clip, threshold, contour or none')
    op.SetInputData(data)
    op.Update()
    out=op.GetOutput()
    if not out.GetNumberOfCells():
        raise ValueError('The requested filter does not intersect the dataset')
    return out


def probe(data,position):
    import vtk
    if data is None:
        raise ValueError('Open a mesh or solution first')
    xyz=vector(position)
    points=vtk.vtkPoints()
    points.SetDataTypeToDouble()
    points.InsertNextPoint(*xyz)
    loc=vtk.vtkPolyData()
    loc.SetPoints(points)
    sample=vtk.vtkProbeFilter()
    sample.SetSourceData(data)
    sample.SetInputData(loc)
    sample.Update()
    if not sample.GetValidPoints().GetNumberOfTuples():
        raise ValueError('Probe lies outside the displayed cells')
    attrs=sample.GetOutput().GetPointData()
    fields={}
    for i in range(attrs.GetNumberOfArrays()):
        arr=attrs.GetArray(i)
        if arr and arr.GetName() and arr.GetName()!='vtkValidPointMask':
            values=[v if math.isfinite(v) else None for v in arr.GetTuple(0)]
            fields[arr.GetName()]=values[0] if len(values)==1 else values
    return dict(position=xyz.tolist(),fields=fields)


def statistics(data,field,component=-1):
    from vtk.util.numpy_support import vtk_to_numpy
    if data is None:
        raise ValueError('Open a mesh or solution first')
    a=array(data,field)
    if type(component) is not int or not -1<=component<a.GetNumberOfComponents():
        raise ValueError('Invalid component')
    x=vtk_to_numpy(a).astype(float)
    if x.ndim==2:
        x=np.linalg.norm(x,axis=1) if component==-1 else x[:,component]
    valid=x[np.isfinite(x)]
    if not len(valid):
        raise ValueError('No finite field values')
    return dict(field=field,component=component,count=len(valid),excluded=len(x)-len(valid),
                min=float(valid.min()),max=float(valid.max()),mean=float(valid.mean()),
                rms=float(np.sqrt(np.mean(valid**2))),std=float(valid.std()))


def integral(data,field):
    """Integrate all components over cells of the highest topological dimension."""
    import vtk
    if data is None:
        raise ValueError('Load a solution first')
    source=array(data,field)
    op=vtk.vtkIntegrateAttributes()
    op.SetInputData(data)
    op.Update()
    summary=op.GetOutput()
    cells=summary.GetCellData()
    measure=next((k for k in ('Volume','Area','Length') if cells.HasArray(k)),None)
    if not measure:
        raise ValueError('No length, area or volume could be integrated')
    total=cells.GetArray(measure).GetTuple1(0)
    if not np.isfinite(total) or total<=0:
        raise ValueError('A finite positive measure is required')
    if field=='cell/'+measure:
        raise ValueError('Field name conflicts with the geometric measure')
    result=array(summary,field)
    values=np.asarray(result.GetTuple(0))
    if not np.isfinite(values).all() or len(values)!=source.GetNumberOfComponents():
        raise ValueError('Field cannot be integrated')
    return dict(field=field,measure=measure,size=total,integral=values.tolist(),
                weighted_mean=(values/total).tolist(),scope='Highest dimensional cells only')


def cell_info(data,index):
    if data is None or type(index) is not int or not 0<=index<data.GetNumberOfCells():
        raise ValueError('Select an existing cell in the current display')
    cell=data.GetCell(index)
    ids=[cell.GetPointId(i) for i in range(cell.GetNumberOfPoints())]
    return dict(index=index,kind=cell.GetClassName(),point_ids=ids,
                coordinates=[data.GetPoint(i) for i in ids],bounds=cell.GetBounds())


def distance(start,end):
    return dict(start=vector(start).tolist(),end=vector(end).tolist(),
                distance=float(np.linalg.norm(vector(end)-vector(start))))



def vector_overlay(data,field,mode='vectors',samples=400,scale=1.0,seed=None):
    """Create display geometry for point vectors, padding planar fields with zero z."""
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy,numpy_to_vtk
    if data is None or not field.startswith('point/'):
        raise ValueError('Select a point vector field')
    if type(samples) is not int or not 1<=samples<=100000 or not 0<float(scale)<np.inf:
        raise ValueError('Invalid vector count or scale')
    vec=array(data,field)
    if vec.GetNumberOfComponents() not in (2,3):
        raise ValueError('Expected a vector with two or three components')
    values=vtk_to_numpy(vec)
    if values.shape[1]==2:
        values=np.column_stack((values,np.zeros(len(values))))
    if not np.isfinite(values).all():
        raise ValueError('Vector field contains nonfinite values')
    speeds=np.linalg.norm(values,axis=1)
    if not speeds.max():
        raise ValueError('Vector field is zero')
    source=data.NewInstance()
    source.ShallowCopy(data)
    velocity=numpy_to_vtk(values,deep=True)
    velocity.SetName('SU2Flow vectors')
    source.GetPointData().SetVectors(velocity)
    if mode=='vectors':
        mask=vtk.vtkMaskPoints()
        mask.SetInputData(source)
        mask.RandomModeOff()
        mask.SetOnRatio(max(1,int(np.ceil(len(values)/samples))))
        mask.SetMaximumNumberOfPoints(samples)
        arrow=vtk.vtkArrowSource()
        glyph=vtk.vtkGlyph3D()
        glyph.SetSourceConnection(arrow.GetOutputPort())
        glyph.SetInputConnection(mask.GetOutputPort())
        glyph.SetVectorModeToUseVector()
        glyph.SetScaleModeToScaleByVector()
        glyph.SetScaleFactor(data.GetLength()*.04*scale/speeds.max())
        glyph.OrientOn()
        glyph.Update()
        out=glyph.GetOutput()
    elif mode=='streamline':
        if seed is None:
            raise ValueError('Enter the streamline seed coordinates')
        tracer=vtk.vtkStreamTracer()
        tracer.SetInputData(source)
        tracer.SetStartPosition(*vector(seed))
        tracer.SetIntegrationDirectionToBoth()
        tracer.SetIntegratorTypeToRungeKutta45()
        tracer.SetMaximumPropagation(data.GetLength()*scale)
        tracer.SetMaximumNumberOfSteps(10000)
        tracer.SetComputeVorticity(False)
        tracer.Update()
        out=tracer.GetOutput()
    else:
        raise ValueError('Choose vectors or streamline')
    if not out.GetNumberOfCells():
        raise ValueError('No display geometry. Check the field and seed location.')
    return out

