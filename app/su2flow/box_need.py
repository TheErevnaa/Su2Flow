"""How wide a box must be for its text. Without the main window, so every editor can use it."""
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QLineEdit, QStyle, QStyleOptionFrame

BOX_WIDTH = 52                      # the least width of one of several boxes in a row. A box with a longer text gets more


def box_need(box):
    """The width in which this box shows its whole text."""
    if not isinstance(box, QLineEdit):
        return box.minimumSizeHint().width()
    box.ensurePolished()
    option = QStyleOptionFrame()
    box.initStyleOption(option)
    option.rect = QRect(0, 0, 400, 24)
    inner = box.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, box).width()
    margins = box.textMargins()
    text = box.text() or box.placeholderText()
    buttons = sum(20 for action in box.actions() if not action.icon().isNull())
    return box.fontMetrics().horizontalAdvance(text)+400-inner+margins.left()+margins.right()+buttons+6
