"""One marker, one SU2 boundary condition. Pure logic behind the Boundary Conditions page."""
import math
import re
from core.su2model.objects.boundary import (ALIGNED,COMPANIONS,
    KIND_COMPANIONS,PAIR_ROLES,WEAK_KINDS,ROLES as ROLE_KEYS,_companion_record)
from . import boundary_choices,formula_links,given_values
from .boundary_choices import KINDS,KIND_BY_NAME,KIND_BY_KEY        # the labels of the window
from .list_fields import ListDraft,columns

ROLES=(('monitoring','Forces and heat flux'),('plotting','Surface output'),('analyze','Surface averages'))
NOT_USED='Not used for this type'
# These records join markers of two zones, so Master holds them.
INTERFACES=('cht_interface','fluid_interface')
# kind: (field, setting) of the type that a kind has for each boundary
ALIGNED_KINDS=dict(inlet=('inc_inlet_type','INC_INLET_TYPE'),outlet=('inc_outlet_type','INC_OUTLET_TYPE'))
# SU2 finds the roughness by marker name, so a CHT wall keeps it (CTurbSSTSolver, CTurbSASolver).
# Wall functions stop SU2 on an incompressible CHT wall (CIncNSSolver.cpp:676), so they are not offered.
# CRadP1Solver.hpp 199: a slip wall reads its emissivity.
KIND_COMPANIONS={**KIND_COMPANIONS,'euler_wall':('emissivity',),'cht_interface':('roughness',),'supersonic_inlet':('inlet_turbulent','inlet_species')}
# CTurbSASolver.cpp:545 and CTurbSSTSolver.cpp:427. CNSSolver.cpp:833 and CIncNSSolver.cpp:797.
READ_BY=dict(roughness=('RANS','INC_RANS'),wall_function=('NAVIER_STOKES','RANS','INC_NAVIER_STOKES','INC_RANS'))
DISK=('bem_cg','bem_axis')


def inherited(case,scope,key):
    """The zone has no list of its own and reads the one in Master."""
    return scope!='master' and key not in case.keys(scope) and case.get(key,scope).is_set


def refuse_inherited(key):
    raise ValueError(f'This zone uses the {key} list from Whole case. A zone list would replace it. '
                     'Edit the condition for the whole case or move the list to the zone first.')


def names_of(entry):
    if isinstance(entry,tuple):
        return tuple(entry)
    return tuple(n for n in (getattr(entry,'marker',entry),getattr(entry,'partner',None)) if n)


def listed(case,scope,key,marker):
    """(place, record) of a marker in the list that SU2 reads in this scope."""
    for i,entry in enumerate(case.get(key,scope).value or ()):
        if marker in names_of(entry)[:2 if key in PAIRED else 1]:
            return i,entry
    return None,None


def held(case,scope,field,marker):
    """An optional record as companion() gives it, or None."""
    key,layout,_=COMPANIONS[field]
    entry=listed(case,scope,key,marker)[1]
    if entry is None:
        return None
    if layout=='wall_function':
        return entry.kind,tuple(entry.values)
    if layout=='wall_species':
        return tuple(tuple(p) for p in entry.species)
    return entry.values[0] if layout=='value1' and entry.values else tuple(entry.values)


def same(a,b):
    if isinstance(a,(tuple,list)) and isinstance(b,(tuple,list)):
        return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    try:
        return float(a)==float(b)
    except (TypeError,ValueError):
        return str(getattr(a,'text',a))==str(getattr(b,'text',b))


def effective(case,scope,values):
    """Add what the marker takes from lists the object does not show: inherited ones and the disk pair."""
    marker,kind=values['marker'],values['kind']
    for field in KIND_COMPANIONS.get(kind,()):
        if field in COMPANIONS and values.get(field) is None:
            value=held(case,scope,field,marker)
            if field=='wall_function' and value is not None:
                values['wall_function_values']=value[1]
                value=value[0]
            values[field]=value
    for field,(key,primary) in ALIGNED.items():
        if kind in KIND_BY_NAME and KIND_BY_NAME[kind].key==primary and values.get(field) is None:
            index=listed(case,scope,primary,marker)[0]
            types=case.get(key,scope).value or ()
            if index is not None and index<len(types):
                values[field]=types[index]
    roles=list(values.get('roles') or ())
    for name,_ in ROLES:
        if name not in roles and marker in (case.get(ROLE_KEYS[name],scope).value or ()):
            roles.append(name)
    values['roles']=tuple(roles)
    return values


