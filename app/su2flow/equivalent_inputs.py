"""Check the exact optional TargetEA.dat in staged SU2 8.6.0 jobs."""
from collections import defaultdict
from io import TextIOWrapper
from pathlib import PurePosixPath
import csv
import math
import re

import numpy as np

TARGET="TargetEA.dat"


def review(case,mode,needs,errors,warnings):
    if mode=="deformation":
        return None
    scopes=case.zone_scopes() or ["master"]
    active=[s for s in scopes if case.get("EQUIV_AREA",s).value]
    selected="additional input" in needs.get(TARGET,())
    if not active:
        if selected:
            warnings.append("TargetEA.dat selected but EQUIV_AREA is off. The solver will not evaluate equivalent area.")
        return None
    for name in needs:
        if PurePosixPath(name).name.casefold()==TARGET.casefold() and name!=TARGET:
            errors.append("EQUIV_AREA / Use exactly TargetEA.dat at the top level of Additional files.")
    if TARGET in needs and not selected:
        errors.append("EQUIV_AREA / TargetEA.dat conflicts with another input. Select the target explicitly in Additional files.")
    if selected:
        warnings.append("EQUIV_AREA / TargetEA.dat selected. The solver uses rows and azimuth columns by position without "
                        "interpolation. The package and staged run check the selected file against the initial mesh.")
    else:
        warnings.append("EQUIV_AREA / No TargetEA.dat selected. The solver uses a zero target. To compare a target, "
                        "add TargetEA.dat in Additional files using the matching Equivalent_Area.dat layout.")
    if mode=="optimization":
        if not selected:
            warnings.append("The adjoint driver can request TARGET_EA even when the direct solver uses "
                            "zero targets. Supply a complete explicit zero matrix for a zero-target optimization.")
        else:
            warnings.append("Verify that the near-field stations remain fixed during design changes.")
    if len(active)>1:
        warnings.append("All equivalent-area zones read the same TargetEA.dat and write the same output names.")
    settings={}
    for scope in active:
        def get(key):
            return case.get(key,scope).value
        prefix=f"{scope} / EQUIV_AREA / "
        if get("SOLVER") not in ("EULER","NAVIER_STOKES","RANS"):
            warnings.append(prefix+"Check solver support. Equivalent area is implemented in compressible flow output.")
        markers=[m for m in get("MARKER_NEARFIELD") or () if m and m!="NONE"]
        if not markers:
            errors.append(prefix+"Set MARKER_NEARFIELD before computing equivalent area.")
        try:
            mach=float(get("MACH_NUMBER"))
            if not math.isfinite(mach) or mach<=1:
                errors.append(prefix+"Use a supersonic Mach number for the equivalent-area integral.")
            start,end,radius=map(float,get("EA_INT_LIMIT"))
            angle=float(get("AOA"))
            fix=float(get("FIX_AZIMUTHAL_LINE"))
            if not all(map(math.isfinite,(start,end,radius,angle,fix))) or start>end or radius==0:
                raise ValueError()
        except (ValueError,TypeError,OverflowError):
            errors.append(prefix+"Check Mach, incidence, azimuth and EA_INT_LIMIT (ordered X bounds and nonzero radius).")
            continue
        if get("TIME_DOMAIN") or get("FIXED_CL_MODE"):
            warnings.append(prefix+"Only initial station geometry can be checked. TargetEA.dat has no time suffix.")
        settings[scope]=dict(markers=markers,aoa=angle,fix=fix,radius=abs(radius),us=get("SYSTEM_MEASUREMENTS")=="US")
    return dict(selected=selected,state="pending" if selected else "zero_target",zones=settings)


