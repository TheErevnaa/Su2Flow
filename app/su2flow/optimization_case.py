"""Which kind of optimization a case holds. The outline, the pages, the console and the interface use this.

Only entries written in the configuration count, not the defaults of SU2. Values that equal the example in the
SU2 8.6.0 template count as not set, because many cases start as a copy of that file.
"""
import re
from dataclasses import dataclass

# The example entries of config_template.cfg (SU2 8.6.0). The file is not in the packages.
# tests/test_optimization_case.py compares them with the file.
EXAMPLE_OBJECTIVE = 'DRAG'
EXAMPLE_VARIABLES = '; '.join(f'( 1, 1.0 | airfoil | {side}, {step / 20:.2f} )'
                              for side, steps in ((0, range(1, 20)), (1, range(1, 20))) for step in steps)
EXAMPLE_FFD = ('(MAIN_BOX, 0.5, 0.25, -0.25, 1.5, 0.25, -0.25, 1.5, 0.75, -0.25, 0.5, 0.75, -0.25, '
               '0.5, 0.25, 0.25, 1.5, 0.25, 0.25, 1.5, 0.75, 0.25, 0.5, 0.75, 0.25)')

TEXT = {'shape': 'Shape optimization', 'topology': 'Topology optimization',
        'discrete_adjoint': 'Discrete adjoint', 'continuous_adjoint': 'Continuous adjoint', 'ffd': 'FFD box'}
DOT = ' \u00b7 '


@dataclass(frozen=True)
class Kind:
    """kinds: any of 'shape', 'topology', 'discrete_adjoint', 'continuous_adjoint', or only 'ffd'."""
    kinds: tuple = ()
    text: str = ''          # 'Shape optimization \u00b7 Discrete adjoint'
    summary: str = ''       # the text, objectives, number of design variables, for the first line of each page

    @property
    def marked(self):
        """True for a highlighted heading. A case with only an FFD box is named in grey."""
        return bool(self.kinds) and self.kinds != ('ffd',)


def plain(value):
    """A value without spaces, line continuations and case, for a comparison."""
    return re.sub(r'[\s\\]+', '', value).upper()


_EXAMPLES = {plain(value) for value in (EXAMPLE_VARIABLES, EXAMPLE_FFD)}


def _written(case, key):
    """The values of a key in the master and in every zone file that has it. Empty and NONE are left out."""
    found = []
    for scope in case.scopes():
        if scope != 'master' and case.zone_missing(scope):
            continue
        document = case.document(scope)
        if document.has(key):
            value = document.get_raw(key)
            if plain(value) not in ('', 'NONE', '(NONE)'):
                found.append(value)
    return found


def _objectives(values):
    names = []
    for value in values:
        for part in value.split(';'):
            name = re.search(r'[A-Za-z_]\w*', part)
            if name and name[0].upper() not in names:
                names.append(name[0].upper())
    return names


def of(session):
    """The Kind of an open document (model.Session) or None.

    session.latest_run_mode is set by optimization_mark. A case whose latest run was an optimization is marked even
    when its design variables are the example, as long as design variables are written."""
    case = getattr(session, 'case', None)
    if case is None:
        return Kind()
    variables, objectives = _written(case, 'DEFINITION_DV'), _written(case, 'OPT_OBJECTIVE')
    own = [value for value in variables if plain(value) not in _EXAMPLES]
    ran = getattr(session, 'latest_run_mode', None) == 'optimization'
    kinds = []
    if own and objectives or variables and ran:
        kinds.append('shape')
    if any(plain(value) == 'YES' for value in _written(case, 'TOPOLOGY_OPTIMIZATION')):
        kinds.append('topology')
    problems = {plain(value) for value in _written(case, 'MATH_PROBLEM')}
    kinds += [name for name in ('discrete_adjoint', 'continuous_adjoint') if name.upper() in problems]
    if not kinds:
        if any(plain(value) not in _EXAMPLES for value in _written(case, 'FFD_DEFINITION')):
            return Kind(('ffd',), TEXT['ffd'], TEXT['ffd'])
        return Kind()
    line = [TEXT[kinds[0]]]
    names = _objectives(objectives if 'shape' in kinds else _written(case, 'OBJECTIVE_FUNCTION'))
    if names:
        from .target_names import target
        line.append(', '.join(map(target,names)))
    if 'shape' in kinds:
        count = sum(1 for value in variables for part in value.split(';') if plain(part))
        line.append(f'{count} design variable' + ('' if count == 1 else 's'))
    line += [TEXT[kind].lower() for kind in kinds[1:]]
    return Kind(tuple(kinds), DOT.join(TEXT[kind] for kind in kinds), DOT.join(line))