def scope_for(case,zone_ids,region):
    """The mesh loader names regions zone<ID>. A single zone has '' or the default name.
    Zone files keep the mesh order."""
    scopes=list(case.zone_scopes())
    if not region or len(zone_ids)==1 and len(scopes)<2:
        return scopes[0] if len(scopes)==1 else 'master'
    names=['zone'+str(i) for i in zone_ids]
    if region not in names or len(scopes)!=len(names):
        raise ValueError('Link one case settings file to each mesh zone in Zones and meshes first.')
    return scopes[names.index(region)]


def condition(session,scope,marker):
    """The marker's record and the scope that holds it. A zone inherits key by key from Master."""
    for owner in dict.fromkeys((scope,'master')):
        for item in session.case.objects('Boundary',owner):
            values=item.fields()
            if item.id!=marker or values['kind'] is None:
                continue
            # A pair in Master joins two zones. Each zone still needs its own wall or load there (steady_fsi tutorial).
            if owner!=scope and values['kind'] in WEAK_KINDS:
                continue
            key=KIND_BY_NAME[values['kind']].key if values['kind'] in KIND_BY_NAME else None
            if owner!=scope and key and key in session.case.keys(scope):
                continue
            return owner,effective(session.case,scope,values)
    for item in session.case.objects('Boundary',scope):
        if item.id==marker:
            return scope,effective(session.case,scope,item.fields())
    blank=effective(session.case,scope,dict(marker=marker,kind=None,roles=()))
    return scope,blank if blank['roles'] else None


def caption(session,scope,marker):
    owner,values=condition(session,scope,marker)
    if not values or not values['kind']:
        if scope!='master' and any(marker in map(str,pair) for pair in session.case.get('MARKER_ZONE_INTERFACE').value or ()):
            return 'Zone interface · Whole case'
        return 'No condition set'
    name=boundary_choices.label(session,scope,boundary_choices.choice_of(session,scope,marker,values))
    return name+(' · Whole case' if owner!=scope else '')


def kinds(session,scope,current=None):
    """Conditions that act with the solver of this scope, plus the one in use."""
    return [k for k in KINDS if k.key in session.active[scope] or k.name==current
            or (k.name in INTERFACES and k.key in session.active['master'])]


class _Case:
    """Answer one aligned type choice before it is written."""
    def __init__(self,case,key,index,choice):
        self._case,self._key,self._index,self._choice=case,key,index,choice

    def __getattr__(self,name):
        return getattr(self._case,name)

    def get(self,key,scope='master'):
        value=self._case.get(key,scope)
        if key!=self._key:
            return value
        if self._index is None:         # one type for all records, ACTDISK_TYPE
            return _Value(value,self._choice)
        values=list(value.value or ())
        values+=[None]*(self._index+1-len(values))
        values[self._index]=self._choice
        return _Value(value,tuple(values))


class _Value:
    def __init__(self,value,replacement):
        self._value,self.value=value,replacement

    def __getattr__(self,name):
        return getattr(self._value,name)


class _Session:
    def __init__(self,session,case):
        self._session,self.case=session,case

    def __getattr__(self,name):
        return getattr(self._session,name)


def aligned(session,scope,kind):
    """The per-marker type that only incompressible solvers read."""
    for field,(key,primary) in ALIGNED.items():
        if kind and KIND_BY_NAME[kind].key==primary and key in session.active[scope]:
            return field,key,list(session.options(key,scope))
    return None


def row(session,scope,key,marker):
    raw=session.case.get(key,scope)
    if not raw.is_set:
        return 0,()
    rows=ListDraft.read(session.case.table.get(key),raw.raw).rows
    for index,values in enumerate(rows):
        if values and marker in values[:2 if key in PAIRED else 1]:
            return index,values
    return len(rows),()


PAIRED=frozenset(k.key for k in KINDS if k.partner)|{'MARKER_ACTDISK_BEM_CG','MARKER_ACTDISK_BEM_AXIS'}


