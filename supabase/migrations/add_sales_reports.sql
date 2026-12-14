-- ============================================================
--  KIOSKO — Reportes de venta
--  Ejecutar en: Supabase → SQL Editor
--  No requiere cambios en la app de Python.
-- ============================================================


-- ============================================================
-- 1. VISTA: resumen por día  →  v_daily_sales
--    La admin puede consultar esta vista directamente con:
--      SELECT * FROM v_daily_sales ORDER BY date DESC
-- ============================================================
CREATE OR REPLACE VIEW v_daily_sales AS
SELECT
    o.order_date                                        AS date,
    COUNT(o.id)                                         AS total_orders,
    SUM(o.total)                                        AS total_revenue,
    ROUND(AVG(o.total))::int                            AS avg_order_value,
    MIN(o.total)                                        AS min_order,
    MAX(o.total)                                        AS max_order,
    -- Artículos vendidos en el día (suma de cantidades)
    COALESCE(
        (SELECT SUM(oi.quantity)
         FROM   order_items oi
         JOIN   orders o2 ON o2.id = oi.order_id
         WHERE  o2.order_date = o.order_date), 0
    )                                                   AS total_items_sold
FROM  orders o
GROUP BY o.order_date
ORDER BY o.order_date DESC;


-- ============================================================
-- 2. FUNCIÓN: reporte detallado de un día  →  get_daily_report(date)
--    Devuelve un JSON con:
--      - resumen del día
--      - productos más vendidos (top 10)
--      - adiciones más pedidas (top 10)
--      - lista de órdenes del día
--
--    Uso desde la admin:
--      SELECT get_daily_report('2025-11-12');
--    O vía Supabase JS SDK:
--      supabase.rpc('get_daily_report', { p_date: '2025-11-12' })
-- ============================================================
CREATE OR REPLACE FUNCTION get_daily_report(p_date date)
RETURNS json
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    v_summary      json;
    v_top_products json;
    v_top_addons   json;
    v_orders       json;
BEGIN
    -- 2a. Resumen del día
    SELECT json_build_object(
        'date',            p_date,
        'total_orders',    COUNT(id),
        'total_revenue',   COALESCE(SUM(total), 0),
        'avg_order_value', COALESCE(ROUND(AVG(total))::int, 0),
        'min_order',       COALESCE(MIN(total), 0),
        'max_order',       COALESCE(MAX(total), 0)
    )
    INTO v_summary
    FROM orders
    WHERE order_date = p_date;

    -- 2b. Productos más vendidos en el día
    SELECT json_agg(row ORDER BY row.total_qty DESC)
    INTO   v_top_products
    FROM (
        SELECT
            oi.product_id,
            oi.name                         AS product_name,
            SUM(oi.quantity)                AS total_qty,
            SUM(oi.unit_price * oi.quantity) AS total_revenue
        FROM   order_items  oi
        JOIN   orders        o  ON o.id = oi.order_id
        WHERE  o.order_date = p_date
        GROUP  BY oi.product_id, oi.name
        ORDER  BY total_qty DESC
        LIMIT  10
    ) row;

    -- 2c. Adiciones más pedidas en el día
    SELECT json_agg(row ORDER BY row.total_qty DESC)
    INTO   v_top_addons
    FROM (
        SELECT
            oia.addon_id,
            oia.name                          AS addon_name,
            SUM(oi.quantity)                  AS total_qty,
            SUM(oia.unit_price * oi.quantity) AS total_revenue
        FROM   order_item_addons oia
        JOIN   order_items       oi  ON oi.id = oia.order_item_id
        JOIN   orders             o  ON o.id  = oi.order_id
        WHERE  o.order_date = p_date
        GROUP  BY oia.addon_id, oia.name
        ORDER  BY total_qty DESC
        LIMIT  10
    ) row;

    -- 2d. Lista de órdenes del día con sus líneas
    SELECT json_agg(
        json_build_object(
            'id',            o.id,
            'ticket_number', o.ticket_number,
            'total',         o.total,
            'created_at',    o.created_at,
            'items',         (
                SELECT json_agg(
                    json_build_object(
                        'product_id',   oi.product_id,
                        'name',         oi.name,
                        'quantity',     oi.quantity,
                        'unit_price',   oi.unit_price,
                        'addons', (
                            SELECT json_agg(
                                json_build_object(
                                    'addon_id',   oia.addon_id,
                                    'name',       oia.name,
                                    'unit_price', oia.unit_price
                                )
                            )
                            FROM order_item_addons oia
                            WHERE oia.order_item_id = oi.id
                        )
                    )
                )
                FROM order_items oi
                WHERE oi.order_id = o.id
            )
        )
        ORDER BY o.created_at
    )
    INTO v_orders
    FROM orders o
    WHERE o.order_date = p_date;

    RETURN json_build_object(
        'summary',      v_summary,
        'top_products', COALESCE(v_top_products, '[]'::json),
        'top_addons',   COALESCE(v_top_addons,   '[]'::json),
        'orders',       COALESCE(v_orders,        '[]'::json)
    );
END;
$$;


-- ============================================================
-- 3. FUNCIÓN: rango de fechas  →  get_sales_range(desde, hasta)
--    Para gráficas de tendencia en la admin.
--    Uso:
--      SELECT get_sales_range('2025-11-01', '2025-11-12');
--    O vía SDK:
--      supabase.rpc('get_sales_range', { p_from: '...', p_to: '...' })
-- ============================================================
CREATE OR REPLACE FUNCTION get_sales_range(p_from date, p_to date)
RETURNS json
LANGUAGE sql
STABLE
SECURITY DEFINER
AS $$
    SELECT json_agg(row ORDER BY row.date)
    FROM (
        SELECT
            order_date            AS date,
            COUNT(id)             AS total_orders,
            COALESCE(SUM(total), 0) AS total_revenue,
            COALESCE(ROUND(AVG(total))::int, 0) AS avg_order_value
        FROM  orders
        WHERE order_date BETWEEN p_from AND p_to
        GROUP BY order_date
        ORDER BY order_date
    ) row;
$$;


-- ============================================================
-- 4. RLS — las tres funciones usan SECURITY DEFINER,
--    así que el rol anon puede llamarlas sin necesitar
--    acceso directo a las tablas.
--    Si tu admin usa el rol `service_role` esto no hace falta,
--    pero si usa el cliente público (anon), ejecuta esto:
-- ============================================================
GRANT EXECUTE ON FUNCTION get_daily_report(date)      TO anon, authenticated;
GRANT EXECUTE ON FUNCTION get_sales_range(date, date) TO anon, authenticated;

-- La vista v_daily_sales sí requiere que RLS de `orders` lo permita.
-- Si orders tiene RLS activo para anon, agrega:
--   GRANT SELECT ON v_daily_sales TO anon, authenticated;
-- Si tu admin usa service_role (recomendado), no es necesario.
