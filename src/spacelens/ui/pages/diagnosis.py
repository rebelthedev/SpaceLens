"""Página Diagnóstico: o que pode estar sobrando, com o motivo de cada item.

Estados: vazio, em andamento e resultado (como a página Análise). A lógica
fica em `core/diagnosis/`; aqui só mostramos o relatório, com filtros, uma
tabela e um painel com o caminho completo do item selecionado.

O SpaceLens não apaga, move nem altera nada. A página deixa isso claro e
oferece só uma ação por item: mostrar onde ele está, no Explorador.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QRect,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from spacelens.core.diagnosis import (
    CATEGORY_LABELS,
    EVIDENCE_LABELS,
    Category,
    DiagnosisProgress,
    DiagnosisReport,
    Evidence,
    Finding,
)
from spacelens.core.formatting import format_bytes, format_count
from spacelens.ui import icons, motion, theme
from spacelens.ui.components import (
    Card,
    EmptyState,
    FadeStack,
    GhostButton,
    IconButton,
    PrimaryButton,
    Ruler,
    RulerActivity,
    SecondaryButton,
    StatCard,
    elide_label,
    make_label,
)
from spacelens.ui.locate import context_menu, locator
from spacelens.ui.pages import PAGE_MARGINS

EMPTY, RUNNING, RESULT = 0, 1, 2

# Colunas da tabela.
COL_NAME, COL_CATEGORY, COL_SIZE, COL_EVIDENCE, COL_REASON, COL_PATH, COL_ACTION = range(7)
HEADERS = ["Nome", "Categoria", "Tamanho", "Verificação", "Motivo", "Caminho", ""]

CATEGORY_ORDER = [Category.DUPLICATE, Category.TEMPORARY, Category.CACHE, Category.LARGE,
                  Category.OLD, Category.INTEGRITY]
EVIDENCE_COLORS = {
    Evidence.CONFIRMED: theme.TEXT,
    Evidence.SUSPECTED: theme.WARNING,
    Evidence.INCONCLUSIVE: theme.TEXT_MUTED,
}
SORT_ROLE = Qt.ItemDataRole.UserRole + 1
FINDING_ROLE = Qt.ItemDataRole.UserRole + 2

PLURAL_LABELS = {
    Category.DUPLICATE: "duplicados", Category.TEMPORARY: "temporários", Category.CACHE: "caches",
    Category.LARGE: "grandes", Category.OLD: "antigos", Category.INTEGRITY: "possivelmente corrompidos",
}

ESTIMATE_NOTE = ("Estimativa, não garantia. Soma só cópias extras de duplicados confirmados, "
                 "itens em pastas temporárias e caches reconhecidos.")


def _duration(seconds: float) -> str:
    if seconds < 1:
        return "menos de 1 s"
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes} min {secs} s" if minutes else f"{secs} s"


# ---- modelo da tabela -------------------------------------------------------------
class FindingsModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.findings: list[Finding] = []

    def set_findings(self, findings: list[Finding]) -> None:
        self.beginResetModel()
        self.findings = list(findings)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802 (API do Qt)
        return 0 if parent.isValid() else len(self.findings)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section]
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.TextAlignmentRole:
            if section == COL_SIZE:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        f = self.findings[index.row()]
        col = index.column()
        if role == FINDING_ROLE:
            return f
        if role == Qt.ItemDataRole.DisplayRole:
            if col == COL_NAME:
                return f.name
            if col == COL_CATEGORY:
                label = CATEGORY_LABELS[f.category]
                return f"{label} · grupo {f.group}" if f.group else label
            if col == COL_SIZE:
                return format_bytes(f.size)
            if col == COL_EVIDENCE:
                return EVIDENCE_LABELS[f.evidence]
            if col == COL_REASON:
                return f.reason
            if col == COL_PATH:
                return f.path
            return None
        if role == SORT_ROLE:
            if col == COL_SIZE:
                return f.size
            if col == COL_EVIDENCE:
                return list(Evidence).index(f.evidence)
            if col == COL_CATEGORY:
                return (CATEGORY_ORDER.index(f.category), f.group or 0)
            return self.data(index).lower() if col != COL_ACTION else 0
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == COL_ACTION:
                return "Abrir pasta no Explorador" if f.is_dir else "Mostrar no Explorador"
            if col in (COL_REASON, COL_PATH, COL_NAME):
                return f.path if col != COL_REASON else f.reason
        if role == Qt.ItemDataRole.ForegroundRole:
            if col == COL_EVIDENCE:
                return QColor(EVIDENCE_COLORS[f.evidence])
            if col in (COL_PATH, COL_REASON, COL_CATEGORY):
                return QColor(theme.TEXT_SECONDARY)
        if role == Qt.ItemDataRole.TextAlignmentRole and col == COL_SIZE:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.FontRole and col in (COL_SIZE, COL_PATH):
            return theme.mono_font(12)
        return None


class FindingsFilter(QSortFilterProxyModel):
    """Filtra por categoria e por tipo de evidência (None = todas)."""

    def __init__(self) -> None:
        super().__init__()
        self.category: Category | None = None
        self.evidence: Evidence | None = None
        self.setSortRole(SORT_ROLE)

    def set_filters(self, category: Category | None, evidence: Evidence | None) -> None:
        self.beginFilterChange()
        self.category, self.evidence = category, evidence
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, row: int, parent) -> bool:  # noqa: N802
        f = self.sourceModel().findings[row]
        return ((self.category is None or f.category == self.category)
                and (self.evidence is None or f.evidence == self.evidence))


class _ElideRight(QStyledItemDelegate):
    """Motivo: corta no fim (o começo é o que importa). Caminhos cortam no meio."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.textElideMode = Qt.TextElideMode.ElideRight


