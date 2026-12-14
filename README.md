<div align="center">

```text
██╗  ██╗██╗ ██████╗ ███████╗██╗  ██╗ ██████╗ 
██║ ██╔╝██║██╔═══██╗██╔════╝██║ ██╔╝██╔═══██╗
█████╔╝ ██║██║   ██║███████╗█████╔╝ ██║   ██║
██╔═██╗ ██║██║   ██║╚════██║██╔═██╗ ██║   ██║
██║  ██╗██║╚██████╔╝███████║██║  ██╗╚██████╔╝
╚═╝  ╚═╝╚═╝ ╚═════╝ ╚══════╝╚═╝  ╚═╝ ╚═════╝ 
```

### Autoservicio para restaurantes · hecho para vivir en una Raspberry Pi

**Elige ➜ Personaliza ➜ Imprime ➜ Paga con el ticket en la mano**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-Qt_for_Python-41CD52?style=for-the-badge&logo=qt&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/Raspberry_Pi_4-2_GB_RAM-C51A4A?style=for-the-badge&logo=raspberrypi&logoColor=white)
![Estado](https://img.shields.io/badge/estado-en_desarrollo-F5A623?style=for-the-badge)

<br>

[Características](#caracteristicas) · [Arquitectura](#arquitectura) · [Cerebro del stock](#stock) · [Actualización automática](#auto-update) · [Instalación](#instalacion) · [Manual del sistema](MANUAL.md) · [PDF](MANUAL.pdf) · [Seguridad](#seguridad) · [Roadmap](#roadmap)

</div>

---

## ¿Qué es esto?

**Kiosko** es una aplicación de **autoservicio** para restaurantes. Una pantalla táctil conectada a una **Raspberry Pi 4** recibe al cliente: ve el menú por categorías, arma su pedido, personaliza cada plato con **adiciones** y al confirmar sale un **ticket impreso**. Con ese ticket en la mano, el cliente paga en caja. Nada de filas para tomar el pedido.

Detrás hay un cerebro que **no deja vender lo que no existe**: el stock de ingredientes, de productos y de adiciones se controla en tiempo casi real, y el servidor valida todo antes de aceptar un pedido.

> [!NOTE]
> Este repositorio es la **app del cliente** (la que corre en la Raspberry Pi).
> El **panel de administración** (productos, fotos, ingredientes, stock) es una página web en su propio repositorio:
> [`Santromix03/kiosko-admin`](https://github.com/Santromix03/kiosko-admin)

<!--
CAPTURAS (descomenta cuando guardes las imágenes en docs/img/)

<div align="center">
  <img src="docs/img/cliente.png" width="85%" alt="Pantalla del cliente">
  <br><br>
  <img src="docs/img/adiciones.png" width="42%" alt="Selector de adiciones">
  <img src="docs/img/ticket.png" width="42%" alt="Ticket de pedido">
</div>
-->

---

<a id="caracteristicas"></a>
## Características

| Experiencia del cliente | Inteligencia detrás del mostrador |
|---|---|
| Menú por **categorías con íconos** | Stock por **ingredientes** (unidad, gramos o mililitros) |
| Productos con **foto** (descargadas y guardadas en caché local) | Stock **directo** para productos como gaseosas |
| Carrito con botones **＋ / －** y total en vivo; toca **“Tu pedido”** para verlo a pantalla completa | El menú se **refresca solo cada 15 s** con el stock real |
| **Adiciones** en columnas de hasta 5 filas (10 → 2×5, 15 → 3×5), solo las de la categoría; las agotadas se ven marcadas *Agotado* | El carrito **no deja pedir más de lo que hay** y muestra *Agotado* |
| **Observaciones opcionales** por producto, escritas con el teclado táctil de la app | La observación separa las líneas del carrito y **sale impresa en el ticket** |
| **Pago dividido**: combina Efectivo, Nequi, Llave y Bancolombia, asignando un valor a cada uno hasta completar el total | El servidor valida que la suma de los pagos coincida con el total del pedido |
| **Ticket** con número del día, productos **agrupados por categoría** y margen extra antes del corte | Precios y stock **validados en el servidor**, nunca en la pantalla |
| **Tickets del día**: reimprimir o cancelar desde la pantalla | Cancelar **devuelve el stock** y borra el pedido de hoy |
| Diseño minimalista rojo y blanco, pensado para **pantalla táctil** | Cada adición tiene su **propio stock** y categorías permitidas |

---

<a id="arquitectura"></a>
## Arquitectura

```mermaid
flowchart LR
    subgraph PI["Raspberry Pi 4 · 2 GB"]
        APP["App del cliente<br/>Python + PySide6"]
        PRN["Impresora térmica"]
        APP -->|ticket| PRN
    end

    subgraph CLOUD["Supabase"]
        DB[("PostgreSQL<br/>RLS · RPC · triggers")]
        STO["Storage<br/>fotos de productos"]
    end

    ADMIN["Panel de administración<br/>HTML · CSS · JS"]

    APP <-->|menú y create_order| DB
    APP -.->|descarga y cachea| STO
    ADMIN <-->|CRUD y stock| DB
    ADMIN -->|sube fotos| STO
```

### Cómo fluye un pedido

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant A as App (Pi)
    participant S as Supabase
    participant P as Impresora

    C->>A: Toca un producto
    A->>C: Ventana de adiciones (solo las de su categoría)
    C->>A: Marca adiciones y pulsa Confirmar pedido
    A->>C: Permite distribuir el total entre Efectivo/Nequi/Llave/Bancolombia
    C->>A: Asigna los valores y confirma cuando el saldo llega a cero
    A->>S: rpc create_order(productos + adiciones)
    Note over S: Valida precios, stock de ingredientes,<br/>stock directo y stock de adiciones
    S-->>A: Número de ticket + total
    A->>S: rpc save_order_payments (si la migración está aplicada)
    A->>P: Imprime el ticket con el desglose de pagos
    A->>C: Muestra el número de ticket
    C->>C: Paga en caja con el ticket en la mano
```

### Modelo de datos

```mermaid
erDiagram
    categories ||--o{ products : contiene
    products ||--o{ recipe_items : "tiene receta"
    ingredients ||--o{ recipe_items : "se usa en"
    categories ||--o{ addon_categories : permite
    addons ||--o{ addon_categories : "se ofrece en"
    orders ||--o{ order_items : incluye
    order_items ||--o{ order_item_addons : lleva
    products ||--o{ order_items : "se vende como"
    addons ||--o{ order_item_addons : "se vende como"

    products {
        bigint id PK
        text name
        int price
        text stock_mode
        int stock
    }
    ingredients {
        bigint id PK
        text name
        text unit
        numeric stock
    }
    addons {
        bigint id PK
        text name
        int price
        int stock
    }
```

---

<a id="stock"></a>
## El cerebro del stock

Cada producto elige **cómo se controla su stock**:

| Modo | Ideal para | ¿Qué se descuenta al vender? |
|---|---|---|
| `none` | Productos sin control | Nada |
| `direct` | Una gaseosa, una botella | Las unidades del propio producto (lo hace un *trigger*) |
| `recipe` | Hamburguesa, latte | Los ingredientes de la receta (lo hace `create_order`) |

Los ingredientes se miden en **tres unidades**: `unidad` (panes), `g` (café, carne) y `ml` (leche).

> **Hamburguesa:** 1 pan + 1 carne + 20 g lechuga + 1 loncha de queso
>
> **Latte:** 10 g de café molido + 90 ml de leche

El límite que ve el cliente se calcula así:

```text
límite del producto = el menor entre
   · el tope general por producto (20)
   · el stock directo                      (si es de stock directo)
   · ⌊ stock del ingrediente ÷ cantidad ⌋  (por cada ingrediente de la receta)
```

Las **adiciones** (aloe, fibra, té herbal…) funcionan aparte: precio, **stock propio** y una lista de **categorías permitidas**. Un trigger en la base de datos rechaza cualquier combinación inválida, aunque alguien intentara saltarse la interfaz.

<details>
<summary><b>Objetos de la base de datos</b></summary>

<br>

| Objeto | Tipo | Para qué sirve |
|---|---|---|
| `menu_products` | Vista | Menú público con el límite (`max_qty`) ya calculado |
| `create_order(p_items)` | Función RPC | Crea el pedido y descuenta stock, todo en una sola transacción |
| `adjust_addon_stock` | Función RPC | Suma o resta stock de una adición (nunca baja de 0) |
| `adjust_ingredient_stock` | Función RPC | Suma o resta stock de un ingrediente (nunca baja de 0) |
| `apply_direct_stock` | Trigger | Descuenta el stock directo al insertar una línea de pedido |
| `check_addon_category` | Trigger | Impide vender una adición en una categoría no permitida |
| `cancel_ticket(p_order_id)` | Función RPC | Cancela un pedido de hoy, devuelve el stock y borra el ticket (`deploy/tickets_kiosko.sql`) |
| `get_today_tickets()` | Función RPC | Lista los pedidos de hoy con productos, adiciones y observaciones para la pantalla Tickets |
| `save_order_notes(p_ticket_number, p_notes)` | Función RPC | Guarda las observaciones de cada línea al crear el pedido, para que la reimpresión también las muestre |
| `save_order_payment(p_ticket_number, p_method)` | Función RPC | Guarda el método de pago (Efectivo, Nequi, Llave o Bancolombia) para la pantalla Tickets y la reimpresión (`supabase/migrations/add_payment_method.sql`) |
| `save_order_payments(p_ticket_number, p_payments)` | Función RPC | Valida y guarda los medios y valores que completan el total (`supabase/migrations/add_split_payments.sql`) |

</details>

---

<a id="instalacion"></a>
## Instalación

> ¿Solo quieres usarlo o administrarlo? Consulta el **[Manual del sistema](MANUAL.md)** o descárgalo en **[PDF](MANUAL.pdf)**, con la operación diaria, la impresora, el mantenimiento y la solución de problemas.

### Paso 1: Requisitos

- Python **3.11+**
- Un proyecto en [Supabase](https://supabase.com) con el esquema de la base de datos ya creado
- Raspberry Pi OS **64-bit** (el que instala Raspberry Pi Imager) para el despliegue final

### Paso 2: Clonar e instalar

**Windows (desarrollo):**

```powershell
git clone <url-del-repositorio>
cd Kiosko
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / Raspberry Pi:**

```bash
git clone <url-del-repositorio>
cd Kiosko
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt`:

```text
PySide6
supabase
python-dotenv
# python-escpos   ← se agrega al conectar la impresora térmica (en la Pi)
```

### Paso 3: Configurar el entorno

Crea un archivo `.env` en la raíz (**nunca se sube a Git**):

```env
SUPABASE_URL=https://TU-PROYECTO.supabase.co
SUPABASE_ANON_KEY=tu_clave_anon_aqui
NOMBRE_LOCAL=Mi Restaurante
TICKET_WIDTH=32
PRINTER_MODE=file
```

| Variable | Descripción |
|---|---|
| `SUPABASE_URL` | Solo la URL base del proyecto, sin `/rest/v1` ni barra final |
| `SUPABASE_ANON_KEY` | Clave **anon** o *publishable*. Nunca la `service_role` |
| `NOMBRE_LOCAL` | Nombre que aparece en el título y en el ticket |
| `TICKET_WIDTH` | Columnas del ticket: `32` para papel de 58 mm, `48` para 80 mm |
| `PRINTER_MODE` | `file` (guarda en `tickets/`) · `bluetooth` (impresora térmica ESC/POS) |
| `AUTO_UPDATE_ENABLED` | `true` / `false` — activa o desactiva la actualización automática (por defecto `true`) |
| `AUTO_UPDATE_INTERVAL_HOURS` | Cada cuántas horas buscar nuevos releases (por defecto `6`) |
| `AUTO_UPDATE_WINDOW` | Ventana horaria `HH:MM-HH:MM` (ej. `02:00-05:00`). Vacía por defecto = basta la inactividad |
| `AUTO_UPDATE_IDLE_MINUTES` | Minutos sin interacción y con carrito vacío antes de aplicar (por defecto `10`) |
| `AUTO_UPDATE_PRERELEASE` | `true` / `false` — aceptar pre-releases (por defecto `false`) |

### Paso 4: Assets

| Qué | Dónde va | Fuente |
|---|---|---|
| Íconos de categorías (`coffee`, `glass-water`, `hamburger`, `cup-soda`, `utensils`) | `assets/icons/*.svg` | [Lucide](https://lucide.dev) |
| `Poppins-Regular.ttf`, `Poppins-Bold.ttf` | `assets/fonts/` | [Google Fonts](https://fonts.google.com/specimen/Poppins) |
| `PlayfairDisplay-Bold.ttf` | `assets/fonts/` | [Google Fonts](https://fonts.google.com/specimen/Playfair+Display) |

Las fuentes viajan dentro del proyecto para que se vean igual en la Raspberry Pi.

### Paso 5: ¡A correr!

```bash
python main_cliente.py
```

> Para la pantalla **Tickets** (reimprimir / cancelar) y para que las
> **observaciones**, la **categoría** y los **pagos** salgan también
> en la reimpresión, ejecuta una vez `deploy/tickets_kiosko.sql` en
> Supabase → SQL Editor. Si actualizas desde una versión anterior, vuelve a
> pegar el archivo; si vienes de 1.8.2 o antes, aplica también
> `supabase/migrations/add_payment_method.sql` para guardar el método de pago.
> Para pagos divididos, ejecuta también `supabase/migrations/add_split_payments.sql`.
> Sin esa migración el pedido y su primer ticket se generan, pero el desglose
> no se guarda para consultarlo o reimprimirlo desde Tickets.

---

## Stack

| Capa | Tecnología |
|---|---|
| Interfaz | **PySide6** (Qt for Python) + hojas de estilo QSS |
| Backend | **Supabase**: PostgreSQL, RLS, funciones RPC, triggers y Storage |
| Hardware | Raspberry Pi 4 (2 GB) + pantalla táctil + impresora térmica |
| Administración | HTML · CSS · JavaScript puro + Supabase JS |

---

## Estructura del proyecto

```text
Kiosko/
├── main_cliente.py          ← punto de entrada de la app del cliente
├── config.py                ← lee el .env
├── requirements.txt
├── core/                    ← lógica pura, sin interfaz
│   ├── supabase_client.py   ← cliente único de Supabase
│   ├── models.py            ← Category, Product, Addon, CartItem
│   ├── cart.py              ← carrito, límites de stock y adiciones
│   └── workers.py           ← hilos para que la UI nunca se congele
├── services/                ← todo lo que habla con el exterior
│   ├── catalog_service.py   ← menú, productos y adiciones
│   ├── order_service.py     ← envía el pedido (create_order)
│   ├── tickets_service.py   ← tickets del día: listar, reimprimir y cancelar
│   ├── image_cache.py       ← descarga y cachea fotos
│   └── printer_service.py   ← arma e imprime el ticket
├── ui/
│   ├── common/              ← estilos (QSS), widgets y assets reutilizables
│   └── cliente/             ← ventana principal, carrito, detalle del pedido, adiciones y tickets
├── assets/                  ← íconos y fuentes
├── cache/                   ← fotos descargadas (no se sube a Git)
└── tickets/                 ← tickets generados en modo `file` (no se sube a Git)
```

**Regla de oro:** la interfaz **nunca** habla con Supabase directamente. Todo pasa por `services/`, y las llamadas de red corren en hilos aparte.

---

<a id="auto-update"></a>
## Actualización automática

Las instalaciones empaquetadas en Linux/Raspberry Pi y Windows buscan releases nuevos en GitHub (`Santromix03/Kiosko-App`) en segundo plano, validan su integridad con `SHA256SUMS.txt`, cambian de versión y hacen **rollback automático** si la versión nueva falla al arrancar. En Windows, ejecuta `instalar_windows.ps1` desde la carpeta extraída del ZIP: configura `releases/` y el junction `current` que necesita el actualizador. Abrir `Kiosko.exe` directamente desde el ZIP permite usar la app, pero no aplicar actualizaciones automáticamente.

> **Requisito:** el repositorio debe ser **público**. La API de releases y los assets se consultan sin token; si el repositorio es privado, GitHub responde `404` y ninguna Pi verá actualizaciones.

### Estructura en la Pi (`$HOME/Kiosko`)

```text
$HOME/Kiosko/
├── .env                  ← configuración del local (nunca se sobrescribe)
├── cache/                ← imágenes en caché
├── tickets/              ← tickets en modo file
├── logs/
│   ├── kiosko.log        ← errores de la app y tareas en segundo plano
│   └── updater.log       ← registro discreto de actualizaciones
├── releases/
│   ├── v1.8.0/           ← versión anterior (respaldo para rollback)
│   └── v1.8.3/           ← versión nueva
├── current -> releases/v1.8.3   ← enlace simbólico atómico
├── staging/              ← descargas temporales y paquetes verificados
└── update_state.json     ← ETag de GitHub, versión pendiente y versiones fallidas
```

Los accesos directos del escritorio y del autoarranque apuntan siempre a `$HOME/Kiosko/current/Kiosko`, por lo que siguen funcionando después de cada actualización sin usar `sudo`.

### Instalación en Windows para activar actualizaciones

1. Extrae `Kiosko-vX.Y.Z-windows-x64.zip`.
2. Abre PowerShell en la carpeta extraída y ejecuta `powershell -ExecutionPolicy Bypass -File .\instalar_windows.ps1`.
3. Crea `$env:LOCALAPPDATA\Kiosko\.env` usando `.env.example` y configura Supabase.
4. Abre Kiosko desde el acceso directo del escritorio. El instalador conserva `.env`, `cache/` y `tickets/` en `$env:LOCALAPPDATA\Kiosko` y guarda cada versión en `releases/`.

El worker espera a que la app se cierre, cambia el junction `current` y valida el arranque; si falla, vuelve a la versión anterior. Las actualizaciones usan el mismo intervalo, ventana horaria e inactividad configurados por `AUTO_UPDATE_*`.

### Cuándo se descarga y cuándo se aplica

1. **Búsqueda y descarga (en segundo plano):** al iniciar y luego cada `AUTO_UPDATE_INTERVAL_HOURS` horas usando `ETag` (`304 Not Modified` no consume cuota de la API de GitHub). Ignora pre-releases salvo que `AUTO_UPDATE_PRERELEASE=true` y nunca baja a una versión igual o menor.
2. **Verificación obligatoria:** comprueba espacio libre en disco, descarga a `.part` con reintentos y verifica `SHA256SUMS.txt` antes de descomprimir nada en `staging/`.
3. **Aplicación segura:**
   - **Nunca** durante un pedido, con el carrito con ítems, con el diálogo de adiciones abierto o mostrando el ticket.
   - Se aplica al detectar **inactividad** (`AUTO_UPDATE_IDLE_MINUTES` min sin toques y carrito vacío, o en la pantalla de login) **y dentro de `AUTO_UPDATE_WINDOW`** si está configurada (si está vacía, basta la inactividad).
   - También puede aplicarse **al arrancar** (antes de abrir la interfaz) si quedó una actualización pendiente lista en `staging/` y se cumple la ventana horaria.
4. **Rollback automático:** tras cambiar `current`, el actualizador espera que la nueva versión confirme arranque sano (`.startup_ok`). Si falla o se cuelga en los primeros 15 segundos, restaura `current` a la versión anterior, relanza la app vieja y anota la versión mala en `failed_versions` para no volver a intentarla.

### Instalación inicial en una Raspberry Pi

Las Pi con versiones anteriores a esta función se actualizan a mano una única vez.

**Con el paquete del release** (ya incluye el instalador):

```bash
tar -xzf ~/Descargas/Kiosko-vX.Y.Z-linux-arm64.tar.gz
cd ~/Descargas/Kiosko-vX.Y.Z-linux-arm64
chmod +x instalar_pi.sh
./instalar_pi.sh
nano "$HOME/Kiosko/.env"
```

**Desde el repositorio:**

```bash
chmod +x deploy/instalar_pi.sh
./deploy/instalar_pi.sh ~/Descargas/Kiosko-vX.Y.Z-linux-arm64.tar.gz
nano "$HOME/Kiosko/.env"
```

### Migrar una instalación actual desde `Descargas` sin perder `.env`

Si hoy corres la app desde `~/Descargas/Kiosko-vX.Y.Z-linux-arm64` (donde ya tienes tu `.env`, `cache/` o `tickets/`):

```bash
mkdir -p "$HOME/Kiosko/releases" "$HOME/Kiosko/cache" "$HOME/Kiosko/tickets" "$HOME/Kiosko/logs"
cp -a ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/.env "$HOME/Kiosko/.env"
[ -d ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/cache ] && cp -a ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/cache/. "$HOME/Kiosko/cache/"
[ -d ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/tickets ] && cp -a ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/tickets/. "$HOME/Kiosko/tickets/"

chmod +x deploy/instalar_pi.sh
./deploy/instalar_pi.sh ~/Descargas/Kiosko-vNUEVA-linux-arm64.tar.gz
```

Si prefieres usar el instalador que viene dentro del paquete nuevo:

```bash
cd ~/Descargas/Kiosko-vNUEVA-linux-arm64
chmod +x instalar_pi.sh
./instalar_pi.sh
```

### Rollback manual

```bash
ls -1 "$HOME/Kiosko/releases"
ln -sfn releases/vX.Y.Z "$HOME/Kiosko/current"
```

> Cierra la app antes de cambiar el enlace (panel oculto → **Salir del kiosco**) y vuelve a abrirla con `$HOME/Kiosko/iniciar_kiosko.sh`.
>
> Si el release malo sigue publicado, la Pi podría volver a actualizarse. Retíralo en GitHub (bórralo o márcalo como *Pre-release*) o añade su versión a `failed_versions` en `$HOME/Kiosko/update_state.json`.

### ¿Qué pasa si publicas un release malo?

- **Las Pi que aún no lo han descargado:** si lo eliminas en GitHub Releases **o** lo marcas como *Pre-release* (con `AUTO_UPDATE_PRERELEASE=false`), `releases/latest` dejará de devolverlo inmediatamente y las Pi no lo descargarán.
- **Las Pi que lo descargaron pero no arrancó:** el healthcheck ejecuta **rollback automático** a la versión anterior y mete la versión mala en `failed_versions`.
- **Las Pi que sí llegaron a arrancar con el release malo:** publica un release nuevo con parche (ej. `v1.8.3` si la mala fue `v1.8.2`) con el arreglo o revertido, y las Pi se actualizarán solas.

### Modos de prueba sin efectos

Con la app instalada:

```bash
"$HOME/Kiosko/current/Kiosko" --check-update
"$HOME/Kiosko/current/Kiosko" --dry-run-update
```

Con un release recién descomprimido (sin instalar):

```bash
./Kiosko --check-update
./Kiosko --dry-run-update
./Kiosko --dry-run-update --api-base http://127.0.0.1:8765
```

`--check-update` solo consulta GitHub. `--dry-run-update` descarga, verifica el SHA256 y extrae en una carpeta temporal, pero **no** toca `current` ni reinicia nada.

### Pruebas automáticas

```bash
export QT_QPA_PLATFORM=offscreen          # Windows PowerShell: $env:QT_QPA_PLATFORM="offscreen"
python -m tests.test_version_and_check
python -m tests.test_download_and_verify
python -m tests.test_apply_and_rollback
```

Las tres usan servidores HTTP locales y carpetas temporales: no necesitan GitHub, impresora ni Bluetooth.

---

<a id="seguridad"></a>
## Seguridad

- La app usa solo la clave **anon**. La seguridad real vive en las políticas **RLS** de Supabase.
- El público solo puede **leer** el menú, las adiciones activas y sus categorías.
- Los pedidos se crean **únicamente** a través de `create_order`, que calcula el total con los precios de la base de datos. Modificar precios desde la pantalla no sirve.
- Productos, ingredientes, recetas y ventas solo los edita un **administrador autenticado**.
- El bucket de fotos es de lectura pública; subir o borrar requiere sesión de administrador.
- El `.env` está en el `.gitignore`.

> [!WARNING]
> Nunca pongas la clave `service_role` en el código, en el `.env` de la app ni en el repositorio.

> [!IMPORTANT]
> La actualización automática verifica **SHA256**, lo que protege contra descargas corruptas o manipuladas en tránsito, pero **no** contra una cuenta de GitHub comprometida: quien controle el repositorio podría subir un binario alterado y recalcular `SHA256SUMS.txt`. Activa 2FA, protege los tags `v*` y, si necesitas más garantía, firma `SHA256SUMS.txt` con una clave offline (Ed25519/minisign) y verifícala con una clave pública incluida en la app.

---

## Solución de problemas

<details>
<summary><b>PGRST125 · Invalid path specified in request URL</b></summary>

<br>

`SUPABASE_URL` trae una ruta de más. Debe ser solo `https://TU-PROYECTO.supabase.co`, sin `/rest/v1` y sin barra final.

</details>

<details>
<summary><b>No se pudo cargar el menú</b></summary>

<br>

Revisa que el SQL del esquema esté ejecutado (tablas, vista `menu_products`, funciones) y que el `.env` tenga la URL y la clave correctas.

</details>

<details>
<summary><b>Failed building wheel for PyYAML (en Windows)</b></summary>

<br>

Viene de `python-escpos`. Esa librería solo hace falta con la impresora térmica real, así que instálala **únicamente en la Raspberry Pi**.

</details>

<details>
<summary><b>"Sin stock suficiente de: …" al confirmar</b></summary>

<br>

Otro pedido se llevó las últimas unidades antes de confirmar. Es normal: el servidor tiene la última palabra y el menú se refresca solo cada 15 segundos.

</details>

<details>
<summary><b>Categorías sin ícono, productos sin foto o letra diferente</b></summary>

<br>

Faltan archivos en `assets/icons/` o `assets/fonts/`. Los productos sin foto muestran *Sin imagen*.

</details>

<details>
<summary><b>La app no detecta actualizaciones</b></summary>

<br>

Revisa `$HOME/Kiosko/logs/updater.log`. Si dice `HTTP 404`, el repositorio está privado o el nombre en `AUTO_UPDATE_REPO` es incorrecto. Si dice `rate_limited`, espera a que GitHub reinicie la cuota. Si dice `no_release`, todavía no hay un release estable publicado.

</details>

<details>
<summary><b>El paquete se rechaza por SHA256</b></summary>

<br>

La descarga llegó incompleta o el `SHA256SUMS.txt` no corresponde al archivo. La app no extrae ni ejecuta nada en ese caso. Vuelve a intentarlo y, si sigue, vuelve a publicar el release con sus assets y sumas generadas por el workflow.

</details>

<details>
<summary><b>El release falla al publicarse en GitHub Actions</b></summary>

<br>

Si el error es `Artifact storage quota has been hit`, borra artefactos viejos en **Actions → Artifacts** o deja que expire la retención de 1 día que trae el workflow. Los builds pueden haber terminado bien; lo que falla es la subida de artefactos.

</details>

---

<a id="roadmap"></a>
## Roadmap

- [x] Menú por categorías con íconos y fotos
- [x] Carrito con límites de stock y refresco automático
- [x] Adiciones con stock propio y categorías permitidas
- [x] Stock por ingredientes (unidad, g, ml) y stock directo
- [x] Ticket con número diario, vista previa e impresión a archivo o consola
- [x] **Tickets del día** en el kiosco: reimprimir y cancelar con devolución de stock
- [x] **Observaciones opcionales** por producto con teclado táctil, impresas en el ticket
- [x] **Detalle del pedido a pantalla completa**, con cantidades y su X para volver
- [x] Ticket con **encabezados de categoría** y más espacio antes del corte
- [x] **Actualización automática** desde GitHub Releases, con SHA256 y rollback
- [x] Panel de administración web (repositorio aparte)
- [ ] Impresión en **impresora térmica ESC/POS** desde la Pi
- [ ] **Modo kiosco**: pantalla completa y reinicio del pedido por inactividad
- [ ] **Autoarranque** en la Raspberry Pi al encender
- [ ] **Ventas del día** en el panel de administración
- [ ] Consolidar todo el SQL en `database/schema.sql`
- [ ] Pruebas automáticas de la lógica del carrito

---

## Créditos

- Íconos por [Lucide](https://lucide.dev) (licencia ISC)
- Tipografías **Poppins** y **Playfair Display** (licencia OFL)
- [Qt for Python](https://doc.qt.io/qtforpython-6/) · [Supabase](https://supabase.com)

<div align="center">

<br>

**Hecho con café, mucho Python y un poquito de caos por [Santromix03](https://github.com/Santromix03) y el equipo**

<sub>Proyecto académico · en construcción constante</sub>

</div>