def boxes(session,scope,key,index,values,choice=None):
    """(label, type, choices) of every value except the marker names."""
    alignment={primary:own for own,primary in ALIGNED.values()}
    view=session
    if choice and key in alignment:
        view=_Session(session,_Case(session.case,alignment[key],index,choice))
    elif choice and key=='MARKER_ACTDISK':
        view=_Session(session,_Case(session.case,'ACTDISK_TYPE',None,choice))
    return columns(view,key,scope,index,values)[2 if key in PAIRED else 1:]


def not_used(label):
    """A number that the chosen type leaves out. SU2 still wants it in the record."""
    return label.startswith(NOT_USED) or label.endswith('(unused)')


def number(label,text,integer=False):
    text=text.strip()
    from .field_errors import decimal_comma
    if not text:
        raise ValueError(f'{label} needs a value.')
    if re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?\s*(?![Ee][+-]?\d)[A-Za-z°%][^\s,;]*',text):
        raise ValueError(f'{label} takes the number only. The unit is next to the box.')
    if ',' in text or ';' in text or len(text.split())>1:
        raise ValueError(f'{label} takes one value. Enter the others in their own boxes.'+decimal_comma(text))
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?',text) or not math.isfinite(float(text)):
        raise ValueError(f'{label} needs one finite number.')
    if integer:
        if not re.fullmatch(r'\+?\d+',text):
            raise ValueError(f'{label} needs a whole number.')
        return int(text)
    return float(text)


def convert(cells,texts):
    if len(cells)!=len(texts):
        raise ValueError('The number of values changed. Review the form.')
    result=[]
    for (label,kind,options),text in zip(cells,texts):
        if kind=='enum':
            if text not in options:
                raise ValueError(f'Choose {label}.')
            result.append(text)
        else:
            result.append(number(label,text,kind=='integer'))
    return result


def named(kind,values):
    """Record values by generator field name, in SU2 order."""
    result,values={},list(values)
    for field in KIND_BY_NAME[kind].fields:
        taken=[values.pop(0) for _ in range(field.width)]
        result[field.name]=tuple(taken) if field.width>1 else taken[0]
    if values:
        raise ValueError('Too many values for this condition.')
    return result


def companion(field,values):
    layout=COMPANIONS[field][1]
    if layout=='value1':
        return values[0]
    if layout=='wall_function':
        return values[0],tuple(values[1:])
    if layout=='wall_species':
        return tuple(zip(values[::2],values[1::2]))
    return tuple(values)


def extras(session,scope,kind):
    """Optional per-marker records that act for this condition."""
    return [(f,COMPANIONS[f][0],COMPANIONS[f][2]) for f in KIND_COMPANIONS.get(kind,())
            if f in COMPANIONS and COMPANIONS[f][0] in session.active[scope]
            and used(session.case,scope,f,COMPANIONS[f][0])]


def used(case,scope,field,key):
    """Only the flow and turbulence solvers read these two wall records. A set one always shows."""
    solvers=READ_BY.get(field)
    if solvers is None or case.is_set(key,scope):
        return True
    scopes=[scope,*(case.zone_scopes() if scope=='master' else ())]
    return any(case.get('SOLVER',s).value in solvers for s in scopes)


def consequences(session,scope,marker,kind,partner=None):
    """What a change of condition removes besides the old values."""
    case=session.case
    owner,values=condition(session,scope,marker)
    lost=[]
    if values and values['kind']!=kind:
        lost+=formulas(case,marker,kind)
        keep=KIND_COMPANIONS.get(kind,())
        for field,(key,_,title) in COMPANIONS.items():
            if field in keep:
                continue
            if key in case.keys(owner) and listed(case,owner,key,marker)[1] is not None:
                lost.append(title)
    old=(values or {}).get('partner')
    if old and values['kind'] in KIND_BY_NAME and KIND_BY_NAME[values['kind']].partner and (
            values['kind']!=kind or partner and partner!=old):
        lost.append('the same condition on '+old)
    if partner:
        for place in partner_places(case,scope,kind):
            item=item_of(case,place,partner)
            held_kind=item.fields()['kind'] if item else None
            if held_kind in KIND_BY_NAME and not (held_kind==values_kind(values) and item.fields().get('partner')==marker):
                lost.append(f'{KIND_BY_NAME[held_kind].label} on {partner}')
                if held_kind!=kind:
                    lost+=[f'{name} on {partner}' for name in formulas(case,partner,kind)]
                lost+=[f'{COMPANIONS[f][2]} on {partner}' for f in COMPANIONS
                       if item.fields().get(f) is not None and f not in KIND_COMPANIONS.get(kind,())]
    return list(dict.fromkeys(lost))


