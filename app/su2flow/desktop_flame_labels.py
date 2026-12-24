"""Allow table-defined names to wrap in the native two-column controls."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


class ScalarCaption(QLabel):
    def __init__(self,text):
        super().__init__(wordWrap=True)
        self.setTextFormat(Qt.PlainText)
        self.setText(text)

    def setText(self,text):
        super().setText(text)
        self._measure()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self._measure()

    def _measure(self):
        if self.width()>40:
            needed=self.heightForWidth(self.width())
            if needed>0 and self.minimumHeight()!=needed:
                self.setMinimumHeight(needed)
