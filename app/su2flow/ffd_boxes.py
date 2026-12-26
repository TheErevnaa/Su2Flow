"""Free-form boxes of a run and the limits they give to SU2 8.6.0 design variables.

SU2_DEF reads the boxes from the mesh (CSurfaceMovement.cpp 4235-4603). Only DV_KIND= FFD_SETTING
builds them from FFD_DEFINITION and FFD_DEGREE (CSurfaceMovement.cpp 4615-4700).
"""
from collections import OrderedDict
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePath
import re

from core.source_store import digest_of

HARD,ADVISED='hard','advised'
MAXIMUM=15                                        # MAX_NUMBER_FFD, option_structure.hpp 79
# Lattice direction of each index after the box name.
AXES={'FFD_CONTROL_POINT':'ijk','FFD_CONTROL_POINT_2D':'ij','FFD_NACELLE':'ijk','FFD_CAMBER':'ij','FFD_THICKNESS':'ij',
      'FFD_CAMBER_2D':'i','FFD_THICKNESS_2D':'i','FFD_GULL':'j','FFD_TWIST':'j'}
EVERY=('FFD_CONTROL_POINT','FFD_CONTROL_POINT_2D','FFD_NACELLE')       # -1 selects all points
NAMES={'mesh':'mesh','setup':'case'}


@dataclass(frozen=True)
class Box:
    tag:str
    degrees:tuple                                 # as written: two values in 2D, three in 3D
    order:tuple=()                                # B-spline orders as written, empty for Bezier
    level:int=0
    parents:tuple=()
    children:tuple=()
    corners:tuple=()                              # the corner points as the mesh holds them

    def degree(self,polar=False):
        """Degrees i, j, k that SU2 uses. A 2D box has two layers (CSurfaceMovement.cpp 4296-4319)."""
        if len(self.degrees)>2:
            return self.degrees[:3]
        i,j=self.degrees
        return (i,1,j) if polar else (i,j,1)


@dataclass(frozen=True)
class Boxes:
    items:tuple=()
    source:str='mesh'
    levels:int=1
    problem:str=''                                # why SU2 cannot read the section

    @property
    def tags(self):
        return tuple(dict.fromkeys(box.tag for box in self.items))

    def named(self,tag):
        return [box for box in self.items if box.tag==tag]


def _start(stream):
    """Offset of the last FFD_NBOX line. SU2 appends it, so the search runs from the end."""
    word,step=b'FFD_NBOX=',1<<20
    end=stream.seek(0,2)
    tail=b''
    while end>0:
        start=max(0,end-step)
        stream.seek(start)
        data=stream.read(end-start)+tail
        at=data.rfind(word)
        while at>=0:
            if data[at-1:at]==b'\n' or at==0 and start==0:
                return start+at
            at=data.rfind(word,0,at)
        tail=data[:len(word)]
        end=start
    return None


def _int(text):
    match=re.match(r'\s*([+-]?\d+)',text)          # atoi
    return int(match[1]) if match else 0


