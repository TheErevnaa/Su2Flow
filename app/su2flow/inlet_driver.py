"""Portable inlet driver for SU2 8.6.0, serial or MPI."""
import json
import math
from pathlib import Path
import sys

if __package__:
    from .thermal_driver import expression,first_step,number,open_driver,rank_count,settings
else:
    # The launcher checks both files. Do not add the case directory to sys.path.
    import importlib.util
    spec=importlib.util.spec_from_file_location('thermal_driver',Path(__file__).with_name('thermal_driver.py'))
    arithmetic=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(arithmetic)
    expression,number=arithmetic.expression,arithmetic.number
    first_step,open_driver=arithmetic.first_step,arithmetic.open_driver
    rank_count,settings=arithmetic.rank_count,arithmetic.settings

PREFIX='% SU2Flow.inlet.v1 '
LABELS={
    'TOTAL_CONDITIONS':('Total temperature (K)','Total pressure (Pa)'),
    'MASS_FLOW':('Density (kg/m³)','Speed (m/s)'),
    'VELOCITY_INLET':('Temperature (K)','Speed (m/s)'),
    'PRESSURE_INLET':('Temperature (K)','Total pressure (Pa)'),
}


def read(text):
    return [json.loads(line[len(PREFIX):]) for line in text.splitlines() if line.startswith(PREFIX)]


def compile_rows(rows):
    if not isinstance(rows,list):
        raise ValueError('Supply a list of inlet overrides.')
    result={}
    for row in rows:
        if not isinstance(row,dict) or not {'marker','kind'}<=row.keys() or row.keys()-{'marker','kind','first','second','direction'}:
            raise ValueError('Use boundary, kind and the first, second or direction formulas.')
        name,kind=row['marker'],row['kind']
        if not isinstance(name,str) or not name or name in result:
            raise ValueError('Each inlet needs a unique boundary name.')
        if not isinstance(kind,str) or kind not in LABELS:
            raise ValueError('Select a supported inlet type.')
        if not any(key in row for key in ('first','second','direction')):
            raise ValueError(f'Choose at least one override for {name}.')
        direction=row.get('direction',[])
        if not isinstance(direction,list) or ('direction' in row and len(direction)!=3):
            raise ValueError(f'{name} needs separate X, Y and Z direction components.')
        def parse(text,key,index):
            try:
                return expression(text)
            except ValueError as exc:
                raise FieldError(name,kind,key,index,str(exc)) from exc
        result[name]=(kind,[parse(row[k],k,0) if k in row else None for k in ('first','second')],
                      [parse(v,'direction',i) for i,v in enumerate(direction)])
    return result


class FieldError(ValueError):
    def __init__(self,name,kind,key,index,message):
        self.pair=(name,kind)
        self.key=key
        self.index=index
        label='Direction '+'XYZ'[index] if key=='direction' else LABELS[kind][int(key=='second')]
        super().__init__(f'{name} / {label} / {message}')


def check_constants(bindings,dimension=None):
    if dimension is not None and (type(dimension)!=int or dimension not in (2,3)):
        raise ValueError('Choose 2D or 3D.')
    for name,binding in bindings.items():
        sample(binding,0,0,0,0,dimension or 3,name,constants=True)


def sample(binding,x,y,z,t,dimension,name='',constants=False):
    kind,scalars,direction=binding
    point=tuple(map(number,(x,y,z,t)))
    if dimension not in (2,3) or type(dimension)!=int or t<0 or (dimension==2 and z!=0):
        raise ValueError('Use 2D or 3D, nonnegative time and Z = 0 in 2D.')
    def evaluate(fn,key,index=0):
        if fn is None or (constants and fn.variables):
            return None
        try:
            return fn(*point)
        except ValueError as exc:
            raise FieldError(name,kind,key,index,str(exc)) from exc
    values=[evaluate(fn,key) for key,fn in zip(('first','second'),scalars)]
    if values[0] is not None and values[0]<=0:
        raise FieldError(name,kind,'first',0,'Value must be positive.')
    if values[1] is not None:
        if kind=='TOTAL_CONDITIONS' and values[1]<=0:
            raise FieldError(name,kind,'second',0,'Total pressure must be positive.')
        if kind in ('MASS_FLOW','VELOCITY_INLET') and values[1]<0:
            raise FieldError(name,kind,'second',0,'Speed must be nonnegative.')
    vector=[evaluate(fn,'direction',i) for i,fn in enumerate(direction)]
    if vector:
        if dimension==2 and vector[2] not in (None,0):
            raise FieldError(name,kind,'direction',2,'Use zero for the Z direction in 2D.')
        if None in vector:
            return values+[None]
        norm=math.hypot(*vector)
        if not norm or not math.isfinite(norm):
            raise FieldError(name,kind,'direction',0,'The direction must have finite nonzero length.')
        vector=[v/norm for v in vector]
    return values+[vector or None]


def run():
    binary=Path(sys.argv[1]).resolve(strict=True)
    text=Path('case.cfg').read_text(encoding='utf8',errors='surrogateescape')
    bindings=compile_rows(read(text))
    if not bindings:
        raise ValueError('Missing inlet overrides.')
    driver,group=open_driver(binary,rank_count(sys.argv))
    group.guard(lambda:_steps(driver,group,bindings,first_step(settings(text))),driver.Finalize)


def _steps(driver,group,bindings,start):
    # A rank lists only the markers that its part of the mesh touches.
    ids=driver.GetMarkerIndices()
    dim=driver.GetNumberDimensions()
    points,totals={},{}
    for name in bindings:
        points[name]=[]
        if name in ids:
            coords=driver.MarkerCoordinates(ids[name])
            points[name]=[list(coords.Get(i)) for i in range(driver.GetNumberMarkerNodes(ids[name]))]
        totals[name]=group.total(len(points[name]))
        if not totals[name]:
            raise ValueError('No inlet nodes for '+name)
    dt=driver.GetUnsteadyTimeStep()
    for step in range(start,driver.GetNumberTimeIter()):
        for name,binding in bindings.items():
            idx=ids.get(name)
            values=[[],[]]
            for i,point in enumerate(points[name]):
                x,y,z=point if len(point)==3 else (*point,0.)
                try:
                    first,second,direction=sample(binding,x,y,z,step*dt,dim,name)
                except ValueError as exc:
                    raise ValueError(f'Inlet node {i} step {step} / {exc}') from exc
                if first is not None:
                    driver.SetMarkerCustomInletFlowVar0(idx,i,first)
                    values[0].append(first)
                if second is not None:
                    driver.SetMarkerCustomInletFlowVar1(idx,i,second)
                    values[1].append(second)
                if direction is not None:
                    driver.SetMarkerCustomInletFlowDirection(idx,i,direction)
            group.say(f'Inlet {name} step {step} time {step*dt:g} s · {totals[name]} nodes')
            for label,data,fn in zip(LABELS[binding[0]],values,binding[1]):
                if fn is not None:
                    low,high=group.low(min(data,default=math.inf)),group.high(max(data,default=-math.inf))
                    group.say(f'{label} min {low:.12g} max {high:.12g}')
        driver.BoundaryConditionsUpdate()
        driver.Preprocess(step)
        driver.Run()
        driver.Postprocess()
        driver.Update()
        stop=driver.Monitor(step)
        driver.Output(step)
        if stop:
            break


if __name__=='__main__':
    run()
