"""Boxes for a decimal number that read a typed or pasted comma as the decimal point. Qt takes it for a separator of
thousands, or drops it, and reads 0,05 as 5."""
from PySide6 import QtCore, QtGui, QtWidgets


class DecimalValidator(QtGui.QDoubleValidator):
    """For a line edit whose text float() reads."""
    def __init__(self, *args):
        super().__init__(*args)
        self.setLocale(QtCore.QLocale.c())

    def validate(self, text, pos):
        return super().validate(text.replace(",", "."), pos)


class DecimalSpinBox(QtWidgets.QDoubleSpinBox):
    def validate(self, text, pos):
        return super().validate(text.replace(",", self.locale().decimalPoint()), pos)
