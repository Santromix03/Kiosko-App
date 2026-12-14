import argparse
import os
import sys
import threading
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

import config
from core.workers import run_async
from services import shift_service
from services.update_applier import (
    can_apply_updates,
    launch_updater_worker,
    mark_startup_healthy,
    maybe_apply_pending_on_startup,
    run_updater_worker,
)
from services.update_service import (
    check_and_prepare_update,
    check_for_update,
    get_valid_pending_update,
    is_within_update_window,
)
from ui.cliente.login_dialog import LoginDialog
from ui.cliente.main_window import ClientWindow
from ui.common.assets import load_fonts


def _run_check_update(api_base: str | None) -> int:
    result = check_for_update(force=True, api_base=api_base)
    print(f"Versión actual: {result.current_version}")
    print(f"Estado:         {result.status}")
    if result.release:
        print(f"Último release: {result.release.tag_name} (pre-release={result.release.prerelease})")
        print(f"Paquete:        {result.release.asset_name}")
    print(f"Detalle:        {result.message}")
    print(f"Log:            {config.LOGS_DIR / 'updater.log'}")
    return 1 if result.status == "error" else 0


def _run_dry_run_update(api_base: str | None) -> int:
    check_res, prep_res = check_and_prepare_update(force=True, dry_run=True, api_base=api_base)
    print(f"Versión actual: {check_res.current_version}")
    print(f"Detección:      {check_res.status} — {check_res.message}")
    if prep_res is not None:
        print(f"Simulación:     {'OK' if prep_res.ok else 'ERROR'} — {prep_res.message}")
        if prep_res.sha256:
            print(f"SHA256:         {prep_res.sha256}")
    print(f"Log:            {config.LOGS_DIR / 'updater.log'}")
    if check_res.status == "error" or (prep_res is not None and not prep_res.ok):
        return 1
    return 0


