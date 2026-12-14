from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

import config
from core.payments import PAYMENT_METHODS
from ui.common.widgets import format_price


class PaymentDialog(QDialog):
    """Distribuye el total entre uno o varios medios de pago."""

    def __init__(self, total: int, parent=None):
        super().__init__(parent)
        self.total = max(0, int(total))
        self._amounts = {method: 0 for method in PAYMENT_METHODS}
        self._checks = {}
        self._inputs = {}
        self._active_method = None
        self._replace_amount = True

        self.setWindowTitle("Método de pago")
        self.setObjectName("PaymentDialog")
        self.setModal(True)
        self.setWindowFlag(Qt.FramelessWindowHint, config.KIOSK_FULLSCREEN)

        title = QLabel("¿CÓMO VAS A PAGAR?")
        title.setObjectName("PaymentTitle")
        subtitle = QLabel("Selecciona uno o varios medios y asigna cada valor con el teclado numérico.")
        subtitle.setObjectName("PaymentSub")
        title.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        subtitle.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        text_box = QVBoxLayout()
        text_box.setSpacing(0)
        text_box.addWidget(title)
        text_box.addWidget(subtitle)

        self.close_btn = QPushButton("X")
        self.close_btn.setObjectName("ExitButton")
        self.close_btn.setFixedSize(44, 44)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Volver al menú")
        self.close_btn.clicked.connect(self.reject)

        head = QHBoxLayout()
        head.addLayout(text_box, 1)
        head.addWidget(self.close_btn, 0, Qt.AlignTop)

        options = QGridLayout()
        options.setHorizontalSpacing(14)
        options.setVerticalSpacing(4)
        for index, method in enumerate(PAYMENT_METHODS):
            row = QHBoxLayout()
            row.setSpacing(8)
            check = QCheckBox(method)
            check.setObjectName("PaymentMethodCheck")
            check.setMinimumHeight(40)
            check.setCursor(Qt.PointingHandCursor)
            amount = QLineEdit()
            amount.setObjectName("PaymentAmount")
            amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            amount.setReadOnly(True)  # la Pi usa el teclado táctil de abajo
            amount.setFocusPolicy(Qt.StrongFocus)
            amount.setPlaceholderText("Monto")
            amount.setMinimumHeight(40)
            amount.setMaximumWidth(145)
            amount.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9.]*"), amount))
            amount.setEnabled(False)
            amount.installEventFilter(self)
            check.toggled.connect(lambda checked, m=method: self._toggle_method(m, checked))
            row.addWidget(check, 1)
            row.addWidget(QLabel("$"))
            row.addWidget(amount)
            options.addLayout(row, index // 2, index % 2)
            self._checks[method] = check
            self._inputs[method] = amount

        keyboard_host = QWidget()
        keyboard = QGridLayout(keyboard_host)
        keyboard.setContentsMargins(0, 0, 0, 0)
        keyboard.setSpacing(4)
        for column in range(3):
            keyboard.setColumnStretch(column, 1)
        keys = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "Borrar", "0", "Borrar 1")
        for index, key in enumerate(keys):
            button = QPushButton(key)
            button.setObjectName("PaymentKey")
            button.setMinimumHeight(38)
            button.setCursor(Qt.PointingHandCursor)
            if key == "Borrar":
                button.clicked.connect(self._clear_amount)
            elif key == "Borrar 1":
                button.clicked.connect(self._backspace_amount)
            else:
                button.clicked.connect(lambda _=False, digit=key: self._append_digit(digit))
            keyboard.addWidget(button, index // 3, index % 3)
        keyboard_host.setMaximumWidth(390)
        keyboard_host.setMinimumWidth(320)
        keyboard_host.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        self.total_value = QLabel(format_price(self.total))
        self.total_value.setObjectName("PaymentTotal")
        self.remaining_value = QLabel(format_price(self.total))
        self.remaining_value.setObjectName("PaymentRemaining")
        stats = QHBoxLayout()
        total_box = QVBoxLayout()
        total_box.addWidget(QLabel("Total de la compra"))
        total_box.addWidget(self.total_value)
        remaining_box = QVBoxLayout()
        remaining_box.addWidget(QLabel("Falta por asignar"))
        remaining_box.addWidget(self.remaining_value)
        stats.addLayout(total_box)
        stats.addStretch(1)
        stats.addLayout(remaining_box)

        back = QPushButton("Volver al menú")
        back.setObjectName("ClearButton")
        back.setMinimumHeight(44)
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self.reject)
        self.confirm = QPushButton("Confirmar pedido")
        self.confirm.setObjectName("ConfirmButton")
        self.confirm.setMinimumHeight(44)
        self.confirm.setMinimumWidth(220)
        self.confirm.setEnabled(False)
        self.confirm.setCursor(Qt.PointingHandCursor)
        self.confirm.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addWidget(back)
        footer.addStretch(1)
        footer.addWidget(self.confirm)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(5)
        layout.addLayout(head)
        layout.addLayout(options)
        layout.addWidget(keyboard_host, 0, Qt.AlignHCenter)
        layout.addStretch(1)
        layout.addLayout(stats)
        layout.addLayout(footer)

        # Al marcar el primer medio, se asigna automáticamente el saldo completo.
        self._refresh_summary()

    @property
    def payments(self) -> list[dict[str, int | str]]:
        return [
            {"method": method, "amount": self._amounts[method]}
            for method in PAYMENT_METHODS
            if self._checks[method].isChecked() and self._amounts[method] > 0
        ]

    @property
    def method(self) -> str:
        """Compatibilidad para pantallas o utilidades antiguas."""
        return self.payments[0]["method"] if len(self.payments) == 1 else ""

    def _format_amount(self, amount: int) -> str:
        return f"{amount:,}".replace(",", ".") if amount else ""

    def _set_amount(self, method: str, amount: int):
        self._amounts[method] = max(0, int(amount))
        self._inputs[method].setText(self._format_amount(self._amounts[method]))

    def _toggle_method(self, method: str, checked: bool):
        self._inputs[method].setEnabled(checked)
        if checked:
            self._active_method = method
            if self._amounts[method] == 0:
                self._set_amount(method, self._remaining())
            self._replace_amount = True
        else:
            self._set_amount(method, 0)
            if self._active_method == method:
                self._active_method = next(
                    (m for m in PAYMENT_METHODS if self._checks[m].isChecked()), None
                )
                self._replace_amount = True
        self._refresh_summary()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonPress:
            method = next((m for m, edit in self._inputs.items() if edit is watched), None)
            if method is not None and self._checks[method].isChecked():
                self._active_method = method
                self._replace_amount = True
        return super().eventFilter(watched, event)

    def _remaining(self) -> int:
        return self.total - sum(self._amounts.values())

    def _refresh_summary(self):
        remaining = self._remaining()
        self.remaining_value.setText(format_price(remaining))
        self.confirm.setEnabled(remaining == 0 and bool(self.payments))

    def _active_limit(self) -> int:
        if self._active_method is None:
            return 0
        others = sum(v for m, v in self._amounts.items() if m != self._active_method)
        return max(0, self.total - others)

    def _append_digit(self, digit: str):
        method = self._active_method
        if method is None or not self._checks[method].isChecked():
            return
        current = 0 if self._replace_amount else self._amounts[method]
        candidate = int(f"{current}{digit}") if current else int(digit)
        if candidate > self._active_limit():
            return
        self._set_amount(method, candidate)
        self._replace_amount = False
        self._refresh_summary()

    def _clear_amount(self):
        method = self._active_method
        if method is None:
            return
        self._set_amount(method, 0)
        self._replace_amount = False
        self._refresh_summary()

    def _backspace_amount(self):
        method = self._active_method
        if method is None:
            return
        current = str(self._amounts[method])
        candidate = int(current[:-1] or "0")
        self._set_amount(method, min(candidate, self._active_limit()))
        self._replace_amount = False
        self._refresh_summary()

    def accept(self):
        if self._remaining() != 0 or not self.payments:
            return
        super().accept()

    def run_fullscreen(self):
        self.showFullScreen()
        return self.exec()