def formulas(case,marker,kind):
    keys=[KIND_BY_NAME[kind].key] if kind in KIND_BY_NAME else []
    keys+=[COMPANIONS[f][0] for f in KIND_COMPANIONS.get(kind,()) if f in COMPANIONS]
    return formula_links.lost(case,marker,keys)


def values_kind(values):
    return values['kind'] if values else None


def notes(session,scope,marker,kind,partner=None,adds=False):
    """What stays behind after a change, so the user can clear it. ``adds``: apply is called with ``linked``."""
    case=session.case
    from .boundary_support import finding
    place='master' if kind in INTERFACES and scope not in case.zone_scopes() else scope
    problem=finding(case,place,KIND_BY_NAME[kind].key) if kind in KIND_BY_NAME else None
    found=[problem.text] if problem else []
    if kind=='giles' and not any(case.get('MARKER_TURBOMACHINERY',s).value for s in {place,'master'}):
        found.append('Giles needs the pairs of turbomachinery inflow and outflow boundaries. Set them under '
                     'More settings on this page, in “Turbomachinery Inflow and Outflow”.')
    from .heat_guidance import open_end
    found+=open_end(case,marker,kind,partner,adds)
    from .page_hints import far_field
    found+=far_field(case,scope,kind)
    from .silent_heat import note
    silent=note(case,place,kind,marker)
    if silent:
        found.append(silent)
    owner,values=condition(session,scope,marker)
    if not values or values['kind'] not in KIND_BY_NAME or values['kind']==kind:
        return found
    for place in case.scopes():
        for key in PAIR_ROLES.values():
            if key in case.keys(place):
                for pair in case.get(key,place).value or ():
                    if marker in map(str,pair):
                        other=next((str(n) for n in pair if str(n)!=marker),marker)
                        found.append(f'{marker} stays joined to {other} in {key} of {place}. Change that list too.')
    for field,(key,_,title) in COMPANIONS.items():
        if field in KIND_COMPANIONS.get(kind,()):
            continue
        for place in case.scopes():
            if place!=owner and key in case.keys(place) and listed(case,place,key,marker)[1] is not None:
                found.append(f'{title} of {marker} stays in the {key} list of {place}.')
    return found


def order(session,scope,marker,kind,partner):
    """Which marker SU2 reads first. A disk and a periodic pair depend on it (config_template.cfg 1277, 1316)."""
    if kind not in ('actuator_disk','periodic'):
        return []
    now=condition(session,scope,marker)[1] or {}
    first,second=marker,partner or 'the partner boundary'
    if now.get('kind')==kind and now.get('side')==1:
        first,second=second,first
    if kind=='periodic':
        return [f'The angles and the translation lead from {first} to {second}.']
    return [f'Inlet face of the disk: {first}. Outlet face: {second}.']


def item_of(case,scope,marker):
    return next((o for o in case.objects('Boundary',scope) if o.id==marker),None)


def partner_condition(session,scope,marker,kind,partner):
    """(what the partner is now, True when it is joined to another marker), or None when it loses nothing."""
    for place in partner_places(session.case,scope,kind):
        item=item_of(session.case,place,partner)
        fields=item.fields() if item is not None else {}
        spec=KIND_BY_NAME.get(fields.get('kind'))
        if spec is None or fields.get('partner')==marker:
            continue
        if spec.partner:
            return f'{partner} is already joined to {fields["partner"]}. Change that pair first.',True
        from .boundary_choices import FIXED,choice_of,label
        from .page_hints import short_values,values_of
        choice=choice_of(session,place,partner,fields)
        try:
            values='' if choice in FIXED else short_values(values_of(session,place,partner))
        except (ValueError,IndexError,KeyError,TypeError):
            values=''                       # an unfinished record keeps its name only
        return f'{partner} has the condition {label(session,place,choice)}'+(f', {values}' if values else '')+'.',False
    return None


