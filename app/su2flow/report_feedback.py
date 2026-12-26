"""Mark the input of a report that the reason of a failed Compute speaks of."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

# (word in the reason, rows of the form that hold it), the first word that matches a shown row wins
ROWS = (
    ('filter', ('filter',)),
    ('surface', ('surfaces', 'patches', 'boundaries')),
    ('boundar', ('boundaries', 'patches', 'surfaces', 'snap')),
    ('field', ('field', 'fields')),
    ('zone', ('region', 'over')),
    ('selection', ('over', 'volumeId')),
    ('section', ('over', 'volumeId')),
    ('direction', ('dragX', 'liftX')),
    ('centre', ('centerX',)),
    ('point', ('x',)),
)
STYLE = 'border: 2px solid #d32f2f;'


def mark(form, reason: str):
    """Frame the box of ``form`` that ``reason`` speaks of; '' takes the frame away. Returns its key."""
    if form is None:
        return None
    old = getattr(form, '_marked', None)
    if old is not None:
        box, style = old
        box.setStyleSheet(style)
        box.setProperty('su2Marked', False)
        form._marked = None
    text = str(reason or '').split(' · ')[-1].casefold()     # without the "Surface · " in front
    if not text:
        return None
    for word, keys in ROWS:
        if word not in text:
            continue
        for key in keys:
            for row, holder, _ in form._rows:
                if (row.key == key or key in row.keys) and not holder.isHidden():
                    box = holder.layout().itemAt(1).widget()
                    if isinstance(box, QLabel):
                        continue
                    form._marked = box, box.styleSheet()
                    if not box.objectName():
                        box.setObjectName(f'results.quantities.marked.{key}')
                    box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                    box.setStyleSheet(f'QWidget[objectName="{box.objectName()}"] {{ {STYLE} }}')
                    box.setProperty('su2Marked', True)
                    return key
    return None
