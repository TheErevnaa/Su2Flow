#!/usr/bin/env python
# -*- coding: utf-8 -*-

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from su2flow_ui.base.graphic.color_scheme import ColormapScheme, getColorTable


class ColorbarWidget(QWidget):
    NUMBER_OF_VALUES = 256
    def __init__(self, scheme: ColormapScheme, width: int, height: int, parent=None):
        super().__init__(parent)
        self._scheme = scheme
        self._width = width
        self._height = height
        self._colorTable = getColorTable(scheme, self.NUMBER_OF_VALUES)
        self.look = None        # (scheme, count) -> the colours of the legend (colormap_truth)

    def paintEvent(self, event):
        painter = QPainter(self)
        rect = self.rect()
        gradient = QLinearGradient(rect.topLeft(), rect.topRight())
        if self.look is not None:       # one block for each colour, as the legend draws them
            colours = self.look(self._scheme, self.NUMBER_OF_VALUES)
            step = rect.width() / len(colours)
            for i, colour in enumerate(colours):
                painter.fillRect(QRectF(i * step, 0, step + 1, rect.height()), QColor.fromRgbF(*colour))
        else:
            for i in range(self.NUMBER_OF_VALUES):
                gradient.setColorAt(i / (self.NUMBER_OF_VALUES-1), QColor.fromRgbF(self._colorTable[i*3], self._colorTable[i*3+1], self._colorTable[i*3+2]))
            painter.fillRect(rect, gradient)

        painter.end()

    def sizeHint(self):
        return self.minimumSizeHint()

    def minimumSizeHint(self):
        return QSize(self._width, self._height)
