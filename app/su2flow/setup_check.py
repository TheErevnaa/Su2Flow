"""Text of the Validate window: what is wrong or missing in the settings, in words of the pages."""
import re
from types import SimpleNamespace

from .boundary_names import label as boundary_name,shown

EXPLICIT=re.compile(r'SU2 needs an explicit value here \([^)]*\); set it before writing')
INTERNAL=re.compile(r'; it applies when .*\bis_\w.*',re.S)      # names of the generator that no page shows


def _place(session,item):
    """Zone and field of one diagnostic."""
    zones=session.zones()
    several=len(session.case.scopes())>1
    where=zones.get(item.scope,'Master' if item.scope=='master' else '') if several else ''
    label=''
    if item.key:
        label=item.key
        if session.schema.has(item.key):
            spec=session.schema.get(item.key)
            label=(boundary_name(item.key) if 'MARKER' in item.key else f'{spec.label} ({item.key})' if spec.label
                   else item.key)
    return ' · '.join(filter(None,(where,label)))


def refusals(session):
    """The errors for which the run check refuses this case, as rows of config.validate."""
    from .staging import prepare
    adjoint=session.case.get('MATH_PROBLEM').value in ('DISCRETE_ADJOINT','CONTINUOUS_ADJOINT')
    try:
        # Files that the user names at the start of the run are no matter of the settings.
        errors=prepare(session,mode='adjoint' if adjoint else 'direct',extras=['named-at-the-run'])[0]['errors']
    except ValueError as exc:
        errors=[str(exc)]
    scopes=session.case.scopes()
    for text in errors:
        parts=text.split(' / ')
        first=parts[0].split(' ')                # some lines join the zone and the option with a space
        if len(first)==2 and first[0] in scopes and session.schema.has(first[1]):
            parts[:1]=first
        scope=parts.pop(0) if parts[0] in scopes and len(parts)>1 else None
        key=parts.pop(0) if session.schema.has(parts[0]) and len(parts)>1 else None
        yield dict(severity='error',code='run_check',message=' / '.join(parts),key=key,line=None,scope=scope)


def diagnostics(session):
    found=[]
    for row in session.check_case():
        text=EXPLICIT.sub('Choose a value. SU2 has no usable default here.',row['message'])
        text=INTERNAL.sub('.',text)
        found.append(': '.join(filter(None,(_place(session,SimpleNamespace(**row)),shown(text)))))
    return list(dict.fromkeys(found))


def interfaces(session,window=None):
    """Coupled pairs without a zone interface, and names that the loaded mesh does not have."""
    from .heat_guidance import unlinked
    found=unlinked(session.case)
    if window is None or not session.case.zone_scopes():
        return found
    from .setup_ops import markers
    names=set()
    for scope in session.case.zone_scopes():
        try:
            names.update(markers(window,scope))
        except (ValueError,KeyError,AttributeError):
            return found                # no mesh to compare with
    if not names:
        return found
    from .heat_guidance import NAMES,_pairs
    missing={}
    for key in ('MARKER_ZONE_INTERFACE',*NAMES):
        for ends in _pairs(session.case,key).values():
            for name in ends:
                if name not in names:
                    missing.setdefault(name,key)
    return found+[f'{key} / {name} is not a boundary of the loaded mesh.' for name,key in missing.items()]


def problems(session,window=None):
    from .structural_check import problems as structural
    return diagnostics(session)+interfaces(session,window)+structural(session,window)


def report(session,window=None):
    found=problems(session,window)
    lines=['\n\n'.join(found) if found else 'No problems found in the settings.']
    if not session.case.is_set('MESH_FILENAME','master'):
        lines.append('MESH_FILENAME is not set. A run uses the loaded mesh. A configuration that you save for another program needs it.')
    lines.append('This looks at the settings only. SU2 has not checked the case.')
    return '\n\n'.join(lines)
