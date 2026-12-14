from dataclasses import dataclass

from postgrest.exceptions import APIError

from core.cart import Cart
from core.payments import normalize_payment_method
from core.supabase_client import get_client
from services.tickets_service import save_order_notes, save_order_payment


@dataclass
class OrderResult:
    ticket_number: int
    total: int
    payment_method: str = ""


def create_order(cart: Cart, payment_method: str = "") -> OrderResult:
    if cart.is_empty:
        raise ValueError("El carrito está vacío")

    method = normalize_payment_method(payment_method)

    try:
        resp = get_client().rpc(
            "create_order", {"p_items": cart.to_order_payload()}
        ).execute()
    except APIError as e:
        raise ValueError(getattr(e, "message", str(e))) from e

    row = resp.data[0] if isinstance(resp.data, list) else resp.data
    result = OrderResult(
        ticket_number=row["out_ticket"],
        total=row["out_total"],
        payment_method=method,
    )

    # Las observaciones ya van impresas en el ticket; guardarlas es solo para
    # poder reimprimirlo después. Si falta el SQL, el pedido sigue valiendo.
    try:
        save_order_notes(result.ticket_number, cart.items)
    except Exception:
        pass

    # Igual con el método de pago: si la migración no está aplicada, el ticket
    # ya salió con el dato y el pedido no se pierde.
    if method:
        try:
            save_order_payment(result.ticket_number, method)
        except Exception:
            pass
    return result