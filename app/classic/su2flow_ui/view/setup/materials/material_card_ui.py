# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'material_card.ui'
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
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QSpacerItem, QVBoxLayout,
    QWidget)
import resource_rc

class Ui_MaterialCard(object):
    def setupUi(self, MaterialCard):
        if not MaterialCard.objectName():
            MaterialCard.setObjectName(u"MaterialCard")
        MaterialCard.resize(279, 182)
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(MaterialCard.sizePolicy().hasHeightForWidth())
        MaterialCard.setSizePolicy(sizePolicy)
        self.verticalLayout_3 = QVBoxLayout(MaterialCard)
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.verticalLayout_3.setContentsMargins(9, 0, 9, -1)
        self.frame = QFrame(MaterialCard)
        self.frame.setObjectName(u"frame")
        self.frame.setFrameShape(QFrame.Box)
        self.frame.setFrameShadow(QFrame.Raised)
        self.verticalLayout_2 = QVBoxLayout(self.frame)
        self.verticalLayout_2.setSpacing(0)
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.verticalLayout_2.setContentsMargins(0, -1, 0, -1)
        self.widget = QWidget(self.frame)
        self.widget.setObjectName(u"widget")
        self.horizontalLayout = QHBoxLayout(self.widget)
        self.horizontalLayout.setSpacing(2)
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.name = QLabel(self.widget)
        self.name.setObjectName(u"name")

        self.horizontalLayout.addWidget(self.name)

        self.phase = QLabel(self.widget)
        self.phase.setObjectName(u"phase")

        self.horizontalLayout.addWidget(self.phase)

        self.horizontalSpacer = QSpacerItem(23, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout.addItem(self.horizontalSpacer)

        self.edit = QPushButton(self.widget)
        self.edit.setObjectName(u"edit")
        sizePolicy1 = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy1.setHorizontalStretch(0)
        sizePolicy1.setVerticalStretch(0)
        sizePolicy1.setHeightForWidth(self.edit.sizePolicy().hasHeightForWidth())
        self.edit.setSizePolicy(sizePolicy1)
        icon = QIcon()
        icon.addFile(u":/icons/create-outline.svg", QSize(), QIcon.Mode.Normal, QIcon.State.Off)
        self.edit.setIcon(icon)

        self.horizontalLayout.addWidget(self.edit)

        self.verticalLayout_2.addWidget(self.widget)

        self.widget_6 = QWidget(self.frame)
        self.widget_6.setObjectName(u"widget_6")
        self.verticalLayout = QVBoxLayout(self.widget_6)
        self.verticalLayout.setSpacing(0)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.verticalLayout.setContentsMargins(-1, 0, -1, -1)

        self.verticalLayout_2.addWidget(self.widget_6)


        self.verticalLayout_3.addWidget(self.frame)


        self.retranslateUi(MaterialCard)

        QMetaObject.connectSlotsByName(MaterialCard)
    # setupUi

    def retranslateUi(self, MaterialCard):
        MaterialCard.setWindowTitle(QCoreApplication.translate("MaterialCard", u"Form", None))
        self.name.setProperty(u"role", QCoreApplication.translate("MaterialCard", u"cardTitle", None))
        self.name.setText(QCoreApplication.translate("MaterialCard", u"TextLabel", None))
        self.phase.setText(QCoreApplication.translate("MaterialCard", u"TextLabel", None))
        self.edit.setText("")
    # retranslateUi

