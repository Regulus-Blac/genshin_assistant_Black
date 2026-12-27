"""Keep unselected form controls from consuming the page's wheel events."""
from weakref import ref

from PyQt5.QtCore import QEvent, QObject, Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QComboBox,
    QPlainTextEdit, QScrollBar, QTextEdit,
)

_FIELDS = (QComboBox, QAbstractSpinBox, QAbstractSlider, QPlainTextEdit, QTextEdit, QAbstractItemView)


def _field(widget):
    while widget is not None:
        if isinstance(widget, QScrollBar):
            return None
        if isinstance(widget, _FIELDS):
            return widget
        widget = widget.parentWidget()
    return None


class WheelGuard(QObject):
    selected = None

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and hasattr(obj, "parentWidget"):
            target = _field(obj)
            self.selected = ref(target) if target else None
        elif kind == QEvent.FocusIn and isinstance(obj, _FIELDS):
            if event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.MouseFocusReason):
                self.selected = ref(obj)
        elif kind == QEvent.Wheel and hasattr(obj, "parentWidget"):
            field = _field(obj)
            if field is None or field.window().windowType() == Qt.Popup:
                return False
            if not self.selected or field is not self.selected() or not field.hasFocus():
                event.ignore()
                return True
        elif kind == QEvent.Show and isinstance(obj, _FIELDS) and obj.focusPolicy() == Qt.WheelFocus:
            obj.setFocusPolicy(Qt.StrongFocus)
        return False
