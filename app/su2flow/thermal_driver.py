"""Portable SU2Flow serial heat driver. Only the explicit arithmetic below is executable."""
import ast
import json
import math
import operator
from pathlib import Path
import sys

PREFIX='% SU2Flow.thermal.v1 '
UNITS={'MARKER_HEATFLUX':'W/m²','MARKER_ISOTHERMAL':'K'}
BINARY={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
        ast.Div:operator.truediv,ast.Pow:math.pow}
FUNCTIONS={name:(getattr(math,name),1) for name in
           'sqrt sin cos tan log log10 exp fabs asin acos atan sinh cosh tanh floor ceil'.split()}
FUNCTIONS.update(abs=(abs,1),pow=(math.pow,2),fmin=(min,2),fmax=(max,2),atan2=(math.atan2,2))


def number(value):
    if type(value) not in (int,float) or (type(value) is int and value.bit_length()>1023) or not math.isfinite(float(value)):
        raise ValueError('Expected a finite number.')
    return float(value)


def expression(text):
    if not isinstance(text,str) or not text.isascii() or not text.strip() or len(text)>512 or any(c in text for c in '#\r\n\\'):
        raise ValueError('Enter a single formula of up to 512 characters.')
    try:
        tree=ast.parse(text.strip(),mode='eval').body
    except (SyntaxError,RecursionError) as exc:
        raise ValueError('Check the formula syntax and parentheses.') from exc
    if sum(1 for _ in ast.walk(tree))>128:
        raise ValueError('Simplify the formula to at most 128 syntax nodes.')
    def compile_node(node):
        if isinstance(node,ast.Constant):
            value=number(node.value)
            return lambda env:value
        if isinstance(node,ast.Name) and node.id in ('x','y','z','t','pi'):
            return lambda env:env[node.id]
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            operand=compile_node(node.operand)
            sign=-1 if isinstance(node.op,ast.USub) else 1
            return lambda env:sign*operand(env)
        if isinstance(node,ast.BinOp) and type(node.op) in BINARY:
            a,b=compile_node(node.left),compile_node(node.right)
            fn=BINARY[type(node.op)]
            return lambda env:number(fn(a(env),b(env)))
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in FUNCTIONS:
            fn,n=FUNCTIONS[node.func.id]
            if node.keywords or len(node.args)!=n:
                raise ValueError(f'{node.func.id} requires {n} positional arguments.')
            args=list(map(compile_node,node.args))
            return lambda env:number(fn(*(arg(env) for arg in args)))
        raise ValueError('Use x, y, z, t, pi, arithmetic and supported math functions only.')
    fn=compile_node(tree)
    def sample(x,y,z,t):
        try:
            return fn(dict(x=number(x),y=number(y),z=number(z),t=number(t),pi=math.pi))
        except (ArithmeticError,ValueError) as exc:
            raise ValueError(f'Invalid result at ({x}, {y}, {z}) m and {t} s. {exc}') from exc
    sample.variables=frozenset(node.id for node in ast.walk(tree)
                               if isinstance(node,ast.Name) and node.id in ('x','y','z','t'))
    return sample


def records(text):
    rows=[]
    for line in text.splitlines():
        if line.startswith(PREFIX):
            rows.append(json.loads(line[len(PREFIX):]))
    return rows


def prepare(rows):
    if not isinstance(rows,list):
        raise ValueError('Supply a list of thermal formulas.')
    bindings={}
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'marker','key','formula'}:
            raise ValueError('Each rule needs a boundary, key and formula.')
        marker,key=row['marker'],row['key']
        if not isinstance(marker,str) or not marker or marker in bindings:
            raise ValueError('Each boundary needs a unique name.')
        if not isinstance(key,str) or key not in UNITS:
            raise ValueError('Choose a wall temperature or heat flux.')
        try:
            bindings[marker]=(key,expression(row['formula']))
        except ValueError as exc:
            raise ValueError(f'{marker} / {exc}') from exc
    return bindings


def evaluate(key,fn,x,y,z,t):
    value=fn(x,y,z,t)
    if key=='MARKER_ISOTHERMAL' and value<=0:
        raise ValueError(f'Wall temperature must be positive at ({x}, {y}, {z}) m and {t} s.')
    return value


class Group:
    """The MPI ranks of one run. A serial run has no communicator."""
    def __init__(self,mpi=None):
        self.mpi=mpi
        self.comm=mpi.COMM_WORLD if mpi else None
        self.root=mpi is None or self.comm.Get_rank()==0

    def total(self,value):
        return self.comm.allreduce(value,op=self.mpi.SUM) if self.mpi else value

    def low(self,value):
        return self.comm.allreduce(value,op=self.mpi.MIN) if self.mpi else value

    def high(self,value):
        return self.comm.allreduce(value,op=self.mpi.MAX) if self.mpi else value

    def gather(self,items):
        """All items on the first rank, and an empty list on the others."""
        if not self.mpi:
            return list(items)
        return [item for part in self.comm.gather(list(items),root=0) or () for item in part]

    def say(self,text):
        if self.root:
            print(text,flush=True)

    def guard(self,work,finish):
        """One failed rank leaves the others waiting in a collective call, so end them all."""
        try:
            work()
        except BaseException:
            if self.mpi and self.comm.Get_size()>1:
                import traceback
                traceback.print_exc()
                sys.stderr.flush()
                self.comm.Abort(1)
            finish()
            raise
        finish()


