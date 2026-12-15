"""Configuração compartilhada dos testes (o pytest carrega este arquivo sozinho).

`offscreen` faz o Qt desenhar as janelas na memória em vez de na tela.
Assim os testes rodam sem abrir janelas e funcionam até em servidores
sem monitor (ex.: integração contínua no Linux).
"""

import os
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from spacelens.core.models import AnalysisResult, StorageNode  # noqa: E402
from spacelens.ui.theme import apply_theme  # noqa: E402

# Preferências dos testes vão para uma pasta temporária, nunca para as
# configurações reais do usuário (registro do Windows / ~/.config).
_SETTINGS_DIR = tempfile.mkdtemp(prefix="spacelens-tests-")
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, _SETTINGS_DIR)


@pytest.fixture(scope="session")
def qapp():
    """Um único QApplication para todos os testes (o Qt exige isso)."""
    app = QApplication.instance() or QApplication([])
    app.setOrganizationName("SpaceLensTests")
    app.setApplicationName("SpaceLensTests")
    apply_theme(app)
    yield app


@pytest.fixture(autouse=True)
def _no_real_file_dialog(monkeypatch):
    """Nenhum teste pode abrir o seletor nativo de pastas (ele travaria a execução).

    Testes que precisam "escolher" uma pasta substituem `MainWindow.choose_folder`.
    """
    def forbidden(*args, **kwargs):
        raise AssertionError("Um teste tentou abrir o seletor de pastas real.")

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(forbidden))


@pytest.fixture(autouse=True)
def launched(monkeypatch):
    """Nenhum teste abre o Explorador de verdade: os comandos são só registrados.

    Testes que verificam "abrir no Explorador" leem esta lista.
    """
    from spacelens.services import file_locator

    calls: list[list[str]] = []
    monkeypatch.setattr(file_locator, "launcher", calls.append)
    return calls


def wait_until(condition, timeout: float = 3.0) -> bool:
    """Processa eventos do Qt até `condition()` ser verdadeira (ou estourar o tempo)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        QTest.qWait(10)
    return condition()


@pytest.fixture
def sample_result() -> AnalysisResult:
    """Dados SINTÉTICOS, usados só nos testes para exercitar os estados da UI."""
    docs = StorageNode("Documentos", 300, children=[StorageNode("a.pdf", 200), StorageNode("b.txt", 100)])
    videos = StorageNode("Vídeos", 500, children=[StorageNode("filme.mp4", 500)])
    root = StorageNode("Teste", 900, path="/teste", children=[docs, videos, StorageNode("solto.bin", 100)])
    return AnalysisResult(root=root, file_count=4, folder_count=2)
