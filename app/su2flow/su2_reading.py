"""What SU2 8.6.0 reads from an .su2 file, where it differs from the mesh SU2Flow shows.

SU2 (CSU2ASCIIMeshReaderBase.cpp) looks for the exact keywords, takes the number behind them by position and then
reads one line per point, element and marker entry. A comment or a blank line there counts as data. SU2Flow and other
tools skip such lines, so the same file gives two meshes."""
from pathlib import Path
import re

import numpy as np

KEYS = ('NDIME', 'NPOIN', 'NELEM', 'NMARK', 'NZONE', 'IZONE')
BLOCKS = dict(NPOIN='list of points', NELEM='list of elements', MARKER_ELEMS='elements of a boundary')
#: these characters end a name in a configuration (CConfig::TokenizeString)
ENDS = re.compile(r'[\s(){}:,%]')
_DATA = np.zeros(256, dtype=bool)
_DATA[list(b'0123456789+-.')] = True
_BLANK = np.zeros(256, dtype=bool)
_BLANK[list(b' \t\r')] = True


class MeshTextError(ValueError):
    """SU2 would compute on another mesh than the one shown."""


def _lines(stream, cancelled):
    """(line number, text) of each line that does not start with a number."""
    from core.source_store import check_cancel
    row = 1
    while part := stream.read(1 << 20):
        check_cancel(cancelled)
        part += stream.readline()
        if not part.endswith(b'\n'):
            part += b'\n'
        raw = np.frombuffer(part, dtype=np.uint8)
        ends = np.flatnonzero(raw == 10)
        starts = np.concatenate(([0], ends[:-1] + 1))
        rows = np.arange(len(starts))
        at, found = starts, []
        while len(at):
            lead = raw[at]
            blank = _BLANK[lead]
            found.append(rows[~blank & ~_DATA[lead]])
            at, rows = at[blank] + 1, rows[blank]
        for i in np.sort(np.concatenate(found)).tolist():
            yield row + i, part[starts[i]:ends[i]].decode('utf-8', 'replace').rstrip('\r')
        row += len(starts)


def _number(text):
    """atoi of SU2."""
    found = re.match(r'\s*[+-]?\d+', text)
    return int(found[0]) if found else 0


def differences(stream, cancelled=None):
    """(faults, names): lines that make SU2 read another mesh, and marker names that it reads differently."""
    faults, names, seen = [], [], set()
    until, block = 0, ''        # the last line of the block being read
    markers, expected = 0, None     # markers still to come, and the line where SU2 reads the next entry
    for row, text in _lines(stream, cancelled):
        clean = text.partition('%')[0].strip()
        kind = 'blank' if not text.strip() else 'a comment' if not clean else 'no data'
        if row <= until:
            faults.append(f'Line {row} is {kind} inside the {block}.')
            until, expected = 0, None
        key = next((k for k in ('MARKER_TAG', 'MARKER_ELEMS', *KEYS) if clean.upper().startswith(k)), None)
        if key is None:
            if expected is not None:
                faults.append(f'Line {row} is {kind} inside the list of boundaries.')
                expected = None
            for k in KEYS:
                if k not in seen and k + '=' in text:
                    faults.append(f'Line {row} is a comment with {k}=, which the solver takes for the keyword.')
            continue
        value = clean.partition('=')[2].strip()
        exact = text[len(key) + 1:]
        if key == 'MARKER_TAG':
            read = exact.replace(' ', '')
            shown = clean.split('=')[1].strip() if '=' in clean else ''
            if read != shown:
                names.append(f'The solver reads the boundary "{shown}" (line {row}) as "{read}".')
            elif ENDS.search(shown):
                names.append(f'A configuration cannot hold the boundary name "{shown}" (line {row}).')
        elif _number(exact) != _number(value) or (key != 'MARKER_ELEMS' and key + '=' not in text):
            faults.append(f'Line {row}: the solver needs {key}= at the start of the line, in capitals and without a blank '
                          f'before the equals sign. The line is "{text.strip()[:60]}".')
        if key == 'IZONE':
            seen -= {'NDIME', 'NPOIN', 'NELEM', 'NMARK'}
        seen.add(key)
        if expected is not None and row != expected:
            faults.append(f'Line {expected} is no boundary entry. The solver reads one there.')
            expected = None
        if key in BLOCKS:
            until, block = row + _number(value), BLOCKS[key]
        if key == 'NMARK':
            markers = _number(value)
            expected = row + 1 if markers else None
        elif key == 'MARKER_TAG' and expected is not None:
            expected = row + 1
        elif key == 'MARKER_ELEMS' and expected is not None:
            markers -= 1
            expected = until + 1 if markers else None
    return faults, names


def refusal(name, faults):
    more = f' {len(faults) - 3} more lines are of this kind.' if len(faults) > 3 else ''
    return MeshTextError(f'The solver would read another mesh from {name} than SU2Flow shows, because it reads this file line '
                         f"by line. {' '.join(faults[:3])}{more} Correct or remove these lines in the file and load it "
                         'again.')


def renamed(names):
    """What to do about names, one sentence per marker."""
    return [text + ' Rename it in the mesh file. Use letters, numbers and _ only.' for text in names]


def review(path, cancelled=None, name=None):
    """Notes on the marker names of a file that a person wants to load. Refuses another mesh."""
    with Path(path).open('rb') as stream:
        faults, names = differences(stream, cancelled)
    if faults:
        raise refusal(name or Path(path).name, faults)
    return renamed(names)
