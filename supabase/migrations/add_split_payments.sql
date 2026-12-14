-- Guarda pagos divididos en orders.payment_method (texto legible para reportes
-- y reimpresión) y valida que la suma coincida con orders.total.
-- Ejecutar una vez después de tickets_kiosko.sql / add_payment_method.sql.

alter table public.orders
  add column if not exists payment_method text;

create or replace function public.save_order_payments(
  p_ticket_number bigint,
  p_payments jsonb
)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  v_order bigint;
  v_total bigint;
  v_sum bigint := 0;
  v_payment jsonb;
  v_method text;
  v_amount bigint;
  v_amount_text text;
  v_amount_label text;
  v_summary text := '';
  v_seen text[] := array[]::text[];
begin
  if coalesce(public.my_role(), 'ninguno') not in ('admin', 'employee') then
    raise exception 'Solo un empleado activo puede guardar el pago';
  end if;

  select id, total into v_order, v_total
    from public.orders
   where ticket_number = p_ticket_number
     and order_date = (now() at time zone 'America/Bogota')::date
   order by created_at desc
   limit 1
   for update;

  if v_order is null then
    return;
  end if;

  if jsonb_typeof(p_payments) is distinct from 'array' then
    raise exception 'Formato de pagos inválido';
  end if;
  if jsonb_array_length(p_payments) = 0 then
    raise exception 'Debes enviar al menos un método de pago';
  end if;

  for v_payment in select value from jsonb_array_elements(p_payments)
  loop
    if jsonb_typeof(v_payment) is distinct from 'object' then
      raise exception 'Formato de pago inválido';
    end if;

    v_method := trim(coalesce(v_payment->>'method', ''));
    v_amount_text := coalesce(v_payment->>'amount', '');
    if v_method not in ('Efectivo', 'Nequi', 'Llave', 'Bancolombia') then
      raise exception 'Método de pago inválido: %', v_method;
    end if;
    if v_method = any(v_seen) then
      raise exception 'El método % aparece más de una vez', v_method;
    end if;
    if v_amount_text !~ '^[1-9][0-9]*$' then
      raise exception 'El valor de % debe ser un entero mayor que cero', v_method;
    end if;

    v_amount := v_amount_text::bigint;
    v_seen := array_append(v_seen, v_method);
    v_sum := v_sum + v_amount;
    if v_sum > v_total then
      raise exception 'Los pagos superan el total del pedido';
    end if;

    -- Formato de miles colombiano, independiente de la configuración regional de PostgreSQL.
    v_amount_text := v_amount::text;
    v_amount_label := '';
    while length(v_amount_text) > 3 loop
      v_amount_label := '.' || right(v_amount_text, 3) || v_amount_label;
      v_amount_text := left(v_amount_text, length(v_amount_text) - 3);
    end loop;
    v_amount_label := '$' || v_amount_text || v_amount_label;
    v_summary := concat_ws(' · ', nullif(v_summary, ''), v_method || ' ' || v_amount_label);
  end loop;

  if v_sum <> v_total then
    raise exception 'Los pagos suman %, pero el total del pedido es %', v_sum, v_total;
  end if;

  update public.orders
     set payment_method = v_summary
   where id = v_order;
end;
$$;

revoke all on function public.save_order_payments(bigint, jsonb) from public, anon;
grant execute on function public.save_order_payments(bigint, jsonb) to authenticated;
