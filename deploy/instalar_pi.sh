#!/usr/bin/env bash
# ╔══════════════════════════════════════════════════════════════╗
# ║  CAFEMAFE KIOSKO — instalador para Raspberry Pi              ║
# ║                                                              ║
# ║  Uso:                                                        ║
# ║    ./instalar_pi.sh                                          ║
# ║    ./instalar_pi.sh [archivo.tar.gz | carpeta_del_release]   ║
# ║    ./instalar_pi.sh --desinstalar                            ║
# ║                                                              ║
# ║  Qué hace:                                                   ║
# ║   1. Instala el release en $HOME/Kiosko/releases/<tag>       ║
# ║   2. Apunta $HOME/Kiosko/current de forma atómica            ║
# ║   3. Respeta .env, cache/, tickets/ y logs/ en $HOME/Kiosko  ║
# ║   4. Crea el lanzador y accesos directos (sin usar sudo)     ║
# ║   5. Verifica el grupo bluetooth para la impresora           ║
# ╚══════════════════════════════════════════════════════════════╝
set -euo pipefail

ROJO='\033[1;31m'; VERDE='\033[1;32m'; AMAR='\033[1;33m'; AZUL='\033[1;34m'; NORM='\033[0m'
info()  { echo -e "  ${AZUL}»${NORM} $1"; }
ok()    { echo -e "  ${VERDE}✔${NORM} $1"; }
warn()  { echo -e "  ${AMAR}!${NORM} $1"; }
die()   { echo -e "  ${ROJO}✖ $1${NORM}"; exit 1; }

banner() {
echo -e "${ROJO}"
cat <<'BANNER'
   ____  ___  ____   __  __ ___ _   _
  / ___|/ _ \|  _ \ |  \/  |_ _| \ | |
 | |   | | | | |_) || |\/| || |  \| |
 | |___| |_| |  _ < | |  | || | |\  |
  \____|\___/|_| \_\|_|  |_|___|_| \_|
         kiosco de pedidos · installer
BANNER
echo -e "${NORM}"
}

# ---- desinstalar -------------------------------------------------------------
if [[ "${1:-}" == "--desinstalar" ]]; then
    banner
    if [ -f "$HOME/Kiosko/.env" ]; then
        cp "$HOME/Kiosko/.env" "$HOME/kiosko.env.bak"
        ok "Guardé una copia de tu .env en $HOME/kiosko.env.bak"
    fi
    rm -rf "$HOME/Kiosko" "$HOME/.config/autostart/kiosko.desktop" "$HOME/Desktop/kiosko.desktop" "$HOME/Escritorio/kiosko.desktop"
    ok "Kiosco desinstalado"
    exit 0
fi

# ---- Validaciones ------------------------------------------------------------
[[ $EUID -eq 0 ]] && die "No lo corras como root/sudo: se instala en tu carpeta personal."

# Sin argumentos se usa la carpeta actual (la del release descomprimido).
SRC="${1:-$PWD}"
APP_DIR="$HOME/Kiosko"
RELEASES_DIR="$APP_DIR/releases"
banner
info "Origen del release: $SRC"
echo

mkdir -p "$RELEASES_DIR" "$APP_DIR/cache" "$APP_DIR/tickets" "$APP_DIR/logs" "$APP_DIR/staging"

# ---- Nombre de versión a partir del paquete o carpeta ------------------------
# Kiosko-v1.8.1-linux-arm64 -> v1.8.1 (también con pre-release: v1.9.0-rc.1).
tag_from_name() {
    local name
    name="$(basename "$1")"
    name="${name#Kiosko-}"
    name="${name%-linux-arm64}"
    name="${name%-linux-x64}"
    name="${name%-windows-x64}"
    printf '%s' "$name"
}

# Evita borrar la carpeta desde la que se está ejecutando el instalador.
same_dir() {
    [ -d "$1" ] && [ -d "$2" ] && \
        [ "$(cd "$1" && pwd -P)" = "$(cd "$2" && pwd -P)" ]
}

# ---- 1) Desempaquetar / copiar en $HOME/Kiosko/releases/<tag> ----------------
if [ -f "$SRC" ]; then
    case "$SRC" in
        *.tar.gz|*.tgz) ;;
        *) die "El archivo '$SRC' no es un paquete .tar.gz. Pasa el .tar.gz del release o su carpeta descomprimida." ;;
    esac
    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_DIR"' EXIT
    tar -xzf "$SRC" -C "$TMP_DIR"
    UNPACKED="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
    [ -n "$UNPACKED" ] || die "El archivo $SRC no contiene una carpeta raíz."
    TAG="$(tag_from_name "$UNPACKED")"
    [ -n "$TAG" ] || TAG="$(basename "$UNPACKED")"
    DEST="$RELEASES_DIR/$TAG"
    rm -rf "$DEST"
    mv "$UNPACKED" "$DEST"
elif [ -d "$SRC" ]; then
    [ -f "$SRC/Kiosko" ] || die "La carpeta '$SRC' no contiene el ejecutable Kiosko. Pasa el .tar.gz del release o la carpeta descomprimida."
    TAG="$(tag_from_name "$SRC")"
    if [ -z "$TAG" ] || [ "$TAG" = "Kiosko" ]; then
        if [ -f "$SRC/VERSION" ]; then
            TAG="v$(tr -d '[:space:]' < "$SRC/VERSION")"
        else
            TAG="$(basename "$SRC")"
        fi
    fi
    DEST="$RELEASES_DIR/$TAG"
    if [ -d "$DEST" ] && same_dir "$SRC" "$DEST"; then
        die "Ya estás dentro de la instalación ($DEST). Ejecuta el instalador desde otra copia o pasa el .tar.gz."
    fi
    rm -rf "$DEST"
    cp -a "$SRC" "$DEST"
