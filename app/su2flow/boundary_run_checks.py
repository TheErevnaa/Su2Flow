"""The checks of the boundary conditions before a run. They work without the window and its library, such as on a server."""
from importlib import import_module

#: Modules with ``checks(session)``, which gives (level, "scope / setting / sentence") or (level, sentence).
PARTS = ('wall_thermal', 'inlet_velocity_state', 'turbulence_state', 'inlet_built_state', 'boundary_checks')


def checks(session):
    return [row for name in PARTS for row in import_module('.'+name, __package__).checks(session) or ()]
