"""Inspect the same input labels and encoders as the desktop without editing the case."""
from .numeric_fields import NumericDraft,caption,components
from .list_fields import ListDraft,columns,supported


DESIGN_RECORDS={
    'FFD_DEFINITION':'FFDBox','FFD_DEGREE':'FFDBox',
    'DV_PARAM':'DesignVariable','DEFINITION_DV':'DesignVariable',
    'OPT_OBJECTIVE':'Objective','OPT_CONSTRAINT':'Constraint',
}


def binding(spec):
    """Advertise the structured editing route without opening a GUI or a case."""
    key = spec.name
    if key == 'CONFIG_LIST':
        return dict(editor='zones', read='zones.list', write='zones.add',
                    remove='zones.remove', payload='filename')
    if key in DESIGN_RECORDS:
        route = dict(editor='record', kind=DESIGN_RECORDS[key], read='objects.list',
                     write='objects.put', remove='objects.delete', payload='fields')
        if key in ('DV_PARAM', 'DEFINITION_DV', 'OPT_OBJECTIVE'):
            route['side'] = 'solver' if key == 'DV_PARAM' else 'optimizer'
        return route
    if spec.codec == 'numeric_list' or supported(spec):
        return dict(editor='numeric' if spec.codec == 'numeric_list' else 'list',
                    read='fields.components', write='fields.apply',
                    remove='fields.unset', payload='fields[].rows')
    return dict(editor='field', read='fields.get', write='fields.set',
                remove='fields.unset', payload='value')


def inspect(session,key,scope='master',rows=None,*,syntax_only=False):
    case=session.case
    field=case.get(key,scope)
    spec=case.table.get(key)
    result=dict(key=key,scope=scope,applicable=key in session.active[scope],
                read_only=field.read_only or key=='CONFIG_LIST',codec=spec.codec)
    if key in ('CUSTOM_OUTPUTS','CUSTOM_OBJFUNC'):
        from .expressions import FUNCTIONS, LIMIT
        result.update(functions=FUNCTIONS.copy(),max_expression_nodes=LIMIT)
    if rows is not None:
        if result['read_only'] or key in DESIGN_RECORDS:
            raise ValueError('Use the corresponding zone or record operation.')
        if not isinstance(rows,list) or any(not isinstance(row,list) for row in rows):
            raise ValueError('Supply a list of rows.')
        if any(type(value) not in (int,float,str) for row in rows for value in row):
            raise ValueError('Supply only text or numeric components.')
        rows=tuple(tuple(str(value) for value in row) for row in rows)
    raw=field.raw if field.is_set else ''
    if key in DESIGN_RECORDS:
        return dict(result,editor='record',kind=DESIGN_RECORDS[key],operation='objects.list')
    if spec.codec=='numeric_list':
        if rows is not None and len(rows)!=1:
            raise ValueError('Supply one row of numeric components.')
        item=session.nav.item(key)
        draft=NumericDraft(components(raw) if rows is None else rows[0])
        count=max(len(draft.entries),spec.arity or len(item.parts or ()) or 1)
        result.update(editor='numeric',rows=[list(draft.entries)],arity=spec.arity,
                      components=[caption(session,key,scope,i) for i in range(count)])
    elif supported(spec):
        draft=ListDraft.read(spec,raw) if rows is None else ListDraft(rows)
        if key == 'USER_SOURCE_NAMES':
            from .list_fields import source_pairs
            draft = ListDraft(source_pairs(draft.rows))
        result.update(editor='zones' if key=='CONFIG_LIST' else 'list',rows=list(draft.rows),
                      components=[[dict(label=label,type=kind,options=list(options))
                                   for label,kind,options in columns(session,key,scope,i,row)]
                                  for i,row in enumerate(draft.rows or [()])])
    else:
        if rows is not None:
            raise ValueError('Use fields.set for individual values.')
        return dict(result,editor='field',operation='fields.get')
    from .output_choices import OUTPUT_KEYS, overlaps, suggestions
    if key in OUTPUT_KEYS:
        result['suggestions']=suggestions(case,scope,key)
        if key!='VOLUME_OUTPUT':
            result['warnings']=overlaps(key,(r[0] for r in draft.rows if r),result['suggestions'])
    if key=='CUSTOM_OUTPUTS':
        from .custom_outputs import preview
        from .output_symbols import contexts
        result['profiles']=[] if syntax_only else contexts(case,scope)
        if rows is not None:
            result['preview'],result['warnings']=preview(spec,draft.rows,profiles=result['profiles'])
            result['unset']=not rows
    elif rows is not None and key in ('MARKER_INLET_TURBULENT','MARKER_WALL_FUNCTIONS'):
        result['preview']=draft.serialize(session,key,scope,defer_context=syntax_only)
    elif rows is not None:
        result['preview']=draft.serialize(session,key,scope)
    if key=='MARKER_WALL_FUNCTIONS' and rows is None:
        from .wall_functions import reason
        for row,parts in zip(draft.rows,result['components']):
            if row[1] not in parts[1]['options']:
                parts[1].update(retained=row[1],reason=reason(case,scope,row[1]))
    if key in ('MARKER_GILES','MARKER_RIEMANN'):
        from .boundary_support import types
        refused=types(case,scope,key)
        for row,parts in zip(draft.rows,result['components']):
            if row[1] in refused:
                parts[1].update(retained=row[1],reason=refused[row[1]])
    from .setting_support import why
    if why(case,scope,key):
        result['reason']=why(case,scope,key)
    return result

