"""Many design variables of a plan written in one go.

The generator writes the complete DV_KIND, DV_PARAM and DV_VALUE lists for every variable it adds, so the time grows
with the square of their number (576 variables took 23 s). Here every variable goes through the same checks of the
generator, one by one in an empty case, and the lists are written once. Whatever the generator would refuse, or
anything unexpected, answers False and leaves the case untouched: the steps then run one by one with their own message.
"""
from copy import deepcopy

FEWEST = 8


def run_length(steps, start):
    """How many steps from ``start`` add a design variable of one side to one scope."""
    def kind(step):
        if step.get('do') != 'add' or step.get('type') != 'DesignVariable':
            return None
        side = (step.get('fields') or {}).get('side')
        return (side, step.get('scope') or 'master') if side in ('solver', 'optimizer') else None

    first, count = kind(steps[start]), 0
    while first and start + count < len(steps) and kind(steps[start + count]) == first:
        count += 1
    return count


def _solver(design, kind, case, empty, scope, rows):
    new = dict(kind._solver_plan(case, scope, None, rows[0], adding=True))
    kinds, params, markers = list(new['DV_KIND']), list(new['DV_PARAM']), new['DV_MARKER']
    values = None if new['DV_VALUE'] is None else list(new['DV_VALUE'])
    for row in rows[1:]:
        one = kind._solver_plan(empty, 'master', None, row, adding=True)
        if (one['DV_VALUE'] is None) != (values is None):
            raise ValueError('some variables have no value')
        kinds += one['DV_KIND']
        params += one['DV_PARAM']
        markers = design._merge(markers, one['DV_MARKER'])
        if values is not None:
            values += one['DV_VALUE']
    new = dict(DV_KIND=tuple(kinds), DV_MARKER=markers, DV_PARAM=tuple(params),
               DV_VALUE=None if values is None else tuple(values))
    design._raise_rule_errors(design._rules.rule_dv_param(design._getter(new), case.table))
    design._raise_rule_errors(design._rules.rule_dv_value_count(design._getter(new), case.table))
    if design.mixed_kind_problem(new['DV_KIND'], new['DV_PARAM']):
        raise ValueError('mixed kinds')
    return lambda target: kind._write_solver(target, scope, new)


def _optimizer(design, kind, case, empty, scope, rows):
    new = kind._optimizer_plan(case, scope, None, rows[0], adding=True)
    for row in rows[1:]:
        new += kind._optimizer_plan(empty, 'master', None, row, adding=True)
    return lambda target: design._put(target, scope, 'DEFINITION_DV', new, design._own(target, scope, 'DEFINITION_DV'))


def add_many(case, scope, rows):
    """Write these variables (the fields of the steps, all of one side) in one go. False when that is not possible."""
    from core.su2model.case import Case
    from core.su2model.objects import design, object_type
    try:
        side = rows[0]['side']
        rows = [{key: value for key, value in row.items() if key != 'side'} for row in rows]
        write = (_solver if side == 'solver' else _optimizer)(
            design, object_type('DesignVariable'), case, Case.new(), scope, rows)
        write(deepcopy(case, {id(case.table): case.table}))         # a refusal must not leave half of the lists
    except Exception:                                               # noqa: BLE001 - one by one names the step
        return False
    write(case)
    return True
