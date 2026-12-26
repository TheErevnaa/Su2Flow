"""One filter text for each Results page, and a line that says how much the filter hides."""
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget


def _count(tree, item, hidden=False) -> tuple:
    """(entries, entries shown) below ``item``."""
    entries = shown = 0
    for i in range(item.childCount()):
        child = item.child(i)
        gone = hidden or child.isHidden()
        if tree._refOf(child) is not None:
            entries += 1
            shown += not gone
        more, seen = _count(tree, child, gone)
        entries, shown = entries + more, shown + seen
    return entries, shown


def addLine(page, layout) -> None:
    """The "2 of 7 shown" line under the filter box of ``page``."""
    page._filterTexts = {}
    line = QWidget()
    row = QHBoxLayout(line)
    row.setContentsMargins(0, 0, 0, 0)
    label = QLabel()
    label.setObjectName('treeFilterCount')
    clear = QPushButton(page.tr('Clear'))
    clear.setObjectName('treeFilterClear')
    clear.setAutoDefault(False)
    clear.clicked.connect(lambda *_: page._treeFilter.clear())
    row.addWidget(label)
    row.addStretch(1)
    row.addWidget(clear)
    line.hide()
    page._filterLine, page._filterCount, page._filterClear = line, label, clear
    layout.addWidget(line)


def update(page) -> None:
    """Shows the line when the filter hides entries of the shown page."""
    tree = page._tree
    top = tree._categoryItems.get(page._activeCategory)
    entries = shown = 0
    if top is not None and page._treeFilter.text().strip():
        entries, shown = _count(tree, top, top.isHidden())
    page._filterCount.setText(page.tr('{0} of {1} shown').format(shown, entries))
    page._filterLine.setHidden(shown >= entries)


def changePage(page, old, new) -> None:
    """Keeps the text of the page that is left and brings back that of the page shown."""
    if old is new:
        return
    page._filterTexts[old] = page._treeFilter.text()
    text = page._filterTexts.get(new, '')
    if text != page._treeFilter.text():
        page._treeFilter.blockSignals(True)     # not typed by the user: no filter command
        page._treeFilter.setText(text)
        page._treeFilter.blockSignals(False)
        page._tree.setFilterText(text)
