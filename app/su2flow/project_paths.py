"""Apply inherited folder checks while allowing interior spaces in SU2 projects."""
from dataclasses import replace
import re


def check_spaces(path, check):
    """FoamFlow 1.1.7 only warns about any whitespace. Tabs, line breaks and names that
    start or end with a space stay refused: Windows and the shell do not keep them."""
    text = '' if path is None else str(path)
    if not re.search(r'\s', text):
        return check(path)
    # Mask only internal ASCII spaces for the lexical checks. The original
    # projectPathError still probes the real folder for write access.
    masked = re.sub(r'(?<=[^\\/\s]) +(?=[^\\/\s])', lambda m: '_' * len(m[0]), text)
    issues = [replace(issue, severity='error', message=f'The folder "{issue.part}" starts or ends with a space, '
                      'or contains a tab or line break. Rename it.')
              if re.search(r'\s', issue.part) and issue.severity == 'warning' else issue
              for issue in check(masked)]
    return sorted(issues, key=lambda issue: issue.severity != 'error')
