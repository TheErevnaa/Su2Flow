"""Release what the dock library deletes itself.

A getter such as addDockWidget() or dockAreaWidget() ties the Python wrapper it returns to the wrapper
it was called on: the dock manager or a dock, and both live as long as the window. The dock library
later deletes the area or the floating window in C++. The wrapper is then invalid, but it stays tied,
with everything Python stored on it (event filters, resize handles). No garbage collection frees it.

QPropertyAnimation.targetObject() ties the wrapper to the animation instead. Dropping the animation
after the C++ object is gone releases the wrapper. An animation that is never started changes nothing.
"""
from PySide6.QtCore import QObject, QPropertyAnimation, QTimer

MARK = '_wrapperReleased'
_gone = []


def _untie(obj):
    animation = QPropertyAnimation(obj, b'objectName')
    animation.targetObject()
    _gone.append(animation)
    if len(_gone) == 1:
        QTimer.singleShot(0, _gone.clear)    # after the destructor, never while the object lives


def releaseWhenDeleted(obj: QObject) -> None:
    """Only for objects that C++ owns and deletes. A second call does nothing."""
    if obj is not None and obj.property(MARK) is None:
        obj.setProperty(MARK, True)
        obj.destroyed.connect(_untie)


def _floating(container) -> None:
    releaseWhenDeleted(container)
    releaseWhenDeleted(container.dockContainer())


def watchDockManager(manager) -> None:
    """Every dock area and floating window that this manager makes from now on."""
    manager.dockAreaCreated.connect(releaseWhenDeleted)
    manager.floatingWidgetCreated.connect(_floating)
