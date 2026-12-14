from dataclasses import dataclass
import logging

from postgrest.exceptions import APIError

from core.cart import Cart
from core.payments import format_payment_breakdown, normalize_payment_breakdown
from core.supabase_client import get_client
from services.tickets_service import save_order_notes, save_order_payments, save_order_payment

log = logging.getLogger("kiosko")


@dataclass
class OrderResult:
    ticket_number: int
    total: int
    payment_method: str = ""
    payments: list[dict[str, int | str]] | None = None


def create_order(cart: Cart, payment_method="") -> OrderResult:
    if cart.is_empty:
        raise ValueError("El carrito está vacío")

    payments = normalize_payment_breakdown(payment_method, cart.total) if payment_method else []
    method = format_payment_breakdown(payments)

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
        payments=payments,
    )

    # Las observaciones ya van impresas en el ticket; guardarlas es solo para
    # poder reimprimirlo después. Si falta el SQL, el pedido sigue valiendo.
    try:
        save_order_notes(result.ticket_number, cart.items)
    except Exception:
        pass

    # Igual con el método de pago: si la migración no está aplicada, el ticket
    # ya salió con el dato y el pedido no se pierde.
    if payments:
        try:
            save_order_payments(result.ticket_number, payments)
        except Exception:
            log.exception("No se pudo guardar el desglose de pago del ticket #%s", result.ticket_number)
            # Una sola forma sigue siendo compatible con instalaciones que
            # aún no ejecutaron la nueva migración de pagos divididos.
            if len(payments) == 1:
                try:
                    save_order_payment(result.ticket_number, str(payments[0]["method"]))
                except Exception:
                    log.exception("Tampoco se pudo guardar el método de pago tradicional")
    return result
