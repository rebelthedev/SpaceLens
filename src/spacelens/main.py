"""Ponto de entrada do SpaceLens.

Toda aplicação Qt segue o mesmo roteiro:
1. Criar UM objeto QApplication (ele gerencia eventos, teclado, mouse...).
2. Criar e mostrar a janela principal.
3. Entrar no "loop de eventos" com app.exec(), que só termina quando
   o usuário fecha a janela.
"""

import sys

from PySide6.QtWidgets import QApplication

from spacelens import APP_NAME, __version__
from spacelens.ui.main_window import MainWindow


def main() -> int:
    """Inicia o aplicativo e devolve o código de saída (0 = sucesso)."""
    # Só pode existir um QApplication por processo. Se já houver um
    # (por exemplo, durante os testes), reaproveitamos.
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)

    window = MainWindow()
    window.show()

    # Bloqueia aqui até a janela ser fechada.
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
