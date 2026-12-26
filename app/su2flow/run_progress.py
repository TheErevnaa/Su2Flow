"""Read observed SU2 console positions without estimating convergence."""
import re

_BANNERS = {
    'Computational Fluid Dynamics': 'CFD',
    'Geometry Definition': 'Geometry',
    'Mesh Deformation': 'Deformation',
}
_ITERATIONS = {'Inner_Iter', 'Outer_Iter', 'Time_Iter'}


class Progress:
    def __init__(self, kind=None):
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

