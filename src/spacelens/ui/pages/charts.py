"""Página Gráficos: treemap com legenda de tipos e detalhes do item selecionado."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from spacelens.core.models import AnalysisResult
from spacelens.ui.components import Card, EmptyState, FadeStack, PrimaryButton
from spacelens.ui.pages import PAGE_MARGINS
from spacelens.ui.treemap_view import TreemapPanel


class ChartsPage(QWidget):
    analysis_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_MARGINS)
        self.states = FadeStack(rise=0)
        layout.addWidget(self.states)

        empty = Card(padding=0)
        self.start_button = PrimaryButton("Iniciar análise", "play")
        self.start_button.clicked.connect(self.analysis_requested)
        empty.body.addWidget(EmptyState(
            "chart",
            "O mapa aparece depois de uma análise",
            "Cada bloco é um arquivo ou pasta, com área proporcional ao espaço ocupado e cor pelo "
            "tipo de arquivo. Clique numa pasta para entrar nela e use o clique direito para abri-la "
            "no Explorador.",
            self.start_button,
        ))
        self.states.addWidget(empty)

        self.treemap = TreemapPanel("Mapa de armazenamento", with_legend=True)
        self.states.addWidget(self.treemap)

    @property
    def has_result(self) -> bool:
        return self.states.currentIndex() == 1

    def set_result(self, result: AnalysisResult | None) -> None:
        self.treemap.set_root(result.root if result else None, result.folder_categories if result else None)
        self.states.setCurrentIndex(1 if result else 0)
