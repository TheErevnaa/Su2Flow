"""One command that stops the mesh import that is running, whoever started it.

Every import works on private copies until it installs the mesh. Up to that point it can stop and nothing changed.
"""
from contextlib import contextmanager

NAME = 'mesh.import.cancel'
INSTALLING = 'The mesh is already being installed, so the import can no longer be cancelled.'


class Running:
    def __init__(self, name, stop):
        self.name, self.stop, self.held = name, stop, ''

    def hold(self, reason=INSTALLING):
        """From here Cancel is refused with this reason. An empty reason allows it again."""
        self.held = reason


def current(window):
    record = getattr(window, 'su2_import', None)
    return record if isinstance(record, Running) else None


@contextmanager
def running(window, name, stop):
    """Yield the record of this import. The outer one of two nested blocks lasts, with the inner stop event."""
    outer = current(window)
    record = outer or Running(name, stop)
    record.stop = stop
    record.hold('')
    window.su2_import = record
    try:
        yield record
        record.hold()           # an outer block goes on: the file is read and gets installed
    finally:
        if outer is None:
            window.su2_import = None


def cancel(window):
    record = current(window)
    if record is None:
        raise ValueError('No mesh import is running.')
    if record.held:
        raise ValueError(record.held)
    record.stop.set()
    return dict(cancelling=record.name)


def commands(window):
    from .setup_ops import TEXT, contract, result
    return {NAME: contract(lambda: cancel(window), result(
        'The import that stops. The call that started it ends with the message that it was cancelled.',
        cancelling=TEXT))}
