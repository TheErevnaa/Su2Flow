"""Numeric views over SU2's printed Multizone Summary in a staged run."""
from collections import Counter
from pathlib import Path
import re

import numpy as np

TITLE='Multizone summary'
AXES=('Screen_Row','Time_Iter','Outer_Iter','Inner_Iter')
ZONE=re.compile(r'\[(\d+)\](?:\(|$)')


def _rows(lines,*,names_only=False):
    header=None
    waiting=False
    for line in lines:
        line=line.strip()
        if not line or line.startswith('+'):
            continue
        if not (line.startswith('|') and line.endswith('|')):
            header=None
            waiting=False
            continue
        cells=tuple(s.strip() for s in line[1:-1].split('|'))
        if cells==('Multizone Summary',):
            waiting=True
            header=None
            continue
        if waiting:
            waiting=False
            if cells[0] in ('Time_Iter','Outer_Iter') and 'Outer_Iter' in cells and all(cells):
                header=cells
            continue
        if header is None:
            continue
        if cells==header:
            continue
        if len(cells)!=len(header) or not all(re.fullmatch(r'\d+',s)
                for k,s in zip(header,cells) if k in AXES):
            header=None
            continue
        if names_only:
            yield header,()
            continue
        values=[]
        for value in cells:
            try:
                v=float(value)
            except ValueError:
                v=np.nan
            values.append(v if np.isfinite(v) else np.nan)
        yield header,values


def views(root,*,names_only=False):
    """Keep truncated labels as printed. Split changed layouts into separate tables."""
    path=Path(root)/'console.log'
    if path.is_symlink() or not path.is_file():
        return {}
    layouts={}
    with path.open(encoding='utf-8-sig',errors='replace') as stream:
        for header,row in _rows(stream,names_only=names_only):
            rows=layouts.setdefault(header,[])
            if not names_only:
                rows.append(row)
    result={}
    for index,(header,rows) in enumerate(layouts.items(),1):
        title=TITLE if index==1 else f'{TITLE} {index}'
        counts=Counter(header)
        data={'Screen_Row':np.arange(1,len(rows)+1,dtype=float)}
        zones={}
        columns=[None]*len(header) if names_only else np.asarray(rows).T
        for i,(label,values) in enumerate(zip(header,columns),1):
            key=label if counts[label]==1 and label not in data else f'{label} · column {i}'
            data[key]=values
            match=ZONE.search(label)
            if match:
                zones.setdefault(int(match[1]),[]).append(key)
        result[title]=data
        for zone in sorted(zones):
            result[f'{title} · zone {zone}']={k:v for k,v in data.items()
                                               if k in AXES or k in zones[zone]}
    return result

