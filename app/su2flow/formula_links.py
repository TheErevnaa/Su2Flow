"""Formulas that belong to one marker and to its condition. A change of the condition takes them along."""
import json
from . import given_values
from .inlet_driver import PREFIX as INLET
from .thermal_driver import PREFIX as THERMAL
from .wrapper_driver import PREFIX as WRAPPER

CUSTOM='MARKER_PYTHON_CUSTOM'
WRAPPED={'TEMPERATURE':('MARKER_ISOTHERMAL','Wrapper formula for temperature'),
         'HEAT_FLUX':('MARKER_HEATFLUX','Wrapper formula for heat flux'),
         'SCALAR':('MARKER_WALL_SPECIES','Wrapper formulas for species')}


def rows(case):
    """(line, marker, key of the condition, name, listed in MARKER_PYTHON_CUSTOM) of each stored formula."""
    found=[]
    for line in case.document().to_text().splitlines():
        prefix=next((p for p in (INLET,THERMAL,WRAPPER) if line.startswith(p)),None)
        if prefix is None:
            continue
        try:
            row=json.loads(line[len(prefix):])
            if prefix==INLET:
                found.append((line,row['marker'],'MARKER_INLET','Inlet formulas',False))
            elif prefix==THERMAL:
                found.append((line,row['marker'],row['key'],'Thermal formula',True))
            elif row['kind'] in WRAPPED:
                found.append((line,row['target'],*WRAPPED[row['kind']],True))
        except (ValueError,KeyError,TypeError):
            continue                    # the check before a run reports a damaged record
    return found


def holds(case,key,marker):
    return any(getattr(entry,'marker',entry)==marker for entry in case.get(key).value or ())


def lost(case,marker,keys):
    """Names of the formulas of a marker that end when only these keys remain."""
    return list(dict.fromkeys(name for _,at,key,name,_ in rows(case)
                              if at==marker and key not in keys and holds(case,key,marker)))


def follow(before,after):
    """Remove the formulas whose condition was there before and is gone now, and how its values were given."""
    given_values.follow(before,after)
    now=rows(after)
    gone=[r for r in now if holds(before,r[2],r[1]) and not holds(after,r[2],r[1])]
    if not gone:
        return
    lines={r[0] for r in gone}
    doc=after.document()
    for block in doc._blocks:
        block.plines=[p for p in block.plines if p.text().rstrip('\r\n') not in lines]
    doc._blocks=[b for b in doc._blocks if b.plines]
    doc._modified=True
    doc._restructure()
    needed={r[1] for r in now if r[4] and r not in gone}
    free={r[1] for r in gone if r[4]}-needed
    held=tuple(after.get(CUSTOM).value or ())
    left=tuple(m for m in held if str(m) not in free)
    if left!=held:
        after.set(CUSTOM,left) if left else after.unset(CUSTOM)
