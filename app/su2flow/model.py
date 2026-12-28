"""Qt-free SU2Flow session. All changes go through the 8.6 Case model."""
from codecs import BOM_UTF8
from copy import copy, deepcopy
from dataclasses import asdict, is_dataclass, replace
from pathlib import Path
from inspect import signature
from itertools import groupby
import copyreg
import re
import json
from core.su2model import Case, errors, package_files
from core.su2model.document import CfgDocument
from core.su2model import case as case_module
from core.su2model.navigation import offered_values
from core.su2model.objects import TYPE_MODULES,object_type
from core.su2model.objects.base import ObjectError
from core.su2model.tokenizer import TokenizeError
from . import input_folder, materials, value_ranges  # value_ranges also sets the 64-bit integer sizes of SU2 on Linux
from .argument_types import check_steps
from .design_variables import clearer,fill_peers
from .field_values import displayed_scheme, field_value


def plain(value):
    return json.loads(json.dumps(value, default=lambda x: asdict(x) if is_dataclass(x) else str(x),
                                 allow_nan=False))


def typed(value):
    if isinstance(value,list):
        return tuple(typed(x) for x in value)
    return value


def repair_objective_comment(case,scope,value):
    """Move a misplaced inline comment only on an explicit, identical typed edit."""
    key='CUSTOM_OBJFUNC'
    old=case.get(key,scope)
    if old.inherited_from or not any(d.code=='multiple_values' for d in old.diagnostics):
        return
    document=case.document(scope)
    entries=document.entries(key)
    if len(entries)!=1:
        raise ValueError('Resolve duplicate CUSTOM_OBJFUNC assignments in the configuration editor.')
    from core.su2model.codecs import encode
    text=encode(case.table.get(key),value)
    if text!=old.raw or not text.startswith("'"):
        return
    # Case.set skips identical trimmed text, even when the gap before % prevented
    # SU2 from recognizing the closing quote. The document writer preserves the comment.
    lines=entries[0].lines
    if len(lines)!=1 or not re.search(r"'[ \t]+%",lines[0]):
        raise ValueError('Move the CUSTOM_OBJFUNC comment to its own line in the configuration editor.')
    document.set_raw(key,text)
    repaired=case.get(key,scope)
    if repaired.value!=value or errors(repaired.diagnostics):
        raise ValueError('Could not safely repair the CUSTOM_OBJFUNC comment.')


def check_zone_name(case,filename):
    if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*\.cfg',filename,re.I):
        raise ValueError(f'{filename!r} cannot name a zone file. Use letters, digits, points, - and _ and the ending .cfg, such as solid.cfg.')
    if filename.casefold() in {case.zone_filename(s).casefold() for s in case.zone_scopes()}:
        raise ValueError('Duplicate zone filename')
    if case.path and Path(case.path).name.casefold()==filename.casefold():
        raise ValueError('A zone cannot use the name of the main case settings file')

def zone_there(case,filename):
    """True when a file of this name lies beside the opened master."""
    return bool(filename and case.path and (Path(case.path).parent/filename).exists())

def link_zone(case,filename):
    """Add a zone. A file of its name beside the master is read, as opening the master does."""
    check_zone_name(case,filename)
    if not zone_there(case,filename):
        case.add_zone(filename)
        return
    case.set('CONFIG_LIST',(*(case.zone_filename(s) for s in case.zone_scopes()),filename))
    scope=case.zone_scopes()[-1]
    if case.zone_missing(scope):
        raise ValueError(f'{filename} is beside the main case settings file but cannot be read. Choose another name.')
    check_encoding(case.to_bytes(scope),filename)

def conditions_of(case):
    """(scope, boundary) to the settings that give it a condition, for every boundary with more than one."""
    found={}
    for scope in case.scopes():
        for issue in object_type('Boundary').validate(case,scope):
            if issue.code=='marker_two_kinds':
                name,keys=re.match(r"marker '(.*)' has \d+ kinds \((.*)\);",issue.message).groups()
                found[scope,name]=set(keys.replace(' (from the master)','').split(', '))
    return found


def check_one_condition(before,after):
    """An edit gives no boundary a second condition. The window holds each boundary to one. A case that was opened
    with two keeps them until a person changes it."""
    held=conditions_of(before)
    for (scope,name),keys in conditions_of(after).items():
        if not keys<=held.get((scope,name),set()):
            raise ValueError(f'{name} would have two conditions, {" and ".join(sorted(keys))}. Give each boundary one '
                             'condition: take it out of the other one first.')


def takes_rows(key):
    return (f'{key} takes rows, one for each boundary: send "rows" instead of "value". Each row is the boundary and '
            'then its values, for example rows=[["wall", "300"]] for MARKER_ISOTHERMAL. fields.components lists the '
            'columns.')


def marked_files(case):
    """Scope and file name of every configuration that starts with a UTF-8 byte-order mark. SU2 stops on it."""
    return {s:case.zone_filename(s) if s!='master' else Path(case.path).name if case.path else s
            for s in case.scopes() if case.document(s).has_bom}