def read(stream):
    """The boxes of a native SU2 mesh. SU2 reads the section line by line and compares no key."""
    start=_start(stream)
    if start is None:
        return Boxes()
    stream.seek(start)
    boxes=[]
    levels=0

    def value(key):
        line=stream.readline().decode('latin-1')
        if not line.startswith(key+'='):
            raise ValueError(f'the FFD section needs {key}= here, not "{line.strip()[:40]}".' if line.strip() else
                             f'the FFD section ends before {key}=.')
        if key=='FFD_BLENDING' and line.strip().endswith('BEZIER') and line.rstrip('\n')[14:]!='BEZIER':
            # 4335-4341 compare the whole line. SU2 takes this one as a B-spline and loses its place in the file.
            raise ValueError('The solver misreads the line FFD_BLENDING= BEZIER, because it ends with '+
                             ('a Windows line end. Save the mesh with Unix line ends.' if line.endswith('\r\n') else 'a space.'))
        return line[len(key)+1:].strip()

    def names(key):
        return tuple(stream.readline().decode('latin-1').strip() for _ in range(max(0,_int(value(key)))))

    def skip(count):
        for _ in range(count):
            if not stream.readline():
                raise ValueError('the FFD section ends early.')
    try:
        count=_int(value('FFD_NBOX'))
        if count<=0:
            return Boxes()
        if count>MAXIMUM:
            raise ValueError(f'it has {count} FFD boxes. The solver has room for {MAXIMUM}.')
        levels=_int(value('FFD_NLEVEL'))
        points=0
        for _ in range(count):
            tag=value('FFD_TAG').replace(' ','')
            level=_int(value('FFD_LEVEL'))
            degrees=[_int(value('FFD_DEGREE_I')),_int(value('FFD_DEGREE_J'))]
            here=stream.tell()
            if stream.readline().startswith(b'FFD_DEGREE_K='):
                stream.seek(here)
                degrees.append(_int(value('FFD_DEGREE_K')))
            else:
                stream.seek(here)
            order=()
            if value('FFD_BLENDING')=='BSPLINE_UNIFORM':
                order=tuple(_int(value('BSPLINE_ORDER_'+axis)) for axis in 'IJK'[:len(degrees)])
            parents,children=names('FFD_PARENTS'),names('FFD_CHILDREN')
            corners=[]
            for _ in range(_int(value('FFD_CORNER_POINTS'))):
                line=stream.readline()
                if not line:
                    raise ValueError('the FFD section ends early.')
                try:
                    corners.append(tuple(map(float,line.split())))
                except ValueError:
                    corners.append(())
            found=_int(value('FFD_CONTROL_POINTS'))
            points+=found
            skip(found)
            skip(_int(value('FFD_SURFACE_POINTS')))
            boxes.append(Box(tag,tuple(degrees),order,level,parents,children,tuple(corners)))
        if not points:
            raise ValueError('the FFD boxes have no control points. Run DV_KIND= FFD_SETTING first.')     # 206-211
        tags={box.tag for box in boxes}
        for box in boxes:                         # 275-280 and 456-481 use the entry after the last box
            missing=[tag for tag in (*box.parents,*box.children) if tag not in tags]
            if missing:
                raise ValueError(f'box {box.tag} names the nested box {missing[0]}, which the mesh does not have.')
            if any(order<1 for order in box.order):
                raise ValueError(f'box {box.tag} has a B-spline order below 1.')
    except ValueError as exc:
        return Boxes(tuple(boxes),'mesh',levels,str(exc))
    return Boxes(tuple(boxes),'mesh',levels)


_CACHE=OrderedDict()


def from_mesh(path):
    """Boxes of a mesh file, read again only after its size or time changes. None when it cannot be opened."""
    try:
        info=path.stat()
        key,stamp=str(path),(info.st_size,info.st_mtime_ns)
        if _CACHE.get(key,(None,))[0]!=stamp:
            with open(path,'rb') as stream:
                _CACHE[key]=stamp,read(stream)
        _CACHE.move_to_end(key)
    except OSError:
        return None
    _trim()
    return _CACHE[key][1]


def _trim():
    while len(_CACHE)>16:
        _CACHE.popitem(last=False)


def _rows(case,key,scope):
    value=case.get(key,scope).value
    return value if isinstance(value,(tuple,list)) else ()


def creates(case,scope='master'):
    """The run builds the boxes from the case. SU2 looks at the first design variable only."""
    return [str(kind) for kind in _rows(case,'DV_KIND',scope)[:1]]==['FFD_SETTING']


def from_case(case,scope='master'):
    """The boxes DV_KIND= FFD_SETTING will create, or None while they are incomplete."""
    boxes,degrees=_rows(case,'FFD_DEFINITION',scope),_rows(case,'FFD_DEGREE',scope)
    if not boxes or len(boxes)!=len(degrees):
        return None
    planar=case.mesh_dimension(scope)==2
    try:
        items=tuple(Box(str(box.tag),tuple(int(n) for n in degree)[:2 if planar or not int(degree[2]) else 3])
                    for box,degree in zip(boxes,degrees))
    except (AttributeError,IndexError,TypeError,ValueError):
        return None
    return Boxes(items,'setup')


