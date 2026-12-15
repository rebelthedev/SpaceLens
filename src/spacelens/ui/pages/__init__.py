"""Páginas (seções) da janela principal: uma por item da barra lateral."""

from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

PAGE_MARGINS = (32, 8, 32, 32)   # esquerda, topo, direita, base (grade de 4 px)


class ScrollPage(QScrollArea):
    """Página com rolagem vertical: o conteúdo nunca é cortado em janelas pequenas."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.content = QVBoxLayout(inner)
        self.content.setContentsMargins(*PAGE_MARGINS)
        self.content.setSpacing(24)
        self.setWidget(inner)