def link(case,marker,partner,old=None):
    """List a coupled pair for the transfer between the zones. The pair of the old partner goes when nothing couples it."""
    from .contact_pairs import pairs
    key='MARKER_ZONE_INTERFACE'
    if not case.zone_scopes():
        return
    now=pairs(case,key)
    coupled={frozenset(p) for k in ('MARKER_CHT_INTERFACE','MARKER_FLUID_INTERFACE') for p in pairs(case,k)}
    kept=[p for p in now if not (old and old!=partner and frozenset(p)==frozenset((marker,old)) and frozenset(p) not in coupled)]
    if frozenset((marker,partner)) not in map(frozenset,kept):
        kept.append((marker,partner))
    if kept!=now:
        case.set(key,tuple(kept))


def partner_places(case,scope,kind):
    return list(case.scopes()) if kind in INTERFACES else [scope]


def adopt_types(case,scope):
    """INC_INLET_TYPE follows the zone's own MARKER_INLET by position. Give the zone its copy before that list moves."""
    for key,primary in ALIGNED.values():
        if primary in case.keys(scope) and inherited(case,scope,key):
            types=tuple(case.get(key,scope).value or ())
            if len(types)==len(case.get(primary,scope).value or ()):
                case.set(key,types,scope)


def averaged(case):
    """MARKER_ANALYZE of each configuration. SU2 takes the pressure drop as the second boundary minus the first."""
    return {place:tuple(case.get('MARKER_ANALYZE',place).value or ()) for place in case.scopes()}


def outlet_first(case,place,old,now):
    """The averaged boundaries with a new pair of inlet and outlet turned round, so that the drop is inlet minus outlet
    (CFlowOutput.cpp 521-528). A list that had two or more already has its order."""
    def among(*keys):
        return {str(getattr(e,'marker',e)) for p in {place,'master'} for key in keys for e in case.get(key,p).value or ()}
    if (len(old)<2<=len(now) and str(now[0]) in among('MARKER_INLET','MARKER_SUPERSONIC_INLET')
            and str(now[1]) in among('MARKER_OUTLET','MARKER_SUPERSONIC_OUTLET')):
        return (now[1],now[0],*now[2:])
    return tuple(now)


def order_pair(case,before):
    for place,now in averaged(case).items():
        if (turned:=outlet_first(case,place,before.get(place,()),now))!=now:
            case.set('MARKER_ANALYZE',turned,place)


def write(case,scope,marker,kind,values=None,optional=None,roles=None,keep=()):
    """Change one marker inside a transaction. keep names optional records that stay when kind is None."""
    before=averaged(case)
    _write(case,scope,marker,kind,values,optional,roles,keep)
    order_pair(case,before)


def _write(case,scope,marker,kind,values,optional,roles,keep):
    values=dict(values or {})
    current=item_of(case,scope,marker)
    old=current.fields() if current is not None else None
    moves=old is None or old['kind']!=kind
    if kind in KIND_BY_NAME:
        key=KIND_BY_NAME[kind].key
        if inherited(case,scope,key):
            refuse_inherited(key)
    if scope!='master':
        adopt_types(case,scope)
    if roles is not None:
        now={name for name,_ in ROLES if marker in (case.get(ROLE_KEYS[name],scope).value or ())}
        for name,_ in ROLES:
            if (name in roles)!=(name in now) and inherited(case,scope,ROLE_KEYS[name]):
                refuse_inherited(ROLE_KEYS[name])
        roles=[r for r in roles if not inherited(case,scope,ROLE_KEYS.get(r,''))]
    if roles is not None and current is not None:
        shown={name for name,_ in ROLES}
        wanted=tuple(r for r in old['roles'] if r not in shown)+tuple(roles)
        if set(wanted)!=set(old['roles']):
            current.set('roles',wanted)
            current=item_of(case,scope,marker)
    # The inlet face of a disk names the blade element lists, whichever face is edited.
    disk={}
    if old and old['kind']=='actuator_disk':
        first=old['partner'] if old.get('side')==1 else marker
        partner=values.get('partner',old['partner'])
        if moves or partner!=old['partner']:
            for field in DISK:
                value=held(case,scope,field,first)
                if value is not None and COMPANIONS[field][0] in case.keys(scope):
                    if not moves:
                        disk[field]=value
                    item_of(case,scope,first).set(field,None)
            current=item_of(case,scope,marker)
    if current is None:
        if kind is None and not roles:
            return
        case.add('Boundary',scope,marker=marker,kind=kind,roles=tuple(roles or ()),**values)
    elif not moves:
        for name,value in values.items():
            if old.get(name)!=value and not (name in ALIGNED and same(value,current.fields().get(name))):
                current.set(name,value)
    else:
        stay=(*KIND_COMPANIONS.get(kind,()),*keep)
        for field in COMPANIONS:
            if old.get(field) is not None and field not in stay and field not in DISK:
                current.set(field,None)
        current.change_kind(kind,**values)
    set_optional(case,scope,marker,{**disk,**(optional or {})})


