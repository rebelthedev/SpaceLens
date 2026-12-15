"""Página Análise com três estados: vazio, em andamento e resultado.

A janela principal controla esta página só por estes métodos:
`show_empty()`, `start_scanning()`, `show_progress(...)`, `show_cancelling()`
e `show_result(...)`. A troca entre estados usa a mesma transição discreta
das páginas (e é instantânea com as animações desligadas).
"""

import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from spacelens.core.formatting import format_bytes, format_count
from spacelens.core.models import AnalysisResult, RankedItem
from spacelens.core.scanner import ScanProgress
from spacelens.ui import motion, theme
from spacelens.ui.components import (
    Card,
    EmptyState,
    FadeStack,
    GhostButton,
    IconButton,
    PrimaryButton,
    RulerActivity,
    SecondaryButton,
    StatCard,
    elide_label,
    make_label,
)
from spacelens.ui.locate import context_menu, locator
from spacelens.ui.pages import PAGE_MARGINS

EMPTY, SCANNING, RESULT = 0, 1, 2
LIST_SIZE = 10        # itens nas listas de "maiores"
ISSUES_SHOWN = 30     # erros listados em detalhe


def _format_duration(seconds: float) -> str:
    if seconds < 1:
        return "menos de 1 s"
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes} min {secs} s" if minutes else f"{secs} s"


class _ShareBar(QWidget):
    """Barra fina com a fração de um item. Só o primeiro da lista usa o acento."""

    def __init__(self, fraction: float, lead: bool) -> None:
        super().__init__()
        self._fraction = max(0.0, min(1.0, fraction))
        self._color = QColor(theme.ACCENT if lead else "#4A4A4F")
        self.setFixedHeight(3)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRect(self.rect())
        p.setBrush(self._color)
        p.drawRect(QRectF(0, 0, max(2.0, self.width() * self._fraction), self.height()))


class _RankRow(QWidget):
    """Linha de uma lista de maiores: posição, nome, caminho, barra e tamanho."""

    def __init__(self, position: int, item: RankedItem, largest: int, is_dir: bool) -> None:
        super().__init__()
        self.item = item
        self.is_dir = is_dir
        self.setFixedHeight(52)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)
        number = make_label(f"{position:>2}", "mono")
        number.setFixedWidth(20)
        row.addWidget(number)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        name = elide_label(make_label(os.path.basename(item.path.rstrip("\\/")) or item.path))
        path = elide_label(make_label(os.path.dirname(item.path), "mono"))
        for label in (name, path):
            label.setToolTip(item.path)
        texts.addWidget(name)
        texts.addWidget(path)
        texts.addWidget(_ShareBar(item.size / largest if largest else 0, position == 1))
        row.addLayout(texts, 1)
        size = make_label(format_bytes(item.size), "mono")
        size.setStyleSheet(f"color: {theme.TEXT};")
        size.setFixedWidth(72)
        size.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(size)
        tip = "Abrir pasta no Explorador" if is_dir else "Mostrar no Explorador"
        self.reveal_button = IconButton("folder-open" if is_dir else "reveal", tip, 16)
        self.reveal_button.clicked.connect(lambda: locator.reveal(item.path))
        row.addWidget(self.reveal_button)

    def contextMenuEvent(self, event) -> None:
        context_menu(self, self.item.path, self.is_dir).exec(event.globalPos())


class _RankList(Card):
    def __init__(self, title: str, is_dir: bool) -> None:
        super().__init__(padding=20, spacing=8)
        self.is_dir = is_dir
        self.body.addWidget(make_label(title, "section"))
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        self.body.addLayout(self.rows)
        self.body.addStretch()
        self.items: list[RankedItem] = []

    def set_items(self, items: list[RankedItem], total: int) -> None:
        while self.rows.count():
            widget = self.rows.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        self.items = [item for item in items if item.size > 0][:LIST_SIZE]   # 0 B não é "maior"
        if not self.items:
            self.rows.addWidget(make_label("Nenhum item encontrado", "caption"))
        largest = self.items[0].size if self.items else 0
        for position, item in enumerate(self.items, 1):
            self.rows.addWidget(_RankRow(position, item, largest, self.is_dir))


