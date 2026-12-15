"""Janela principal do SpaceLens.

Por enquanto ela apenas apresenta o aplicativo. Nas próximas etapas,
o conteúdo central será substituído pela visualização da análise.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMainWindow, QVBoxLayout, QWidget

from spacelens import APP_NAME, __version__


class MainWindow(QMainWindow):
    """Janela principal. QMainWindow já traz barra de menus e barra de status."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(800, 500)
        self.resize(1000, 650)

        # Conteúdo central: um título e uma frase de boas-vindas,
        # empilhados verticalmente (QVBoxLayout) e centralizados.
        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("titleLabel")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self.title_label.font()
        font.setPointSize(28)
        font.setBold(True)
        self.title_label.setFont(font)

        self.subtitle_label = QLabel(
            "Descubra o que está ocupando espaço no seu computador."
        )
        self.subtitle_label.setObjectName("subtitleLabel")
        self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout = QVBoxLayout()
        layout.addStretch()
        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)
        layout.addStretch()

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.statusBar().showMessage(f"Versão {__version__} — pronto")
