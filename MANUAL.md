# Manual del sistema · Kiosko

**Sistema de autoservicio de pedidos para restaurantes**

| Dato | Valor |
|---|---|
| Versión del sistema | **1.8.8** |
| Fecha de actualización | 14 de diciembre de 2026 |
| Aplicación del kiosco | Python + PySide6 (Raspberry Pi) |
| Base de datos | Supabase (PostgreSQL) |
| Panel administrativo | Repositorio aparte: [Santromix03/kiosko-admin](https://github.com/Santromix03/kiosko-admin) |
| Pantalla objetivo | 800 × 480 px (táctil de 7") |

Este manual explica cómo instalar, configurar, operar, mantener y actualizar el sistema. Está pensado para dos públicos:

- **Personal del restaurante:** cómo tomar pedidos, imprimir tickets, reimprimir, cancelar y cerrar turno.
- **Responsable técnico:** instalación en la Raspberry Pi, configuración de Supabase, impresora, respaldos y actualizaciones.

---

## Índice

1. [Descripción general](#1-descripción-general)
2. [Componentes del sistema](#2-componentes-del-sistema)
3. [Roles y accesos](#3-roles-y-accesos)
4. [Requisitos](#4-requisitos)
5. [Instalación en la Raspberry Pi](#5-instalación-en-la-raspberry-pi)
6. [Instalación para desarrollo](#6-instalación-para-desarrollo)
7. [Configuración del sistema](#7-configuración-del-sistema)
8. [Manual de operación del kiosco](#8-manual-de-operación-del-kiosco)
9. [Panel de administración](#9-panel-de-administración)
10. [Control de stock](#10-control-de-stock)
11. [Tickets e impresora](#11-tickets-e-impresora)
12. [Mantenimiento](#12-mantenimiento)
13. [Solución de problemas](#13-solución-de-problemas)
14. [Seguridad](#14-seguridad)
15. [Referencia técnica](#15-referencia-técnica)
16. [Listas de verificación](#16-listas-de-verificación)
17. [Glosario](#17-glosario)

---

## 1. Descripción general

**Kiosko** es una aplicación de autoservicio para restaurantes. El cliente llega a una pantalla táctil, elige sus productos, los personaliza con adiciones y observaciones, confirma el pedido y recibe un **ticket impreso** con su número. Con ese ticket paga en caja.

El sistema **no procesa pagos**: solo toma el pedido, descuenta el stock y entrega el comprobante para pagar en caja.

### Flujo resumido

```text
Empleado inicia sesión
        ↓
Cliente elige categoría y producto
        ↓
Marca adiciones y, si quiere, escribe una observación
        ↓
Revisa “Tu pedido” a pantalla completa
        ↓
Confirma el pedido
        ↓
El servidor valida precios y stock
        ↓
Se crea el ticket y se imprime
        ↓
El cliente paga en caja con el ticket
```

### Qué controla el sistema

- Menú por categorías, con fotos e íconos.
- Adiciones por categoría, con stock propio.
- Observaciones por producto (máximo 120 caracteres).
- Límite de unidades según stock de ingredientes, stock directo o tope general.
- Tickets del día: reimprimir y cancelar con devolución de stock.
- Turnos de empleados: se abren y cierran al entrar y salir del kiosco.

---

## 2. Componentes del sistema

| Componente | Dónde vive | Función |
|---|---|---|
| **App del kiosco** | Raspberry Pi | Interfaz táctil, carrito, tickets e impresión |
| **Supabase** | Nube | Base de datos, autenticación, stock y funciones RPC |
| **Panel de administración** | Navegador (equipo del administrador) | Menú, productos, fotos, adiciones, ingredientes, recetas, empleados, turnos y reportes |
| **Impresora térmica** | Junto a la Raspberry Pi | Imprime el ticket en papel de 58 mm u 80 mm |
| **Pantalla táctil** | Kiosco | Pantalla oficial de 7" (800 × 480) |

### Arquitectura

```text
┌──────────────────────────────┐
│ Raspberry Pi 4               │
│  App Kiosko (PySide6)        │──── Bluetooth ───► Impresora térmica
└──────────────┬───────────────┘
               │ HTTPS
               ▼
┌──────────────────────────────┐
│ Supabase                     │
│  PostgreSQL + RLS + RPC      │
│  Storage (fotos)             │
└──────────────┬───────────────┘
               │ HTTPS
               ▼
┌──────────────────────────────┐
│ Panel de administración web  │
└──────────────────────────────┘
```

La app del kiosco **nunca escribe directamente** en las tablas de ventas. Todo pedido pasa por la función `create_order`, que valida precios y stock en el servidor.

---

## 3. Roles y accesos

### 3.1 Cliente

No inicia sesión. Usa la pantalla para armar su pedido y recibe un ticket.

### 3.2 Empleado del kiosco

- Entra con **correo y contraseña** creados desde el panel de administración.
- Puede tomar pedidos, imprimir, reimprimir y cancelar tickets del día.
- Al entrar se **abre su turno**; al salir con la **X** se cierra.
- Si su cuenta está desactivada, el sistema rechaza el acceso.

### 3.3 Administrador

- Entra al **panel web** con su cuenta de Supabase Auth.
- Gestiona categorías, productos, fotos, adiciones, ingredientes, recetas, stock, empleados, turnos y reportes.
- Puede crear empleados y asignar permisos.
- No necesita la Raspberry Pi para administrar el menú.

> **Importante:** el panel administrativo es un proyecto aparte. Este repositorio contiene únicamente la app que corre en la Raspberry Pi.

---

## 4. Requisitos

### 4.1 Hardware

| Elemento | Recomendado |
|---|---|
| Computadora | Raspberry Pi 4, **2 GB de RAM** o más |
| Sistema operativo | Raspberry Pi OS **64-bit** |
| Pantalla | Táctil de 7", 800 × 480 px |
| Impresora | Térmica Bluetooth compatible con ESC/POS |
| Papel | 58 mm (estándar) u 80 mm |
| Alimentación | Fuente oficial de la Pi |
| Red | Wi-Fi estable o Ethernet |

### 4.2 Software

- Python **3.11 o superior** (solo para desarrollo o instalación desde código).
- Cuenta y proyecto de **Supabase**.
- Navegador moderno para el panel administrativo.

### 4.3 Redes y cuentas

- La Pi necesita internet para consultar el menú y crear pedidos.
- La impresora se conecta por **Bluetooth** a la Pi.
- El panel administrativo requiere conexión a Supabase.

> **Si se cae internet**, el kiosco no puede crear pedidos nuevos ni refrescar el stock. Los tickets ya creados se pueden reimprimir solo si la consulta a Supabase funciona.

---

## 5. Instalación en la Raspberry Pi

Esta es la forma recomendada para producción: usar el **release oficial** ya compilado, sin instalar Python ni dependencias.

### 5.1 Preparar la Raspberry Pi

1. Instala **Raspberry Pi OS 64-bit** con Raspberry Pi Imager.
2. Configura usuario, Wi-Fi y acceso SSH si lo necesitas.
3. Actualiza el sistema:

```bash
sudo apt update && sudo apt upgrade -y
```

4. Agrega tu usuario al grupo Bluetooth:

```bash
sudo usermod -aG bluetooth $USER
```

5. Reinicia la Pi.

### 5.2 Descargar el release

1. Abre la página de releases:

   <https://github.com/Santromix03/Kiosko-App/releases>

2. Descarga el archivo **`Kiosko-vX.Y.Z-linux-arm64.tar.gz`** (para Raspberry Pi).
3. Descomprímelo:

```bash
tar -xzf Kiosko-v1.8.3-linux-arm64.tar.gz
```

### 5.3 Ejecutar el instalador

Entra a la carpeta descomprimida y ejecuta:

```bash
cd Kiosko-v1.8.3-linux-arm64
chmod +x instalar_pi.sh
./instalar_pi.sh
```

> No lo ejecutes con `sudo`. El instalador copia la app a tu carpeta personal.

El instalador hace automáticamente:

1. Instala la versión en `~/Kiosko/releases/<tag>`.
2. Apunta `~/Kiosko/current` al release nuevo mediante un enlace simbólico.
3. Conserva `.env`, `cache/`, `tickets/` y `logs/` en `~/Kiosko`.
4. Crea el lanzador `~/Kiosko/iniciar_kiosko.sh`.
5. Registra el arranque automático en `~/.config/autostart/kiosko.desktop`.
6. Verifica que tu usuario esté en el grupo `bluetooth`.
7. Configura la pantalla para que no se apague ni entre en reposo.

La estructura final queda así:

```text
~/Kiosko/
├── .env
├── cache/
├── tickets/
├── logs/
├── releases/
│   └── v1.8.3/          ← app instalada
├── current -> releases/v1.8.3
└── staging/
```

El lanzador y el acceso directo usan siempre `~/Kiosko/current/Kiosko`, así que siguen funcionando después de cada actualización.

### 5.4 Configurar las credenciales

Edita el archivo:

```bash
nano ~/Kiosko/.env
```

Completa como mínimo:

```env
SUPABASE_URL=https://TU-PROYECTO.supabase.co
SUPABASE_ANON_KEY=tu_clave_anon_aqui
NOMBRE_LOCAL=Nombre de tu restaurante
KIOSK_FULLSCREEN=1
```

Guarda con `Ctrl+O`, `Enter` y sal con `Ctrl+X`.

> La `SUPABASE_ANON_KEY` es la clave pública **anon** o *publishable*. **Nunca** uses la clave `service_role` en la Pi.

### 5.5 Primer arranque

```bash
reboot
```

Al encender, la app abre sola en pantalla completa y muestra el **login de empleado**.

### 5.6 Configurar la impresora

1. Enciende la impresora térmica.
2. En la pantalla del kiosco, **mantén presionado el título** durante **2,5 segundos**.
3. Se abre el panel oculto **Impresora**.
4. Pulsa **Escanear** y espera unos 10 segundos.
5. Toca la impresora en la lista para copiar su MAC.
6. Pulsa **Emparejar** y confirma en la impresora si lo pide.
7. Deja el **canal** en `auto (1-10)` salvo que conozcas el canal exacto.
8. Pulsa **Imprimir prueba**.
9. Si sale el papel de prueba, pulsa **Guardar**.

### 5.7 Desinstalar

```bash
cd ~/Descargas/Kiosko-vX.Y.Z-linux-arm64   # o ~/Kiosko/releases/vX.Y.Z
./instalar_pi.sh --desinstalar
```

El instalador guarda una copia del `.env` en `~/kiosko.env.bak` antes de borrar.

---

## 6. Instalación para desarrollo

Solo para probar cambios o trabajar en el código.

### 6.1 Windows

```powershell
git clone https://github.com/Santromix03/Kiosko-App.git
cd Kiosko-App
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 6.2 Linux

```bash
git clone https://github.com/Santromix03/Kiosko-App.git
cd Kiosko-App
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 6.3 Configurar y ejecutar

Copia `.env.example` a `.env`, completa tus claves y ejecuta:

```powershell
# Windows
.\venv\Scripts\python.exe main_cliente.py
```

```bash
# Linux
python main_cliente.py
```

### 6.4 Modo de prueba sin impresora

En el `.env`:

```env
PRINTER_MODE=file
```

Los tickets se guardan como PNG en la carpeta persistente `tickets/` (`~/Kiosko/tickets/` en la Pi, fuera de `releases/`).

### 6.5 Pruebas automáticas

En Windows (Qt sin pantalla):

```powershell
$env:QT_QPA_PLATFORM="offscreen"
.\venv\Scripts\python.exe test_addons_notas.py
.\venv\Scripts\python.exe test_cart_detail.py
.\venv\Scripts\python.exe test_tickets.py
.\venv\Scripts\python.exe test_ticket_categorias.py
.\venv\Scripts\python.exe test_scroll_productos.py
.\venv\Scripts\python.exe test_sesiones.py
.\venv\Scripts\python.exe test_roles_turnos.py
.\venv\Scripts\python.exe -m tests.test_version_and_check
.\venv\Scripts\python.exe -m tests.test_download_and_verify
.\venv\Scripts\python.exe -m tests.test_apply_and_rollback
```

En Linux:

```bash
export QT_QPA_PLATFORM=offscreen
python test_addons_notas.py
python test_cart_detail.py
python test_tickets.py
python test_ticket_categorias.py
python test_scroll_productos.py
python test_sesiones.py
python test_roles_turnos.py
python -m tests.test_version_and_check
python -m tests.test_download_and_verify
python -m tests.test_apply_and_rollback
```

Las tres pruebas de `tests/` usan servidores HTTP locales y carpetas temporales: no necesitan GitHub, impresora ni Bluetooth.

Algunas pruebas intentan conectarse a Supabase y pueden mostrar un error de red al final; lo importante es que impriman `OK`.

---

## 7. Configuración del sistema

### 7.1 Archivo `.env`

El archivo `.env` vive en la carpeta persistente de la instalación:

- Desarrollo: en la raíz del proyecto.
- Producción: en `~/Kiosko/.env` (nunca dentro de `releases/`, para que no se pierda al actualizar).

| Variable | Obligatoria | Descripción |
|---|---|---|
| `SUPABASE_URL` | Sí | URL base del proyecto, sin `/rest/v1` y sin barra final |
| `SUPABASE_ANON_KEY` | Sí | Clave pública **anon** o *publishable* |
| `NOMBRE_LOCAL` | Sí | Nombre que aparece en el login, el título y el ticket |
| `KIOSK_FULLSCREEN` | Recomendada | `1` para pantalla completa sin bordes |
| `PRINTER_MODE` | Sí | `bluetooth` para impresora térmica, `file` para guardar PNG |
| `PRINTER_MAC` | Si usas Bluetooth | MAC de la impresora, por ejemplo `00:11:22:33:44:55` |
| `PRINTER_CHANNEL` | No | Canal RFCOMM fijo. Vacío o `0` = probar del 1 al 10 |
| `PAPER_MM` | No | Ancho del papel: `58` (por defecto) u `80` |
| `TICKET_HEADER` | No | Líneas extra del encabezado, separadas por `|` |
| `TICKET_WIDTH` | No | Se conserva por compatibilidad; el ancho real se toma de `PAPER_MM` |
| `AUTO_UPDATE_ENABLED` | No | `true` / `false`. Por defecto `true` |
| `AUTO_UPDATE_INTERVAL_HOURS` | No | Cada cuántas horas buscar releases. Por defecto `6` |
| `AUTO_UPDATE_WINDOW` | No | Ventana `HH:MM-HH:MM` (ej. `02:00-05:00`). Vacía = basta la inactividad |
| `AUTO_UPDATE_IDLE_MINUTES` | No | Minutos sin interacción y con carrito vacío. Por defecto `10` |
| `AUTO_UPDATE_PRERELEASE` | No | `true` para aceptar pre-releases. Por defecto `false` |
| `AUTO_UPDATE_REPO` | No | Repositorio de GitHub. Por defecto `Santromix03/Kiosko-App` |
| `AUTO_UPDATE_API_BASE` | No | Solo pruebas: URL base de la API (ej. un servidor local) |

### 7.2 Ejemplo completo

```env
SUPABASE_URL=https://abcdefgh.supabase.co
SUPABASE_ANON_KEY=eyJhbGciOi...
NOMBRE_LOCAL=God's Wishes
KIOSK_FULLSCREEN=1

PRINTER_MODE=bluetooth
PRINTER_MAC=00:11:22:33:44:55
PRINTER_CHANNEL=
PAPER_MM=58

TICKET_HEADER=NIT 000.000.000-0|Calle 00 #00-00

AUTO_UPDATE_ENABLED=true
AUTO_UPDATE_INTERVAL_HOURS=6
AUTO_UPDATE_WINDOW=
AUTO_UPDATE_IDLE_MINUTES=10
AUTO_UPDATE_PRERELEASE=false
```

### 7.3 Panel oculto de la impresora

Se abre **manteniendo presionado el título** de la pantalla principal durante **2,5 segundos**.

Permite:

- Cambiar entre `bluetooth` y `file`.
- Escanear y emparejar impresoras.
- Elegir la MAC.
- Fijar el canal o dejarlo automático.
- Imprimir una página de prueba.
- Guardar la configuración en el `.env` y aplicarla sin reiniciar.
- **Salir del kiosco** (cierra la aplicación).

> Este panel es la vía de salida ordenada. Si se cierra la app desde ahí, el arranque automático la vuelve a abrir en el siguiente encendido.

---

## 8. Manual de operación del kiosco

### 8.1 Iniciar sesión

1. Al encender, aparece la pantalla **Acceso de empleado**.
2. Escribe el correo y la contraseña con el teclado táctil.
3. Pulsa **Entrar**.

> En el campo de la contraseña hay un **ojo**: tócalo para **ver** lo que escribiste y vuelve a tocarlo para **ocultarlo**. Así se evitan errores de digitación en la pantalla táctil.

Al entrar:

- Se abre el turno del empleado automáticamente.
- Se carga el menú con las categorías activas.
- El stock se actualiza cada **15 segundos**.

Mensajes frecuentes:

| Mensaje | Significado |
|---|---|
| *Correo o contraseña incorrectos* | Revisa los datos |
| *Este correo aún no está confirmado* | El administrador debe confirmar la cuenta |
| *Tu cuenta está desactivada* | Habla con el administrador |
| *Esta cuenta no tiene acceso al kiosco* | La cuenta no es de empleado ni administrador |

### 8.2 Elegir productos

1. Toca una **categoría** en la fila superior.
2. Desliza la cuadrícula con el dedo para ver más productos.
3. Toca un producto para agregarlo.

Si el producto tiene adiciones disponibles, se abre el cuadro **Adiciones**.

### 8.3 Adiciones

- Las adiciones se muestran en **columnas de máximo 5 filas**:
  - 10 adiciones → 2 columnas × 5 filas.
  - 15 adiciones → 3 columnas × 5 filas.
  - 20 adiciones → 4 columnas × 5 filas.
- Solo aparecen las adiciones permitidas para la categoría del producto.
- Las que no tienen stock se muestran como **Agotado** y no se pueden marcar.
- Abajo está el botón **Añadir observación**.

### 8.4 Observaciones

1. Pulsa **Añadir observación**.
2. Escribe con el teclado táctil, por ejemplo: *sin cebolla, bien cocido*.
3. Acepta.

La observación:

- Se guarda por línea del carrito.
- Separa líneas del mismo producto con distinta observación.
- Sale impresa en el ticket con un `*`.
- Tiene un máximo de **120 caracteres**.

### 8.5 Carrito

En el panel derecho **Tu pedido**:

- Usa **−** y **+** para cambiar cantidades.
- El total se actualiza en vivo.
- **Vaciar pedido** elimina todo.
- **Tu pedido ›** abre el detalle a pantalla completa.

### 8.6 Detalle a pantalla completa

Muestra:

- Producto, adiciones y observación de cada línea.
- Precio unitario, cantidad y subtotal.
- Botones **− / +** para ajustar.
- Total general.
- **X** arriba a la derecha para volver.
- Botón **Volver al menú**.

Los cambios de cantidad se reflejan de inmediato en el carrito.

### 8.7 Confirmar el pedido

1. Pulsa **Confirmar pedido**.
2. Aparece la pantalla **¿Cómo vas a pagar?** con el total del pedido.
3. Selecciona uno o varios métodos: **Efectivo**, **Nequi**, **Llave** o **Bancolombia**. Usa el teclado numérico para indicar cuánto pagas con cada uno. El saldo pendiente baja con cada valor y **Confirmar pedido** solo se habilita cuando llega a `$0`.
   La **X** o **Volver al menú** cancelan la confirmación y dejan el carrito intacto.
   En modo kiosco, esta pantalla ocupa todo el monitor; en Windows de escritorio se abre centrada y con un tamaño ajustado a la pantalla.
4. El servidor valida precios, stock de productos y stock de adiciones.
5. Si todo está bien:
   - Se crea el ticket.
   - Se imprime con el desglose, por ejemplo **`Pago: Efectivo $20.000 · Nequi $15.000`**.
   - Aparece el número de pedido en pantalla.
6. Si algo falla, se muestra el motivo y el pedido no se crea.

> Para guardar el desglose en Supabase y mostrarlo en Tickets/reimpresiones, ejecuta `supabase/migrations/add_split_payments.sql` una vez. Si falta, el pedido y el ticket inicial funcionan, pero el desglose no queda guardado para consultar o reimprimir.

> Aunque la impresora falle, **el pedido ya quedó creado**. La pantalla muestra el número para que el cajero lo registre.

### 8.8 Tickets del día

Pulsa **Tickets** en la esquina superior izquierda.

La pantalla muestra:

- Número de ticket.
- Hora.
- Total.
- **Desglose de pago** (uno o varios métodos y su valor).
- Resumen de productos, adiciones y observaciones.
- Botones **Imprimir** y **Cancelar**.

La lista se actualiza sola cada **25 segundos** o con **Actualizar**.

#### Reimprimir

1. Pulsa **Imprimir** en el ticket.
2. La app genera de nuevo la imagen y la envía a la impresora.
3. Espera el mensaje *Ticket reimpreso*.

La reimpresión incluye las **categorías** y el **desglose de pago** si la migración `supabase/migrations/add_split_payments.sql` está aplicada en Supabase.

#### Cancelar

1. Pulsa **Cancelar**.
2. Confirma en el diálogo.
3. El pedido se borra del día y **el stock vuelve a la carta**.

> Cancelar no se puede deshacer. Úsalo solo si el pedido se canceló realmente.

### 8.9 Salir del kiosco

- La **X** de la pantalla de pedidos vuelve al **login de empleado** y cierra el turno.
- En el login, **X Salir del kiosco** cierra la aplicación.
- Desde el panel oculto de impresora también se puede salir.

---

## 9. Panel de administración

El panel es una aplicación web independiente:

<https://github.com/Santromix03/kiosko-admin>

### 9.1 Para qué sirve

- Crear y ordenar **categorías**.
- Crear **productos** con precio, foto y modo de stock.
- Definir **adiciones** y las categorías donde se ofrecen.
- Administrar **ingredientes** y sus unidades (`unidad`, `g`, `ml`).
- Armar **recetas** y consultar su historial.
- Gestionar **empleados**, roles y turnos.
- Consultar **reportes de ventas** y generar PDF por rango de fechas.

### 9.2 Cómo abrirlo

En el equipo del administrador:

1. Clona el repositorio del panel.
2. Copia la URL y la clave anon de Supabase en `js/config.js`.
3. Ejecuta:

```bash
python serve.py
```

4. Abre <http://localhost:5500>.

### 9.3 Crear un empleado

1. Entra al panel como administrador.
2. Ve a **Roles → Nuevo empleado**.
3. Escribe nombre, correo y contraseña.
4. La cuenta queda creada y confirmada.
5. El empleado ya puede entrar al kiosco.

### 9.4 Desactivar un empleado

- Usa **Desactivar**, no borres la cuenta.
- Al desactivarla se cierra su turno y se bloquea el acceso.
- Un empleado con turnos registrados no se puede borrar desde Authentication.

### 9.5 Turnos

- El kiosco abre el turno al iniciar sesión con `start_shift`.
- Lo cierra al salir con `end_shift`.
- El panel muestra al empleado en **En turno ahora**.
- Los turnos abiertos más de **14 horas** se cierran automáticamente.

### 9.6 Fotos de productos

- Se suben al bucket **`product-images`** de Supabase Storage.
- La app las descarga y las guarda en caché local.
- Si un producto no tiene foto, el kiosco muestra **Sin imagen**.

### 9.7 Recomendaciones de uso

- Mantén los nombres de productos cortos: el ticket y las tarjetas tienen espacio limitado.
- Revisa que cada producto tenga su categoría correcta.
- Usa adiciones con nombres claros y precios actualizados.
- Desactiva productos agotados en lugar de borrarlos, para conservar el historial.
- No cambies precios durante una jornada con pedidos abiertos sin avisar a caja.

---

## 10. Control de stock

Cada producto define su modo de stock:

| Modo | Uso ideal | Qué descuenta al vender |
|---|---|---|
| `none` | Productos sin control | Nada |
| `direct` | Gaseosas, botellas, productos unitarios | Las unidades del propio producto |
| `recipe` | Hamburguesas, pizzas, café | Los ingredientes de la receta |

### 10.1 Unidades de ingredientes

| Unidad | Ejemplo |
|---|---|
| `unidad` | Panes, lonchas de queso |
| `g` | Carne, café molido, lechuga |
| `ml` | Leche, salsas |

### 10.2 Límite que ve el cliente

```text
límite = el menor entre:
  · 20 unidades por producto
  · stock directo del producto
  · ⌊ stock del ingrediente ÷ cantidad de la receta ⌋
```

Si el límite es 0, el producto se muestra como **Agotado**.

### 10.3 Adiciones

- Cada adición tiene **stock propio**.
- Solo se ofrece en las categorías configuradas.
- Al vender, se descuenta su stock.
- Al cancelar un ticket, se devuelve.
- Si llega a 0, aparece como **Agotado** pero sigue visible.

### 10.4 Actualización en el kiosco

- El menú se refresca cada **15 segundos**.
- Si el stock cambió, el carrito se ajusta automáticamente.
- Si otro cliente se llevó las últimas unidades, al confirmar aparece *Sin stock suficiente de…*.

> **Recomendación:** después de un cambio grande de stock, espera hasta 15 segundos o reinicia la sesión del kiosco para verlo de inmediato.

---

## 11. Tickets e impresora

### 11.1 Contenido del ticket

El ticket incluye, en este orden:

1. Logo (si existe `assets/logo.png`) y nombre del local.
2. Líneas de encabezado opcionales (`TICKET_HEADER`).
3. Fecha y hora.
4. Número de pedido.
5. Recuadro **PREFACTURA**.
6. Tabla **Cant / Producto / Valor**.
7. **Categoría en mayúsculas y negrita** arriba de sus productos.
8. Adiciones con su precio.
9. Observaciones con `*`.
10. Subtotal y **TOTAL**.
11. Mensaje de pago en caja.
12. Espacio extra antes del corte.

Ejemplo:

```text
Cant Producto                         Valor
──────────────────────────────────────────
HAMBURGUESAS
1    HAMBURGUESA DOBLE              $20.000
     + Queso                        $3.000
     * sin cebolla

PERROS CALIENTES
2    PERRO SENCILLO                $12.000
──────────────────────────────────────────
Subtotal:                           $35.000
TOTAL:                              $35.000
```

### 11.2 Tamaño del papel

| Papel | Configuración | Ancho de imagen |
|---|---|---|
| 58 mm | `PAPER_MM=58` | 384 px |
| 80 mm | `PAPER_MM=80` | 576 px |

Después de cambiar `PAPER_MM`, reinicia la aplicación para que el nuevo ancho se aplique.

### 11.3 Modos de impresión

| Modo | Comportamiento |
|---|---|
| `bluetooth` | Envía comandos ESC/POS a la impresora por Bluetooth |
| `file` | Guarda el ticket como PNG en `tickets/` |

El modo `file` es ideal para probar sin impresora o para diagnosticar problemas.

### 11.4 Conectar una impresora Bluetooth

1. Enciende la impresora y ponla en modo emparejamiento.
2. En el kiosco, mantén presionado el título 2,5 segundos.
3. Pulsa **Escanear**.
4. Selecciona la impresora.
5. Pulsa **Emparejar**.
6. Pulsa **Imprimir prueba**.
7. Si imprime, pulsa **Guardar**.

Si la impresora no aparece:

```bash
bluetoothctl
power on
agent on
default-agent
scan on
```

Verifica también:

```bash
groups
```

Debe aparecer `bluetooth`. Si no:

```bash
sudo usermod -aG bluetooth $USER
```

Y reinicia la Pi.

### 11.5 Corte del papel

La app ya deja:

- **80 px de espacio blanco** al final de la imagen.
- Un avance de **6 líneas** antes del corte (`ESC d 6`).

Si el papel sigue saliendo cortado:

1. Revisa que la impresora tenga papel suficiente.
2. Comprueba que el modo sea `bluetooth` y no `file`.
3. Aumenta el margen solo si es necesario en `services/ticket_renderer.py` y vuelve a compilar.
4. Verifica que el rollo sea del ancho configurado.

### 11.6 Reimpresión y categorías

- El ticket recién impreso toma la categoría del menú cargado en memoria.
- La reimpresión consulta la categoría actual del producto en la base de datos.
- Para que la reimpresión muestre categorías, ejecuta en Supabase:

```text
deploy/tickets_kiosko.sql
```

Si no está aplicado, la reimpresión funciona pero sin encabezados de categoría.

---

## 12. Mantenimiento

### 12.1 Rutina diaria

**Al abrir:**

- [ ] Encender la Pi y la impresora.
- [ ] Verificar que la app abra en pantalla completa.
- [ ] Iniciar sesión con el empleado del turno.
- [ ] Revisar que el menú cargue y que el stock se vea correcto.
- [ ] Imprimir un ticket de prueba si hubo cambios de impresora o papel.

**Al cerrar:**

- [ ] Revisar los tickets del día.
- [ ] Cancelar pedidos que no se hayan cobrado, si corresponde.
- [ ] Salir del kiosco con la **X**.
- [ ] Apagar la impresora si no se usará.
- [ ] Dejar la Pi encendida o apagarla correctamente con `sudo shutdown now`.

### 12.2 Rutina semanal

- Revisar stock de ingredientes y adiciones.
- Revisar que las fotos de productos carguen.
- Verificar que los turnos de empleados estén correctos.
- Revisar espacio libre en la Pi:

```bash
df -h
```

- Limpiar tickets PNG antiguos si usas modo `file`:

```bash
rm -f ~/Kiosko/tickets/*.png
```

### 12.3 Rutina mensual

- Descargar un respaldo de la base de datos desde Supabase.
- Revisar cuentas de empleados activas.
- Revisar precios y recetas.
- Revisar `logs/updater.log` y el espacio libre en disco.
- Revisar los logs de errores.

### 12.4 Respaldos

**Base de datos:**

1. Entra a Supabase.
2. Ve a **Database → Backups**.
3. Descarga el respaldo más reciente o programa respaldos automáticos.

**Configuración de la Pi:**

```bash
cp ~/Kiosko/.env ~/kiosko.env.bak
```

**Fotos:** están en Supabase Storage; descarga el bucket `product-images` periódicamente.

> Nunca guardes el `.env` en Git ni lo compartas por canales públicos.

### 12.5 Actualizar la app

#### Automática (recomendada)

Los paquetes de Linux/Raspberry Pi y Windows se actualizan solos desde GitHub Releases:

1. Al iniciar y cada `AUTO_UPDATE_INTERVAL_HOURS` horas (6 por defecto) consultan el último release.
2. Si hay una versión mayor, descargan el paquete de la plataforma (`linux-arm64`, `linux-x64` o `windows-x64`), comprueban el SHA256 y lo preparan en `staging/`.
3. La actualización se aplica **solo** si el carrito está vacío, no hay un pedido ni un ticket en pantalla, y pasaron `AUTO_UPDATE_IDLE_MINUTES` minutos sin interacción (10 por defecto). Si configuras `AUTO_UPDATE_WINDOW`, además debe estar dentro de esa franja.
4. Linux cambia el enlace `current`; Windows cambia el junction `current`. En ambos casos abre la versión nueva y espera la confirmación de arranque. Si no arranca, vuelve sola a la versión anterior.

**Windows:** para la primera instalación, abre PowerShell en la carpeta extraída y ejecuta `powershell -ExecutionPolicy Bypass -File .\instalar_windows.ps1`. Instala en `%LOCALAPPDATA%\Kiosko\releases\vX.Y.Z`, crea `%LOCALAPPDATA%\Kiosko\current` y un acceso directo en el escritorio. Crea `%LOCALAPPDATA%\Kiosko\.env` desde `.env.example` antes de iniciar. Ejecutar `Kiosko.exe` directamente desde la carpeta extraída permite usar la app, pero no aplicar actualizaciones automáticamente.

Si una instalación anterior de Windows descargó una versión pero dejó `current` apuntando a la versión vieja, cierra Kiosko, extrae el ZIP nuevo y vuelve a ejecutar `instalar_windows.ps1`. Conserva `.env` y el mismo acceso directo; después de esta reparación las versiones futuras pueden aplicarse automáticamente.

> El repositorio debe ser **público** para que la Pi consulte la API sin token. Si es privado, no habrá actualizaciones automáticas.

No se muestra nada al cliente. Todo queda registrado en `~/Kiosko/logs/updater.log`.

#### Manual (primera instalación o emergencia)

1. Descarga el release `linux-arm64` nuevo.
2. Descomprímelo y ejecuta:

```bash
cd ~/Descargas/Kiosko-vX.Y.Z-linux-arm64
chmod +x instalar_pi.sh
./instalar_pi.sh
```

3. El instalador **respeta `.env`, `cache/`, `tickets/` y `logs/`**.
4. Si el release incluye cambios de base de datos, ejecuta los SQL indicados en las notas del release.
5. Reinicia la Pi si quieres validar el arranque completo.

#### Migrar una instalación plana anterior

Si hoy corres la app desde `~/Descargas/Kiosko-vX.Y.Z-linux-arm64` (con `.env`, `cache/` o `tickets/` dentro):

```bash
mkdir -p "$HOME/Kiosko/cache" "$HOME/Kiosko/tickets" "$HOME/Kiosko/logs"
cp -a ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/.env "$HOME/Kiosko/.env"
[ -d ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/cache ] && cp -a ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/cache/. "$HOME/Kiosko/cache/"
[ -d ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/tickets ] && cp -a ~/Descargas/Kiosko-vX.Y.Z-linux-arm64/tickets/. "$HOME/Kiosko/tickets/"
```

Después instala el release nuevo con `instalar_pi.sh`. La primera vez hay que hacerlo a mano; a partir de ahí las actualizaciones son automáticas.

#### Rollback manual

```bash
ls -1 "$HOME/Kiosko/releases"
ln -sfn releases/vX.Y.Z "$HOME/Kiosko/current"
```

Cierra la app antes (panel oculto → **Salir del kiosco**) y vuelve a abrirla.

#### Si publicaste un release malo

- **Antes de que lo descarguen:** bórralo de GitHub Releases o márcalo como *Pre-release* (con `AUTO_UPDATE_PRERELEASE=false`).
- **Si ya se descargó y no arranca:** el rollback automático vuelve a la versión anterior y bloquea esa versión.
- **Si ya arrancó pero funciona mal:** publica un release nuevo con el arreglo (ej. `v1.8.3`) o haz rollback manual y retira el release malo.

### 12.6 Logs

| Archivo | Ubicación | Contenido |
|---|---|---|
| `kiosko.log` | `~/Kiosko/logs/kiosko.log` | Errores de red, Supabase y tareas en segundo plano |
| `updater.log` | `~/Kiosko/logs/updater.log` | Versión detectada, descarga, SHA256, aplicación, rollback y errores |
| `kiosko_salida.log` | `~/kiosko_salida.log` | Salida estándar del lanzador automático |

Ver las últimas líneas:

```bash
tail -n 50 ~/Kiosko/logs/kiosko.log
tail -n 50 ~/Kiosko/logs/updater.log
tail -n 50 ~/kiosko_salida.log
```

### 12.7 Limpieza de caché

Las fotos se guardan en `cache/`. Si hay imágenes viejas o corruptas:

```bash
rm -rf ~/Kiosko/cache/*
```

La app las vuelve a descargar al iniciar.

---

## 13. Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| *No se encontró el archivo .env* | Falta `.env` o está en otra carpeta | Créalo en `~/Kiosko/.env` con `SUPABASE_URL` y `SUPABASE_ANON_KEY` |
| **PGRST125 · Invalid path** | `SUPABASE_URL` incluye `/rest/v1` o barra final | Usa solo `https://TU-PROYECTO.supabase.co` |
| *No se pudo cargar el menú* | Esquema incompleto, sin internet o claves malas | Revisa SQL, red y `.env` |
| No aparecen categorías | Categorías inactivas o sin productos | Actívalas en el panel |
| Los productos no tienen foto | Falla la descarga o falta la imagen | Revisa Storage y limpia `cache/` |
| *Correo o contraseña incorrectos* | Credenciales mal escritas | Verifica en el panel |
| *Tu cuenta está desactivada* | Empleado desactivado | Reactívalo en el panel |
| No se puede entrar al kiosco | Cuenta sin rol `employee` o `admin` | Revisa `my_role()` y la tabla de empleados |
| El cuadro de adiciones no aparece | El producto no tiene adiciones en su categoría | Configura `addon_categories` en el panel |
| Adiciones en *Agotado* | Stock 0 | Súbeles stock en el panel |
| *Ya no quedan más unidades de…* | El carrito ya usa todo el stock de esa adición | Baja cantidades o repón stock |
| *Solo hay N de…* | Límite por stock o tope de 20 | Ajusta cantidades |
| *Sin stock suficiente de…* | Otro pedido tomó las últimas unidades | Refresca el menú; el servidor tiene la última palabra |
| No se imprime | Impresora apagada, sin emparejar o MAC incorrecta | Usa el panel oculto, escanea y prueba |
| *No se pudo conectar a la impresora* | Bluetooth desconectado o canal equivocado | Deja canal automático, empareja de nuevo |
| El ticket sale en blanco | Papel al revés o impresora sin térmico | Revisa el rollo y la impresora |
| El ticket sale cortado | Margen o papel mal configurado | Verifica `PAPER_MM`, usa el release actualizado |
| La pantalla se ve pequeña | `KIOSK_FULLSCREEN` desactivado | Pon `KIOSK_FULLSCREEN=1` y reinicia |
| La pantalla se apaga | Falta configuración de X11 | Ejecuta el lanzador `iniciar_kiosko.sh` |
| No aparece la pantalla Tickets | Falta ejecutar el SQL | Pega `deploy/tickets_kiosko.sql` en Supabase |
| La reimpresión no muestra categorías | SQL viejo | Vuelve a pegar `deploy/tickets_kiosko.sql` |
| Los cambios de stock no se ven | El menú tarda hasta 15 s | Espera o reinicia la sesión |
| *No se pudieron leer los tickets* | Sin internet o RPC faltante | Revisa red y SQL |
| Error `Failed building wheel for PyYAML` | Se intentó instalar `python-escpos` en Windows | Instala esa librería solo en la Pi, si la necesitas |
| La app no abre al encender | Falta autostart | Reinstala con `instalar_pi.sh` |
| La app no detecta actualizaciones | Repo privado, sin internet, límite de GitHub o sin release estable | Revisa `logs/updater.log`. `HTTP 404` = repo privado; `rate_limited` = espera; `no_release` = aún no hay release |
| El paquete se rechaza por SHA256 | Descarga incompleta o sumas que no corresponden | La app no extrae ni ejecuta nada; reintenta y vuelve a publicar el release |
| La actualización no se aplica | Carrito con ítems, modal abierto, poca inactividad o fuera de la ventana | Espera a que el kiosco quede inactivo; revisa `AUTO_UPDATE_*` y el log |
| El release falla en GitHub Actions | Cuota de artefactos agotada | Borra artefactos viejos; el workflow ya usa retención de 1 día |
| El teclado del sistema aparece | IME de Qt activo | La app lo desactiva sola; revisa variables `QT_IM_MODULE` |

### 13.1 Diagnóstico rápido

**¿Hay internet?**

```bash
ping -c 3 supabase.co
```

**¿La app escribe logs?**

```bash
tail -n 50 ~/Kiosko/logs/kiosko.log
```

**¿Qué pasó con la última actualización?**

```bash
tail -n 50 ~/Kiosko/logs/updater.log
```

**¿La impresora está emparejada?**

```bash
bluetoothctl devices
```

**¿El usuario está en el grupo Bluetooth?**

```bash
groups
```

**¿La app está corriendo?**

```bash
ps aux | grep Kiosko
```

**¿Cuánto espacio queda?**

```bash
df -h
```

---

## 14. Seguridad

### 14.1 Reglas básicas

- Usa únicamente la clave **anon** en la app y en el panel web.
- **Nunca** pongas la clave `service_role` en el código, en el `.env` de la Pi ni en el repositorio.
- No compartas el archivo `.env`.
- Mantén Supabase con **RLS activado** en todas las tablas.
- Cierra el registro público de usuarios en Supabase Auth.
- Desactiva empleados que ya no trabajen; no borres sus cuentas.
- Cambia las contraseñas periódicamente.
- Mantén la Raspberry Pi actualizada.

### 14.2 Permisos esperados

| Actor | Puede |
|---|---|
| Público (anon) | Leer menú, categorías activas y adiciones activas |
| Empleado | Crear pedidos, ver tickets del día, reimprimir y cancelar |
| Administrador | Todo lo del empleado + menú, stock, recetas, empleados, turnos y reportes |

### 14.3 Validación en el servidor

- Los precios se calculan en la base de datos, no en la pantalla.
- El stock se valida dentro de `create_order`.
- Los triggers impiden vender adiciones en categorías no permitidas.
- La app nunca lee ni escribe directamente las tablas de ventas.

### 14.4 Recomendaciones de contraseña

- Mínimo 10 caracteres.
- No reutilizar contraseñas personales.
- Una cuenta por empleado.
- Cambiar la contraseña al retirar a un empleado.

---

## 15. Referencia técnica

### 15.1 Estructura del proyecto

```text
Kiosko-App/
├── main_cliente.py          ← entrada de la app del kiosco
├── config.py                ← lectura del .env
├── core/
│   ├── supabase_client.py   ← cliente único de Supabase
│   ├── models.py            ← Category, Product, Addon, CartItem
│   ├── cart.py              ← carrito, límites y stock
│   └── workers.py           ← tareas en segundo plano
├── services/
│   ├── auth_service.py      ← login de empleados
│   ├── shift_service.py     ← apertura y cierre de turnos
│   ├── catalog_service.py   ← menú, productos y adiciones
│   ├── order_service.py     ← creación del pedido
│   ├── tickets_service.py   ← tickets del día
│   ├── ticket_renderer.py   ← imagen del ticket
│   ├── printer_service.py   ← ESC/POS y Bluetooth
│   └── image_cache.py       ← caché de fotos
├── ui/
│   ├── common/              ← estilos, teclado táctil y widgets
│   └── cliente/             ← pantallas del kiosco
├── deploy/
│   ├── instalar_pi.sh       ← instalador para Raspberry Pi
│   ├── kiosko.desktop       ← plantilla de autostart
│   ├── tickets_kiosko.sql   ← RPC de tickets y observaciones
│   └── menu_godswishes.sql  ← semilla de menú de ejemplo
├── assets/                  ← logo, íconos y fuentes
├── tests/                   ← pruebas del proyecto
└── tickets/                 ← tickets PNG en modo file
```

### 15.2 Funciones RPC de Supabase

| Función | Uso |
|---|---|
| `create_order(p_items)` | Crea el pedido, valida precios y descuenta stock |
| `my_role()` | Devuelve el rol del usuario autenticado |
| `start_shift()` | Abre el turno del empleado |
| `end_shift()` | Cierra el turno del empleado |
| `get_today_tickets()` | Lista los pedidos de hoy (SQL del kiosco) |
| `save_order_notes(...)` | Guarda observaciones para reimpresión |
| `save_order_payment(...)` | Guarda el método de pago para reimpresión y reportes |
| `save_order_payments(...)` | Valida y guarda varios medios de pago y sus valores |
| `cancel_ticket(p_order_id)` | Cancela un pedido y devuelve stock |
| `adjust_addon_stock(...)` | Ajusta stock de una adición |
| `adjust_ingredient_stock(...)` | Ajusta stock de un ingrediente |

### 15.3 SQL que debe ejecutarse en Supabase

| Archivo | Cuándo |
|---|---|
| Esquema base del proyecto | Una vez, al crear Supabase |
| `deploy/tickets_kiosko.sql` | Una vez y al actualizar desde versiones anteriores |
| `supabase/migrations/add_payment_method.sql` | Al actualizar a 1.8.3 (método de pago). El pedido funciona aunque falte |
| `supabase/migrations/add_split_payments.sql` | Para pagos divididos. Aplicar una vez antes de usar la nueva versión |
| `deploy/menu_godswishes.sql` | Solo si se quiere cargar la carta de ejemplo |
| Migraciones del panel admin | Según el README de `kiosko-admin` |

### 15.4 Pruebas incluidas

| Prueba | Qué valida |
|---|---|
| `test_addons_notas.py` | Cuadrícula de adiciones, agotados y observaciones |
| `test_cart_detail.py` | Detalle a pantalla completa, X y cantidades |
| `test_tickets.py` | Lista, reimpresión, cancelación y arrastre |
| `test_ticket_categorias.py` | Categorías en el ticket y margen de corte |
| `test_scroll_productos.py` | Deslizamiento sin agregar productos por error |
| `test_sesiones.py` | Flujo completo de sesión |
| `test_roles_turnos.py` | Roles y turnos con Supabase simulado |
| `tests/test_version_and_check.py` | Semver, pre-releases, ETag/304, 404, límite de cuota y JSON inválido |
| `tests/test_download_and_verify.py` | Descarga `.part`, reintentos, espacio en disco, SHA256 y extracción segura |
| `tests/test_apply_and_rollback.py` | Swap atómico de `current`, healthcheck, rollback, ventana horaria y poda de releases |

Las pruebas de `tests/` se ejecutan desde la raíz del proyecto con `python -m tests.test_...`. Usan servidores HTTP locales y carpetas temporales: no necesitan GitHub, impresora ni Bluetooth.

### 15.5 Compilar el ejecutable

```bash
pyinstaller kiosko.spec --clean --noconfirm
```

El resultado queda en `dist/Kiosko/`.

La versión que muestra la app se toma del archivo `VERSION` (lo inyecta el workflow al publicar) o, en desarrollo, del tag de Git más cercano. Si no hay ninguno, muestra `0.0.0-dev`.

### 15.6 Publicar un release

1. Haz commit de los cambios.
2. Crea un tag de versión:

```bash
git tag -a vX.Y.Z -m "Descripción del cambio"
git push origin main
git push origin vX.Y.Z
```

3. GitHub Actions compila automáticamente:
   - `windows-x64`
   - `linux-x64`
   - `linux-arm64`
4. El job `release` publica los tres paquetes y el archivo **`SHA256SUMS.txt`** con el que las Pi verifican cada descarga.
5. Los artefactos intermedios de Actions se conservan solo 1 día (`retention-days: 1`) para no agotar la cuota de almacenamiento.
6. Cada paquete incluye el manual (`MANUAL.md`, `MANUAL.pdf`), `instalar_pi.sh` y `kiosko.desktop`, así que se puede instalar sin clonar el repositorio.

> El repositorio debe ser **público**: la API de releases se consulta sin token. Un repositorio privado responde `404` y las Pi nunca verán actualizaciones.

**Probarlo antes de publicar:**

```bash
./Kiosko --check-update
./Kiosko --dry-run-update
```

`--check-update` solo consulta la API. `--dry-run-update` descarga, verifica el SHA256 y extrae en una carpeta temporal, pero no toca `current`.

### 15.7 Dependencias

```text
PySide6
supabase
python-dotenv
Pillow
```

`python-escpos` no es necesario para el funcionamiento actual: la app envía comandos ESC/POS directamente.

---

## 16. Listas de verificación

### 16.1 Instalación nueva

- [ ] Raspberry Pi OS 64-bit instalado y actualizado.
- [ ] Usuario en el grupo `bluetooth`.
- [ ] Release `linux-arm64` descargado.
- [ ] `instalar_pi.sh` ejecutado sin `sudo`.
- [ ] `.env` con URL y clave anon correctas.
- [ ] Esquema de Supabase creado.
- [ ] `deploy/tickets_kiosko.sql` ejecutado.
- [ ] Empleado creado desde el panel.
- [ ] Login del kiosco funciona.
- [ ] Categorías y productos visibles.
- [ ] Impresora emparejada y probada.
- [ ] Ticket de prueba impreso correctamente.
- [ ] `AUTO_UPDATE_ENABLED=true` y `AUTO_UPDATE_*` revisados en `.env`.
- [ ] Repositorio público y `--check-update` detecta el release vigente.
- [ ] `--dry-run-update` descarga y verifica el SHA256 sin errores.
- [ ] Reinicio de la Pi y arranque automático verificado.

### 16.2 Antes de abrir al público

- [ ] Precios revisados.
- [ ] Stock de ingredientes y adiciones cargado.
- [ ] Fotos de productos visibles.
- [ ] Adiciones asignadas a sus categorías.
- [ ] Empleados del día activos.
- [ ] Impresora con papel suficiente.
- [ ] Ticket de prueba con categorías y sin corte.
- [ ] Pantalla limpia y calibrada.
- [ ] `logs/updater.log` sin errores recientes.
- [ ] Espacio libre suficiente en la SD (`df -h`).

### 16.3 Cierre del día

- [ ] Tickets del día revisados.
- [ ] Pedidos no cobrados cancelados.
- [ ] Turno cerrado con la X.
- [ ] Impresora apagada.
- [ ] Pi apagada correctamente o dejada encendida.
- [ ] Novedades anotadas para el administrador.

### 16.4 Después de una actualización

- [ ] `~/Kiosko/current` apunta al release nuevo (`readlink -f ~/Kiosko/current`).
- [ ] `logs/updater.log` muestra la descarga, el SHA256 y el cambio de versión.
- [ ] `.env`, `cache/`, `tickets/` y `logs/` siguen intactos.
- [ ] La app abre, el menú carga y se imprime un ticket de prueba.
- [ ] La versión aparece en el panel de administración.
- [ ] Si algo falla: rollback manual desde `~/Kiosko/releases` y retirar el release malo.

---

## 17. Glosario

| Término | Significado |
|---|---|
| **Adición** | Producto extra que se agrega a un plato (queso, tocineta, etc.) |
| **Carrito** | Lista temporal de productos antes de confirmar |
| **Categoría** | Grupo del menú (Pizzas, Hamburguesas, Bebidas…) |
| **ESC/POS** | Lenguaje de comandos de impresoras térmicas |
| **Ingrediente** | Insumo que consume una receta (pan, carne, leche) |
| **Kiosco** | Pantalla de autoservicio donde el cliente hace el pedido |
| **RPC** | Función remota de Supabase que ejecuta lógica en el servidor |
| **RLS** | Row Level Security: reglas de acceso por fila en PostgreSQL |
| **Stock directo** | Unidades disponibles de un producto sin receta |
| **Stock por receta** | Disponibilidad calculada desde los ingredientes |
| **Ticket** | Comprobante impreso con número de pedido y total |
| **Turno** | Periodo de trabajo de un empleado |
| **Anon key** | Clave pública de Supabase para la app |
| **Release** | Versión empaquetada y publicada en GitHub con sus archivos |
| **SHA256** | Huella digital que confirma que el paquete descargado no se alteró |
| **Rollback** | Volver automáticamente a la versión anterior si la nueva falla |

---

## Contacto y soporte

- **Repositorio del kiosco:** <https://github.com/Santromix03/Kiosko-App>
- **Releases:** <https://github.com/Santromix03/Kiosko-App/releases>
- **Panel administrativo:** <https://github.com/Santromix03/kiosko-admin>
- **Responsable:** Santromix03 y el equipo

> Este manual corresponde a la versión **1.8.3**. Si actualizas el sistema, revisa las notas del release por si cambió algún paso de instalación o algún SQL.
