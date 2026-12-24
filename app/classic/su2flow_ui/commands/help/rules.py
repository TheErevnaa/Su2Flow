# -*- coding: utf-8 -*-
"""What the Help dialogs show, without widgets (the dialogs build their views from these).

* ``SOFTWARES``: Help > About > Third-party Softwares (name, version, url, licence, licence url).
* ``attribution_files``: Help > About > Material Library Data (the library's ATTRIBUTION.md and
  every file of its licences/ folder, in display order).
"""
from __future__ import annotations

from pathlib import Path

SOFTWARES = [
    ('PySide6', '6.11.1', 'https://pypi.org/project/PySide6/', 'Commercial, GPLv2, LGPLv3', 'https://pypi.org/project/PySide6/'),
    ('VTK', '9.6.2', 'https://vtk.org/', 'BSD-3-Clause license', 'https://vtk.org/about/#license'),
    ('Matplotlib', '3.10.9', 'https://matplotlib.org/stable/index.html', 'BSD compatible', 'https://matplotlib.org/stable/users/project/license.html'),
    ('NumPy', '2.4.6', 'https://numpy.org/', 'BSD-3-Clause license', 'https://numpy.org/doc/stable/license.html'),
    ('SciPy', '1.17.1', 'https://scipy.org/', 'BSD-3-Clause license', 'https://github.com/scipy/scipy/blob/main/LICENSE.txt'),
    ('lxml', '6.0.4', 'https://lxml.de/', 'BSD-3-Clause license', 'https://github.com/lxml/lxml/blob/master/LICENSE.txt'),
    ('xmlschema', '4.3.2', 'https://github.com/sissaschool/xmlschema', 'MIT license', 'https://github.com/sissaschool/xmlschema/blob/master/LICENSE'),
    ('qasync', '0.27.1', 'https://github.com/CabbageDevelopment/qasync', 'BSD-2-Clause license', 'https://github.com/CabbageDevelopment/qasync/blob/master/LICENSE'),
    ('ionicons', '', 'https://ionic.io/ionicons', 'Completely open source, MIT licensed', 'https://ionic.io/ionicons'),
]


def library_dir() -> Path:
    from resources import resource
    return resource.file('material_library')


def attribution_files(root: Path = None):
    """[(tab title, path, is_markdown)] for ATTRIBUTION.md and each licences/* file, in display order."""
    root = library_dir() if root is None else Path(root)
    out = []
    att = root / 'ATTRIBUTION.md'
    if att.is_file():
        out.append(('Attribution', att, True))
    lic = root / 'licences'
    if lic.is_dir():
        for p in sorted(lic.iterdir(), key=lambda q: q.name.lower()):
            if p.is_file():
                out.append((p.stem.replace('_', ' '), p, False))
    return out
