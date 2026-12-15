"""Janela principal do SpaceLens.

Organização (igual ao diagrama de referência):

    ┌──────────┬──────────────────────────────────────────┐
    │          │  Cabeçalho (título da seção)             │
    │ Sidebar  ├──────────────────────────────────────────┤
    │          │  Página atual (Início, Análise, ...)     │
    │          ├──────────────────────────────────────────┤
    │          │  Barra de status + controles             │
    └──────────┴──────────────────────────────────────────┘

A janela só ORGANIZA as peças e liga os sinais entre elas; o conteúdo de
cada seção fica em `ui/pages/`.
"""

import os

from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from spacelens import APP_NAME
from spacelens.core.diagnosis import DiagnosisProgress, DiagnosisReport, HashCache
from spacelens.core.formatting import format_bytes, format_count
from spacelens.core.models import AnalysisResult
from spacelens.core.scanner import ScanOptions, ScanProgress
from spacelens.services.storage import get_disk_usage
from spacelens.ui import icons, motion, theme
from spacelens.ui.components import FadeStack, IconButton, make_label
from spacelens.ui.locate import locator
from spacelens.ui.pages.about import AboutPage
from spacelens.ui.pages.analysis import AnalysisPage
from spacelens.ui.pages.charts import ChartsPage
from spacelens.ui.pages.diagnosis import DiagnosisPage
from spacelens.ui.pages.home import HomePage
from spacelens.ui.pages.settings import SettingsPage
from spacelens.ui.diagnosis_worker import DiagnosisWorker, options_from_preferences
from spacelens.ui.preferences import Preferences
from spacelens.ui.scan_worker import ScanWorker
from spacelens.ui.sidebar import Sidebar

HOME, ANALYSIS, CHARTS, DIAGNOSIS, SETTINGS, ABOUT = range(6)

# (texto do menu, ícone, título do cabeçalho, subtítulo do cabeçalho)
PAGES = [
    ("Início", "home", "Início", "Espaço do disco do sistema e ponto de partida"),
    ("Análise", "search", "Análise", "Tamanho real de pastas e unidades"),
    ("Gráficos", "chart", "Gráficos", "Mapa proporcional do espaço ocupado"),
    ("Diagnóstico", "diagnosis", "Diagnóstico", "O que pode estar sobrando, com o motivo de cada item"),
    ("Configurações", "settings", "Configurações", "Preferências salvas neste computador"),
    ("Sobre", "info", "Sobre", "Versão, licença e modo de operação"),
]

STATUS_COLORS = {"ready": theme.ACCENT, "busy": theme.TEXT_SECONDARY, "warning": theme.WARNING, "error": theme.DANGER}


