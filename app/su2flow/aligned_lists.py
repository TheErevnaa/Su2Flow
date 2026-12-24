"""Lists that SU2 reads by the position of an entry in another list. They follow when that list changes.

INC_INLET_TYPE belongs to MARKER_INLET, INC_OUTLET_TYPE to MARKER_OUTLET, the motion lists to MARKER_MOVING,
objectives, weights and moment origins to MARKER_MONITORING (CConfig.cpp 4046-4078, 4957-5016), and the write
intervals of OUTPUT_WRT_FREQ to OUTPUT_FILES, where the last interval also stands for all later files (3744-3771).
Contact resistances follow MARKER_ZONE_INTERFACE instead, see contact_pairs.py.
"""
from core.su2model.objects.boundary import ALIGNED,MOVING,ROLES

PARTNERS={primary:((key,1),) for key,primary in ALIGNED.values()}
PARTNERS[ROLES['moving']]=tuple((key,max(1,width)) for key,width,_ in MOVING.values())
# One value stands for all entries of these, so a list with one value belongs to no entry.
SHARED={'MARKER_MONITORING':('OBJECTIVE_FUNCTION','OBJECTIVE_WEIGHT','REF_ORIGIN_MOMENT_X','REF_ORIGIN_MOMENT_Y',
                             'REF_ORIGIN_MOMENT_Z'),
        'OUTPUT_FILES':('OUTPUT_WRT_FREQ',)}
PARTNERS.update({primary:tuple((key,1) for key in keys) for primary,keys in SHARED.items()})
PRIMARY={key:primary for primary,rows in PARTNERS.items() for key,_ in rows}


def names(case,scope,key):
    return [getattr(row,'marker',row) for row in case.get(key,scope).value or ()]


def place(old,new,index):
    """Where the marker of new row ``index`` stood in the old list. A name typed over a removed one keeps
    its place. None for an added marker."""
    name=new[index]
    if name in old:
        return old.index(name)
    return index if index<len(old) and old[index] not in new else None


def follow(before,draft,changed,given=()):
    """Move the entries of the partner lists with their markers. ``given`` lists were set in the same edit."""
    for scope,primary in changed:
        if primary not in PARTNERS or scope not in before.scopes() or scope not in draft.scopes():
            continue
        old,new=names(before,scope,primary),names(draft,scope,primary)
        if old==new or len(set(old))!=len(old) or len(set(new))!=len(new):
            continue
        if primary in SHARED and (len(old)<2 or not new):
            continue
        for key,width in PARTNERS[primary]:
            if (scope,key) in changed or (scope,key) in given or not draft.is_set(key,scope):
                continue
            values=tuple(draft.get(key,scope).value or ())
            if key=='OUTPUT_WRT_FREQ' and 1<len(values)<len(old):
                values+=values[-1:]*(len(old)-len(values))
            if not old or len(values)!=len(old)*width:
                continue                        # these lists did not fit before, and the review reports it
            places=[place(old,new,i) for i in range(len(new))]
            while places and places[-1] is None:
                places.pop()                    # an added marker has no entry yet, and the review asks for it
            if None in places:
                added=new[places.index(None)]
                what='a file' if primary=='OUTPUT_FILES' else 'a boundary'
                raise ValueError(f'{primary} / {added if isinstance(added,str) else " - ".join(added)} is new and stands before {what} with an entry '
                                 f'in {key}. Add it at the end, or change {key} in the same edit.')
            moved=tuple(v for p in places for v in values[p*width:(p+1)*width])
            if moved==values:
                continue
            if moved:
                draft.set(key,moved,scope)
            elif key in draft.keys(scope):
                draft.unset(key,scope)