class _LoginIdleUpdater(QObject):
    """Permite buscar/aplicar actualizaciones mientras el kiosco espera en el login."""

    def __init__(self, dialog: QDialog):
        super().__init__(dialog)
        self._dialog = dialog
        self._last_touch = time.monotonic()
        self._checking = False
        self._applying = False
        self.applied = False

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        QTimer.singleShot(5000, self._check)
        self._check_timer = QTimer(self)
        self._check_timer.timeout.connect(self._check)
        self._check_timer.start(config.AUTO_UPDATE_INTERVAL_HOURS * 3600 * 1000)

        self._apply_timer = QTimer(self)
        self._apply_timer.timeout.connect(self._try_apply)
        self._apply_timer.start(30000)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.MouseButtonPress, QEvent.TouchBegin, QEvent.KeyPress):
            self._last_touch = time.monotonic()
        return super().eventFilter(watched, event)

    def stop(self):
        self._check_timer.stop()
        self._apply_timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

    def _check(self):
        if self._checking or self._applying:
            return
        self._checking = True
        fn = check_and_prepare_update if config.FROZEN else check_for_update
        run_async(fn, self._on_checked, self._on_check_error)

    def _on_checked(self, _res):
        self._checking = False

    def _on_check_error(self, _err):
        self._checking = False

    def _try_apply(self):
        if self._applying or self._checking or not can_apply_updates()[0]:
            return
        if (time.monotonic() - self._last_touch) < config.AUTO_UPDATE_IDLE_MINUTES * 60:
            return
        if not is_within_update_window(config.AUTO_UPDATE_WINDOW):
            return
        pending = get_valid_pending_update()
        if not pending:
            return
        self._applying = True
        if launch_updater_worker(os.getpid(), pending):
            self.applied = True
            self._dialog.reject()
        else:
            self._applying = False


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--check-update", action="store_true")
    parser.add_argument("--dry-run-update", action="store_true")
    parser.add_argument("--updater-worker", action="store_true")
    parser.add_argument("--wait-pid", type=int, default=0)
    parser.add_argument("--api-base", default=None)
    args, qt_args = parser.parse_known_args(sys.argv[1:])

    if args.updater_worker:
        return run_updater_worker(args.wait_pid)
    if args.dry_run_update:
        return _run_dry_run_update(args.api_base)
    if args.check_update:
        return _run_check_update(args.api_base)

    # La app trae su propio teclado táctil (el login lo usa). Si el entorno
    # tiene configurado un IME de Qt (p.ej. QT_IM_MODULE=qtvirtualkeyboard
    # instalado a mano o por una versión anterior), se desactiva: así ningún
    # teclado del sistema asoma en los diálogos de la Pi.
    os.environ.pop("QT_IM_MODULE", None)
    for var in [k for k in os.environ if k.startswith("QT_VIRTUALKEYBOARD")]:
        os.environ.pop(var, None)

    app = QApplication([sys.argv[0], *qt_args])
    load_fonts()

    qss = config.RESOURCE_DIR / "ui" / "common" / "styles.qss"
    app.setStyleSheet(qss.read_text(encoding="utf-8"))

    if not (config.SUPABASE_URL and config.SUPABASE_ANON_KEY):
        QMessageBox.critical(
            None,
            "Falta la configuración",
            "No se encontró el archivo .env con SUPABASE_URL y SUPABASE_ANON_KEY.\n\n"
            f"Créalo en esta carpeta (hay una plantilla .env.example):\n{config.DATA_DIR}",
        )
        return 1

    if maybe_apply_pending_on_startup():
        return 0

    QTimer.singleShot(2000, mark_startup_healthy)

    # sesiones repetibles: la X del kiosco vuelve al login, y "Salir del
    # kiosco" (en el login) cierra la app. Cada empleado tiene su turno.
    while True:
        if maybe_apply_pending_on_startup():
            return 0
        login = LoginDialog(kiosk=config.KIOSK_FULLSCREEN)
        if config.KIOSK_FULLSCREEN:
            login.setWindowFlag(Qt.FramelessWindowHint)
            login.showFullScreen()
        idle_updater = _LoginIdleUpdater(login) if config.AUTO_UPDATE_ENABLED else None
        try:
            accepted = login.exec() == QDialog.Accepted
        finally:
            if idle_updater is not None:
                idle_updater.stop()
        if idle_updater is not None and idle_updater.applied:
            return 0
        if not accepted or not login.employee:
            return 0
        if not _correr_sesion(app, login.employee):
            return 0


def _correr_sesion(app: QApplication, employee: dict) -> bool:
    """Corre el kiosco para un empleado. Devuelve True si hay que volver al login.

    Abre el turno del empleado al entrar (mismos RPC que el panel web,
    «Roles y turnos» → «En turno ahora») y lo cierra al salir.
    """
    window = ClientWindow()
    window.employee = employee
    if config.KIOSK_FULLSCREEN:
        window.showFullScreen()
    else:
        window.resize(800, 480)          # pantalla táctil oficial de 7" de Raspberry Pi
        window.showMaximized()

    shift = {}

    def on_shift_open(_shift):
        shift["open"] = True

    def on_shift_fail(_message):
        pass   # ya quedó registrado en kiosko.log; no molesta al kiosco

    run_async(shift_service.start_shift, on_shift_open, on_shift_fail)

    def close_shift():
        if not shift.get("open"):
            return
        shift["open"] = False            # evita el doble cierre
        # en otro hilo, pero esperando hasta 3s: al apagar no debe colgar la Pi
        t = threading.Thread(target=shift_service.end_shift, daemon=True)
        t.start()
        t.join(timeout=3.0)

    app.aboutToQuit.connect(close_shift)

    volver = {"flag": False}

    def volver_al_login():
        volver["flag"] = True
        app.quit()                       # termina el ciclo de eventos de la sesión

    window.exit_requested.connect(volver_al_login)

    try:
        app.exec()
    finally:
        try:
            app.aboutToQuit.disconnect(close_shift)
        except Exception:
            pass
        close_shift()                    # por si la salida no pasó por aboutToQuit
        window.close()
    return volver["flag"]


if __name__ == "__main__":
    sys.exit(main())