def _stations(zone,settings):
    """Repeat the nominal static SU2 coordinate/normal filter before the positional lookup."""
    normals=defaultdict(float)
    points=np.asarray(zone.points,dtype=float)
    dim=zone.ndime
    for name in settings["markers"]:
        markers=[m for m in zone.markers if m.name==name]
        if len(markers)!=1:
            raise ValueError("Expected one near-field boundary named "+name+".")
        for cell in markers[0].cells:
            nodes=cell[1:]
            if not all(0<=n<len(points) for n in nodes):
                raise ValueError("Invalid near-field mesh connectivity.")
            xy=points[list(nodes),:2]
            if dim==2 and cell[0]==3 and len(nodes)==2:
                dx=xy[1,0]-xy[0,0]
                for n in nodes:
                    normals[n]+=dx/2
            elif dim==3 and cell[0] in (5,9) and len(nodes) in (3,4):
                # Project vertex-to-midpoint-to-centroid dual areas onto the Z axis.
                center=xy.mean(axis=0)
                for j,n in enumerate(nodes):
                    a=xy[j-1]-xy[(j+1)%len(nodes)]
                    b=center-xy[j]
                    normals[n]+=(a[0]*b[1]-a[1]*b[0])/4
            else:
                raise ValueError("Unsupported near-field face type.")
    a=math.radians(-settings["aoa"])
    bins=defaultdict(list)
    for n,normal in normals.items():
        if normal<=0 or points[n,dim-1]>=0:
            continue
        x,y,z=points[n,:3]
        phi=0
        if dim==3:
            rotated=x*math.sin(a)+z*math.cos(a)
            angle=math.degrees(math.atan2(abs(y),abs(rotated)))
            if abs(angle-settings["fix"])<=.1:
                angle=settings["fix"]-.1
            phi=math.floor(angle+.5)
        if 0<=phi<=60:
            bins[phi].append((x,x*math.cos(a)-z*math.sin(a)))
    if not bins or len(set(map(len,bins.values())))!=1:
        raise ValueError("The initial mesh needs nonempty near-field azimuths with equal station counts.")
    angles=sorted(bins)
    x=np.array([coord for _,coord in sorted(bins[angles[0]])])
    return angles,x-x[0]


def _read_target(stream):
    header=[stream.readline(),stream.readline()]
    if not all(row.strip() for row in header):
        raise ValueError("Expected two header lines followed by a complete equivalent-area matrix.")
    rows=[]
    for number,line in enumerate(stream,3):
        tokens=line.split(",")
        if "_" in line or len(tokens)<2 or (rows and len(tokens)!=len(rows[0])):
            raise ValueError(f"Incomplete comma-separated matrix at line {number}.")
        try:
            values=list(map(float,tokens))
        except ValueError:
            raise ValueError(f"Invalid target number at line {number}.") from None
        if not all(map(math.isfinite,values)):
            raise ValueError(f"Nonfinite target at line {number}.")
        rows.append(values)
    if not rows:
        raise ValueError("No target stations after the two header lines.")
    return header,np.asarray(rows)


def _check_header(header,angles,settings,warnings):
    from .equivalent_area import _header, _ANGLE
    from io import StringIO
    try:
        axis,unit,fields=_header(StringIO("".join(header)))
    except (ValueError,csv.Error):
        warnings.append("TargetEA.dat has custom headers. Check the area units, radius and azimuth order manually.")
        return
    radius=settings["radius"]*(12 if settings["us"] else 1)
    if unit!=("ft" if settings["us"] else "m") or not math.isclose(float(axis.split("r=")[1].split()[0]),radius,rel_tol=1e-6):
        raise ValueError("Header units or radius disagree with SYSTEM_MEASUREMENTS or EA_INT_LIMIT.")
    pattern=re.compile(re.escape(f"Equivalent Area ({unit}<sup>2</sup>), ")+_ANGLE)
    labels=[pattern.fullmatch(label) for label in fields]
    if not all(labels) or [int(v[1]) for v in labels]!=angles:
        raise ValueError("Azimuth order or units disagree with the initial mesh. Use the matching Equivalent_Area.dat.")


def attach(report,spec,open_input):
    from core.multizone_mesh import _parse_su2_lines
    audit=report["equivalent_area"]
    if not audit["selected"]:
        return
    try:
        with open_input(TARGET) as raw, TextIOWrapper(raw,encoding="utf-8-sig") as stream:
            header,table=_read_target(stream)
        for scope,settings in audit["zones"].items():
            entry=spec.get("zones",{}).get(scope,spec)
            if not entry.get("mesh"):
                raise ValueError("Cannot verify positional targets without a mesh.")
            with open_input(entry["mesh"]) as raw, TextIOWrapper(raw,encoding="utf-8-sig") as stream:
                zones=_parse_su2_lines(stream,boundary_only=True).zones
            index=0 if len(zones)==1 else int(scope.split(":")[1])
            angles,x=_stations(zones[index],settings)
            if table.shape!=(len(x),1+len(angles)):
                raise ValueError(f"Expected {len(x)} stations and {len(angles)} area columns plus the coordinate.")
            _check_header(header,angles,settings,report["warnings"])
            if not np.allclose(table[:,0],x,rtol=1e-6,atol=1e-10):
                raise ValueError("Station coordinates differ from the initial mesh. The solver reads targets by row and does not interpolate.")
            settings.update(stations=len(x),azimuth_deg=angles)
        audit.update(state="checked",sha256=report["sha256"][TARGET])
    except (ValueError,IndexError,KeyError,OverflowError) as exc:
        raise ValueError(f"TargetEA.dat / {exc}") from exc