def box_fields(case,kind,scope,fields=None,adding=False):
    """SU2 reads 24 coordinates of an FFD box and skips more of them in the last box. The generator refuses such a
    box, so an edit writes only what SU2 reads. Returns the fields without the same surplus."""
    boxes=case.get('FFD_DEFINITION',scope).value if kind=='FFDBox' else None
    surplus=[tuple(box.coords) for box in boxes or () if len(box.coords)>24]
    if surplus:
        case.set('FFD_DEFINITION',tuple(replace(box,coords=tuple(box.coords)[:24]) for box in boxes),scope)
    coords=(fields or {}).get('coords') if kind=='FFDBox' else None
    # A new box, too: SU2 ignores a 25th number, which the generator refuses.
    if isinstance(coords,(list,tuple)) and (adding and len(coords)==25 or tuple(coords[24:]) in [row[24:] for row in surplus]):
        fields=dict(fields,coords=coords[:24])
    return fields


def restore(held):
    """Put back the files of a package that could not be written completely. Returns the names that failed."""
    lost=[]
    for dest,data in held.items():
        try:
            if data is None:
                dest.unlink(missing_ok=True)
            elif dest.read_bytes()!=data:
                dest.write_bytes(data)
        except OSError:
            lost.append(dest.name)
    return lost


def give_params(case,kind,scope,fields,index):
    """A file with DV_KIND and no DV_PARAM: the generator cannot change its variable until the list exists."""
    if (kind!='DesignVariable' or index!=0 or not (fields or {}).get('params')
            or case.get('DV_PARAM',scope).value or len(case.get('DV_KIND',scope).value or ())!=1):
        return
    if case.objects(kind,scope)[0].fields()['side']=='solver':
        case.set('DV_PARAM',(tuple(fields['params']),),scope)


def update_object(kind, obj, fields):
    if kind in ('FFDBox', 'DesignVariable', 'Objective', 'Constraint'):
        obj.update(**fields)
    else:
        for key, value in fields.items():
            obj.set(key, value)


def step_scope(case,step):
    scopes={case.zone_filename(s):s for s in case.zone_scopes()}
    scopes['master']='master'
    name=step.get('scope') or 'master'
    if name not in scopes:
        raise ValueError(f'This case has no zone file {name}.')
    return scopes[name]


def saved_state(case):
    """What Undo restores: the place and the text of every file."""
    from .plot_choice import state
    return case.path,[(s,'' if s=='master' else (case.zone_filename(s),case.zone_missing(s)),case.to_bytes(s))
                      for s in case.scopes()],state(case)


def add_variables(case,steps):
    try:
        scope=step_scope(case,steps[0])
        rows=[{k:typed(v) for k,v in step['fields'].items()} for step in steps]
    except Exception:
        return False                    # apply_step names the step and the reason
    return design_plan.add_many(case,scope,rows)


def apply_step(case,step):
    action=step['do']
    if action=='zone':
        link_zone(case,step['file'])
        return
    scope=step_scope(case,step)
    if action=='set':
        if step['key'].upper()=='CONFIG_LIST':
            raise ValueError('Use zone steps for multi-zone packages')
        case.set(step['key'],field_value(case,step['key'],typed(step['value'])),scope)
        return
    kind=step['type']
    if action=='order':
        box_fields(case,kind,scope)
        case.reorder(kind,scope,step['list'],step['order'])
        return
    fields=box_fields(case,kind,scope,{k:typed(v) for k,v in step['fields'].items()},action=='add')
    if action=='add':
        fields=fill_peers(case,kind,scope,fields,None)
        case.add(kind,scope,**fields)
    elif action=='edit':
        # JSON round trips turn compound generator IDs into arrays. Compare
        # wire values so that false never selects the integer ID zero.
        target = json.dumps(step['id'], allow_nan=False)
        obj = next((o for o in case.objects(kind,scope)
                    if json.dumps(o.id, allow_nan=False) == target), None)
        if obj is None:
            raise ValueError(f'No {kind} with ID {target} in {scope}.')
        update_object(kind, obj, fields)
    else:
        raise ValueError('Unknown action')


from . import design_plan,loaded_mesh,solid_materials,token_memory,transport,liquid_properties

token_memory.install()
loaded_mesh.install()


def _one_zone_heading(render):
    """A new case of one zone has ITER and TIME_DOMAIN. The generator files them under 'Multizone definition'."""
    def text(values,table):
        made=render(values,table)
        if any(key in values for key in ('MULTIZONE','CONFIG_LIST','OUTER_ITER')):
            return made
        return made.replace('% ---- Multizone definition ----','% ---- Run length and time ----')
    return text


case_module.render_new_case=_one_zone_heading(case_module.render_new_case)

UTF16='This file is UTF-16 text. Save it as UTF-8 and import it again.'
#: lines of a configuration on which SU2 stops while it reads them
STOPPING=('missing_equals','missing_key','multiple_keys')


