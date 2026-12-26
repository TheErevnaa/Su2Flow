"""Enter in a table of a window goes to the next cell that takes a value. It presses no button."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QAbstractItemDelegate


def advance(table):
    """Select the next cell that can be typed in, row by row."""
    columns = table.columnCount()
    start = table.currentRow()*columns+table.currentColumn()
    for place in range(start+1, table.rowCount()*columns):
        row, column = divmod(place, columns)
        item = table.item(row, column)
        if item is not None and item.flags() & Qt.ItemIsEditable and not table.isRowHidden(row):
            table.setCurrentCell(row, column)
            return


def bind(table):
    """After Enter closes the box of a cell, go on to the next one. Tab and a click behave as before."""
    def closed(editor, hint):
        if hint == QAbstractItemDelegate.SubmitModelCache:
            QTimer.singleShot(0, table, lambda: advance(table))
    table.itemDelegate().closeEditor.connect(closed)
