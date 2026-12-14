"""Métodos de pago que el kiosco ofrece antes de confirmar el pedido."""

PAYMENT_METHODS = ("Efectivo", "Nequi", "Llave", "Bancolombia")


def normalize_payment_method(value: str | None) -> str:
    """Devuelve el método tal como está escrito en la lista o cadena vacía."""
    text = (value or "").strip()
    for method in PAYMENT_METHODS:
        if text.casefold() == method.casefold():
            return method
    return ""


def normalize_payment_breakdown(values, total: int) -> list[dict[str, int | str]]:
    """Valida que los medios únicos sumen exactamente el total del pedido."""
    if isinstance(values, str):  # compatibilidad con create_order(cart, "Nequi")
        method = normalize_payment_method(values)
        values = [{"method": method, "amount": total}] if method else []

    normalized = []
    seen = set()
    for item in values or []:
        method = normalize_payment_method(item.get("method"))
        amount = item.get("amount")
        if not method:
            raise ValueError("Selecciona un método de pago válido")
        if method in seen:
            raise ValueError(f"El método {method} aparece más de una vez")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise ValueError(f"Escribe un valor mayor que cero para {method}")
        seen.add(method)
        normalized.append({"method": method, "amount": amount})

    if sum(item["amount"] for item in normalized) != int(total):
        raise ValueError("Los valores de pago deben completar exactamente el total")
    return normalized


def format_payment_breakdown(values) -> str:
    """Texto compacto para imprimir y mostrar en la lista de tickets."""
    parts = []
    for item in values or []:
        method = normalize_payment_method(item.get("method"))
        amount = int(item.get("amount") or 0)
        if method and amount > 0:
            formatted = f"${amount:,}".replace(",", ".")
            parts.append(f"{method} {formatted}")
    return " · ".join(parts)
