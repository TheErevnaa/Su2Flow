# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'user_parameters_dialog.ui'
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
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QSizePolicy, QSpacerItem,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from widgets.flat_push_button import FlatPushButton
import resource_rc

class Ui_UserParametersDialog(object):
    def setupUi(self, UserParametersDialog):
        if not UserParametersDialog.objectName():
            UserParametersDialog.setObjectName(u"UserParametersDialog")
        UserParametersDialog.resize(400, 300)
        self.verticalLayout = QVBoxLayout(UserParametersDialog)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.widget = QWidget(UserParametersDialog)
        self.widget.setObjectName(u"widget")
        self.horizontalLayout = QHBoxLayout(self.widget)
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.horizontalLayout.setContentsMargins(0, -1, -1, -1)
        self.label = QLabel(self.widget)
        self.label.setObjectName(u"label")

        self.horizontalLayout.addWidget(self.label)

        self.horizontalSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout.addItem(self.horizontalSpacer)


        self.verticalLayout.addWidget(self.widget)

        self.label_2 = QLabel(UserParametersDialog)
        self.label_2.setObjectName(u"label_2")
        self.label_2.setWordWrap(True)

        self.verticalLayout.addWidget(self.label_2)

        self.parameters = QTreeWidget(UserParametersDialog)
        self.parameters.headerItem().setText(2, "")
        self.parameters.setObjectName(u"parameters")
        self.parameters.setIndentation(0)
        self.parameters.setColumnCount(3)
        self.parameters.header().setVisible(True)
        self.parameters.header().setStretchLastSection(False)

        self.verticalLayout.addWidget(self.parameters)

        self.tableActions = QWidget(UserParametersDialog)
        self.tableActions.setObjectName(u"tableActions")
        self.tableActionsLayout = QHBoxLayout(self.tableActions)
        self.tableActionsLayout.setObjectName(u"tableActionsLayout")
        self.tableActionsLayout.setContentsMargins(0, 0, 0, 0)
        self.add = QPushButton(self.tableActions)
        self.add.setObjectName(u"add")
        self.add.setAutoDefault(False)

        self.tableActionsLayout.addWidget(self.add)

        self.remove = QPushButton(self.tableActions)
        self.remove.setObjectName(u"remove")
        self.remove.setAutoDefault(False)

        self.tableActionsLayout.addWidget(self.remove)

        self.tableActionsSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.tableActionsLayout.addItem(self.tableActionsSpacer)


        self.verticalLayout.addWidget(self.tableActions)

        self.widget_2 = QWidget(UserParametersDialog)
        self.widget_2.setObjectName(u"widget_2")
        self.horizontalLayout_2 = QHBoxLayout(self.widget_2)
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.horizontalLayout_2.setContentsMargins(-1, -1, 0, -1)
        self.horizontalSpacer_2 = QSpacerItem(208, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_2.addItem(self.horizontalSpacer_2)

        self.ok = QPushButton(self.widget_2)
        self.ok.setObjectName(u"ok")

        self.horizontalLayout_2.addWidget(self.ok)

        self.cancel = QPushButton(self.widget_2)
        self.cancel.setObjectName(u"cancel")

        self.horizontalLayout_2.addWidget(self.cancel)


        self.verticalLayout.addWidget(self.widget_2)


        self.retranslateUi(UserParametersDialog)

        self.ok.setDefault(True)


        QMetaObject.connectSlotsByName(UserParametersDialog)
    # setupUi

    def retranslateUi(self, UserParametersDialog):
        UserParametersDialog.setWindowTitle(QCoreApplication.translate("UserParametersDialog", u"Edit Parameters", None))
        self.label.setProperty(u"role", QCoreApplication.translate("UserParametersDialog", u"heading", None))
        self.label.setText(QCoreApplication.translate("UserParametersDialog", u"Parameter Values", None))
        self.label_2.setText(QCoreApplication.translate("UserParametersDialog", u"Use SU2 names, such as AOA, or CFL_ADAPT_PARAM[2] for the second value of a list.", None))
        ___qtreewidgetitem = self.parameters.headerItem()
        ___qtreewidgetitem.setText(1, QCoreApplication.translate("UserParametersDialog", u"Value", None));
        ___qtreewidgetitem.setText(0, QCoreApplication.translate("UserParametersDialog", u"Name", None));
        self.add.setText(QCoreApplication.translate("UserParametersDialog", u"Add", None))
        self.remove.setText(QCoreApplication.translate("UserParametersDialog", u"Remove", None))
        self.ok.setText(QCoreApplication.translate("UserParametersDialog", u"OK", None))
        self.cancel.setText(QCoreApplication.translate("UserParametersDialog", u"Cancel", None))
    # retranslateUi