def _targets(case,scope):
    """The scopes whose mesh SU2 deforms with the design variables of this scope."""
    zones=case.zone_scopes()
    if scope!='master' or not zones:
        return [scope]
    return [zone for zone in zones if 'DV_KIND' not in case.keys(zone)] or ['master']


# Set by the window: returns (file name, content) of the loaded mesh, or None.
loaded_mesh=None


def _name(case,scope):
    from core.su2model.package import mesh_file_name
    return PurePath(str(mesh_file_name(case.get('MESH_FILENAME',scope).value,'SU2')).replace('\\','/')).name


def _from_loaded(case,scope):
    """Boxes of the mesh loaded in the window, when it is the mesh of this scope. A new case has no folder
    to look in until it is saved, and a run uses the loaded mesh."""
    held=loaded_mesh() if loaded_mesh else None
    if held is None or case.zone_scopes() or case.is_set('MESH_FILENAME','master') and held[0]!=_name(case,scope):
        return None
    raw=held[1]
    key=digest_of(raw)
    if key not in _CACHE:
        with open(raw.path,'rb') if hasattr(raw,'path') else BytesIO(raw) as stream:       # a large mesh is a private file
            _CACHE[key]=key,read(stream)
        _trim()
    _CACHE.move_to_end(key)
    return _CACHE[key][1]


def _boxes(case,scope):
    if case.get('MESH_FORMAT',scope).value!='SU2':
        return None
    loaded=_from_loaded(case,scope)
    if loaded is not None and case.is_set('MESH_FILENAME','master'):
        return loaded                             # a run takes the loaded mesh, not an older file of that name
    path=case._mesh_path(scope)
    found=from_mesh(path) if path is not None else None
    return loaded if found is None else found


def _meshes(case,scope):
    files={(case._mesh_path(target),case.get('MESH_FORMAT',target).value):target for target in reversed(_targets(case,scope))}
    return [_boxes(case,target) for target in reversed(files.values())]


def _usable(found):
    return [boxes for boxes in found if boxes and boxes.items and not boxes.problem]


def sources(case,scope='master',design=False):
    """Every distinct set of boxes that applies to this scope, usually one. The two sources never mix.

    ``design`` asks for DEFINITION_DV. The optimizer replaces DV_KIND and always deforms the mesh, so the
    boxes of a set-up step count only while the mesh has none."""
    if design or not creates(case,scope):
        found=_usable(_meshes(case,scope))
        if found or not creates(case,scope):
            return found
    return _usable([from_case(case,scope)])


def mesh_boxes(case,scope='master'):
    """The boxes of the mesh, in the form of the records of FFD_DEFINITION. No coordinates when the mesh lacks them."""
    result=[]
    for boxes in _usable(_meshes(case,scope)):
        for box in boxes.items:
            planar=len(box.degrees)<3
            points=box.corners
            coords=[]
            if len(points)==(4 if planar else 8) and all(len(p)>=(2 if planar else 3) for p in points):
                coords=[c for p in points for c in ((*p[:2],0.0) if planar else p[:3])]
                coords+=[0.0]*(24-len(coords))
            degree=[*box.degrees,0] if planar else list(box.degrees)
            result.append(dict(tag=box.tag,layout='2d' if planar else '3d',degree=degree,coords=coords))
    return result


