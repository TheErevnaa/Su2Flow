# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'parallelogram_dialog.ui'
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
from PySide6.QtWidgets import (QApplication, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSizePolicy,
    QSpacerItem, QVBoxLayout, QWidget)

class Ui_ParallelogramDialog(object):
    def setupUi(self, ParallelogramDialog):
        if not ParallelogramDialog.objectName():
            ParallelogramDialog.setObjectName(u"ParallelogramDialog")
        ParallelogramDialog.resize(420, 10)
        self.verticalLayout = QVBoxLayout(ParallelogramDialog)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.widget = QWidget(ParallelogramDialog)
        self.widget.setObjectName(u"widget")
        self.verticalLayout_3 = QVBoxLayout(self.widget)
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.verticalLayout_3.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(self.widget)
        self.label.setObjectName(u"label")

        self.verticalLayout_3.addWidget(self.label)

        self.name = QLineEdit(self.widget)
        self.name.setObjectName(u"name")

        self.verticalLayout_3.addWidget(self.name)


        self.verticalLayout.addWidget(self.widget)

        self.groupBox_4 = QGroupBox(ParallelogramDialog)
        self.groupBox_4.setObjectName(u"groupBox_4")
        self.gridLayout_3 = QGridLayout(self.groupBox_4)
        self.gridLayout_3.setObjectName(u"gridLayout_3")
        self.label_14 = QLabel(self.groupBox_4)
        self.label_14.setObjectName(u"label_14")
        self.label_14.setAlignment(Qt.AlignCenter)

        self.gridLayout_3.addWidget(self.label_14, 0, 1, 1, 1)

        self.label_13 = QLabel(self.groupBox_4)
        self.label_13.setObjectName(u"label_13")
        self.label_13.setAlignment(Qt.AlignCenter)

        self.gridLayout_3.addWidget(self.label_13, 0, 2, 1, 1)

        self.label_15 = QLabel(self.groupBox_4)
        self.label_15.setObjectName(u"label_15")
        self.label_15.setAlignment(Qt.AlignCenter)

        self.gridLayout_3.addWidget(self.label_15, 0, 3, 1, 1)

        self.label_10 = QLabel(self.groupBox_4)
        self.label_10.setObjectName(u"label_10")

        self.gridLayout_3.addWidget(self.label_10, 1, 0, 1, 1)

        self.originX = QLineEdit(self.groupBox_4)
        self.originX.setObjectName(u"originX")

        self.gridLayout_3.addWidget(self.originX, 1, 1, 1, 1)

        self.originY = QLineEdit(self.groupBox_4)
        self.originY.setObjectName(u"originY")

        self.gridLayout_3.addWidget(self.originY, 1, 2, 1, 1)

        self.originZ = QLineEdit(self.groupBox_4)
        self.originZ.setObjectName(u"originZ")

        self.gridLayout_3.addWidget(self.originZ, 1, 3, 1, 1)

        self.label_11 = QLabel(self.groupBox_4)
        self.label_11.setObjectName(u"label_11")

        self.gridLayout_3.addWidget(self.label_11, 2, 0, 1, 1)

        self.point1X = QLineEdit(self.groupBox_4)
        self.point1X.setObjectName(u"point1X")

        self.gridLayout_3.addWidget(self.point1X, 2, 1, 1, 1)

        self.point1Y = QLineEdit(self.groupBox_4)
        self.point1Y.setObjectName(u"point1Y")

        self.gridLayout_3.addWidget(self.point1Y, 2, 2, 1, 1)

        self.point1Z = QLineEdit(self.groupBox_4)
        self.point1Z.setObjectName(u"point1Z")

        self.gridLayout_3.addWidget(self.point1Z, 2, 3, 1, 1)

        self.label_12 = QLabel(self.groupBox_4)
        self.label_12.setObjectName(u"label_12")

        self.gridLayout_3.addWidget(self.label_12, 3, 0, 1, 1)

        self.point2X = QLineEdit(self.groupBox_4)
        self.point2X.setObjectName(u"point2X")

        self.gridLayout_3.addWidget(self.point2X, 3, 1, 1, 1)

        self.point2Y = QLineEdit(self.groupBox_4)
        self.point2Y.setObjectName(u"point2Y")

        self.gridLayout_3.addWidget(self.point2Y, 3, 2, 1, 1)

        self.point2Z = QLineEdit(self.groupBox_4)
        self.point2Z.setObjectName(u"point2Z")

        self.gridLayout_3.addWidget(self.point2Z, 3, 3, 1, 1)

        self.label_2 = QLabel(self.groupBox_4)
        self.label_2.setObjectName(u"label_2")
        self.label_2.setWordWrap(True)

        self.gridLayout_3.addWidget(self.label_2, 4, 0, 1, 5)


        self.verticalLayout.addWidget(self.groupBox_4)

        self.groupBox_3 = QGroupBox(ParallelogramDialog)
        self.groupBox_3.setObjectName(u"groupBox_3")
        self.gridLayout_4 = QGridLayout(self.groupBox_3)
        self.gridLayout_4.setObjectName(u"gridLayout_4")
        self.label_7 = QLabel(self.groupBox_3)
        self.label_7.setObjectName(u"label_7")

        self.gridLayout_4.addWidget(self.label_7, 0, 0, 1, 1)

        self.point1Samples = QLineEdit(self.groupBox_3)
        self.point1Samples.setObjectName(u"point1Samples")

        self.gridLayout_4.addWidget(self.point1Samples, 0, 1, 1, 1)

        self.label_5 = QLabel(self.groupBox_3)
        self.label_5.setObjectName(u"label_5")

        self.gridLayout_4.addWidget(self.label_5, 1, 0, 1, 1)

        self.point2Samples = QLineEdit(self.groupBox_3)
        self.point2Samples.setObjectName(u"point2Samples")

        self.gridLayout_4.addWidget(self.point2Samples, 1, 1, 1, 1)


        self.verticalLayout.addWidget(self.groupBox_3)

        self.verticalSpacer = QSpacerItem(20, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout.addItem(self.verticalSpacer)

        self.widget_12 = QWidget(ParallelogramDialog)
        self.widget_12.setObjectName(u"widget_12")
        self.horizontalLayout_9 = QHBoxLayout(self.widget_12)
        self.horizontalLayout_9.setObjectName(u"horizontalLayout_9")
        self.horizontalSpacer_7 = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_9.addItem(self.horizontalSpacer_7)

        self.ok = QPushButton(self.widget_12)
        self.ok.setObjectName(u"ok")

        self.horizontalLayout_9.addWidget(self.ok)

        self.cancel = QPushButton(self.widget_12)
        self.cancel.setObjectName(u"cancel")
        self.cancel.setAutoDefault(False)

        self.horizontalLayout_9.addWidget(self.cancel)


        self.verticalLayout.addWidget(self.widget_12)


        self.retranslateUi(ParallelogramDialog)

        self.ok.setDefault(True)


        QMetaObject.connectSlotsByName(ParallelogramDialog)
    # setupUi

    def retranslateUi(self, ParallelogramDialog):
        ParallelogramDialog.setWindowTitle(QCoreApplication.translate("ParallelogramDialog", u"Parallelogram", None))
        self.label.setText(QCoreApplication.translate("ParallelogramDialog", u"Name", None))
        self.groupBox_4.setTitle(QCoreApplication.translate("ParallelogramDialog", u"Corners", None))
        self.label_14.setText(QCoreApplication.translate("ParallelogramDialog", u"X", None))
        self.label_13.setText(QCoreApplication.translate("ParallelogramDialog", u"Y", None))
        self.label_15.setText(QCoreApplication.translate("ParallelogramDialog", u"Z", None))
        self.label_10.setText(QCoreApplication.translate("ParallelogramDialog", u"Origin (m)", None))
        self.label_11.setText(QCoreApplication.translate("ParallelogramDialog", u"Point 1 (m)", None))
        self.label_12.setText(QCoreApplication.translate("ParallelogramDialog", u"Point 2 (m)", None))
        self.label_2.setText(QCoreApplication.translate("ParallelogramDialog", u"The edges run from Origin to Point 1 and from Origin to Point 2.", None))
        self.groupBox_3.setTitle(QCoreApplication.translate("ParallelogramDialog", u"Number of sampling points", None))
        self.label_7.setText(QCoreApplication.translate("ParallelogramDialog", u"Origin to Point 1", None))
        self.label_5.setText(QCoreApplication.translate("ParallelogramDialog", u"Origin to Point 2", None))
        self.ok.setText(QCoreApplication.translate("ParallelogramDialog", u"Update", None))
        self.cancel.setText(QCoreApplication.translate("ParallelogramDialog", u"Cancel", None))
    # retranslateUi

