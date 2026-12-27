"""Entry point da aplicacao desktop."""

from __future__ import annotations

import sys

from app import __version__
from app.core.config import get_settings
from app.core.logging import setup_logging


def main() -> int:
    settings = get_settings()
    setup_logging(level=settings.log_level, log_file=settings.logs_dir / "transcreveai.log")

    # Inicializa schema do DB no startup
    from app.database.connection import get_connection

    get_connection().close()

    # Importa Qt depois do logging
    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("TranscreveAI")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("TranscreveAi")

    window = MainWindow()
    window.show()

    # Centraliza na tela disponivel (respeita taskbar)
    screen = app.primaryScreen()
    if screen:
        ag = screen.availableGeometry()
        wg = window.frameGeometry()
        window.move(
            ag.left() + (ag.width() - wg.width()) // 2,
            ag.top() + (ag.height() - wg.height()) // 2,
        )

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
