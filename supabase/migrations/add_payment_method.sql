-- ╔══════════════════════════════════════════════════════════════╗
-- ║  Kiosko · método de pago del pedido                          ║
-- ║                                                              ║
-- ║  Ejecutar UNA VEZ en Supabase → SQL Editor.                  ║
-- ║  Es idempotente: se puede volver a pegar sin problema.       ║
-- ║                                                              ║
-- ║  Qué hace:                                                   ║
-- ║   1. Agrega orders.payment_method (Efectivo/Nequi/Llave/     ║
-- ║      Bancolombia).                                           ║
-- ║   2. Crea save_order_payment() para guardarlo tras crear el  ║
-- ║      pedido, sin tocar create_order().                       ║
-- ║   3. Actualiza get_today_tickets() para que la reimpresión   ║
-- ║      incluya el método de pago.                              ║
-- ╚══════════════════════════════════════════════════════════════╝

alter table public.orders
  add column if not exists payment_method text;

-- ---------- 1) Guardar el método de pago del pedido recién creado ----------
create or replace function public.save_order_payment(
  p_ticket_number bigint,
  p_method text
)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  v_order bigint;
  v_method text := trim(coalesce(p_method, ''));
begin
  if coalesce(public.my_role(), 'ninguno') not in ('admin', 'employee') then
    raise exception 'Solo un empleado activo puede guardar el método de pago';
  end if;

  if v_method not in ('Efectivo', 'Nequi', 'Llave', 'Bancolombia') then
    raise exception 'Método de pago inválido: %', p_method;
  end if;

  -- El pedido más reciente de hoy con ese número de ticket
  select id into v_order
    from public.orders
   where ticket_number = p_ticket_number
     and order_date = (now() at time zone 'America/Bogota')::date
   order by created_at desc
   limit 1;

  if v_order is null then
    return;                     -- el ticket ya salió impreso con el dato
  end if;

  update public.orders
     set payment_method = v_method
   where id = v_order;
end;
$$;

-- ---------- 2) Pedidos de hoy (ahora con método de pago) ----------
create or replace function public.get_today_tickets()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_day date := (now() at time zone 'America/Bogota')::date;
  v_tickets jsonb;
begin
  if coalesce(public.my_role(), 'ninguno') not in ('admin', 'employee') then
    raise exception 'Solo un empleado activo puede ver los tickets';
  end if;

  select coalesce(jsonb_agg(ticket order by num), '[]'::jsonb)
    into v_tickets
    from (
      select o.ticket_number as num,
             jsonb_build_object(
               'id', o.id,
               'ticket_number', o.ticket_number,
               'created_at', o.created_at,
               'total', o.total,
               'payment_method', coalesce(o.payment_method, ''),
               'items', coalesce((
                 select jsonb_agg(
                          jsonb_build_object(
                            'name', oi.name,
                            'quantity', oi.quantity,
                            'unit_price', oi.unit_price,
                            'note', oi.note,
                            'category', coalesce((
                              select c.name
                                from public.products p
                                join public.categories c on c.id = p.category_id
                               where p.id = oi.product_id
                            ), ''),
                            'addons', coalesce((
                              select jsonb_agg(
                                       jsonb_build_object(
                                         'name', a.name,
                                         'unit_price', a.unit_price
                                       ) order by a.name)
                                from public.order_item_addons a
                               where a.order_item_id = oi.id
                            ), '[]'::jsonb)
                          ) order by oi.id)
                   from public.order_items oi
                  where oi.order_id = o.id
               ), '[]'::jsonb)
             ) as ticket
        from public.orders o
       where o.order_date = v_day
    ) s;

  return v_tickets;
end;
$$;

-- ---------- Permisos ----------
revoke all on function public.save_order_payment(bigint, text) from public, anon;
grant execute on function public.save_order_payment(bigint, text) to authenticated;

revoke all on function public.get_today_tickets() from public, anon;
grant execute on function public.get_today_tickets() to authenticated;

-- Comprobación rápida (opcional):
--   select payment_method from public.orders order by created_at desc limit 5;