def notice(case,scope='master',design=False):
    """One sentence when the box limits cannot be checked, else an empty text."""
    if sources(case,scope,design):
        return ''
    if creates(case,scope):
        return 'FFD_DEFINITION and FFD_DEGREE do not describe the boxes yet. Box names and point numbers are not checked.'
    found=_meshes(case,scope)
    if not any(boxes is not None for boxes in found):
        first=_targets(case,scope)[0]
        kept=case.get('MESH_FORMAT',first).value
        why=(f'SU2Flow reads FFD boxes from .su2 meshes, and MESH_FORMAT is {kept}.' if kept!='SU2'
             else f'The mesh {_name(case,first)} is neither loaded nor in the folder of the case.')
        return why+' FFD box names and point numbers are not checked.'
    broken=next((boxes.problem for boxes in found if boxes and boxes.problem),'')
    if broken:
        return f'The FFD boxes of the mesh cannot be read: {broken}'
    return 'The mesh has no FFD box. Run a deformation with DV_KIND= FFD_SETTING first and use its mesh.'


def polar(case,scope='master'):
    return case.get('FFD_COORD_SYSTEM',scope).value=='POLAR'


def _lattice(kind,is_polar):
    axes=AXES.get(kind,'')
    return 'ik' if is_polar and kind=='FFD_CONTROL_POINT_2D' else axes      # 1010-1014


def every(kind,place,is_polar=False):
    """Whether -1 selects all points at this place. For a planar polar point SU2 loops over j instead of k, so -1 for k
    stays 65535 and lies outside the box (CSurfaceMovement.cpp 1786-1789, 1812-1879)."""
    return kind in EVERY and not (is_polar and kind=='FFD_CONTROL_POINT_2D' and place==2)


def index_limit(boxes,kind,tag,place,is_polar=False):
    """Largest index at this place of the parameter list, or None."""
    axes=_lattice(kind,is_polar)
    if not 1<=place<=len(axes):
        return None
    named=boxes.named(tag)
    return min((box.degree(is_polar)['ijk'.index(axes[place-1])] for box in named),default=None)


def variable(boxes,kind,params,is_polar=False):
    """(kind, text, place) for one design variable that does not fit the boxes, or None."""
    if not kind.startswith('FFD_') or kind=='FFD_SETTING' or not params or not isinstance(params[0],str):
        return None
    tag=params[0]
    named=boxes.named(tag)
    if not named:                                 # 217-225
        where='The mesh has' if boxes.source=='mesh' else 'FFD_DEFINITION has'
        return HARD,f'{where} no FFD box {tag}. It has {", ".join(boxes.tags)}.',0
    for place,axis in enumerate(_lattice(kind,is_polar),1):
        limit=index_limit(boxes,kind,tag,place,is_polar)
        if place<len(params) and int(abs(float(params[place])))>limit:      # 1006-1052 use the absolute value
            also=' or -1 for all' if every(kind,place,is_polar) and limit else ''
            return HARD,f'Index {axis} {float(params[place]):g} is above the degree {limit} of box {tag}. Use 0 to {limit}{also}.',place
    i,j,_=named[0].degree(is_polar)
    if kind=='FFD_CONTROL_SURFACE' and (i<2 or j<4):                        # 2684-2686
        return ADVISED,f'Box {tag} has degrees {i} and {j}. The solver moves a control surface only from degree i 2 and j 4.',0
    if all(box.level>=boxes.levels for box in named):                       # 262-268
        return ADVISED,f'Box {tag} is on level {named[0].level}, but the mesh has {boxes.levels} level(s). The solver skips it.',0
    return None


def held(boxes,kind,params,planes,is_polar=False):
    """(kind, text, place) when FFD_FIX_I, J or K holds the chosen points. ``planes`` maps i, j, k to numbers."""
    axes=_lattice(kind,is_polar)
    if not axes or kind in ('FFD_CAMBER_2D','FFD_THICKNESS_2D') or not params or not isinstance(params[0],str):
        return None
    for box in boxes.named(params[0])[:1]:
        chosen={axis:int(float(params[place])) for place,axis in enumerate(axes,1) if place<len(params)}
        if kind=='FFD_CONTROL_POINT_2D':          # 1786-1814
            chosen['j' if is_polar else 'k']=0
        for axis,limit in zip('ijk',box.degree(is_polar)):
            values={n for n in planes.get(axis,()) if 0<=n<=limit}
            layers={chosen[axis]} if axis in chosen else {0,1} if kind in ('FFD_CAMBER','FFD_THICKNESS') else set()
            if layers&values:
                place=axes.index(axis)+1 if axis in axes else 0
                return ADVISED,f'FFD_FIX_{axis.upper()} holds plane {min(layers&values)} of box {params[0]}. The solver does not move this point.',place
    return None