class _ActionDelegate(QStyledItemDelegate):
    """Última coluna: ícone "mostrar no Explorador", clicável em cada linha."""

    revealed = Signal(object)   # Finding

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        f = index.data(FINDING_ROLE)
        if f is None:
            return
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        color = theme.TEXT if hovered else theme.TEXT_MUTED
        pix = icons.pixmap("folder-open" if f.is_dir else "reveal", color, 16)
        rect = QRect(0, 0, 16, 16)
        rect.moveCenter(option.rect.center())
        painter.drawPixmap(rect, pix)

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            f = index.data(FINDING_ROLE)
            if f is not None:
                self.revealed.emit(f)
                return True
        return super().editorEvent(event, model, option, index)


# ---- painel do item selecionado --------------------------------------------------------
class _DetailsPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.finding: Finding | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = elide_label(make_label("Selecione um item para ver o caminho completo", "muted"))
        self.path = make_label("", "path")
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path.setWordWrap(True)
        self.reason = make_label("", "caption", wrap=True)
        texts.addWidget(self.title)
        texts.addWidget(self.path)
        texts.addWidget(self.reason)
        row.addLayout(texts, 1)
        self.reveal_button = SecondaryButton("Mostrar no Explorador", "reveal")
        self.reveal_button.clicked.connect(lambda: self.finding and locator.reveal(self.finding.path))
        self.copy_button = IconButton("copy", "Copiar caminho", 16)
        self.copy_button.clicked.connect(lambda: self.finding and locator.copy_path(self.finding.path))
        row.addWidget(self.reveal_button, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignTop)
        self.show_finding(None)

    def show_finding(self, f: Finding | None) -> None:
        self.finding = f
        has = f is not None
        self.reveal_button.setEnabled(has)
        self.copy_button.setEnabled(has)
        self.path.setVisible(has)
        self.reason.setVisible(has)
        if not has:
            self.title.setText("Selecione um item para ver o caminho completo")
            return
        parts = [f.name, CATEGORY_LABELS[f.category], EVIDENCE_LABELS[f.evidence].lower(), format_bytes(f.size)]
        if f.modified:
            parts.append("modificado em " + datetime.fromtimestamp(f.modified).strftime("%d/%m/%Y"))
        self.title.setText("  ·  ".join(parts))
        self.title.setToolTip(f.path)
        self.path.setText(f.path)
        self.reason.setText(f.reason)
        self.reveal_button.setText("Abrir pasta" if f.is_dir else "Mostrar no Explorador")


