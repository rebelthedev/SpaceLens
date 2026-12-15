"""Página Sobre: identidade, versão e informações técnicas."""

import platform

import PySide6
from PySide6.QtCore import Qt, qVersion
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from spacelens import APP_NAME, __version__
from spacelens.ui import icons
from spacelens.ui.components import Card, make_label
from spacelens.ui.pages import ScrollPage


class AboutPage(ScrollPage):
    def __init__(self) -> None:
        super().__init__()
        intro = Card(padding=24)
        row = QHBoxLayout()
        row.setSpacing(20)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(64))
        row.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        name = make_label("SpaceLens", "title")
        texts.addWidget(name)
        texts.addWidget(make_label(
            "Mede o espaço ocupado por pastas e unidades e mostra o resultado num mapa proporcional.",
            "subtitle", wrap=True,
        ))
        texts.addSpacing(4)
        texts.addWidget(make_label(
            "Aplicativo desktop de código aberto. Ajuda você a descobrir o que ocupa espaço no "
            "computador e a encontrar arquivos que merecem atenção, sem nunca apagar ou mover "
            "nada por conta própria. O que fazer com cada arquivo é sempre decisão sua.",
            "muted", wrap=True,
        ))
        row.addLayout(texts, 1)
        intro.body.addLayout(row)
        self.content.addWidget(intro)

        info = Card(spacing=12)
        info.body.addWidget(make_label("Informações técnicas", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        rows = [
            ("Aplicativo", f"{APP_NAME} {__version__}"),
            ("Python", platform.python_version()),
            ("Interface", f"PySide6 {PySide6.__version__} (Qt {qVersion()})"),
            ("Sistema", f"{platform.system()} {platform.release()}"),
            ("Modo de operação", "Somente leitura — nada é apagado, movido ou alterado"),
            ("Licença", "MIT — código aberto"),
            ("Metodologia visual", "unslop, de Damir Sokolovsky (CC BY 4.0)"),
        ]
        for index, (label, value) in enumerate(rows):
            grid.addWidget(make_label(label, "caption"), index, 0)
            value_label = make_label(value, "path")
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(value_label, index, 1)
        grid.setColumnStretch(1, 1)
        info.body.addLayout(grid)
        self.content.addWidget(info)
        self.content.addStretch()