class StatusFooter(QFrame):
    """Barra de status: indicador colorido, mensagem, versão e controles."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("StatusFooter")
        self.setFixedHeight(40)
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 0, 8, 0)
        row.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        row.addWidget(self.dot)
        self.message = QLabel()
        self.message.setMinimumWidth(40)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.message, 1)
        self.disk_label = make_label("", "mono")
        row.addWidget(self.disk_label)
        row.addSpacing(8)
        self.refresh_button = IconButton("refresh", "Atualizar informações do disco", 16)
        self.help_button = IconButton("help", "Ajuda e informações", 16)
        self.settings_button = IconButton("settings", "Configurações", 16)
        for button in (self.refresh_button, self.help_button, self.settings_button):
            row.addWidget(button)

    def set_status(self, text: str, kind: str = "ready") -> None:
        self.message.setText(text)
        self.message.setToolTip(text)
        self.dot.setStyleSheet(f"background: {STATUS_COLORS[kind]}; border-radius: 4px;")


class MainWindow(QMainWindow):
    def __init__(self, preferences: Preferences | None = None, on_progress=None) -> None:
        """`on_progress(fração, mensagem)` é chamado a cada página montada (usado pela splash)."""
        super().__init__()
        report = on_progress or (lambda fraction, message: None)
        self.preferences = preferences or Preferences()
        self.result: AnalysisResult | None = None
        self._worker: ScanWorker | None = None
        self._diagnosis_worker: DiagnosisWorker | None = None
        self.diagnosis_report: DiagnosisReport | None = None
        self.hash_cache = HashCache()      # vale pela sessão: rediagnosticar não relê o que não mudou
        motion.set_enabled(self.preferences.animations_enabled)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(1040, 680)
        self.resize(1320, 840)

        root = QWidget()
        root.setObjectName("Root")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.sidebar = Sidebar([(text, icon) for text, icon, _, _ in PAGES])
        root_layout.addWidget(self.sidebar)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        header = QVBoxLayout()
        header.setContentsMargins(32, 28, 32, 16)
        header.setSpacing(4)
        self.page_title = make_label("", "title")
        self.page_subtitle = make_label("", "muted")
        header.addWidget(self.page_title)
        header.addWidget(self.page_subtitle)
        column.addLayout(header)

        # Monta uma página por vez, avisando o progresso entre elas.
        report(0.1, "Montando a tela inicial...")
        self.home_page = HomePage()
        report(0.3, "Preparando a análise...")
        self.analysis_page = AnalysisPage()
        report(0.5, "Preparando os gráficos...")
        self.charts_page = ChartsPage()
        self.diagnosis_page = DiagnosisPage()
        report(0.7, "Carregando suas preferências...")
        self.settings_page = SettingsPage(self.preferences)
        self.about_page = AboutPage()
        report(0.9, "Finalizando a interface...")
        self.stack = FadeStack()
        self.stack.animations_enabled = self.preferences.animations_enabled
        for page in (self.home_page, self.analysis_page, self.charts_page, self.diagnosis_page,
                     self.settings_page, self.about_page):
            self.stack.addWidget(page)
        column.addWidget(self.stack, 1)

        self.footer = StatusFooter()
        column.addWidget(self.footer)
        root_layout.addLayout(column, 1)
        self.setCentralWidget(root)

        # --- ligações entre as peças ---
        self.sidebar.page_selected.connect(self.show_page)
        self.home_page.analysis_requested.connect(self._on_analysis_requested)
        self.home_page.refresh_requested.connect(self._on_refresh_clicked)
        self.analysis_page.analysis_requested.connect(self._on_analysis_requested)
        self.analysis_page.rescan_requested.connect(self._on_rescan_requested)
        self.analysis_page.cancel_requested.connect(self.cancel_scan)
        self.analysis_page.charts_requested.connect(lambda: self.show_page(CHARTS))
        self.charts_page.analysis_requested.connect(self._on_analysis_requested)
        self.analysis_page.diagnosis_requested.connect(self._on_diagnose_analyzed)
        self.diagnosis_page.choose_requested.connect(self._on_diagnosis_choose)
        self.diagnosis_page.rerun_requested.connect(self._on_diagnosis_rerun)
        self.diagnosis_page.cancel_requested.connect(self.cancel_diagnosis)
        self.settings_page.animations_changed.connect(self._on_animations_changed)
        self.footer.refresh_button.clicked.connect(self._on_refresh_clicked)
        self.footer.help_button.clicked.connect(lambda: self.show_page(ABOUT))
        self.footer.settings_button.clicked.connect(lambda: self.show_page(SETTINGS))
        self.home_page.rescan_last_requested.connect(self._on_rescan_last)
        locator.message.connect(self.footer.set_status)

        self.home_page.set_last_folder(self.preferences.last_folder)
        self.show_page(HOME, animated=False)
        self.footer.set_status("Pronto para analisar")

    # ---- navegação -----------------------------------------------------------
    @property
    def current_page(self) -> int:
        return self.stack.currentIndex()

    def show_page(self, index: int, animated: bool = True) -> None:
        _, _, title, subtitle = PAGES[index]
        self.page_title.setText(title)
        self.page_subtitle.setText(subtitle)
        self.sidebar.select(index)
        if animated:
            self.stack.set_current_index_animated(index)
        else:
            self.stack.setCurrentIndex(index)

    # ---- dados reais do sistema ------------------------------------------
    def refresh_storage(self) -> bool:
        """Lê o espaço do disco do sistema. Devolve False se não conseguir."""
        try:
            usage = get_disk_usage()
        except OSError:
            self.home_page.set_disk_usage(None)
            self.footer.disk_label.setText("")
            self.footer.set_status("Não foi possível ler o disco do sistema", "warning")
            return False
        self.home_page.set_disk_usage(usage)
        self.footer.disk_label.setText(f"{usage.path}  ·  {format_bytes(usage.free)} livres")
        return True

    def _on_refresh_clicked(self) -> None:
        if self.refresh_storage():
            self.footer.set_status("Informações do disco atualizadas")

    # ---- análise -------------------------------------------------------------
    @property
    def is_scanning(self) -> bool:
        return self._worker is not None

    def choose_folder(self) -> str | None:
        """Abre o seletor nativo de pastas. Devolve None se o usuário cancelar."""
        start = self.preferences.last_folder
        if not start or not os.path.isdir(start):
            start = os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "Escolha uma pasta ou unidade para analisar", start)
        return os.path.normpath(path) if path else None

    def _on_analysis_requested(self) -> None:
        if self.is_scanning:  # já existe uma análise: só mostra o andamento
            self.show_page(ANALYSIS)
            return
        path = self.choose_folder()
        if not path:
            self.footer.set_status("Seleção cancelada" if self.result is None else "Seleção cancelada — resultado anterior mantido")
            return  # permanece na página em que o usuário estava
        self.start_scan(path)

    def _on_rescan_last(self, path: str) -> None:
        if not self.is_scanning and path:
            self.start_scan(path)

    def _on_rescan_requested(self) -> None:
        if self.result is not None and not self.is_scanning:
            self.start_scan(self.result.root.path)

    def start_scan(self, path: str) -> ScanWorker | None:
        """Inicia a análise de `path` em segundo plano (a interface continua livre)."""
        if self.is_scanning:
            return None
        self.preferences.last_folder = path
        self.home_page.set_last_folder(path)
        options = ScanOptions(include_hidden=self.preferences.include_hidden_files)
        worker = ScanWorker(path, options, self)
        # Os sinais podem chegar depois de uma nova análise ter começado:
        # cada função confere se veio da análise atual.
        worker.progress.connect(lambda p, w=worker: self._on_scan_progress(w, p))
        worker.succeeded.connect(lambda r, w=worker: self._on_scan_succeeded(w, r))
        worker.cancelled.connect(lambda w=worker: self._on_scan_cancelled(w))
        worker.failed.connect(lambda m, w=worker: self._on_scan_failed(w, m))
        self._worker = worker
        self.analysis_page.start_scanning(path)
        self.home_page.set_busy(True)
        self.show_page(ANALYSIS)
        self.footer.set_status(f"Analisando {path}...", "busy")
        worker.start()
        return worker

    def cancel_scan(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self.analysis_page.show_cancelling()
            self.footer.set_status("Cancelando a análise...", "busy")

    def set_scan_progress(self, progress: ScanProgress) -> None:
        self.analysis_page.show_progress(progress)
        if self._worker is None or not self._worker.cancel_requested:
            self.footer.set_status(
                f"Analisando...  {format_count(progress.files)} arquivos  ·  "
                f"{format_count(progress.folders)} pastas  ·  {format_bytes(progress.bytes_found)}",
                "busy",
            )

    def _finish_worker(self, worker: ScanWorker) -> bool:
        """Encerra a análise atual. Devolve False se o sinal veio de uma análise antiga."""
        if worker is not self._worker:
            return False
        self._worker = None
        worker.wait()
        worker.deleteLater()
        self.home_page.set_busy(False)
        return True

    def _on_scan_progress(self, worker: ScanWorker, progress: ScanProgress) -> None:
        if worker is self._worker:
            self.set_scan_progress(progress)

    def _on_scan_succeeded(self, worker: ScanWorker, result: AnalysisResult) -> None:
        if not self._finish_worker(worker):
            return
        self.set_analysis_result(result)
        summary = (f"Análise concluída: {format_bytes(result.total_size)} em "
                   f"{format_count(result.file_count)} arquivos e {format_count(result.folder_count)} pastas")
        if result.issue_count:
            self.footer.set_status(f"{summary}  ·  {format_count(result.issue_count)} itens não puderam ser lidos", "warning")
        else:
            self.footer.set_status(summary)

    def _restore_after_interruption(self, notice: str) -> None:
        if self.result is not None:
            self.analysis_page.show_result(self.result)
        else:
            self.analysis_page.show_empty(notice)

    def _on_scan_cancelled(self, worker: ScanWorker) -> None:
        if not self._finish_worker(worker):
            return
        self._restore_after_interruption("Análise cancelada. Você pode iniciar outra quando quiser.")
        extra = " — exibindo o resultado anterior" if self.result is not None else ""
        self.footer.set_status(f"Análise cancelada{extra}", "warning")

    def _on_scan_failed(self, worker: ScanWorker, message: str) -> None:
        if not self._finish_worker(worker):
            return
        self._restore_after_interruption(message)
        self.footer.set_status(message, "error")

    def set_analysis_result(self, result: AnalysisResult | None) -> None:
        self.result = result
        if result is None:
            self.analysis_page.show_empty()
            self.footer.set_status("Pronto para analisar")
        else:
            self.analysis_page.show_result(result)
            self.footer.set_status("Análise concluída")
        self.charts_page.set_result(result)

    # ---- diagnóstico -------------------------------------------------------------
    @property
    def is_diagnosing(self) -> bool:
        return self._diagnosis_worker is not None

    def _on_diagnose_analyzed(self) -> None:
        if self.result is not None:
            self.start_diagnosis(self.result.root.path)

    def _on_diagnosis_choose(self) -> None:
        if self.is_diagnosing:
            return
        path = self.choose_folder()
        if path:
            self.start_diagnosis(path)
        else:
            self.footer.set_status("Seleção cancelada")

    def _on_diagnosis_rerun(self) -> None:
        if self.diagnosis_report is not None:
            self.start_diagnosis(self.diagnosis_report.root)

    def start_diagnosis(self, path: str) -> DiagnosisWorker | None:
        """Diagnostica `path` em segundo plano. Só uma execução por vez."""
        if self.is_diagnosing:
            self.show_page(DIAGNOSIS)
            return None
        worker = DiagnosisWorker(path, options_from_preferences(self.preferences), self.hash_cache, self)
        worker.progress.connect(lambda p, w=worker: self._on_diagnosis_progress(w, p))
        worker.succeeded.connect(lambda r, w=worker: self._on_diagnosis_succeeded(w, r))
        worker.cancelled.connect(lambda w=worker: self._on_diagnosis_cancelled(w))
        worker.failed.connect(lambda m, w=worker: self._on_diagnosis_failed(w, m))
        self._diagnosis_worker = worker
        self.diagnosis_page.start_running(path)
        self.show_page(DIAGNOSIS)
        self.footer.set_status(f"Diagnosticando {path}...", "busy")
        worker.start()
        return worker

    def cancel_diagnosis(self) -> None:
        if self._diagnosis_worker is not None:
            self._diagnosis_worker.cancel()
            self.diagnosis_page.show_cancelling()
            self.footer.set_status("Cancelando o diagnóstico...", "busy")

    def _finish_diagnosis(self, worker: DiagnosisWorker) -> bool:
        if worker is not self._diagnosis_worker:
            return False
        self._diagnosis_worker = None
        worker.wait()
        worker.deleteLater()
        return True

    def _on_diagnosis_progress(self, worker: DiagnosisWorker, progress: DiagnosisProgress) -> None:
        if worker is self._diagnosis_worker:
            self.diagnosis_page.show_progress(progress)

    def _on_diagnosis_succeeded(self, worker: DiagnosisWorker, report: DiagnosisReport) -> None:
        if not self._finish_diagnosis(worker):
            return
        self.diagnosis_report = report
        self.diagnosis_page.show_report(report)
        self.footer.set_status(
            f"Diagnóstico concluído: {format_count(len(report.findings))} itens apontados  ·  "
            f"cerca de {format_bytes(report.recoverable_estimate)} possivelmente recuperáveis (estimativa)"
        )

    def _on_diagnosis_cancelled(self, worker: DiagnosisWorker) -> None:
        if not self._finish_diagnosis(worker):
            return
        self.diagnosis_page.show_empty("Diagnóstico cancelado. Nada foi alterado.")
        extra = " — exibindo o resultado anterior" if self.diagnosis_report is not None else ""
        self.footer.set_status(f"Diagnóstico cancelado{extra}", "warning")

    def _on_diagnosis_failed(self, worker: DiagnosisWorker, message: str) -> None:
        if not self._finish_diagnosis(worker):
            return
        self.diagnosis_page.show_empty(message)
        self.footer.set_status(message, "error")

    def closeEvent(self, event) -> None:
        """Ao fechar durante uma análise ou diagnóstico, eles são cancelados com segurança antes de sair."""
        worker = self._worker
        if worker is not None:
            worker.cancel()
            worker.wait(10_000)
            self._worker = None
        diagnosis = self._diagnosis_worker
        if diagnosis is not None:
            diagnosis.cancel()
            diagnosis.wait(10_000)
            self._diagnosis_worker = None
        try:
            locator.message.disconnect(self.footer.set_status)
        except (RuntimeError, TypeError):
            pass
        super().closeEvent(event)

    def _on_animations_changed(self, enabled: bool) -> None:
        motion.set_enabled(enabled)
        self.stack.animations_enabled = enabled
