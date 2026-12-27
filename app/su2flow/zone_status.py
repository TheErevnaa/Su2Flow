"""The rows of the Models page in a case with several zones: the model of each zone."""
from .monitor_display import zone_name


def by_zone(case,state):
    """``state(scope)`` gives the model of one zone in words. Zones with one model are named once."""
    scopes=case.zone_scopes()
    found=[state(scope) for scope in scopes]
    if len(set(found))==1:
        return found[0]+' (all zones)'
    return ', '.join(f'{zone_name(case,scope)}: {text}' for scope,text in zip(scopes,found))
