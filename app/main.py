"""Entrada do aplicativo desktop."""

from __future__ import annotations

import sys

from app import __version__


def _startup_message(exc: BaseException) -> str:
    """Traduz as falhas de abertura mais prováveis para algo que se possa resolver."""
    from pydantic import ValidationError

    if isinstance(exc, ValidationError):
        names = ", ".join(str(error["loc"][0]) for error in exc.errors() if error["loc"])
        return f"Há um valor inválido no arquivo .env ou no ambiente: {names}."
    return str(exc) or type(exc).__name__


def _install_error_log() -> None:
    from app.core.logging import get_logger

    log = get_logger("app.main")

    def report(kind, exc, trace) -> None:
        if not issubclass(kind, KeyboardInterrupt):
            log.error("unhandled_error", exc_info=(kind, exc, trace))
        sys.__excepthook__(kind, exc, trace)

    sys.excepthook = report


def main() -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    app.setApplicationName("TranscreveAI")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("TranscreveAi")
    # Associa a janela ao atalho do menu, de onde o Wayland tira o ícone.
    app.setDesktopFileName("transcreveai")

    try:
        from app.core.config import get_settings
        from app.core.logging import setup_logging
        from app.database.connection import get_connection

        settings = get_settings()
        setup_logging(level=settings.log_level, log_file=settings.logs_dir / "transcreveai.log")
        _install_error_log()
        get_connection().close()

        from app.ui.main_window import MainWindow

        window = MainWindow()
    except Exception as exc:  # noqa: BLE001
        # Aberto pelo menu, o aplicativo sumiria sem explicação.
        QMessageBox.critical(None, "O TranscreveAI não abriu", _startup_message(exc))
        print(f"Falha ao abrir: {exc}", file=sys.stderr)
        return 1

    window.show()
    if screen := app.primaryScreen():
        frame = window.frameGeometry()
        frame.moveCenter(screen.availableGeometry().center())
        window.move(frame.topLeft())
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
