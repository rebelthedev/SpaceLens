"""Ponto de entrada do SpaceLens.

Roteiro da inicialização:
1. Cria o QApplication (o "motor" do Qt) e aplica o tema.
2. Mostra a Splash Screen IMEDIATAMENTE, antes do trabalho pesado.
3. Quando o logotipo já está surgindo, carrega o app em etapas reais
   (uma página por vez), avisando a splash a cada uma.
4. A splash some e a janela principal aparece.
5. `app.exec()` mantém o app aberto até a janela ser fechada.
"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from spacelens import APP_NAME, __version__
from spacelens.services.windows_integration import set_app_user_model_id
from spacelens.ui import icons, motion
from spacelens.ui.preferences import Preferences
from spacelens.ui.splash import SplashScreen
from spacelens.ui.theme import apply_theme


def main() -> int:
    """Inicia o aplicativo e devolve o código de saída (0 = sucesso)."""
    # Só pode existir um QApplication por processo. Se já houver um
    # (por exemplo, durante os testes), reaproveitamos.
    # Antes de qualquer janela: o Windows passa a mostrar o ícone do SpaceLens
    # (e não o do Python) na barra de tarefas.
    set_app_user_model_id()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(icons.app_icon())
    apply_theme(app)

    preferences = Preferences()
    motion.set_enabled(preferences.animations_enabled)
    splash = SplashScreen(animated=preferences.animations_enabled)
    loaded = {}  # guarda a janela para ela não ser apagada da memória

    def report(fraction: float, message: str) -> None:
        """Etapa real concluída: atualiza a splash e deixa ela se redesenhar."""
        splash.set_progress(round(10 + fraction * 75), message)
        app.processEvents()

    def load() -> None:
        if loaded:
            return
        report(0.0, "Preparando o SpaceLens")
        # Importado aqui para que a splash apareça antes desse carregamento.
        from spacelens.ui.main_window import MainWindow

        window = MainWindow(preferences, on_progress=report)
        splash.set_progress(90, "Lendo o disco do sistema")
        app.processEvents()
        window.refresh_storage()
        splash.set_progress(100, "Pronto")
        loaded["window"] = window
        splash.finish(window)

    # O carregamento começa quando o logotipo já está aparecendo na splash.
    # QueuedConnection: `load` roda pelo loop de eventos, não dentro da animação.
    splash.ready_for_work.connect(load, Qt.ConnectionType.QueuedConnection)
    splash.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
