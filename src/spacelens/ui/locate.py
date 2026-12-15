"""Ações de localização compartilhadas pela interface (Gráficos, Análise, Diagnóstico).

A lógica (conferir o caminho e montar o comando) está em
`services/file_locator.py`; aqui só ligamos isso à tela: menus de contexto,
cópia do caminho e mensagens no rodapé quando algo não pode ser aberto.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QMenu, QWidget

from spacelens.services import file_locator
from spacelens.ui import icons, theme


class Locator(QObject):
    message = Signal(str, str)   # (texto, tipo: "ready" | "warning" | "error")

    def reveal(self, path: str) -> bool:
        """Pasta: abre. Arquivo: abre a pasta que o contém, com ele selecionado."""
        try:
            action = file_locator.reveal(path)
        except file_locator.LocationUnavailable as error:
            self.message.emit(str(error), "warning")
            return False
        what = "Pasta aberta" if action.kind == "open_folder" else "Arquivo mostrado"
        self.message.emit(f"{what} no Explorador: {action.path}", "ready")
        return True

    def open_containing_folder(self, path: str) -> bool:
        try:
            action = file_locator.open_containing_folder(path)
        except file_locator.LocationUnavailable as error:
            self.message.emit(str(error), "warning")
            return False
        self.message.emit(f"Pasta aberta no Explorador: {action.path}", "ready")
        return True

    def copy_path(self, path: str) -> None:
        QGuiApplication.clipboard().setText(path)
        self.message.emit(f"Caminho copiado: {path}", "ready")


locator = Locator()


def context_menu(parent: QWidget, path: str, is_dir: bool, grouped: bool = False) -> QMenu:
    """Menu de clique direito de um item. `grouped` = vários itens somados (não é um arquivo real)."""
    menu = QMenu(parent)
    color = theme.TEXT_SECONDARY
    if grouped:
        open_action = QAction(icons.icon("folder-open", color, size=16), "Abrir a pasta que contém estes itens", menu)
        open_action.triggered.connect(lambda: locator.open_containing_folder(path))
        menu.addAction(open_action)
    elif is_dir:
        open_action = QAction(icons.icon("folder-open", color, size=16), "Abrir pasta no Explorador", menu)
        open_action.triggered.connect(lambda: locator.reveal(path))
        menu.addAction(open_action)
    else:
        show = QAction(icons.icon("reveal", color, size=16), "Mostrar no Explorador", menu)
        show.triggered.connect(lambda: locator.reveal(path))
        menu.addAction(show)
        parent_action = QAction(icons.icon("folder-open", color, size=16), "Abrir pasta que contém", menu)
        parent_action.triggered.connect(lambda: locator.open_containing_folder(path))
        menu.addAction(parent_action)
    menu.addSeparator()
    copy = QAction(icons.icon("copy", color, size=16), "Copiar caminho", menu)
    copy.triggered.connect(lambda: locator.copy_path(path))
    menu.addAction(copy)
    return menu
