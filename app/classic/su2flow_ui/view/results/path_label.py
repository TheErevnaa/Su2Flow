"""A line of text that may hold a long path: it breaks after a slash, so it never makes the page wider."""
import re

from PySide6.QtWidgets import QLabel

BREAK = '\u200b'     # an invisible place where a line may end


class PathLabel(QLabel):
    def __init__(self, text=''):
        super().__init__()
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text):
        super().setText(re.sub(r'([\\/_])', r'\1'+BREAK, text))

    def text(self):
        return super().text().replace(BREAK, '')
