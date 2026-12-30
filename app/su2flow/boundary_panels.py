"""The place where the parts of the boundary window are listed. Each part is one module of its own.

A module in PARTS may have any of these:

``editor(where, key, cells, texts, draft)``
    A widget in place of desktop_boundary.Boxes for the record ``key``, or None. It has the same names: ``cells``,
    ``fields``, ``texts()``, ``record()``, ``values()``, ``refuse(field, text)``, ``wrong``, ``problem(field)``, ``limit``
    and the signal ``changed``. ``texts()`` are the numbers in the order of SU2, whatever the user typed. It may have
    ``draft()``, which comes back as ``draft`` when the condition is chosen again, and ``given()``, see Group.
``groups(where)``
    A list of Group objects, shown in this order below the values of the condition, or above them with ``above = True``.
``notes(where)``
    Sentences for the note of the window.
The checks before a run are in boundary_run_checks.py, because they work without a window.
``commands(window)``
    {operation: function with its contract}, see original_commands.contract. ``DESCRIPTIONS`` has one line for each.
"""
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any, Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGroupBox

#: The modules in the order of the window.
PARTS = ('wall_thermal', 'far_field', 'inlet_velocity', 'turbulence_given', 'inlet_built', 'periodic_given')


@dataclass
class Where:
    """The boundary that a window edits. ``scope`` holds its condition, ``home`` is its zone: see boundary_form.apply."""
    session: Any
    scope: str
    home: str
    marker: str
    kind: str | None                        # the SU2 condition that is shown
    choice: str | None = None               # the entry of the list, such as adiabatic_wall
    markers: tuple = ()
    mesh: Callable = field(default=lambda: None)        # the zone of the loaded mesh, or None. Ask only when it is needed.
    type: Callable = field(default=lambda: '')          # the text of the box Type, such as VELOCITY_INLET

    @property
    def case(self):
        return self.session.case

    @property
    def dimension(self):
        return self.session.case.mesh_dimension(self.scope)

    def value(self, key):
        return self.session.case.get(key, self.scope).value


class Group(QGroupBox):
    """A titled part of the window with boxes of its own. ``changed`` tells that the user edited it."""
    changed = Signal()
    above = False

    def draft(self):
        """What the user entered, to show it again when the condition is chosen again."""
        return None

    def restore(self, draft):
        pass

    def wrong(self):
        """Mark every wrong box and return these boxes."""
        return []

    def settings(self):
        """[(key, value)] to write in the same undo step. None removes the key."""
        return []

    def given(self):
        """[(topic, inputs, result)] for given_values.keep."""
        return []


def modules():
    return [import_module('.'+name, __package__) for name in PARTS]


def _each(name):
    return [found for module in modules() if (found := getattr(module, name, None)) is not None]


def editor(where, key, cells, texts, draft=None):
    for make in _each('editor'):
        widget = make(where, key, cells, texts, draft)
        if widget is not None:
            return widget
    return None


def groups(where):
    return [group for make in _each('groups') for group in make(where) or ()]


def notes(where):
    return [text for make in _each('notes') for text in make(where) or ()]


def commands(window):
    return {name: run for make in _each('commands') for name, run in make(window).items()}


def descriptions():
    return {name: text for table in _each('DESCRIPTIONS') for name, text in table.items()}
