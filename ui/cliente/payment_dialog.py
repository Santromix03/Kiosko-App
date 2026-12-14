from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QVBoxLayout,
)

from core.payments import PAYMENT_METHODS
from ui.common.widgets import format_price


class PaymentDialog(QDialog):
    """Pregunta cómo va a pagar el cliente antes de crear el pedido."""

    def __init__(self, total: int, parent=None):
        super().__init__(parent)
        self.method = ""
        self.setWindowTitle("Método de pago")
        self.setObjectName("PaymentDialog")
        self.setModal(True)
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

        title = QLabel("¿CÓMO VAS A PAGAR?")
        title.setObjectName("PaymentTitle")
        subtitle = QLabel("Elige el método y confirma tu pedido.")
        subtitle.setObjectName("PaymentSub")
        for label in (title, subtitle):
            label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(title)
        texts.addWidget(subtitle)

        self.close_btn = QPushButton("X")
        self.close_btn.setObjectName("ExitButton")
        self.close_btn.setFixedSize(44, 44)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Volver al menú")
        self.close_btn.clicked.connect(self.reject)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addLayout(texts, 1)
        head.addWidget(self.close_btn, 0, Qt.AlignTop)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        options = QGridLayout()
        options.setSpacing(12)
        for index, method in enumerate(PAYMENT_METHODS):
            button = QPushButton(method)
            button.setObjectName("PaymentOption")
            button.setCheckable(True)
            button.setMinimumHeight(76)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, m=method: self._select(m))
            self.group.addButton(button)
            options.addWidget(button, index // 2, index % 2)

        total_caption = QLabel("Total a pagar")
        total_caption.setObjectName("PaymentTotalLabel")
        self.total_label = QLabel(format_price(total))
        self.total_label.setObjectName("PaymentTotal")

        self.confirm = QPushButton("Confirmar pedido")
        self.confirm.setObjectName("ConfirmButton")
        self.confirm.setMinimumHeight(52)
        self.confirm.setMinimumWidth(250)
        self.confirm.setEnabled(False)
        self.confirm.setCursor(Qt.PointingHandCursor)
        self.confirm.clicked.connect(self.accept)

        back = QPushButton("Volver al menú")
        back.setObjectName("ClearButton")
        back.setMinimumHeight(52)
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self.reject)

        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer.addWidget(total_caption)
        footer.addWidget(self.total_label)
        footer.addStretch(1)
        footer.addWidget(back)
        footer.addWidget(self.confirm)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(14)
        layout.addLayout(head)
        layout.addLayout(options, 1)
        layout.addLayout(footer)

    def _select(self, method: str):
        self.method = method
        self.confirm.setEnabled(True)
        self.confirm.setText(f"Confirmar pedido · {method}")

    def accept(self):
        if not self.method:
            return
        super().accept()

    def run_fullscreen(self):
        self.showFullScreen()
        return self.exec()