def check_encoding(data,name):
    if data[:2] in (b'\xff\xfe',b'\xfe\xff') or b'\0' in data[:400]:
        raise ValueError(f'{name}: {UTF16}')


def _stopping(document):
    """(block, first line, why) for each line without '=' and each second entry of a setting."""
    number,seen=1,{}
    for block in document._blocks:          # the document keeps the logical lines here
        first,number=number,number+len(block.plines)
        if block.kind=='invalid' and block.error.code in STOPPING:
            yield block,first,'no "=" sign' if block.error.code=='missing_equals' else str(block.error).partition(' (')[0]
        elif block.kind=='option':
            if block.name in seen:
                yield block,first,f'{block.name} is written again. The entry of line {seen[block.name]} is shown and kept'
            else:
                seen[block.name]=first
# An opened file keeps the error of an empty value, and every edit works on a copy of the case.
copyreg.pickle(TokenizeError,lambda error:(TokenizeError,(error.code,str(error))))


def reading(case):
    """A view for reads only, which decodes each setting once. Without it a list of n design variables is decoded
    n times. Use it within one call: it does not follow a later change."""
    view,held=copy(case),{}
    def get(key,scope='master'):
        found=held.get((key,scope))
        if found is None:
            found=held[key,scope]=case.get(key,scope)
        return found
    view.get=get
    return view