# ---- página ----------------------------------------------------------------------
class DiagnosisPage(QWidget):
    choose_requested = Signal()     # escolher uma pasta para diagnosticar
    rerun_requested = Signal()      # diagnosticar a mesma pasta de novo
    cancel_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_MARGINS)
        self.states = FadeStack(rise=0)
        layout.addWidget(self.states)
        self.states.addWidget(self._build_empty())
        self.states.addWidget(self._build_running())
        self.states.addWidget(self._build_result())
        self.report: DiagnosisReport | None = None

    # ---- construção --------------------------------------------------------
    def _build_empty(self) -> QWidget:
        card = Card(padding=0)
        self.start_button = PrimaryButton("Escolher pasta", "diagnosis")
        self.start_button.clicked.connect(self.choose_requested)
        self.empty_state = EmptyState(
            "diagnosis",
            "Encontre o que pode estar sobrando",
            "Duplicados confirmados por conteúdo, arquivos temporários, caches conhecidos, arquivos "
            "grandes ou antigos e arquivos possivelmente corrompidos. Cada item vem com o motivo. "
            "O SpaceLens só aponta: decidir e agir fica com você, fora dele.",
            self.start_button,
        )
        self.notice = make_label("", "warning", wrap=True)
        self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.notice.setContentsMargins(64, 0, 64, 0)
        self.notice.hide()
        card.body.addWidget(self.empty_state, 1)
        card.body.addWidget(self.notice)
        card.body.addSpacing(32)
        return card

    def _build_running(self) -> QWidget:
        card = Card(padding=40, spacing=12)
        card.body.addStretch()
        self.run_title = elide_label(make_label("Diagnosticando...", "section"))
        self.run_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.run_title)
        self.run_phase = make_label("", "muted")
        self.run_phase.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.run_phase)

        bar_row = QHBoxLayout()
        bar_row.addStretch()
        self.run_activity = RulerActivity()      # passada pelas pastas: total desconhecido
        self.run_activity.setFixedWidth(420)
        self.run_steps = Ruler()                 # comparação e verificação: total conhecido
        self.run_steps.setFixedWidth(420)
        self.run_steps.hide()
        bar_row.addWidget(self.run_activity)
        bar_row.addWidget(self.run_steps)
        bar_row.addStretch()
        card.body.addSpacing(8)
        card.body.addLayout(bar_row)

        self.run_path = elide_label(make_label("", "mono"))
        self.run_path.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.run_path)

        counters = QHBoxLayout()
        counters.setSpacing(40)
        counters.addStretch()
        self.run_files = self._counter(counters, "arquivos examinados")
        self.run_bytes = self._counter(counters, "examinados")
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
        value.setMinimumWidth(120)
        text = make_label(caption, "caption")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(value)
        box.addWidget(text)
        row.addLayout(box)
        return value

    def _build_result(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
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
        self.rerun_button = SecondaryButton("Diagnosticar de novo", "refresh")
        self.rerun_button.clicked.connect(self.rerun_requested)
        self.other_button = GhostButton("Outra pasta", "search")
        self.other_button.clicked.connect(self.choose_requested)
        header.addWidget(self.rerun_button, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.other_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(16)
        self.estimate_card = StatCard("Espaço possivelmente recuperável")
        self.estimate_card.detail_label.setText(ESTIMATE_NOTE)
        self.found_card = StatCard("Itens apontados")
        self.integrity_card = StatCard("Integridade")
        cards.addWidget(self.estimate_card, 2)
        cards.addWidget(self.found_card, 1)
        cards.addWidget(self.integrity_card, 1)
        layout.addLayout(cards)

        table_card = Card(padding=20, spacing=8)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.category_filter = QComboBox()
        self.evidence_filter = QComboBox()
        self.evidence_filter.addItem("Qualquer verificação", None)
        for evidence in Evidence:
            self.evidence_filter.addItem(EVIDENCE_LABELS[evidence], evidence)
        for combo in (self.category_filter, self.evidence_filter):
            combo.setMinimumWidth(200)
            combo.currentIndexChanged.connect(self._apply_filters)
            filters.addWidget(combo)
        filters.addStretch()
        self.shown_label = make_label("", "caption")
        filters.addWidget(self.shown_label)
        table_card.body.addLayout(filters)

        self.model = FindingsModel()
        self.proxy = FindingsFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setMouseTracking(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        self.table.doubleClicked.connect(self._on_double_clicked)
        head = self.table.horizontalHeader()
        head.setHighlightSections(False)
        head.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for col, width in ((COL_NAME, 180), (COL_CATEGORY, 140), (COL_SIZE, 80), (COL_EVIDENCE, 96),
                           (COL_PATH, 250)):
            self.table.setColumnWidth(col, width)
        head.setSectionResizeMode(COL_REASON, QHeaderView.ResizeMode.Stretch)
        self.reason_delegate = _ElideRight(self.table)
        self.table.setItemDelegateForColumn(COL_REASON, self.reason_delegate)
        head.setSectionResizeMode(COL_ACTION, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(COL_ACTION, 40)
        self.action_delegate = _ActionDelegate(self.table)
        self.action_delegate.revealed.connect(lambda f: locator.reveal(f.path))
        self.table.setItemDelegateForColumn(COL_ACTION, self.action_delegate)
        self.table.selectionModel().currentRowChanged.connect(self._on_current_changed)
        table_card.body.addWidget(self.table, 1)

        self.details = _DetailsPanel()
        table_card.body.addWidget(self.details)
        layout.addWidget(table_card, 1)

        self.notes = make_label("", "caption", wrap=True)
        layout.addWidget(self.notes)
        self._entering = [self.estimate_card, self.found_card, self.integrity_card, table_card]
        return page

    # ---- API usada pela janela principal ----------------------------------
    @property
    def state(self) -> int:
        return self.states.currentIndex()

    def _go(self, state: int) -> None:
        self.states.set_current_index_animated(state)
        if state == RUNNING:
            self.run_activity.start()
        else:
            self.run_activity.stop()

    def show_empty(self, notice: str = "") -> None:
        self.notice.setText(notice)
        self.notice.setVisible(bool(notice))
        if self.report is not None and notice:
            self._go(RESULT)        # mantém o resultado anterior visível
            return
        self._go(EMPTY)

    def start_running(self, path: str) -> None:
        self.run_title.setText(f"Diagnosticando {path}")
        self.run_title.setToolTip(path)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText("Cancelar")
        self.show_progress(DiagnosisProgress("Percorrendo as pastas", path, 0, 0))

    def show_progress(self, progress: DiagnosisProgress) -> None:
        if self.cancel_button.isEnabled():
            self.run_phase.setText(progress.phase)
        self.run_path.setText(progress.current_path)
        self.run_path.setToolTip(progress.current_path)
        self.run_files.setText(format_count(progress.files))
        self.run_bytes.setText(format_bytes(progress.bytes_found))
        determinate = progress.steps > 0
        if determinate:
            self.run_steps.setRange(0, progress.steps)
            self.run_steps.setValue(progress.step)
        if determinate != self.run_steps.isVisible():
            self.run_steps.setVisible(determinate)
            self.run_activity.setVisible(not determinate)
            (self.run_activity.stop if determinate else self.run_activity.start)()
        if self.state != RUNNING:
            self._go(RUNNING)

    def show_cancelling(self) -> None:
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("Cancelando...")
        self.run_phase.setText("Cancelando o diagnóstico...")

    def _on_cancel_clicked(self) -> None:
        self.show_cancelling()
        self.cancel_requested.emit()

    def show_report(self, report: DiagnosisReport) -> None:
        self.report = report
        self.notice.hide()
        self.result_path.setText(report.root)
        self.result_path.setToolTip(report.root)
        self.result_meta.setText(
            f"Diagnóstico concluído em {_duration(report.duration)}  ·  "
            f"{format_count(report.files_examined)} arquivos  ·  {format_bytes(report.bytes_examined)} examinados"
        )
        self.estimate_card.set_value(format_bytes(report.recoverable_estimate), ESTIMATE_NOTE)
        counts = report.counts()
        total = len(report.findings)
        detail = "\n".join(f"{format_count(counts[c])} {PLURAL_LABELS[c]}" for c in CATEGORY_ORDER if counts[c])
        self.found_card.set_value(format_count(total), detail or "nada apontado")
        problems = counts[Category.INTEGRITY]
        if report.integrity_checked or report.integrity_not_verified:
            self.integrity_card.set_value(
                format_count(problems),
                f"com problema em {format_count(report.integrity_checked)} verificados\n"
                f"{format_count(report.integrity_not_verified)} não verificados por tamanho",
            )
        else:
            self.integrity_card.set_value("—", "verificação desligada em Configurações")

        self.model.set_findings(report.findings)
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem(f"Todas as categorias ({format_count(total)})", None)
        for c in CATEGORY_ORDER:
            if counts[c]:
                self.category_filter.addItem(f"{CATEGORY_LABELS[c]} ({format_count(counts[c])})", c)
        self.category_filter.blockSignals(False)
        self.evidence_filter.blockSignals(True)
        self.evidence_filter.setCurrentIndex(0)
        self.evidence_filter.blockSignals(False)
        self.table.sortByColumn(COL_SIZE, Qt.SortOrder.DescendingOrder)
        self._apply_filters()
        self.details.show_finding(None)
        self.notes.setText(self._notes(report))

        entering = self.state != RESULT
        self._go(RESULT)
        if entering and self.isVisible():
            motion.stagger_in(self._entering)

    @staticmethod
    def _notes(report: DiagnosisReport) -> str:
        notes = ["Nada foi apagado, movido ou alterado. O que fazer com cada item é decisão sua, fora do SpaceLens.",
                 "A integridade só é verificada em ZIP (e Office), GZIP, PNG, JPEG e PDF; "
                 "os demais formatos ficam como não verificados, nunca como corrompidos."]
        if report.skipped_hidden:
            notes.append(f"{format_count(report.skipped_hidden)} itens ocultos ignorados (a pasta AppData, onde "
                         "ficam os caches, é oculta; inclua ocultos em Configurações).")
        if report.skipped_cloud:
            notes.append(f"{format_count(report.skipped_cloud)} arquivos só na nuvem não foram lidos, "
                         "para não forçar o download.")
        if report.skipped_links:
            notes.append(f"{format_count(report.skipped_links)} links e junções não foram seguidos.")
        if report.read_errors:
            notes.append(f"{format_count(report.read_errors)} itens não puderam ser lidos.")
        return "  ".join(notes)

    # ---- filtros e seleção -------------------------------------------------------
    def _apply_filters(self) -> None:
        self.proxy.set_filters(self.category_filter.currentData(), self.evidence_filter.currentData())
        shown = self.proxy.rowCount()
        size = sum(self.proxy.index(r, 0).data(FINDING_ROLE).size for r in range(shown))
        self.shown_label.setText(f"{format_count(shown)} itens  ·  {format_bytes(size)}")

    def finding_at(self, row: int) -> Finding | None:
        index = self.proxy.index(row, 0)
        return index.data(FINDING_ROLE) if index.isValid() else None

    def _on_current_changed(self, current, _previous) -> None:
        self.details.show_finding(current.data(FINDING_ROLE) if current.isValid() else None)

    def _on_double_clicked(self, index) -> None:
        f = index.data(FINDING_ROLE)
        if f is not None and index.column() != COL_ACTION:
            locator.reveal(f.path)

    def menu_at(self, pos):
        """Menu de clique direito da linha em `pos` (None fora das linhas)."""
        index = self.table.indexAt(pos)
        f = index.data(FINDING_ROLE) if index.isValid() else None
        return context_menu(self.table, f.path, f.is_dir) if f is not None else None

    def _on_context_menu(self, pos) -> None:
        menu = self.menu_at(pos)
        if menu is not None:
            menu.exec(self.table.viewport().mapToGlobal(pos))