def open_driver(binary,ranks=1,adjoint=False):
    """Check SU2 8.6.0, then construct the single-zone driver on every rank."""
    import os
    import subprocess
    module='pysu2ad' if adjoint else 'pysu2'
    # SU2_CFD must not join this MPI job while it only prints its version.
    env={k:v for k,v in os.environ.items()
         if not k.startswith(('OMPI_','PMIX_','PMI_','PRTE_','MPI_','MPIR_','HYDRA_','HYDI_'))}
    banner=subprocess.check_output([str(binary/('SU2_CFD_AD' if adjoint else 'SU2_CFD')),'--help'],
                                   text=True,env=env).splitlines()[0]
    if not banner.startswith('SU2 v8.6.0 '):
        raise ValueError(f'Expected SU2 8.6.0 next to {module}. Found '+banner)
    group=Group()
    if ranks>1:
        from mpi4py import MPI
        group=Group(MPI)
        if group.comm.Get_size()!=ranks:
            raise ValueError(f'Expected {ranks} MPI ranks, found {group.comm.Get_size()}. '
                             'mpi4py and the launcher must use the same MPI.')
    group.say('SU2_CFD Version 8.6.0 alongside '+module)
    sys.path.insert(0,str(binary))
    if adjoint:
        import pysu2ad as wrapper
        build=wrapper.CDiscAdjSinglezoneDriver
    else:
        import pysu2 as wrapper
        build=wrapper.CSinglezoneDriver
    if ranks>1:
        try:
            return build('case.cfg',1,group.comm),group
        except TypeError as exc:
            raise ValueError(f'This {module} was built without MPI. Use one rank.') from exc
    try:
        return build('case.cfg',1,0),group
    except TypeError:
        # pySU2.i accepts only an mpi4py communicator in a parallel build.
        from mpi4py import MPI
        return build('case.cfg',1,MPI.COMM_WORLD),group


def first_step(config):
    """CSinglezoneDriver.cpp:66 starts a time-dependent restart at RESTART_ITER. Its default is 1."""
    restart=config.get('TIME_DOMAIN')=='YES' and config.get('RESTART_SOL')=='YES'
    return int(config.get('RESTART_ITER') or 1) if restart else 0


def settings(text):
    """Plain values of a staged, already validated configuration."""
    result={}
    for line in text.splitlines():
        body=line.split('%',1)[0]
        if '=' in body:
            key,value=body.split('=',1)
            result[key.strip()]=value.strip()
    return result


def rank_count(argv):
    count=int(argv[2]) if len(argv)>2 else 1
    if count<1:
        raise ValueError('Invalid MPI rank count.')
    return count


def run():
    import subprocess
    binary=Path(sys.argv[1]).resolve(strict=True)
    banner=subprocess.check_output([str(binary/'SU2_CFD'),'--help'],text=True).splitlines()[0]
    if not banner.startswith('SU2 v8.6.0 '):
        raise ValueError('Expected SU2 8.6.0 next to pysu2. Found '+banner)
    print('SU2_CFD Version 8.6.0 alongside pysu2',flush=True)
    sys.path.insert(0,str(binary))
    import pysu2
    bindings=prepare(records(Path('case.cfg').read_text(encoding='utf8',errors='surrogateescape')))
    if not bindings:
        raise ValueError('No thermal formulas found.')
    driver=pysu2.CSinglezoneDriver('case.cfg',1,0)
    try:
        ids=driver.GetMarkerIndices()
        walls=[]
        for name,(key,fn) in bindings.items():
            idx=ids[name]
            coords=driver.MarkerCoordinates(idx)
            points=[list(coords.Get(i)) for i in range(driver.GetNumberMarkerNodes(idx))]
            if not points:
                raise ValueError('No points for '+name)
            setter=(driver.SetMarkerCustomTemperature if key=='MARKER_ISOTHERMAL'
                    else driver.SetMarkerCustomNormalHeatFlux)
            walls.append((name,idx,key,fn,points,setter))
        dt=driver.GetUnsteadyTimeStep()
        for step in range(driver.GetNumberTimeIter()):
            for name,idx,key,fn,points,setter in walls:
                values=[]
                for i,point in enumerate(points):
                    x,y,z=point if len(point)==3 else (*point,0.)
                    value=evaluate(key,fn,x,y,z,step*dt)
                    setter(idx,i,value)
                    values.append(value)
                print(f'Thermal boundary {name} step {step} time {step*dt:g} s '
                      f'min {min(values):.12g} max {max(values):.12g} {UNITS[key]}',flush=True)
            driver.Preprocess(step)
            driver.Run()
            driver.Postprocess()
            driver.Update()
            stop=driver.Monitor(step)
            driver.Output(step)
            if stop:
                break
    finally:
        driver.Finalize()


if __name__=='__main__':
    run()
