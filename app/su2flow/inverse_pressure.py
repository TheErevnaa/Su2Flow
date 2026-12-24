"""Reconstruct SU2 8.6.0 SetCpInverseDesign from a steady, closed planar Euler wall."""
from pathlib import Path
import math
import re

import numpy as np

from core.multizone_mesh import parse_su2_boundaries
from core.result_data import columns
from .mesh_scale import zone_feet

TITLE="Inverse design · computed and target Cp"
TARGET="TargetCp.dat"
CAUTION="SU2 reports zero Cp_Diff when a target file is missing. Check TargetCp.dat or the numbered time-step targets."


class Comparison(dict):
    """The surface point ID here is the original global mesh index."""


def _file(root,name):
    path=root/name
    if Path(name).name!=name or any(c in name for c in ":/\\") or path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a local {name} file in the run folder.")
    return path


def offered(root):
    return [TITLE] if all((Path(root)/key).is_file() and not (Path(root)/key).is_symlink()
                          for key in (TARGET,"case.cfg")) else []


def _settings(root):
    settings={}
    for line in _file(root,"case.cfg").read_text(encoding="utf-8-sig").splitlines():
        key,sep,value=line.partition("%")[0].partition("=")
        if sep:
            key=key.strip()
            if key in settings:
                raise ValueError("Ambiguous duplicate case setting: "+key)
            settings[key]=value.strip()
    if (settings.get("SOLVER")!="EULER" or settings.get("MATH_PROBLEM","DIRECT")!="DIRECT"
            or settings.get("TIME_DOMAIN","NO")!="NO" or "CONFIG_LIST" in settings
            or settings.get("TABULAR_FORMAT","CSV")!="CSV" or settings.get("MARKER_NEARFIELD","NONE").strip(" ()")!="NONE"):
        raise ValueError("Select a steady direct Euler case with one planar wall and CSV history.")
    wall=settings.get("MARKER_EULER","").strip(" ()")
    if not wall or "," in wall:
        raise ValueError("Expected a single Euler wall.")
    mesh=_file(root,settings.get("MESH_FILENAME",""))
    if mesh.suffix.lower()!=".su2":
        raise ValueError("Expected the original 2D SU2 mesh.")
    from .output_names import history_name, output_path
    surface=output_path(root,settings.get("SURFACE_FILENAME","surface")+".csv")
    history=output_path(root,history_name(settings))
    return wall,mesh,surface,history,settings.get("SYSTEM_MEASUREMENTS","SI")=="US"


def _loop(mesh,wall,us=False):
    zones=parse_su2_boundaries(mesh).zones
    if len(zones)!=1 or zones[0].ndime!=2:
        raise ValueError("Expected a single-zone 2D SU2 mesh.")
    zone=zone_feet(zones[0]) if us else zones[0]
    markers=[m for m in zone.markers if m.name==wall]
    if len(markers)!=1:
        raise ValueError("No unique Euler wall on this mesh.")
    links={}
    for cell in markers[0].cells:
        if len(cell)!=3 or cell[0]!=3 or cell[1] in links or not all(0<=i<len(zone.points) for i in cell[1:]):
            raise ValueError("Expected consistently oriented 2D boundary edges.")
        links[cell[1]]=cell[2]
    if len(links)<3 or set(links)!=set(links.values()):
        raise ValueError("Expected one closed wall.")
    order=[]
    start=point=next(iter(links))
    while point in links:
        order.append(point)
        point=links.pop(point)
    if point!=start or links:
        raise ValueError("Expected one connected closed wall.")
    coords=np.array([zone.points[i][:2] for i in order],dtype=float)
    if not np.isfinite(coords).all():
        raise ValueError("Nonfinite wall coordinates.")
    edges=np.roll(coords,-1,axis=0)-coords
    length=np.linalg.norm(edges,axis=1)
    # Rotating the sum of the two half-edges gives the dual normal with unchanged magnitude.
    weight=np.linalg.norm(edges+np.roll(edges,1,axis=0),axis=1)/2
    if np.any(length<=0) or np.any(weight<=0):
        raise ValueError("Degenerate boundary edge or vertex normal.")
    return order,coords,np.r_[0.,np.cumsum(length[:-1])],weight


