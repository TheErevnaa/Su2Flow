# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'monitor_widget.ui'
##
## Created by: Qt User Interface Compiler version 6.9.2
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QSizePolicy,
    QVBoxLayout, QWidget)

class Ui_MonitorWidget(object):
    def setupUi(self, MonitorWidget):
        if not MonitorWidget.objectName():
            MonitorWidget.setObjectName(u"MonitorWidget")
        MonitorWidget.resize(400, 48)
        self.horizontalLayout_2 = QHBoxLayout(MonitorWidget)
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.horizontalLayout_2.setContentsMargins(-1, 4, -1, 4)
        self.widget = QWidget(MonitorWidget)
        self.widget.setObjectName(u"widget")
        self.verticalLayout = QVBoxLayout(self.widget)
        self.verticalLayout.setSpacing(0)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.verticalLayout.setContentsMargins(0, 0, 0, 0)
        self.name = QLabel(self.widget)
        self.name.setObjectName(u"name")

        self.verticalLayout.addWidget(self.name)

        self.type = QLabel(self.widget)
        self.type.setObjectName(u"type")
        self.type.setProperty(u"tone", u"muted")

        self.verticalLayout.addWidget(self.type)


        self.horizontalLayout_2.addWidget(self.widget)


        self.retranslateUi(MonitorWidget)

        QMetaObject.connectSlotsByName(MonitorWidget)
    # setupUi

    def retranslateUi(self, MonitorWidget):
        MonitorWidget.setWindowTitle(QCoreApplication.translate("MonitorWidget", u"Form", None))
        self.name.setProperty(u"role", QCoreApplication.translate("MonitorWidget", u"heading", None))
        self.name.setText(QCoreApplication.translate("MonitorWidget", u"TextLabel", None))
        self.type.setText(QCoreApplication.translate("MonitorWidget", u"TextLabel", None))
    # retranslateUi

