"""Evidence from SU2 8.6.0 console summaries, independent of optimizer status."""
from pathlib import Path
import re


def parse(lines):
    design=None
    active=None
    table=False
    solves=[]
    for number,raw in enumerate(lines,1):
        line=raw.strip()
        if match:=re.fullmatch(r'(?:\./)?DESIGNS/(DSN_\d+)/?',line):
            design=match[1]
            active=None
        elif match:=re.search(r'Suite \(([^()]+) Code\)',line):
            active=None
            table=False
            if match[1]=='Computational Fluid Dynamics':
                active=dict(design=design,stage='Direct',outcome='Unreported',criteria=[],line=number)
                solves.append(active)
        elif active is None:
            continue
        elif line.startswith('Discrete Adjoint equations'):
            active['stage']='Discrete adjoint'
        elif re.match(r'Continuous .*?adjoint equations',line,re.I):
            active['stage']='Continuous adjoint'
        elif match:=re.fullmatch(r'([A-Za-z][A-Za-z0-9_]+) objective function\.?',line):
            if active['outcome']=='Unreported':
                active['objective']=match[1]
        elif line=='All convergence criteria satisfied.' or 'before convergence.' in line:
            if active['outcome']!='Unreported':
                active=dict(design=design,stage=active['stage'],criteria=[])
                solves.append(active)
            active.update(outcome='Converged' if line.startswith('All ') else 'Limit reached',
                          message=line,line=number)
            table=False
        elif line.startswith('|') and line.endswith('|'):
            cells=[cell.strip() for cell in line[1:-1].split('|')]
            if cells==['Convergence Field','Value','Criterion','Converged']:
                table=True
            elif table and len(cells)==4 and cells[-1] in ('Yes','No'):
                active['criteria'].append(dict(field=cells[0],value=cells[1],
                                               criterion=cells[2],met=cells[3]=='Yes'))
            else:
                table=False
        elif not line.startswith('+'):
            table=False
    return dict(solves=solves,converged=sum(s['outcome']=='Converged' for s in solves),
                limited=sum(s['outcome']=='Limit reached' for s in solves),
                unreported=sum(s['outcome']=='Unreported' for s in solves))


def read(root):
    if root is None:
        raise ValueError('Select an SU2 run first.')
    path=Path(root)/'console.log'
    if not path.is_file() or path.is_symlink():
        raise ValueError('This run has no local console.log.')
    with path.open(encoding='utf8',errors='replace') as stream:
        return parse(stream)