class Session:
    def __init__(self):
        from .generator_overlay import tables
        self.schema, self.nav = tables()
        if self.schema.su2_version != '8.6.0':
            raise RuntimeError('SU2Flow requires the 8.6.0 schema')
        self.events = []
        self.history_limit = 50
        self.replace(Case.new())
        self.ops={
            'inlet.formulas':self.inlet_formulas,'inlet.preview':self.inlet_preview,'inlet.apply':self.inlet_apply,
            'thermal.formulas':self.thermal_formulas,'thermal.preview':self.thermal_preview,
            'thermal.apply':self.thermal_apply,
            'catalogue.get':self.catalogue, 'fields.get':self.field,'fields.components':self.components,'fields.apply':self.apply_fields, 'fields.set':self.set_field,
            'plan.apply':self.apply_plan,'zones.list':self.zones,'zones.add':self.add_zone,'zones.remove':self.remove_zone,
            'design.targets.schema':self.design_targets,'design.variables.schema':self.design_variables,
            'design.variables.series':self.design_series,'design.variables.import':self.design_import,
            'design.boxes.mesh':self.mesh_ffd_boxes, 'objects.list':self.objects, 'objects.put':self.put, 'objects.delete':self.delete,
            'config.open':self.open, 'config.save':self.save, 'config.preview':self.preview,
            'fields.unset':self.unset,'history.undo':lambda:self.history(),'history.redo':lambda:self.history(True), 'history.capacity':self.history_capacity, 'changes.list':lambda:self.events, 'config.validate':lambda:self.check_case(),
            'objects.reorder':self.reorder,
            'materials.liquid.list':liquid_properties.catalogue,
            'materials.liquid.preview':self.liquid_preview,'materials.liquid.apply':self.apply_liquid,
            'materials.liquid.review':self.liquid_review,
            'materials.transport.list':transport.catalogue,'materials.transport.preview':transport.preview,
            'materials.transport.apply':self.apply_transport,'materials.transport.review':self.transport_review,
            'materials.solids.list':solid_materials.catalogue,'materials.solids.preview':solid_materials.preview,
            'materials.solids.apply':self.apply_solid,
            'materials.list':materials.catalogue,'materials.properties':materials.properties,
            'materials.preview':materials.convert,'materials.apply':self.apply_material,
            'package.preflight':self.preflight,'package.export':self.export_package,
        }
        from .material_ops import operations
        self.ops.update(operations(self))

    def replace(self, case):
        input_folder.memory(case)       # every later copy shares it
        self.case = case
        self.undo_stack, self.redo_stack = [], []
        self.changed('load')

    def changed(self, action, changes=()):
        self.events.append(dict(sequence=len(self.events)+1, action=action,
                                changes=[asdict(event) for event,_ in groupby(changes)]))
        self.active = {s:set(self.case.applicable(s)) for s in self.case.scopes()}
        if self._uniform_thermal_load():
            self.active['master'].add('FREESTREAM_TEMPERATURE')
        from .expressions import custom_objective_field
        for scope,keys in self.active.items():
            if 'CUSTOM_OBJFUNC' in keys and not custom_objective_field(self.case,scope):
                keys.discard('CUSTOM_OBJFUNC')
        case=reading(self.case)
        from .startup_aids import restrict
        restrict(case,self.active)
        from .linear_settings import restrict as restrict_linear
        restrict_linear(case,self.active)
        from .multigrid_settings import restrict as restrict_multigrid
        restrict_multigrid(case,self.active)
        from .reconstruction import restrict as restrict_reconstruction
        restrict_reconstruction(case,self.active)
        from .operating import restrict as restrict_operating
        restrict_operating(case,self.active)
        from .aero_conditions import restrict as restrict_aero
        restrict_aero(case,self.active)
        from .ffd_planes import restrict as restrict_planes
        restrict_planes(case,self.active)
        from .wall_heat_conditions import restrict as restrict_maxwell
        restrict_maxwell(case,self.active)
        from .setting_support import restrict as restrict_support
        from .boundary_support import restrict as restrict_boundaries
        restrict_support(case,self.active)
        restrict_boundaries(case,self.active)

    def _uniform_thermal_load(self):
        # CFEASolver.cpp initializes single-zone elements from the free stream.
        if self.case.zone_scopes() or self.case.get('SOLVER').value != 'ELASTICITY':
            return False
        get = lambda key: self.case.get(key).value
        expansion = get('MATERIAL_THERMAL_EXPANSION_COEFF')
        return (get('MATERIAL_MODEL') == 'LINEAR_ELASTIC'
                and get('GEOMETRIC_CONDITIONS') == 'SMALL_DEFORMATIONS'
                and isinstance(expansion, (tuple,list)) and len(expansion) == 1
                and isinstance(expansion[0], (int,float)) and expansion[0] != 0)

    def edit(self, action, change, given=()):
        draft = deepcopy(self.case, {id(self.case.table): self.case.table})
        events = []
        unsubscribe = draft.subscribe(events.append)
        try:
            try:
                replacement = change(draft)
            except ObjectError as exc:
                exc.args=(clearer(exc),)
                exc.message=exc.args[0]
                raise
            if not isinstance(replacement,Case):
                keys = {e.key for e in events}
                if 'MARKER_ZONE_INTERFACE' in keys and 'CHT_INTERFACE_CONTACT_RESISTANCE' not in keys:
                    from .contact_pairs import follow
                    follow(self.case,draft)
                from .setting_support import new_case_defaults
                new_case_defaults(self.case,draft,{e.key for e in events if e.scope=='master'})
                from .aligned_lists import follow
                follow(self.case,draft,{(e.scope,e.key) for e in events},given)
        finally:
            unsubscribe()
        if not isinstance(replacement,Case):
            from .value_ranges import check_edits as check_ranges
            check_ranges(draft,[dict(key=e.key,scope=e.scope) for e in events],self.case)
        if isinstance(replacement,Case):
            draft=input_folder.carry(self.case,replacement)
        if saved_state(draft)==saved_state(self.case):
            return                      # nothing changed: Undo and Redo keep their steps
        self.undo_stack = (self.undo_stack + [self.case])[-self.history_limit:]
        self.redo_stack.clear()
        self.case = draft
        self.changed(action, events)

    def inlet_formulas(self):
        from .inlet import describe
        return describe(self.case)

    def inlet_preview(self,rows,x=0,y=0,z=0,t=0,dimension=2):
        from .inlet import preview
        return preview(self.case,rows,x,y,z,t,dimension)

    def inlet_apply(self,rows,dimension=None):
        from .inlet import updated
        self.edit('inlet formulas',lambda case:updated(case,rows,dimension))
        return self.inlet_formulas()

    def thermal_formulas(self):
        from .thermal import describe
        return describe(self.case)

    def thermal_preview(self,rows,x=0,y=0,z=0,t=0):
        from .thermal import sample
        return sample(self.case,rows,x,y,z,t)

    def thermal_apply(self,rows):
        from .thermal import updated
        self.edit('thermal formulas',lambda case:updated(case,rows))
        return self.thermal_formulas()

    def apply_plan(self,steps,check=False):
        if not isinstance(check,bool):
            raise ValueError('check takes true or false.')
        if check:
            from .plan_check import check_plan
            return check_plan(self,steps)
        check_steps(steps)
        def change(draft):
            i=0
            while i<len(steps):
                count=design_plan.run_length(steps,i)
                if count>=design_plan.FEWEST and add_variables(draft,steps[i:i+count]):
                    i+=count
                    continue
                i+=1
                try:
                    apply_step(draft,steps[i-1])
                except Exception as exc:
                    text=clearer(exc) if len(steps)==1 else f'Step {i} failed. {clearer(exc)}'
                    raise ValueError(text) from exc
            check_one_condition(self.case,draft)
        self.edit('plan',change)
        return len(steps)

    def history_capacity(self, limit=None):
        if limit is not None:
            if type(limit) is not int or not 1 <= limit <= 1024:
                raise ValueError('Set an integer history limit from 1 to 1024.')
            if limit < len(self.undo_stack) + len(self.redo_stack):
                raise ValueError('The history holds more changes than this limit. Choose a higher limit.')
            self.history_limit = limit
        return dict(limit=self.history_limit, undo=len(self.undo_stack), redo=len(self.redo_stack))

    def history(self, redo=False):
        src, dst = self.undo_stack, self.redo_stack
        if redo:
            src, dst = dst, src
        if not src:
            raise ValueError('No more changes')
        dst.append(self.case)
        self.case = src.pop()
        self.changed('redo' if redo else 'undo')

    def options(self, key, scope='master'):
        item=self.case.get(key,scope)
        value=item.value
        spec=self.schema.get(key)
        if spec.type=='enum' and item.is_set and value is None:
            choices=offered_values(spec,self.case,scope,current=[],definitions=self.nav.definitions)
            if item.raw and item.raw not in choices:
                choices.append(item.raw)
        else:
            rows=value if isinstance(value,(tuple,list)) else (value,)
            current=[] if displayed_scheme(key,value)!=value else None
            if any(is_dataclass(row) for row in rows):
                current=[row.kind for row in rows if hasattr(row,'kind')]
            if key=='MARKER_WALL_FUNCTIONS':
                from .wall_functions import choices as wall_choices
                return wall_choices(self,scope,current or ())
            choices=offered_values(spec,self.case,scope,current=current,definitions=self.nav.definitions)
        from .operating import unavailable
        blocked=unavailable(self.case,scope,key)
        if blocked:
            held=value if isinstance(value,(tuple,list)) else (value,)
            held=[getattr(v,'kind',v) for v in held] if item.is_set else []
            return [v for v in choices if v not in blocked or v in held]
        return choices

    def components(self,key,scope='master',rows=None):
        from .component_api import inspect
        result = inspect(self,key,scope,rows)
        if rows is not None:
            from .species import EDIT_KEYS, check_edits
            if key in EDIT_KEYS and result.get('preview') and not result.get('unset'):
                draft = deepcopy(self.case, {id(self.case.table): self.case.table})
                self.write_field(draft,key,result['preview'],scope,True)
                check_edits(draft,[dict(key=key,scope=scope)])
            from .value_ranges import KEYS as RANGE_KEYS, check_edits as check_ranges
            if key in RANGE_KEYS and result.get('preview') and not result.get('unset'):
                draft = deepcopy(self.case, {id(self.case.table): self.case.table})
                self.write_field(draft,key,result['preview'],scope,True)
                check_ranges(draft,[dict(key=key,scope=scope)],self.case)
        return plain(result)

    def field(self,key,scope='master'):
        v = self.case.get(key,scope)
        result=dict(**asdict(v), applicable=key in self.active[scope],
                    options=self.options(key,scope))
        effective=displayed_scheme(key,v.value)
        from .setting_support import why
        reason=why(self.case,scope,key)
        if reason:
            result['reason']=reason
        if self.schema.get(key).type=='enum':
            from .selection import selection
            result['selection']=state=selection(self,key,scope,v)
            if state['effective']:
                effective=state['effective']
        if effective!=v.value:
            result['effective_value']=effective
        return plain(result)

    @staticmethod
    def write_field(case,key,value,scope='master',raw=False):
        if key.upper()=='CONFIG_LIST':
            raise ValueError('Use zones.add or zones.remove to edit the package')
        before=case.get(key,scope).raw if case.is_set(key,scope) else None
        if raw:
            held=case.get(key,scope).value
            case.set_raw(key,value,scope)
            decoded=case.get(key,scope)
            issues=errors(decoded.diagnostics)
            if issues or decoded.read_only:
                error = ValueError(issues[0].message if issues else 'Read-only field')
                error.diagnostics = issues
                error.key, error.scope = key, scope
                raise error
            from .value_ranges import check_numbers,check_whole
            check_whole(case,key,scope)
            if check_numbers(case,key,scope,held):
                return
            value=decoded.value
        elif key.upper()=='CUSTOM_OBJFUNC':
            repair_objective_comment(case,scope,value)
        try:
            case.set(key,field_value(case,key,value),scope)
        except Exception as exc:
            if (key.upper().startswith('MARKER_') and isinstance(value,(list,tuple))
                    and ('expected MarkerRecord' in str(exc) or any(isinstance(v,(list,tuple)) for v in value))):
                raise ValueError(takes_rows(key.upper())) from exc
            raise
        # SU2 skips parentheses (CConfig::TokenizeString). A one-value list keeps the plain form of the file.
        after=case.get(key,scope).raw or ''
        if before and before.strip() and '(' not in before and after.startswith('(') and after.endswith(')'):
            plain_text=after[1:-1].strip()
            if plain_text and not any(c in plain_text for c in '(),;{} \t'):
                case.set_raw(key,plain_text,scope)

    def apply_fields(self,fields):
        return self.apply_checked_fields(fields,None)

    def apply_checked_fields(self,fields,check):
        if not isinstance(fields,list) or not fields:
            raise ValueError('Provide one or more field edits')
        def change(case):
            view=copy(self)
            view.case=case
            for row in fields:
                if not isinstance(row,dict) or not isinstance(row.get('key'),str):
                    raise ValueError('Every field edit needs a key.')
                try:
                    if row.get('unset') is True:
                        case.unset(row['key'],row.get('scope','master'))
                    elif 'rows' in row:
                        if set(row)-{'scope','key','rows'} or row['rows'] is None:
                            raise ValueError('Supply only scope, key and component rows.')
                        scope=row.get('scope','master')
                        key=row['key']
                        from .component_api import inspect
                        result=inspect(view,key,scope,row['rows'],syntax_only=True)
                        if result.get('unset'):
                            case.unset(key,scope)
                        else:
                            self.write_field(case,key,result['preview'],scope,True)
                    else:
                        self.write_field(case,**row)
                except Exception as exc:
                    error = ValueError(f"{row.get('key','field')} / {exc}")
                    error.key, error.scope = row.get('key'), row.get('scope', 'master')
                    raise error from exc
            for scope in dict.fromkeys(row.get('scope','master') for row in fields
                                       if row['key'].upper()=='MARKER_INLET_TURBULENT' and 'rows' in row):
                from .list_fields import check_turbulence
                records=case.get('MARKER_INLET_TURBULENT',scope).value or ()
                check_turbulence(case,scope,(len(record.values) for record in records))
            for scope in dict.fromkeys(row.get('scope','master') for row in fields
                                       if row['key'].upper()=='MARKER_WALL_FUNCTIONS' and 'rows' in row):
                from .wall_functions import check_methods
                records=case.get('MARKER_WALL_FUNCTIONS',scope).value or ()
                check_methods(view,scope,(record.kind for record in records))
            from .species import check_edits as check_species
            check_species(case,fields)
            if any(str(row['key']).upper().startswith('MARKER_') and not row.get('raw') for row in fields):
                check_one_condition(self.case,case)
            if check:
                check(case)
            elif any(row.get('key')=='CUSTOM_OUTPUTS' and 'rows' in row for row in fields):
                from .output_targets import check_edits
                check_edits(case,fields,None,None)
        self.edit('apply fields',change,{(row.get('scope') or 'master',row['key'].upper()) for row in fields
                                         if isinstance(row,dict) and isinstance(row.get('key'),str)})
        return len(fields)

    def set_field(self,key,value,scope='master',raw=False):
        def change(case):
            from .species import check_edits
            self.write_field(case,key,value,scope,raw)
            check_edits(case,[dict(key=key,scope=scope,raw=raw)])
            if key.upper().startswith('MARKER_') and not raw:      # text of the file stays free, the run check tells
                check_one_condition(self.case,case)
        self.edit('set '+key,change)
        return self.field(key,scope)

    def unset(self,key,scope='master'):
        if key.upper()=='CONFIG_LIST':
            raise ValueError('Remove zones individually')
        self.edit('unset '+key,lambda c:c.unset(key,scope))

    def unknown_keys(self):
        """(scope, key) of every line that SU2 8.6.0 does not know, such as EXT_ITER of an older version."""
        return [(scope,key) for scope in self.case.scopes() for key in self.case.keys(scope) if not self.case.table.has(key)]

    def remove_unknown(self):
        found=self.unknown_keys()
        self.edit('remove unknown keys',lambda case:[case.unset(key,scope) for scope,key in found] and None)

    def stopping_lines(self):
        """(scope, line, text, why) of every line that stops SU2 while it reads the configuration."""
        found=[]
        for scope in self.case.scopes():
            for block,line,why in _stopping(self.case.document(scope)):
                found.append((scope,line,block.plines[0].content.strip()[:60],why))
        return found

    def comment_out_stopping(self):
        """Turn those lines into comments. Nothing is deleted, and the first entry of a setting stays."""
        def change(case):
            for scope in case.scopes():
                section=case._scope(scope)
                document=section.document
                bad={id(block) for block,_,_ in _stopping(document)}
                if not bad:
                    continue
                text=''.join(''.join('% '+line.content.rstrip(' \t\\')+line.term for line in block.plines)
                             if id(block) in bad else block.text() for block in document._blocks)
                made=CfgDocument.from_bytes((BOM_UTF8 if document.has_bom else b'')+text.encode('utf-8','surrogateescape'),
                                            scope=scope)
                made.path=document.path
                section.document=made
                section.generated=False
        self.edit('comment out lines the solver stops on',change)

    def remove_marks(self):
        def change(case):
            for scope in marked_files(case):
                section=case._scope(scope)
                path=section.document.path
                section.document=CfgDocument.from_bytes(section.document.to_bytes().removeprefix(BOM_UTF8),scope=scope)
                section.document.path=path
                section.generated=False
        self.edit('remove byte-order mark',change)

    def zones(self):
        return {s:self.case.zone_filename(s) for s in self.case.zone_scopes()}

    def add_zone(self,filename):
        self.edit('zone add',lambda c:link_zone(c,filename))
        return self.zones()

    def remove_zone(self,scope,confirm=False):
        if confirm is not True:
            raise ValueError('Confirm removal of this zone from the case')
        self.edit('zone remove',lambda c:c.remove_zone(scope))
        return self.zones()

    def design_series(self,side,kind,values,markers=(),scale=1.0,value=None,scope='master'):
        from .design_series import series
        return series(self,side,kind,values,markers,scale,value,scope)

    def mesh_ffd_boxes(self,scope='master'):
        from .ffd_boxes import mesh_boxes
        return mesh_boxes(self.case,scope)

    def design_import(self,text,scope='master'):
        from .design_series import from_text
        return from_text(text,scope)

    def design_targets(self,kind,side='optimizer',scope='master'):
        from .design_targets import schema
        return schema(self,kind,side,scope)

    def design_variables(self,side,kind=None,params=None,scope='master'):
        from .design_variables import limited
        return limited(self.case,side,kind,params,scope)

    def objects(self,kind,scope='master'):
        return [plain(dict(id=o.id,fields=o.fields())) for o in reading(self.case).objects(kind,scope)]

    def object_edit(self,kind,fields=None,index=None,scope='master',remove=False):
        def change(c):
            given=box_fields(c,kind,scope,fields,index is None and not remove)
            if not remove:
                give_params(c,kind,scope,given,index)
                given=fill_peers(c,kind,scope,given,index)
            if index is None and not remove:
                c.add(kind,scope,**given)
                return
            objects=c.objects(kind,scope)
            if type(index) is not int or not 0 <= index < len(objects):
                raise ValueError(f'Choose an existing {kind} row by its zero-based integer index.')
            obj=objects[index]
            if remove:
                c.remove(obj)
            else:
                update_object(kind, obj, given)
        def checked(c):
            change(c)
            if kind=='Boundary' and fields and 'inlet_species' in fields:
                from .species import check_edits
                check_edits(c,[dict(key='MARKER_INLET_SPECIES',scope=scope)])
        self.edit(kind,checked)
        records=self.objects(kind,scope)
        if kind=='FFDBox' and index is None and not remove and len((fields or {}).get('coords') or ())==25:
            records[-1]['note']='The solver reads 24 coordinates of a box. The 25th number was not used.'
        return records

    def preview(self,scope='master'):
        return self.case.to_bytes(scope).decode('utf8',errors='replace')

    def validate_case(self):
        from .axisymmetric import euler_notice
        from .viscosity_diagnostics import scoped_diagnostics
        from .species_inlets import missing_composition
        from .species import input_issues, transport_notice
        issues = plain(scoped_diagnostics(self.case))
        for scope in self.case.zone_scopes() or ['master']:
            issues.extend(plain(i) for i in input_issues(self.case,scope))
            from .value_ranges import issues as range_issues
            issues.extend(range_issues(self.case,scope))
            warning=transport_notice(self.case,scope)
            if warning:
                issues.append(plain(warning))
            issue=missing_composition(self.case,scope)
            if issue:
                issues.append(plain(issue))
            notice=euler_notice(self.case,scope)
            if notice:
                issues.append(dict(severity='warning', code='axisymmetric_euler_runtime',
                                   message=notice, key='AXISYMMETRIC', line=None, scope=scope))
        from .setting_support import issues as support_issues
        found=support_issues(self.case)
        # The specific reason replaces the general note of the generator.
        told={(i['scope'],i['key']) for i in found}
        told|={('master',key) for _,key in told}
        # A setting that is offered here acts, so the general note would contradict the window.
        issues=[i for i in issues if i['code']!='key_inapplicable' or not
                ((i['scope'],i['key']) in told or i['key'] in self.active.get(i['scope'],()))]+found
        if self._uniform_thermal_load():
            issues = [issue for issue in issues if not (
                issue['key'] == 'FREESTREAM_TEMPERATURE' and issue['scope'] == 'master'
                and issue['code'] == 'key_inapplicable' and issue['severity'] == 'warning')]
        return issues

    def check_case(self,refused=None):
        """validate_case, and the errors for which only the run check refuses the case."""
        from .setup_check import refusals
        issues=self.validate_case()
        told=[(i['scope'],i['message']) for i in issues]
        return issues+[row for row in (refusals(self) if refused is None else refused)
                       if not any(text in row['message'] and row['scope'] in (None,scope) for scope,text in told)]

    def save(self,path,confirm=False,remove_mark=False):
        """config.save, which the desktop APIs do not offer. remove_mark=True takes away the UTF-8 byte-order mark that
        SU2 stops on."""
        files=package_files(self.case,path)
        if len({str(p.resolve()).casefold() for p in files.values()})!=len(files):
            raise ValueError('Master and zone files need distinct filenames')
        for dest in files.values():
            if not dest.resolve().is_relative_to(Path(path).resolve().parent):
                raise ValueError('Zone output would leave the case directory')
            if dest.exists() and confirm is not True:
                raise FileExistsError(dest)
        marked=marked_files(self.case)
        if marked:
            if remove_mark is not True:
                raise ValueError('The solver stops on the UTF-8 byte-order mark at the start of '+', '.join(marked.values())+
                                 '. Save with remove_mark=true to remove it.')
            self.remove_marks()
        before=copy(self.case)          # write() moves the case to the new path
        held={dest:dest.read_bytes() if dest.exists() else None for dest in files.values()}
        try:
            result=self.case.write(path)
        except OSError as exc:
            lost=restore(held)                  # master and zones belong together
            if lost:
                raise OSError(f'{exc}\nThese files could not be put back: '+', '.join(lost)) from exc
            raise
        self.case=input_folder.carry(before,Case.read(result))
        self.undo_stack=[self._moved(case,path) for case in self.undo_stack]
        self.redo_stack=[self._moved(case,path) for case in self.redo_stack]
        self.changed('save')
        return str(result)


    def _moved(self,case,path):
        """A step of Undo or Redo after a save: it lives at the saved files and differs from them."""
        moved=deepcopy(case,{id(case.table):case.table})
        moved._written_to(package_files(moved,path))
        moved._user_changed=True
        return input_folder.carry(case,moved)

    def put(self,kind,fields,index=None,scope='master'):
        return self.object_edit(kind,fields,index,scope)

    def delete(self,kind,index,scope='master',confirm=False):
        if confirm is not True:
            raise ValueError('Confirm deletion')
        return self.object_edit(kind,index=index,scope=scope,remove=True)

    def liquid_preview(self,material,pressure,minimum,maximum,scope='master'):
        return liquid_properties.preview(self,material,pressure,minimum,maximum,scope)

    def apply_liquid(self,material,pressure,minimum,maximum,tolerance,scope='master',confirm=False):
        return liquid_properties.apply(self,material,pressure,minimum,maximum,tolerance,scope,confirm)

    def liquid_review(self,scope='master'):
        if scope not in self.case.scopes():
            raise ValueError('Choose an existing configuration scope.')
        review,note=liquid_properties.saved(self.case,scope)
        return dict(scope=scope,review=review,note=note,applicable=liquid_properties.compatible(self.case,scope))

    def transport_review(self,model,scope='master'):
        from .transport_review import saved
        if not isinstance(model,str) or model not in transport.MODELS:
            raise ValueError('Choose a supported transport model.')
        if scope not in self.case.scopes():
            raise ValueError('Choose an existing configuration scope.')
        review,note=saved(self.case,scope,model)
        return dict(model=model,scope=scope,review=review,note=note,
                    applicable=transport.applicable(self,scope,model))

    def apply_transport(self,material,phase,pressure,model,minimum,maximum,tolerance,stored=False,scope='master',confirm=False):
        return transport.apply(self,material,phase,pressure,model,minimum,maximum,tolerance,stored,scope,confirm)

    def apply_solid(self,material,temperature=None,scope='master',confirm=False):
        return solid_materials.apply(self,material,temperature,scope,confirm)

    def apply_material(self,material,minimum,maximum,tolerance,scope='master',confirm=False):
        return materials.apply(self,material,minimum,maximum,tolerance,scope,confirm)

    def preflight(self,mode='check',ranks=1,gradient=None,optimizer='SLSQP',extras=None,launch=None):
        from .staging import prepare
        return prepare(self,mode,ranks,gradient,optimizer,extras,launch)[0]

    def export_package(self,path,root,mode='check',ranks=1,gradient=None,optimizer='SLSQP',extras=None,launch=None,
                       project=None,start_from=None):
        from .staging import export
        return export(self,path,root,mode=mode,ranks=ranks,gradient=gradient,optimizer=optimizer,extras=extras,launch=launch,
                      project=project,start_from=start_from)

    def reorder(self,kind,name,order,scope='master'):
        def change(c):
            box_fields(c,kind,scope)
            c.reorder(kind,scope,name,order)
        self.edit('order '+kind,change)

    def open(self,path,confirm=False):
        if self.case.modified and confirm is not True:
            raise ValueError('Unsaved changes')
        with open(path,'rb') as stream:
            check_encoding(stream.read(400),Path(path).name)
        case=Case.read(path)
        for scope in case.zone_scopes():
            if not case.zone_missing(scope):
                check_encoding(case.to_bytes(scope),case.zone_filename(scope))
        self.replace(case)
        return str(path)

    def execute(self,op,**params):
        fn=self.ops[op]
        signature(fn).bind(**params)
        return fn(**params)

    def dispatch(self,op,**params):
        try:
            value=self.execute(op,**params)
            return dict(done=True,value=value,diagnostics=[])
        except Exception as exc:
            from .command_feedback import diagnostics
            issues=getattr(exc,'diagnostics',None)
            if not issues and op=='config.save':
                issues=self.validate_case()
            return dict(done=False,value=None,error=str(exc),
                        diagnostics=plain(issues or diagnostics(exc,params)))

    def catalogue(self):
        from .component_api import binding
        fields = {}
        for key in self.schema:
            fields[key] = plain(dict(
                **asdict(self.schema.get(key)), widget=self.nav.widget(key),
                item=asdict(self.nav.item(key)),
                navigation=[n.id for n in self.nav.locate(key) if hasattr(n, 'id')],
                binding=binding(self.case.table.get(key)),
            ))
        tools = {op:{key:{'required':p.default is p.empty,
                          'default':None if p.default is p.empty else p.default}
                     for key,p in signature(fn).parameters.items()} for op,fn in self.ops.items()}
        return dict(version=1,su2_version=self.schema.su2_version,fields=fields,operations=tools,objects=list(TYPE_MODULES),
                    pages=[p.id for section in self.nav.sections for p in section.pages])
