"""Affine edits to SU2 text meshes. Retain all non-coordinate records and IDs."""
from core.source_store import HashedBytes,digest_of
import math
import re
import numpy as np


def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float,str)):
        raise ValueError('Expected a number.')
    try:
        value=float(v)
    except OverflowError as exc:
        raise ValueError('Use finite transform values.') from exc
    if not math.isfinite(value):
        raise ValueError('Use finite transform values.')
    return value


def vector(values):
    if not isinstance(values,(list,tuple)) or len(values)!=3:
        raise ValueError('Expected three components.')
    return np.array([number(v) for v in values])


def affine(kind,values):
    if not isinstance(values,dict):
        raise ValueError('Expected named transform parameters.')
    matrix=np.eye(3)
    offset=np.zeros(3)
    if kind in ('scale','translate') and set(values)==set('xyz'):
        xyz=vector([values[k] for k in 'xyz'])
        if kind=='scale':
            if (xyz<=0).any():
                raise ValueError('Scale factors must be positive. A negative factor turns the cells inside out. '
                                 'Two negative factors are a rotation by 180 degrees.')
            matrix=np.diag(xyz)
        else:
            offset=xyz
    elif kind=='rotate' and set(values)=={'origin','axis','angle'}:
        origin=vector(values['origin'])
        axis=vector(values['axis'])
        norm=math.hypot(*axis)
        if not norm:
            raise ValueError('Use a nonzero rotation axis.')
        # Subnormal lengths may have lost most significant digits. Finite
        # components can also produce a length beyond binary64's range.
        if norm < np.finfo(float).tiny or not math.isfinite(norm):
            axis=axis/max(map(abs,axis))
            norm=math.hypot(*axis)
        x,y,z=axis/norm
        skew=np.array([[0,-z,y],[z,0,-x],[-y,x,0]])
        turn=math.remainder(number(values['angle']),360)
        angle=math.radians(turn)
        sine,cosine=math.sin(angle),math.cos(angle)
        if turn%90==0:      # Quarter turns stay exact, so planes keep their exact coordinate.
            sine,cosine=round(sine),round(cosine)
        matrix+=sine*skew+(1-cosine)*(skew@skew)
        offset=origin-matrix@origin
    else:
        raise ValueError('Use scale or translate with x, y, z, or rotate with origin, axis and angle in degrees.')
    return matrix,offset


def transform(raw,kind,values):
    matrix,offset=affine(kind,values)
    lines=raw.splitlines(keepends=True)
    dimension=None
    points=controls=corners=zones=0
    offsets=[]
    blocks=[]
    for index,line in enumerate(lines):
        if b'=' not in line:
            continue
        key,_,rhs=line.partition(b'%')[0].partition(b'=')
        key=key.strip().upper()
        if key in (b'AOA_OFFSET',b'AOS_OFFSET'):
            offsets.append(line.partition(b'%')[0].decode('ascii','replace').strip())
            continue
        if key not in (b'NDIME',b'NPOIN',b'FFD_CORNER_POINTS',b'FFD_CONTROL_POINTS',b'NPERIODIC'):
            continue
        fields=rhs.split()
        if not fields or not fields[0].isdigit():
            raise ValueError('Invalid mesh section count.')
        count=int(fields[0])
        if key==b'NDIME':
            if count not in (2,3):
                raise ValueError('Expected NDIME 2 or 3.')
            dimension=count
            zones+=1
            if dimension==2 and (offset[2] or matrix[2,:2].any() or matrix[2,2]<=0):
                raise ValueError('Keep a 2D mesh in its XY plane. Use zero Z translation and a Z rotation axis.')
            continue
        if key==b'NPERIODIC':
            if count==1 and index+4<len(lines):
                tag=lines[index+1].partition(b'%')[0].strip()
                vectors=[row.partition(b'%')[0].split() for row in lines[index+2:index+5]]
                if (re.fullmatch(rb'PERIODIC_INDEX\s*=\s*0',tag) and
                        all(len(v)==3 and all(float(x)==0 for x in v) for v in vectors)):
                    continue
            if count:
                raise ValueError('Embedded periodic transformations require a separate coordinate review.')
            continue
        if not dimension or count>len(lines)-index-1:
            raise ValueError('Missing dimension or incomplete mesh records.')
        if key==b'NPOIN':
            points+=count
            blocks.append((index+1,count,0,dimension))
        elif key==b'FFD_CONTROL_POINTS':
            controls+=count
            blocks.append((index+1,count,3,3))
        else:
            # SU2 writes and reads two coordinates here in 2D (CSurfaceMovement.cpp 4498-4511, 5089-5110).
            corners+=count
            blocks.append((index+1,count,0,dimension))
    if not points:
        raise ValueError('Expected SU2 mesh points.')
    if dimension==2:
        # FFD control points of a 2D mesh stay at the Z of their corners, which SU2 fixes at -0.5 and 0.5.
        matrix[2,2]=1.
    for start,count,skip,width in blocks:
        coords=np.zeros((count,3))
        spans=[]
        for j in range(count):
            row=lines[start+j].partition(b'%')[0]
            tokens=list(re.finditer(rb'\S+',row))
            if len(tokens)<skip+width:
                raise ValueError(f'Incomplete coordinate record on line {start+j+1}.')
            coords[j,:width]=[float(t[0]) for t in tokens[skip:skip+width]]
            spans.append((tokens[skip].start(),tokens[skip+width-1].end()))
        with np.errstate(over='ignore',invalid='ignore'):
            moved=coords@matrix.T+offset
        if not np.isfinite(moved).all():
            raise ValueError('Transform produced nonfinite coordinates.')
        if len(np.unique(moved[:,:width],axis=0))<len(np.unique(coords[:,:width],axis=0)):
            raise ValueError('Transform would merge distinct points at mesh precision.')
        for j,(a,b) in enumerate(spans):
            line=lines[start+j]
            xyz=' '.join(format(x,'.17g') for x in moved[j,:width]).encode('ascii')
            lines[start+j]=line[:a]+xyz+line[b:]
    result=HashedBytes(b''.join(lines))
    return result,dict(kind=kind,points=points,ffd_controls=controls,ffd_corners=corners,
                       dimension=dimension,zones=zones,angle_offsets=offsets,
                       source=digest_of(raw),target=result.digest)