def set_optional(case,scope,marker,optional):
    for field,value in optional.items():
        key=COMPANIONS[field][0]
        name=marker
        if field in DISK:
            item=item_of(case,scope,marker) or item_of(case,'master',marker)
            fields=item.fields() if item is not None else {}
            if fields.get('side')==1:
                name=fields['partner']
        now=held(case,scope,field,name)
        if value is None and now is None or value is not None and now is not None and same(value,now):
            continue
        if inherited(case,scope,key):
            refuse_inherited(key)
        item=item_of(case,scope,name)
        if item is not None:
            item.set(field,value)
        elif value is not None:
            records=list(case.get(key,scope).value or ())
            case.set(key,(*records,_companion_record(field,COMPANIONS[field][1],name,value,None)),scope)


def set_shared(case,scope,owner,marker,optional,roles):
    """Outputs and optional records of a marker whose condition sits in Master, in the list its zone reads.
    A new output list goes to the zone: for the whole case it would close that list for every other marker of the zones."""
    for field,value in (optional or {}).items():
        place=scope if COMPANIONS[field][0] in case.keys(scope) else owner
        set_optional(case,place,marker,{field:value})
    before=averaged(case)
    for name,_ in ROLES if roles is not None else ():
        key=ROLE_KEYS[name]
        place=owner if inherited(case,scope,key) else scope
        now=tuple(case.get(key,place).value or ())
        if name in roles and marker not in now:
            case.set(key,(*now,marker),place)
        elif name not in roles and marker in now:
            left=tuple(n for n in now if n!=marker)
            if left:
                case.set(key,left,place)
            else:
                case.unset(key,place)
    order_pair(case,before)


def free_partner(case,scope,marker,kind,partner):
    """A marker that joins a pair leaves its old list."""
    for place in partner_places(case,scope,kind):
        item=item_of(case,place,partner)
        fields=item.fields() if item is not None else {}
        if fields.get('kind') not in KIND_BY_NAME or fields.get('partner')==marker:
            continue
        if KIND_BY_NAME[fields['kind']].partner:
            raise ValueError(f'{partner} is already joined to {fields["partner"]}. Change that pair first.')
        write(case,place,partner,None,keep=KIND_COMPANIONS.get(kind,()))