class AnalysisPage(QWidget):
    analysis_requested = Signal()      # escolher uma pasta e analisar
    rescan_requested = Signal()        # analisar a mesma pasta de novo
    cancel_requested = Signal()
    charts_requested = Signal()        # abrir o treemap em Gráficos
    diagnosis_requested = Signal()     # diagnosticar a pasta analisada

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_MARGINS)
        self.states = FadeStack(rise=0)
        layout.addWidget(self.states)
        self.states.addWidget(self._build_empty())
        self.states.addWidget(self._build_scanning())
        self.states.addWidget(self._build_result())
        self.result: AnalysisResult | None = None

    # ---- construção --------------------------------------------------------
    def _build_empty(self) -> QWidget:
        empty_card = Card(padding=0)
        self.start_button = PrimaryButton("Iniciar análise", "play")
        self.start_button.clicked.connect(self.analysis_requested)
        self.empty_state = EmptyState(
            "search",
            "Escolha uma pasta ou unidade para medir",
            "O SpaceLens soma o tamanho real de tudo o que há dentro dela e mostra os maiores "
            "arquivos e pastas. Ele apenas lê: nada é apagado ou movido.",
            self.start_button,
        )
        self.notice = make_label("", "warning", wrap=True)
        self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.notice.setContentsMargins(64, 0, 64, 0)
        self.notice.hide()
        empty_card.body.addWidget(self.empty_state, 1)
        empty_card.body.addWidget(self.notice)
        empty_card.body.addSpacing(32)
        return empty_card

    def _build_scanning(self) -> QWidget:
        card = Card(padding=40, spacing=12)
        card.body.addStretch()
        self.scan_title = make_label("Medindo...", "section")
        self.scan_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        elide_label(self.scan_title)
        card.body.addWidget(self.scan_title)

        bar_row = QHBoxLayout()
        bar_row.addStretch()
        self.scan_progress = RulerActivity()   # indeterminado: o total não é conhecido de antemão
        self.scan_progress.setFixedWidth(420)
        bar_row.addWidget(self.scan_progress)
        bar_row.addStretch()
        card.body.addSpacing(8)
        card.body.addLayout(bar_row)

        self.scan_path = elide_label(make_label("", "mono"))
        self.scan_path.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.scan_path)

        counters = QHBoxLayout()
        counters.setSpacing(40)
        counters.addStretch()
        self.scan_files = self._counter(counters, "arquivos")
        self.scan_folders = self._counter(counters, "pastas")
        self.scan_size = self._counter(counters, "encontrados")
        self.scan_issues = self._counter(counters, "não lidos")
        counters.addStretch()
        card.body.addSpacing(16)
        card.body.addLayout(counters)

        self.cancel_button = SecondaryButton("Cancelar", "stop")
        self.cancel_button.clicked.connect(self._on_cancel_clicked)
        card.body.addSpacing(16)
        card.body.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignHCenter)
        card.body.addStretch()
        return card

    @staticmethod
    def _counter(row: QHBoxLayout, caption: str):
        box = QVBoxLayout()
        box.setSpacing(0)
        value = make_label("0", "value")
        value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value.setMinimumWidth(96)
        text = make_label(caption, "caption")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(value)
        box.addWidget(text)
        row.addLayout(box)
        return value

    def _build_result(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self.result_path = elide_label(make_label("", "section"))
        self.result_meta = make_label("", "caption")
        texts.addWidget(self.result_path)
        texts.addWidget(self.result_meta)
        header.addLayout(texts, 1)
        self.charts_button = PrimaryButton("Ver treemap", "treemap")
        self.charts_button.clicked.connect(self.charts_requested)
        self.diagnosis_button = SecondaryButton("Diagnosticar", "diagnosis")
        self.diagnosis_button.clicked.connect(self.diagnosis_requested)
        self.rescan_button = SecondaryButton("Analisar novamente", "refresh")
        self.rescan_button.clicked.connect(self.rescan_requested)
        self.new_button = GhostButton("Nova análise", "search")
        self.new_button.clicked.connect(self.analysis_requested)
        for button in (self.charts_button, self.diagnosis_button, self.rescan_button, self.new_button):
            header.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(16)
        self.total_card = StatCard("Tamanho analisado")
        self.files_card = StatCard("Arquivos")
        self.folders_card = StatCard("Pastas")
        cards.addWidget(self.total_card, 2)
        cards.addWidget(self.files_card, 1)
        cards.addWidget(self.folders_card, 1)
        layout.addLayout(cards)

        lists = QGridLayout()
        lists.setSpacing(16)
        self.largest_files = _RankList("Maiores arquivos", is_dir=False)
        self.largest_folders = _RankList("Maiores pastas", is_dir=True)
        lists.addWidget(self.largest_files, 0, 0)
        lists.addWidget(self.largest_folders, 0, 1)
        lists.setColumnStretch(0, 1)
        lists.setColumnStretch(1, 1)
        layout.addLayout(lists)

        self.issues_card = Card(padding=20, spacing=8)
        self.issues_title = make_label("", "section")
        self.issues_card.body.addWidget(self.issues_title)
        self.issues_text = make_label("", "caption", wrap=True)
        self.issues_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.issues_card.body.addWidget(self.issues_text)
        layout.addWidget(self.issues_card)
        layout.addStretch()
        scroll.setWidget(page)
        self._entering = [self.total_card, self.files_card, self.folders_card,
                          self.largest_files, self.largest_folders]
        return scroll

    # ---- API usada pela janela principal ----------------------------------
    @property
    def state(self) -> int:
        return self.states.currentIndex()

    def _go(self, state: int) -> None:
        self.states.set_current_index_animated(state)
        if state == SCANNING:
            self.scan_progress.start()
        else:
            self.scan_progress.stop()

    def show_empty(self, notice: str = "") -> None:
        self.notice.setText(notice)
        self.notice.setVisible(bool(notice))
        self._go(EMPTY)

    def start_scanning(self, path: str) -> None:
        """Prepara a tela de andamento para uma nova análise."""
        self.scan_title.setText(f"Medindo {path}")
        self.scan_title.setToolTip(path)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText("Cancelar")
        self.show_progress(ScanProgress(path, 0, 0, 0, 0))

    def show_progress(self, progress: ScanProgress) -> None:
        self.scan_path.setText(progress.current_path)
        self.scan_path.setToolTip(progress.current_path)
        self.scan_files.setText(format_count(progress.files))
        self.scan_folders.setText(format_count(progress.folders))
        self.scan_size.setText(format_bytes(progress.bytes_found))
        self.scan_issues.setText(format_count(progress.issues))
        if self.state != SCANNING:
            self._go(SCANNING)

    def show_cancelling(self) -> None:
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("Cancelando...")
        self.scan_title.setText("Cancelando a análise...")

    def _on_cancel_clicked(self) -> None:
        self.show_cancelling()
        self.cancel_requested.emit()

    def show_result(self, result: AnalysisResult) -> None:
        self.result = result
        root = result.root
        self.result_path.setText(root.path or root.name)
        self.result_path.setToolTip(root.path or root.name)
        self.result_meta.setText(f"Análise concluída em {_format_duration(result.duration)}")
        self.total_card.set_value(format_bytes(root.size), f"{format_count(root.size)} bytes")
        self.files_card.set_value(format_count(result.file_count), "arquivos encontrados")
        self.folders_card.set_value(format_count(result.folder_count), "pastas encontradas")
        self.largest_files.set_items(result.largest_files, root.size)
        self.largest_folders.set_items(result.largest_folders, root.size)
        self._show_issues(result)
        entering = self.state != RESULT
        self._go(RESULT)
        if entering and self.isVisible():
            motion.stagger_in(self._entering)

    def _show_issues(self, result: AnalysisResult) -> None:
        notes = []
        if result.skipped_links:
            notes.append(f"{format_count(result.skipped_links)} links simbólicos, junções ou pontos de montagem "
                         "não foram seguidos (para não sair da pasta escolhida).")
        if result.skipped_hidden:
            notes.append(f"{format_count(result.skipped_hidden)} itens ocultos foram ignorados "
                         "(altere em Configurações › Incluir arquivos ocultos).")
        if not result.issue_count:
            self.issues_title.setText("Nenhum erro de leitura")
        else:
            self.issues_title.setText(f"{format_count(result.issue_count)} itens não puderam ser lidos")
            lines = [f"• {issue.path} — {issue.reason}" for issue in result.issues[:ISSUES_SHOWN]]
            hidden = result.issue_count - len(lines)
            if hidden > 0:
                lines.append(f"... e mais {format_count(hidden)}.")
            notes.append("Esses itens ficaram de fora dos totais:\n" + "\n".join(lines))
        self.issues_text.setText("\n\n".join(notes) or "Todos os itens foram lidos com sucesso.")
