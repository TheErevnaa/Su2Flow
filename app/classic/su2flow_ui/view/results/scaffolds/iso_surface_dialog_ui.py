# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'iso_surface_dialog.ui'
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
from PySide6.QtWidgets import (QApplication, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSizePolicy, QSlider, QSpacerItem, QSpinBox,
    QVBoxLayout, QWidget)

from su2flow_ui.view.widgets.vector_component_combo_box import VectorComponentComboBox
from widgets.python_combo_box import PythonComboBox

class Ui_IsoSurfaceDialog(object):
    def setupUi(self, IsoSurfaceDialog):
        if not IsoSurfaceDialog.objectName():
            IsoSurfaceDialog.setObjectName(u"IsoSurfaceDialog")
        IsoSurfaceDialog.resize(420, 10)
        self.verticalLayout = QVBoxLayout(IsoSurfaceDialog)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.widget = QWidget(IsoSurfaceDialog)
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

        self.fieldBox = QGroupBox(IsoSurfaceDialog)
        self.fieldBox.setObjectName(u"fieldBox")
        self.fieldForm = QFormLayout(self.fieldBox)
        self.fieldForm.setObjectName(u"fieldForm")
        self.label_2 = QLabel(self.fieldBox)
        self.label_2.setObjectName(u"label_2")

        self.fieldForm.setWidget(0, QFormLayout.ItemRole.LabelRole, self.label_2)

        self.field = PythonComboBox(self.fieldBox)
        self.field.setObjectName(u"field")

        self.fieldForm.setWidget(0, QFormLayout.ItemRole.FieldRole, self.field)

        self.componentLabel = QLabel(self.fieldBox)
        self.componentLabel.setObjectName(u"componentLabel")

        self.fieldForm.setWidget(1, QFormLayout.ItemRole.LabelRole, self.componentLabel)

        self.fieldComponent = VectorComponentComboBox(self.fieldBox)
        self.fieldComponent.setObjectName(u"fieldComponent")

        self.fieldForm.setWidget(1, QFormLayout.ItemRole.FieldRole, self.fieldComponent)


        self.verticalLayout.addWidget(self.fieldBox)

        self.groupBox = QGroupBox(IsoSurfaceDialog)
        self.groupBox.setObjectName(u"groupBox")
        self.verticalLayout_2 = QVBoxLayout(self.groupBox)
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.timeLabel = QLabel(self.groupBox)
        self.timeLabel.setObjectName(u"timeLabel")

        self.verticalLayout_2.addWidget(self.timeLabel)

        self.widget_6 = QWidget(self.groupBox)
        self.widget_6.setObjectName(u"widget_6")
        self.horizontalLayout_8 = QHBoxLayout(self.widget_6)
        self.horizontalLayout_8.setObjectName(u"horizontalLayout_8")
        self.horizontalLayout_8.setContentsMargins(0, 0, 0, 0)
        self.startTime = QLabel(self.widget_6)
        self.startTime.setObjectName(u"startTime")

        self.horizontalLayout_8.addWidget(self.startTime)

        self.horizontalSpacer_3 = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_8.addItem(self.horizontalSpacer_3)

        self.currentTime = QLabel(self.widget_6)
        self.currentTime.setObjectName(u"currentTime")
        self.currentTime.setMinimumSize(QSize(53, 0))
        self.currentTime.setFrameShape(QFrame.Panel)
        self.currentTime.setAlignment(Qt.AlignCenter)

        self.horizontalLayout_8.addWidget(self.currentTime)

        self.horizontalSpacer_4 = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_8.addItem(self.horizontalSpacer_4)

        self.lastTime = QLabel(self.widget_6)
        self.lastTime.setObjectName(u"lastTime")

        self.horizontalLayout_8.addWidget(self.lastTime)


        self.verticalLayout_2.addWidget(self.widget_6)

        self.slider = QSlider(self.groupBox)
        self.slider.setObjectName(u"slider")
        self.slider.setOrientation(Qt.Horizontal)

        self.verticalLayout_2.addWidget(self.slider)

        self.frame = QFrame(self.groupBox)
        self.frame.setObjectName(u"frame")
        self.frame.setFrameShape(QFrame.Box)
        self.frame.setFrameShadow(QFrame.Raised)
        self.horizontalLayout = QHBoxLayout(self.frame)
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.label_4 = QLabel(self.frame)
        self.label_4.setObjectName(u"label_4")

        self.horizontalLayout.addWidget(self.label_4)

        self.rangeMin = QLabel(self.frame)
        self.rangeMin.setObjectName(u"rangeMin")

        self.horizontalLayout.addWidget(self.rangeMin)

        self.label_6 = QLabel(self.frame)
        self.label_6.setObjectName(u"label_6")

        self.horizontalLayout.addWidget(self.label_6)

        self.rangeMax = QLabel(self.frame)
        self.rangeMax.setObjectName(u"rangeMax")

        self.horizontalLayout.addWidget(self.rangeMax)


        self.verticalLayout_2.addWidget(self.frame)

        self.widget_3 = QWidget(self.groupBox)
        self.widget_3.setObjectName(u"widget_3")
        self.horizontalLayout_2 = QHBoxLayout(self.widget_3)
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.horizontalLayout_2.setContentsMargins(0, 0, 0, 0)
        self.horizontalSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_2.addItem(self.horizontalSpacer)

        self.computeRange = QPushButton(self.widget_3)
        self.computeRange.setObjectName(u"computeRange")
        self.computeRange.setAutoDefault(False)

        self.horizontalLayout_2.addWidget(self.computeRange)


        self.verticalLayout_2.addWidget(self.widget_3)


        self.verticalLayout.addWidget(self.groupBox)

        self.groupBox_2 = QGroupBox(IsoSurfaceDialog)
        self.groupBox_2.setObjectName(u"groupBox_2")
        self.isoForm = QFormLayout(self.groupBox_2)
        self.isoForm.setObjectName(u"isoForm")
        self.label_5 = QLabel(self.groupBox_2)
        self.label_5.setObjectName(u"label_5")

        self.isoForm.setWidget(0, QFormLayout.ItemRole.LabelRole, self.label_5)

        self.isoValues = QLineEdit(self.groupBox_2)
        self.isoValues.setObjectName(u"isoValues")

        self.isoForm.setWidget(0, QFormLayout.ItemRole.FieldRole, self.isoValues)

        self.hintSpacer = QLabel(self.groupBox_2)
        self.hintSpacer.setObjectName(u"hintSpacer")

        self.isoForm.setWidget(1, QFormLayout.ItemRole.LabelRole, self.hintSpacer)

        self.label_7 = QLabel(self.groupBox_2)
        self.label_7.setObjectName(u"label_7")

        self.isoForm.setWidget(1, QFormLayout.ItemRole.FieldRole, self.label_7)

        self.label_8 = QLabel(self.groupBox_2)
        self.label_8.setObjectName(u"label_8")

        self.isoForm.setWidget(2, QFormLayout.ItemRole.LabelRole, self.label_8)

        self.surfacesPerValue = QSpinBox(self.groupBox_2)
        self.surfacesPerValue.setObjectName(u"surfacesPerValue")
        self.surfacesPerValue.setMinimum(1)
        self.surfacesPerValue.setMaximum(9999)

        self.isoForm.setWidget(2, QFormLayout.ItemRole.FieldRole, self.surfacesPerValue)

        self.label_9 = QLabel(self.groupBox_2)
        self.label_9.setObjectName(u"label_9")

        self.isoForm.setWidget(3, QFormLayout.ItemRole.LabelRole, self.label_9)

        self.spacing = QLineEdit(self.groupBox_2)
        self.spacing.setObjectName(u"spacing")

        self.isoForm.setWidget(3, QFormLayout.ItemRole.FieldRole, self.spacing)


        self.verticalLayout.addWidget(self.groupBox_2)

        self.verticalSpacer = QSpacerItem(20, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout.addItem(self.verticalSpacer)

        self.widget_12 = QWidget(IsoSurfaceDialog)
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


        self.retranslateUi(IsoSurfaceDialog)

        self.ok.setDefault(True)


        QMetaObject.connectSlotsByName(IsoSurfaceDialog)
    # setupUi

    def retranslateUi(self, IsoSurfaceDialog):
        IsoSurfaceDialog.setWindowTitle(QCoreApplication.translate("IsoSurfaceDialog", u"Iso-Surface", None))
        self.label.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Name", None))
        self.fieldBox.setTitle(QCoreApplication.translate("IsoSurfaceDialog", u"Field", None))
        self.label_2.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Field", None))
        self.componentLabel.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Component", None))
        self.groupBox.setTitle(QCoreApplication.translate("IsoSurfaceDialog", u"Field range (helper)", None))
        self.timeLabel.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Time", None))
        self.startTime.setText(QCoreApplication.translate("IsoSurfaceDialog", u"0", None))
        self.currentTime.setText(QCoreApplication.translate("IsoSurfaceDialog", u"0", None))
        self.lastTime.setText(QCoreApplication.translate("IsoSurfaceDialog", u"0", None))
        self.label_4.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Min", None))
        self.rangeMin.setProperty(u"role", QCoreApplication.translate("IsoSurfaceDialog", u"heading", None))
        self.rangeMin.setText(QCoreApplication.translate("IsoSurfaceDialog", u"0", None))
        self.label_6.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Max", None))
        self.rangeMax.setProperty(u"role", QCoreApplication.translate("IsoSurfaceDialog", u"heading", None))
        self.rangeMax.setText(QCoreApplication.translate("IsoSurfaceDialog", u"0", None))
        self.computeRange.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Compute Range", None))
        self.groupBox_2.setTitle(QCoreApplication.translate("IsoSurfaceDialog", u"Iso-values", None))
        self.label_5.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Values", None))
        self.hintSpacer.setText("")
        self.label_7.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Several values separated by spaces", None))
        self.label_8.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Surfaces per value", None))
        self.label_9.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Spacing", None))
        self.ok.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Update", None))
        self.cancel.setText(QCoreApplication.translate("IsoSurfaceDialog", u"Cancel", None))
    # retranslateUi