def apply(session,scope,marker,kind,values=None,optional=None,roles=None,home=None,linked=False,settings=(),given=()):
    """``home`` is the zone of a marker whose condition sits in Master: its outputs and optional records go there.
    ``linked`` also lists an interface pair in MARKER_ZONE_INTERFACE. ``settings`` are (key, value) of the same undo step, None removes the key.
    ``given`` are (topic, inputs, result) of given_values.keep."""
    if kind is not None and kind not in KIND_BY_NAME and kind not in WEAK_KINDS:
        raise ValueError('Choose a boundary condition.')
    now=condition(session,scope,marker)[1] or {}
    # A pair of two zones sits in Master. Its successor goes to the list that the zone reads.
    leaves=scope!='master' and now.get('kind') in INTERFACES and kind not in INTERFACES
    if leaves and kind in KIND_BY_NAME and inherited(session.case,scope,KIND_BY_NAME[kind].key):
        scope,leaves='master',False
    owner='master' if kind in INTERFACES else scope
    partner=(values or {}).get('partner')
    if partner and kind not in INTERFACES and scope!='master':
        place,other=condition(session,scope,partner)
        if place!=scope and other and other['kind'] in KIND_BY_NAME:
            raise ValueError(f'The condition of {partner} is set in {place}. Change it there first.')
    if home not in (None,scope):
        shown,values=condition(session,home,marker)[1] or {},dict(values or {})
        for field,(key,_) in ALIGNED.items():
            if field in values and key in session.case.keys(home):
                if shown.get('kind')!=kind or shown.get(field)!=values.pop(field):
                    raise ValueError(f'{home} has its own {key} list, so a type for the whole case has no effect there. '
                                     f'Change or clear {key} of this zone first.')
    before=session.case
    def change(case):
        for name,value in settings:
            if value is None:
                case.unset(name,scope)
            else:
                session.write_field(case,name,value,scope,False)
        write_all(case)
        for topic,inputs,result in given:
            given_values.keep(case,scope,marker,topic,inputs,result)
        if linked and partner and kind in INTERFACES:
            link(case,marker,partner,now.get('partner') if now.get('kind') in INTERFACES else None)
    def write_all(case):
        if leaves and item_of(case,'master',marker) is not None:
            write(case,'master',marker,None,keep=KIND_COMPANIONS.get(kind,()))
        if partner:
            free_partner(case,scope,marker,kind,partner)
        if owner==scope:
            if home in (None,scope):
                write(case,owner,marker,kind,values,optional,roles)
            else:
                write(case,owner,marker,kind,values)
                set_shared(case,home,owner,marker,optional,roles)
            formula_links.follow(before,case)
            return
        if item_of(case,scope,marker) is not None:
            write(case,scope,marker,None,keep=KIND_COMPANIONS.get(kind,()))
        write(case,owner,marker,kind,values)
        set_shared(case,scope,owner,marker,optional,roles)
        formula_links.follow(before,case)
    session.edit('boundary '+marker,change)


def copy_losses(session,scope,source,targets):
    """(marker, removed settings, settings that stay behind) of each target of a copy."""
    values=condition(session,scope,source)[1]
    kind=values['kind'] if values else None
    rows=[]
    for target in targets:
        lost=consequences(session,scope,target,kind)
        other=condition(session,scope,target)[1] or {}
        lost+=[COMPANIONS[f][2] for f in KIND_COMPANIONS.get(kind,()) if f in COMPANIONS
               and other.get(f) is not None and values.get(f) is None]
        rows.append((target,list(dict.fromkeys(lost)),notes(session,scope,target,kind)))
    return rows


def copy_refusal(session,scope,source):
    """Why the condition of ``source`` cannot be copied, or ''."""
    values=condition(session,scope,source)[1]
    if not values or values['kind'] not in KIND_BY_NAME:
        return 'Set a boundary condition on '+source+' first.'
    kind=KIND_BY_NAME[values['kind']]
    return kind.label+' joins two boundaries and cannot be copied.' if kind.partner else ''


def copy(session,scope,source,targets):
    """The numbers of the source as they are. boundary_copy.copy works them out again for each target."""
    targets,change=copier(session,scope,source,targets)
    session.edit('copy boundary '+source,change)
    return targets


def copier(session,scope,source,targets,own=None):
    """(targets, change of a case). ``own`` has for a target the values that differ from the source, see boundary_copy.Own."""
    owner,values=condition(session,scope,source)
    refused=copy_refusal(session,scope,source)
    if refused:
        raise ValueError(refused)
    kind=KIND_BY_NAME[values['kind']]
    names=[f.name for f in kind.fields]+[f for f,(_,primary) in ALIGNED.items() if primary==kind.key]
    record={n:values[n] for n in names if values.get(n) is not None}
    optional={}
    for field in KIND_COMPANIONS.get(kind.name,()):
        if field in COMPANIONS:
            held=values.get(field)
            optional[field]=((held,values.get('wall_function_values') or ())
                             if field=='wall_function' and held is not None else held)
    targets=[t for t in dict.fromkeys(targets) if t!=source]
    if not targets:
        raise ValueError('Choose at least one other boundary.')
    for target in targets:
        place,held=condition(session,scope,target)
        if held and held['kind'] and place!=owner:
            raise ValueError(f'{target} is set in another configuration scope. Edit it on its own.')
    before=session.case
    def change(case):
        for target in targets:
            other=(own or {}).get(target)
            write(case,owner,target,kind.name,{**record,**(other.record if other else {})},{**optional,**(other.optional if other else {})})
        formula_links.follow(before,case)
    return targets,change
