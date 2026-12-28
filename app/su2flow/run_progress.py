"""Read observed SU2 console positions without estimating convergence."""
import re
import time
from collections import deque

_BANNERS = {
    'Computational Fluid Dynamics': 'CFD',
    'Geometry Definition': 'Geometry',
    'Mesh Deformation': 'Deformation',
}
_ITERATIONS = {'Inner_Iter', 'Outer_Iter', 'Time_Iter'}
SPEED_OVER = 30     # iterations


def speed_counter(case):
    """(column that counts the run, its number of iterations or None) of one direct or adjoint run."""
    scopes = getattr(case, 'zone_scopes', tuple)()
    if case.get('TIME_DOMAIN').value:
        column, names = 'Time_Iter', ('TIME_ITER',)
    elif scopes or case.get('MULTIZONE').value:
        column, names = 'Outer_Iter', ('OUTER_ITER',)
    else:
        column, names = 'Inner_Iter', ('ITER', 'INNER_ITER')     # CConfig.cpp 4652-4658
    is_set = getattr(case, 'is_set', lambda name: False)
    name = next((name for name in names if is_set(name)), None)
    value = case.get(name).value if name else None
    return column, value if isinstance(value, int) and value > 0 else None


class Progress:
    def __init__(self, kind=None, counter='Inner_Iter', target=None):
        self.counter, self.target = counter, target     # see speed_counter
        self.kind = kind            # flow, heat or structure: what the one SU2 solver works on
        self.restart = None         # (name, iteration) of the last restart file that SU2 reported
        self.design = None
        self.variables = None
        self.stage = None
        self._reset()

    def _reset(self):
        self.variable = None
        self.iterations = {}
        self.columns = ()
        self.residual = None
        self.samples = deque()     # (clock, count) for the speed

    def _sample(self):
        count = self.iterations.get(self.counter)
        if count is None:
            return
        if self.samples and count < self.samples[-1][1]:
            self.samples.clear()
        if not self.samples or count > self.samples[-1][1]:
            self.samples.append((time.monotonic(), count))
            while len(self.samples) > 2 and count - self.samples[1][1] >= SPEED_OVER:
                self.samples.popleft()

    def speed(self):
        """Iterations per second over about the last 30, or None while there is too little to judge."""
        if len(self.samples) < 2:
            return None
        (start, first), (end, last) = self.samples[0], self.samples[-1]
        if last - first < (2 if self.counter == 'Time_Iter' else 5) or end - start < .5:
            return None
        return (last - first) / (end - start)

    def seconds_left(self):
        speed = self.speed()
        if speed is None or self.target is None:
            return None
        return max(0, self.target - self.samples[-1][1] - 1) / speed

    def feed(self, lines):
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            if match := re.fullmatch(r'Number of design variables:\s*(\d{1,9})(?:\s*\(.*\))?', line):
                self.variables = int(match[1])
            elif match := re.fullmatch(r'(?:\./)?DESIGNS/(DSN_\d+)/?', line):
                if self.design != match[1]:
                    self.design = match[1]
                    self.stage = None
                    self._reset()
            elif match := re.search(r'Suite \(([^()]+) Code\)', line):
                self.stage = _BANNERS.get(match[1])
                self._reset()
            elif line.startswith('Discrete Adjoint equations') or re.match(
                    r'Continuous .*?adjoint equations',line,re.I):
                self.stage = line.split()[0] + ' adjoint'
                self._reset()
            elif 'Start gradient evaluation using sensitivity information' in line:
                self.stage = 'Gradient projection'
                self._reset()
            elif match := re.fullmatch(r'Design variable(?: \([A-Z0-9_]+\))? number (\d{1,9})\.', line):
                self.variable = int(match[1])
                if self.stage == 'Geometry':
                    self.stage = 'Geometry gradients'
            elif line.startswith('|') and line.endswith('|'):
                cells = [cell.strip() for cell in line[1:-1].split('|')]
                if cells[0] in _ITERATIONS:
                    self.columns = tuple(cells)
                elif self.columns and len(cells) == len(self.columns):
                    values = {key: cell for key, cell in zip(self.columns, cells) if key in _ITERATIONS}
                    if all(re.fullmatch(r'\d{1,12}', v) for v in values.values()):
                        self.iterations = {key: int(v) for key, v in values.items()}
                        self.residual = next(((key, cell) for key, cell in zip(self.columns, cells)
                                              if key.lower().startswith(('rms[', 'bgs['))), None)
                    else:
                        self.columns = ()
                elif len(cells) == 2 and 'restart' in cells[0].lower() and cells[1].endswith(('.dat', '.csv')):
                    number = self.iterations.get('Time_Iter', self.iterations.get('Inner_Iter'))
                    self.restart = (cells[1], number)
        self._sample()

    def snapshot(self):
        return dict(design=self.design, stage=self.stage, iterations=dict(self.iterations),
                    variable=self.variable, variable_count=self.variables)

    def row(self):
        position = [f"{key.replace('_Iter','')} {v}" for key,v in self.iterations.items()]
        if self.variable is not None:
            position.append(f'Variable ID {self.variable}')
            if self.variables:
                position.append(f'{self.variables} total')
        stage = (self.kind or self.stage) if self.stage == 'CFD' else self.stage
        return ('Last report', ' · '.join(filter(None, (self.design,stage))) or '—',
                ' · '.join(position) or '—')

