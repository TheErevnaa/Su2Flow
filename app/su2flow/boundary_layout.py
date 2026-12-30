"""The order of the boundary window: groups with a name at the left and its box at the right, as in FoamFlow."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QGroupBox, QLabel, QVBoxLayout, QWidget

from .box_captions import BoxGrid, vector

#: The optional groups of a condition. The rows inside have the full names.
TITLES = dict(wall_function='Wall Function', roughness='Roughness', emissivity='Radiation', inlet_turbulent='Turbulence',
              inlet_species='Species', wall_species='Species', bem_cg='Blade Element Centre', bem_axis='Blade Element Axis')
STRUCTURE = ('pressure', 'damper', 'load', 'sine_load', 'displacement')
HEAT = re.compile('temperature|heat|emissivity', re.I)
MOVE = re.compile('rotation|translation', re.I)


def section(kind, label):
    if kind in STRUCTURE:
        return 'Load' if kind != 'displacement' else 'Displacement'
    if ' · ' in label:                                  # the two flight states of a disk
        return label.partition(' · ')[0]
    if kind in ('riemann', 'giles'):
        return 'Values'
    if MOVE.match(label):
        return 'Rotation and Translation'
    if HEAT.search(label) and not label.startswith(('First', 'Second')):
        return 'Thermal'
    return 'Momentum'


def rows(labels, skipped=()):
    """[(name with unit, [places])]: X, Y and Z are one row, every other value has its own. The order of SU2 stays.

    A 2D case has X and Y only."""
    found, at = [], 0
    while at < len(labels):
        parts = None if {at, at+1, at+2} & set(skipped) else vector(labels, at)
        size = 3
        if not parts and at+1 < len(labels) and not {at, at+1} & set(skipped):
            parts, size = vector([*labels[at:at+2], labels[at+1].replace('Y', 'Z')]), 2
        if parts and parts[0]:
            found.append((' '.join(filter(None, parts)), list(range(at, at+size))))
            at += size
            continue
        if at not in skipped:
            found.append((labels[at], [at]))
        at += 1
    return found


def groups(kind, labels, skipped=()):
    """[(title, rows)]. A group ends where the next value belongs to another one, so the Tab key follows SU2."""
    found = []
    for name, places in rows(labels, skipped):
        title = section(kind, name) if kind else ''
        if not found or found[-1][0] != title:
            found.append((title, []))
        found[-1][1].append((name, places))
    return found


def build(host, kind, labels, fields, hints, skipped=()):
    """Put the boxes on ``host``. Returns the names on the left, one for each row."""
    column = QVBoxLayout(host)
    column.setContentsMargins(0, 0, 0, 0)
    names = []
    for title, lines in groups(kind, labels, skipped):
        group = QGroupBox(title) if title else QWidget()
        form = QFormLayout(group)
        if not title:
            form.setContentsMargins(0, 0, 0, 0)
        column.addWidget(group)
        for name, places in lines:
            label = QLabel(name.partition(' · ')[2] or name if title else name, wordWrap=True)
            label.setToolTip(hints[places[0]])
            label.setBuddy(fields[places[0]])
            names.append(label)
            if len(places) == 1:
                form.addRow(label, fields[places[0]])
                continue
            box = QWidget()
            grid = BoxGrid(box)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.place([fields[at] for at in places], list('XYZ')[:len(places)])
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            form.addRow(label, box)
    return names