else
    die "No encuentro el release '$SRC'. Pasa el .tar.gz o la carpeta descomprimida:
       ./instalar_pi.sh ~/Descargas/Kiosko-vX.Y.Z-linux-arm64.tar.gz"
fi

[ -f "$DEST/Kiosko" ] || die "La carpeta instalada ($DEST) no contiene el binario Kiosko."
chmod +x "$DEST/Kiosko"

# Si venías de una instalación plana antigua en $HOME/Kiosko/Kiosko, limpia los binarios viejos del raíz
rm -rf "$APP_DIR/_internal" "$APP_DIR/Kiosko" "$APP_DIR/MANUAL.md" "$APP_DIR/MANUAL.pdf" 2>/dev/null || true

# Nunca dejar un .env dentro de la carpeta de versión
if [ -f "$DEST/.env" ] && [ ! -f "$APP_DIR/.env" ]; then
    mv "$DEST/.env" "$APP_DIR/.env"
else
    rm -f "$DEST/.env"
fi

ln -sfn "releases/$TAG" "$APP_DIR/current"
ok "Release $TAG instalado en $DEST (current -> releases/$TAG)"

# ---- 2) .env -----------------------------------------------------------------
if [ ! -f "$APP_DIR/.env" ]; then
    if [ -f "$DEST/.env.example" ]; then
        cp "$DEST/.env.example" "$APP_DIR/.env"
    fi
    warn "Se creó $APP_DIR/.env desde la plantilla: ábrelo y pon tus claves de Supabase."
    warn "Las credenciales de la impresora las pones luego en el panel oculto de la app."
else
    ok ".env ya existe en $APP_DIR/.env, se respeta tal cual"
fi
grep -q '^KIOSK_FULLSCREEN=' "$APP_DIR/.env" 2>/dev/null || \
    echo "KIOSK_FULLSCREEN=1" >> "$APP_DIR/.env"

# ---- 3) Lanzador (usa $HOME/Kiosko/current/Kiosko + pantalla encendida) ------
info "Creando lanzador…"
cat > "$APP_DIR/iniciar_kiosko.sh" <<'EOF'
#!/usr/bin/env bash
# Lanzador del kiosco (generado por instalar_pi.sh)
APP_DIR="$HOME/Kiosko"
cd "$APP_DIR"
export KIOSK_FULLSCREEN=1

# pantalla encendida siempre: sin salvapantallas, sin atenuar, sin apagado
xset s off        2>/dev/null || true
xset s noblank    2>/dev/null || true
xset -dpms        2>/dev/null || true

# registro de salida para depurar si algo raro pasa
exec "$APP_DIR/current/Kiosko" >> "$HOME/kiosko_salida.log" 2>&1
EOF
chmod +x "$APP_DIR/iniciar_kiosko.sh"
ok "Lanzador en $APP_DIR/iniciar_kiosko.sh"

# ---- 4) Arranque automático y acceso directo ---------------------------------
info "Configurando arranque automático y acceso directo…"
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/kiosko.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Kiosko Cafemafe
Comment=Kiosco de pedidos (arranque automático)
Exec=sh -c 'exec "$HOME/Kiosko/iniciar_kiosko.sh"'
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

for DESK in "$HOME/Desktop" "$HOME/Escritorio"; do
    if [ -d "$DESK" ]; then
        cat > "$DESK/kiosko.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Kiosko Cafemafe
Comment=Kiosco de pedidos
Exec=sh -c 'exec "$HOME/Kiosko/current/Kiosko"'
Terminal=false
EOF
        chmod +x "$DESK/kiosko.desktop"
    fi
done
ok "Accesos apuntando a \$HOME/Kiosko/current/Kiosko"

# ---- 5) Bluetooth -------------------------------------------------------------
# `set -u` + entornos sin USER (cron, algunos terminales) romperían el cierre.
CURRENT_USER="${USER:-$(id -un 2>/dev/null || whoami)}"
if id -nG "$CURRENT_USER" 2>/dev/null | grep -qw bluetooth; then
    ok "Tu usuario pertenece al grupo 'bluetooth'"
else
    warn "Tu usuario NO está en el grupo 'bluetooth'. Ejecuta:"
    echo   -e "       ${AMAR}sudo usermod -aG bluetooth $CURRENT_USER${NORM}"
    warn   "…y reinicia. Sin eso la impresora Bluetooth puede no conectar."
fi

# ---- Cierre -------------------------------------------------------------------
echo
echo -e "${VERDE}  ════════════════════════════════════════════════${NORM}"
ok "Instalación completa"
echo
echo    "   1) Edita $APP_DIR/.env con tus claves de Supabase"
echo    "      (SUPABASE_URL y SUPABASE_ANON_KEY)"
echo    "   2) Reinicia la Pi: la app abre sola desde $APP_DIR/current/Kiosko"
echo    "   3) Logs de actualización: $APP_DIR/logs/updater.log"
echo    "   4) Panel oculto (impresora / salir del kiosco):"
echo    "      mantén presionado el título 2,5 segundos"
echo
echo    "   Desinstalar: ./instalar_pi.sh --desinstalar"
echo -e "${VERDE}  ════════════════════════════════════════════════${NORM}"
