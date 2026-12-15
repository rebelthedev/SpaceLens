"""Testes de inicialização: a janela é criada e o app inicia/encerra sem erro."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel

from spacelens import APP_NAME
from spacelens.main import main
from spacelens.ui.main_window import MainWindow


def test_main_window_basic_properties(qapp):
    window = MainWindow()
    assert window.windowTitle() == APP_NAME
    assert window.minimumWidth() >= 800
    assert window.findChild(QLabel, "titleLabel").text() == APP_NAME
    assert window.statusBar().currentMessage()


def test_main_window_shows(qapp):
    window = MainWindow()
    window.show()
    qapp.processEvents()
    assert window.isVisible()
    window.close()


def test_main_starts_and_exits_cleanly(qapp):
    # Agenda o encerramento logo após o loop de eventos começar;
    # assim main() roda de verdade e retorna em seguida.
    QTimer.singleShot(0, qapp.quit)
    assert main() == 0
