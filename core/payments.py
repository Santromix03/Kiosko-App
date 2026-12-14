"""Métodos de pago que el kiosco ofrece antes de confirmar el pedido."""

PAYMENT_METHODS = ("Efectivo", "Nequi", "Llave", "Bancolombia")


def normalize_payment_method(value: str | None) -> str:
    """Devuelve el método tal como está escrito en la lista o cadena vacía."""
    text = (value or "").strip()
    for method in PAYMENT_METHODS:
        if text.casefold() == method.casefold():
            return method
    return ""