def plane(boxes,axis,number,is_polar=False):
    """Why SU2 ignores one FFD_FIX value, or an empty text (CSurfaceMovement.cpp 1412-1423)."""
    if number<0:
        return f'Plane {number:g} is negative. The solver ignores it.'
    limit=plane_limit(boxes,axis,is_polar)
    return f'Plane {number:g} is above the degree {limit} of every FFD box. The solver ignores it.' if number>limit else ''


def plane_limit(boxes,axis,is_polar=False):
    return max(box.degree(is_polar)['ijk'.index(axis.lower())] for box in boxes.items)


def orders(boxes,is_polar=False,order=()):
    """B-spline orders with fewer control points than the knots need (CBSplineBlending.cpp 47-64).

    ``order`` is FFD_BSPLINE_ORDER for boxes the run creates. A mesh carries its own orders."""
    for box in boxes.items:
        used=tuple(order) if boxes.source=='setup' else box.order+(2,)*(3-len(box.order)) if box.order else ()
        for place,(axis,size,degree) in enumerate(zip('ijk',used,box.degree(is_polar))):
            if size>degree+1:
                yield place,(f'Box {box.tag} has {degree+1} control points in {axis}, fewer than the B-spline order {size:g}. '
                             'The solver gives them no weight. Use an order from 2 to degree + 1.')


def continuity(boxes,is_polar=False):
    """Directions where 2ND_DERIVATIVE does nothing (CSurfaceMovement.cpp 1482-1514)."""
    for box in boxes.items:
        flat=[axis for axis,degree in zip('ijk'[:len(box.degrees)],box.degrees) if degree==1]
        if flat:
            yield (f'Box {box.tag} has degree 1 in {", ".join(flat)}. FFD_CONTINUITY= 2ND_DERIVATIVE fixes no plane there.')


def review(boxes,variables,mode=None,planes=None,blending=None,is_polar=False):
    """(errors, notes) for the mesh a run reads. ``variables`` holds (kind, parameters)."""
    if boxes.problem:
        return [boxes.problem],[]
    if not boxes.items:
        return ['the mesh has no FFD box. Run a deformation with DV_KIND= FFD_SETTING first and use its mesh.'],[]
    errors,notes=[],[]
    planes={axis:tuple(values) for axis,values in (planes or {}).items()} if mode=='USER_INPUT' else {}
    for number,(kind,params) in enumerate(variables,1):
        try:
            found=variable(boxes,kind,params,is_polar) or held(boxes,kind,params,planes,is_polar)
        except (TypeError,ValueError,OverflowError):
            continue                              # the generator reports an incomplete row
        if found:
            (errors if found[0]==HARD else notes).append(f'Row {number} {kind}: {found[1]}')
    for axis,values in planes.items():
        notes.extend(f'FFD_FIX_{axis.upper()}: {text}' for text in (plane(boxes,axis,n,is_polar) for n in values) if text)
    if mode=='2ND_DERIVATIVE':
        notes.extend(continuity(boxes))
    notes.extend(text for _,text in orders(boxes,is_polar))
    if blending and any(bool(box.order)!=(blending=='BSPLINE_UNIFORM') for box in boxes.items):     # 5069-5080
        notes.append(f'The mesh boxes use {"B-splines" if boxes.items[0].order else "Bezier curves"}. '
                     f'The solver writes FFD_BLENDING= {blending} from the case into the deformed mesh.')
    return shorten(errors),shorten(notes)


def shorten(lines,limit=6):
    return lines if len(lines)<=limit else [*lines[:limit],f'{len(lines)-limit} more of these.']
