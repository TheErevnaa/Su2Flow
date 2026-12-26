"""CHT_INTERFACE_CONTACT_RESISTANCE and its pairs. SU2 8.6.0 takes value i for pair i of MARKER_ZONE_INTERFACE
(CInterface.cpp 90-116, CConfig.hpp 3834), but wants as many values as MARKER_CHT_INTERFACE has pairs (CConfig.cpp 3951)."""
KEY='CHT_INTERFACE_CONTACT_RESISTANCE'


def pairs(case,key,scope='master'):
    try:
        return [tuple(map(str,tuple(p)[:2])) for p in case.get(key,scope).value or () if not isinstance(p,str)]
    except (KeyError,ValueError):
        return []


def places(case,scope='master'):
    """[(marker, partner, place in MARKER_ZONE_INTERFACE)] of the CHT pairs that are listed there."""
    zone=[frozenset(p) for p in pairs(case,'MARKER_ZONE_INTERFACE',scope)]
    return [(*p,zone.index(frozenset(p))) for p in pairs(case,'MARKER_CHT_INTERFACE',scope) if frozenset(p) in zone]


def problem(case,scope,count):
    """A CHT pair whose place lies past the list of SU2. One value fills two places for each CHT pair."""
    size=count if count>1 else 2*len(pairs(case,'MARKER_CHT_INTERFACE',scope))
    for a,b,place in places(case,scope) if count else ():
        if place>=size:
            return (f'The solver takes the contact resistance of {a}, {b} from place {place+1} of its list, the place of this pair in '
                    f'MARKER_ZONE_INTERFACE. The list has {size} places. Put the CHT pairs first in MARKER_ZONE_INTERFACE.')
    return ''


def name(case,scope,index):
    zone=pairs(case,'MARKER_ZONE_INTERFACE',scope)
    if index>=len(zone):
        return f'Pair {index+1} (not in MARKER_ZONE_INTERFACE)'
    heat={frozenset(p) for p in pairs(case,'MARKER_CHT_INTERFACE',scope)}
    return f'Pair {index+1}: '+', '.join(zone[index])+('' if frozenset(zone[index]) in heat else ' (no CHT pair, not used)')


def follow(before,after,drop=None):
    """Keep every value with its pair after a change of MARKER_ZONE_INTERFACE. Values of removed pairs go last.
    Only the value of the pair ``drop`` is removed, and returned. Lists in which a CHT pair had no value stay:
    their values belong to no known pair."""
    dropped=[]
    for scope in after.scopes():
        if scope not in before.scopes() or KEY not in after.keys(scope):
            continue
        values=tuple(after.get(KEY,scope).value or ())
        old,new=([frozenset(p) for p in pairs(c,'MARKER_ZONE_INTERFACE',scope)] for c in (before,after))
        if len(values)<2 or old==new and not drop or problem(before,scope,len(values)):
            continue
        held=dict(zip(old,values))
        kept=[p for p in new if p in held]
        if new[:len(kept)]!=kept:
            continue
        dropped+=[v for p,v in held.items() if p==drop]
        moved=(*(held[p] for p in kept if p!=drop),*(v for p,v in held.items() if p not in kept and p!=drop),*values[len(old):])
        if moved!=values:
            after.set(KEY,moved,scope)
    return dropped
