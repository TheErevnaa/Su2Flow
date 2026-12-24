"""A setup page that holds SU2 content only: a title, a line, and the groups desktop_fields adds below them."""
from PySide6.QtWidgets import QFrame,QLabel,QVBoxLayout
from su2flow_ui.view.widgets.content_page import ContentPage


class TaskPage(ContentPage):
    """Its values live in the SU2 document, so the page itself has nothing to load or save."""
    TITLE=''

    def __init__(self,parent):
        super().__init__(parent)
        self.setObjectName(type(self).__name__)
        layout=QVBoxLayout(self)
        title=QLabel(self.TITLE,self)
        title.setObjectName('title')
        title.setProperty('role','heading')
        font=title.font()
        font.setPointSize(14)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        line=QFrame(self)
        line.setObjectName('line')
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(line)
        self.build(layout)

    def build(self,layout):
        """Content of the page's own, between the SU2 rows and the SU2 settings."""
        layout.addStretch(1)