def _targets(path,order,coords,tolerance):
    values={}
    with path.open(encoding="utf-8-sig") as stream:
        next(stream,None)  # The solver skips exactly one header.
        for row in stream:
            fields=row.replace(","," ").split()
            if len(fields)!=5 or not re.fullmatch("[0-9]+",fields[0]):
                raise ValueError("Expected PointID, x, y, pressure and Cp in TargetCp.dat.")
            point=int(fields[0])
            if point in values or any("_" in token for token in fields):
                raise ValueError("Invalid or duplicate TargetCp.dat point.")
            values[point]=list(map(float,fields[1:]))
    if set(values)!=set(order):
        raise ValueError("TargetCp.dat must identify every wall vertex by its global mesh ID.")
    table=np.array([values[i] for i in order])
    if not np.isfinite(table).all() or not np.allclose(table[:,:2],coords,atol=tolerance,rtol=0):
        raise ValueError("TargetCp.dat has invalid values or coordinates inconsistent with the mesh.")
    return table[:,3]


def _computed(path,coords,tolerance):
    raw=columns(path)
    if not {"x","y","Pressure_Coefficient"}.issubset(raw):
        raise ValueError("Include PRIMITIVE in VOLUME_OUTPUT and use WRT_RESTART_COMPACT=NO with SURFACE_CSV.")
    points=np.column_stack((raw["x"],raw["y"]))
    cp=raw["Pressure_Coefficient"]
    if len(points)!=len(coords) or not np.isfinite(points).all() or not np.isfinite(cp).all():
        raise ValueError("Expected finite Cp values over the complete Euler wall alone.")
    # SURFACE_CSV point IDs can be local to the surface. Match by coordinates.
    indices=np.argsort(points[:,0])
    x=points[indices,0]
    rows=[]
    for p in coords:
        candidates=indices[np.searchsorted(x,p[0]-tolerance):np.searchsorted(x,p[0]+tolerance,side="right")]
        matches=candidates[np.linalg.norm(points[candidates]-p,axis=1)<=tolerance]
        if len(matches)!=1:
            raise ValueError("Computed wall coordinates are missing or ambiguous.")
        rows.append(int(matches[0]))
    if len(set(rows))!=len(rows):
        raise ValueError("Duplicate surface coordinate matches.")
    return cp[rows]


def read(root):
    root=Path(root)
    wall,mesh,surface,history,us=_settings(root)
    order,coords,arc,weight=_loop(mesh,wall,us)
    tol=1e-10*max(1.,np.ptp(coords,axis=0).max())+32*np.spacing(np.abs(coords).max())
    target=_targets(_file(root,TARGET),order,coords,tol)
    computed=_computed(surface,coords,tol)
    diff=target-computed
    contribution=weight*diff**2
    reported=columns(history).get("Cp_Diff")
    if reported is None or not math.isfinite(reported[-1]):
        raise ValueError("Include INVERSE_DESIGN_PRESSURE in HISTORY_OUTPUT for the final Cp_Diff.")
    total=math.fsum(contribution)
    if not math.isfinite(total) or not math.isclose(total,float(reported[-1]),rel_tol=1e-7,abs_tol=1e-15):
        raise ValueError("The surface and target do not reproduce the final Cp_Diff. Check the selected files.")
    result=Comparison(Arc_length=arc,Cp=computed,Target_Cp=target,Target_minus_Cp=diff,
                      Dual_length=weight,Cp_Diff_contribution=contribution,PointID=np.asarray(order),
                      x=coords[:,0],y=coords[:,1])
    result.metadata=dict(marker=wall,mesh=mesh.name,target=TARGET,surface=surface.name,
                         history=history.name,reported=float(reported[-1]),reconstructed=total)
    return result
