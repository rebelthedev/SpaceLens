"""Página Início: o que o SpaceLens faz, o espaço do disco e a ação principal.

O "momento" desta tela é a medida do disco do sistema: um número grande e
a régua de uso. Os resultados detalhados ficam em Análise, o treemap em
Gráficos e os achados em Diagnóstico.
"""

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from spacelens.core.formatting import format_bytes, format_percent
from spacelens.core.models import DiskUsage
from spacelens.ui import motion
from spacelens.ui.components import (
    Card,
    GhostButton,
    PrimaryButton,
    SecondaryButton,
    StatCard,
    elide_label,
    make_label,
)
from spacelens.ui.pages import ScrollPage


class HomePage(ScrollPage):
    analysis_requested = Signal()
    refresh_requested = Signal()
    rescan_last_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.content.setSpacing(24)
        self.content.addWidget(self._build_intro())

        cards = QHBoxLayout()
        cards.setSpacing(16)
        self.used_card = StatCard("Espaço utilizado", with_progress=True)
        self.free_card = StatCard("Espaço livre")
        self.free_card.value_label.setProperty("role", "value")
        cards.addWidget(self.used_card, 2)
        cards.addWidget(self.free_card, 1)
        self.content.addLayout(cards)

        self.last_card = Card(padding=16, spacing=4)
        row = QHBoxLayout()
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(make_label("Última pasta analisada", "muted"))
        self.last_path = elide_label(make_label("", "path"))
        texts.addWidget(self.last_path)
        row.addLayout(texts, 1)
        self.last_button = GhostButton("Analisar de novo", "refresh")
        self.last_button.clicked.connect(lambda: self.rescan_last_requested.emit(self.last_path.text()))
        row.addWidget(self.last_button)
        self.last_card.body.addLayout(row)
        self.last_card.hide()
        self.content.addWidget(self.last_card)
        self.content.addStretch()

    def _build_intro(self) -> QWidget:
        intro = QWidget()
        column = QVBoxLayout(intro)
        column.setContentsMargins(0, 8, 0, 8)
        column.setSpacing(8)
        column.addWidget(make_label("Veja o que ocupa cada gigabyte deste computador", "hero"))
        description = make_label(
            "Escolha uma pasta ou unidade. O SpaceLens mede o tamanho real de tudo o que há dentro "
            "e mostra o resultado em listas e num mapa proporcional. Ele apenas lê: nada é apagado, "
            "movido ou alterado.",
            "subtitle", wrap=True,
        )
        # Coluna de leitura confortável: o texto ocupa 2/3 da largura.
        text_row = QHBoxLayout()
        text_row.addWidget(description, 2)
        text_row.addStretch(1)
        column.addLayout(text_row)
        column.addSpacing(16)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        self.start_button = PrimaryButton("Iniciar análise", "play")
        self.start_button.clicked.connect(self.analysis_requested)
        self.refresh_button = SecondaryButton("Atualizar disco", "refresh")
        self.refresh_button.setToolTip("Atualizar informações do disco")
        self.refresh_button.clicked.connect(self.refresh_requested)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch()
        column.addLayout(buttons)
        return intro

    # ---- dados -------------------------------------------------------------
    def set_disk_usage(self, usage: DiskUsage | None) -> None:
        if usage is None:
            self.used_card.title_label.setText("Espaço utilizado")
            self.used_card.set_value("Indisponível", "Não foi possível ler o disco do sistema", 0)
            self.free_card.set_value("Indisponível", "")
            return
        self.used_card.title_label.setText(f"Espaço utilizado em {usage.path}")
        self.used_card.set_value(
            format_bytes(usage.used),
            f"{format_percent(usage.percent_used)} de {format_bytes(usage.total)}",
            usage.percent_used,
        )
        self.free_card.title_label.setText(f"Espaço livre em {usage.path}")
        self.free_card.set_value(
            format_bytes(usage.free),
            f"{format_percent(100 - usage.percent_used)} do disco",
        )

    def set_last_folder(self, path: str) -> None:
        visible = bool(path) and os.path.isdir(path)
        self.last_path.setText(path if visible else "")
        self.last_path.setToolTip(path)
        was_hidden = self.last_card.isHidden()
        self.last_card.setVisible(visible)
        if visible and was_hidden and self.isVisible():
            motion.fade_in(self.last_card)

    def set_busy(self, busy: bool) -> None:
        """Durante uma análise, o botão leva até o andamento em vez de abrir outra."""
        self.start_button.setText("Ver análise em andamento" if busy else "Iniciar análise")
        self.last_button.setEnabled(not busy)
