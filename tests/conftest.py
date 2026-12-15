"""Configuração compartilhada dos testes (o pytest carrega este arquivo sozinho).

`offscreen` faz o Qt desenhar as janelas na memória em vez de na tela.
Assim os testes rodam sem abrir janelas e funcionam até em servidores
sem monitor (ex.: integração contínua no Linux).
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    """Um único QApplication para todos os testes (o Qt exige isso)."""
    app = QApplication.instance() or QApplication([])
    yield app
