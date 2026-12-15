"""Página Configurações: preferências salvas entre execuções."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from spacelens.ui.components import Card, Divider, IconTile, ToggleSwitch, make_label
from spacelens.ui.pages import ScrollPage
from spacelens.ui.preferences import DUPLICATE_MIN_MB, LARGE_FILE_MIN_MB, OLD_FILE_YEARS, Preferences


def _setting_row(icon_name: str, title: str, description: str, control: QWidget) -> QWidget:
    row_widget = QWidget()
    row = QHBoxLayout(row_widget)
    row.setContentsMargins(0, 8, 0, 8)
    row.setSpacing(12)
    row.addWidget(IconTile(icon_name), 0, Qt.AlignmentFlag.AlignTop)
    texts = QVBoxLayout()
    texts.setSpacing(2)
    texts.addWidget(make_label(title))
    texts.addWidget(make_label(description, "caption", wrap=True))
    row.addLayout(texts, 1)
    row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row_widget


def _combo(options: tuple[int, ...], label, current: int) -> QComboBox:
    combo = QComboBox()
    combo.setCursor(Qt.CursorShape.PointingHandCursor)
    for value in options:
        combo.addItem(label(value), value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    combo.setMinimumWidth(144)
    return combo


def _mb(value: int) -> str:
    return "1 GB" if value == 1024 else f"{value} MB"


class SettingsPage(ScrollPage):
    animations_changed = Signal(bool)

    def __init__(self, preferences: Preferences) -> None:
        super().__init__()
        self._preferences = preferences

        appearance = Card(spacing=4)
        appearance.body.addWidget(make_label("Aparência", "section"))
        theme_pill = QLabel("Escuro")
        theme_pill.setObjectName("Pill")
        appearance.body.addWidget(_setting_row(
            "theme", "Tema", "Grafite escuro, pensado para longas sessões e para destacar o mapa", theme_pill,
        ))
        appearance.body.addWidget(Divider())
        self.animations_toggle = ToggleSwitch()
        self.animations_toggle.setChecked(preferences.animations_enabled)
        self.animations_toggle.toggled.connect(self._on_animations)
        appearance.body.addWidget(_setting_row(
            "motion", "Animações da interface",
            "Transições entre páginas, entrada dos blocos do treemap e respostas ao passar o mouse. "
            "Desligadas, tudo funciona igual, sem movimento.",
            self.animations_toggle,
        ))
        self.content.addWidget(appearance)

        analysis = Card(spacing=4)
        analysis.body.addWidget(make_label("Análise", "section"))
        self.hidden_toggle = ToggleSwitch()
        self.hidden_toggle.setChecked(preferences.include_hidden_files)
        self.hidden_toggle.toggled.connect(self._on_hidden)
        analysis.body.addWidget(_setting_row(
            "file", "Incluir arquivos ocultos",
            "Considera arquivos e pastas ocultos (como AppData, onde ficam os caches dos programas). "
            "Vale a partir da próxima análise ou diagnóstico.",
            self.hidden_toggle,
        ))
        self.content.addWidget(analysis)

        diagnosis = Card(spacing=4)
        diagnosis.body.addWidget(make_label("Diagnóstico", "section"))
        self.large_combo = _combo(LARGE_FILE_MIN_MB, lambda v: f"A partir de {_mb(v)}", preferences.large_file_min_mb)
        self.large_combo.currentIndexChanged.connect(self._on_large)
        diagnosis.body.addWidget(_setting_row(
            "weight", "Arquivos grandes", "Tamanho mínimo para um arquivo aparecer como grande", self.large_combo,
        ))
        diagnosis.body.addWidget(Divider())
        self.old_combo = _combo(OLD_FILE_YEARS, lambda v: f"{v} ano" + ("s" if v > 1 else ""), preferences.old_file_years)
        self.old_combo.currentIndexChanged.connect(self._on_old)
        diagnosis.body.addWidget(_setting_row(
            "clock", "Arquivos antigos", "Tempo sem modificação para um arquivo aparecer como antigo", self.old_combo,
        ))
        diagnosis.body.addWidget(Divider())
        self.duplicate_combo = _combo(DUPLICATE_MIN_MB, lambda v: f"A partir de {_mb(v)}", preferences.duplicate_min_mb)
        self.duplicate_combo.currentIndexChanged.connect(self._on_duplicate)
        diagnosis.body.addWidget(_setting_row(
            "copies", "Duplicados",
            "Arquivos menores não são comparados. Valores maiores deixam a verificação mais rápida.",
            self.duplicate_combo,
        ))
        diagnosis.body.addWidget(Divider())
        self.integrity_toggle = ToggleSwitch()
        self.integrity_toggle.setChecked(preferences.check_integrity)
        self.integrity_toggle.toggled.connect(self._on_integrity)
        diagnosis.body.addWidget(_setting_row(
            "shield", "Verificar integridade",
            "Lê o conteúdo de ZIP (e DOCX, XLSX, PPTX), PNG, GZIP, JPEG e PDF para encontrar arquivos "
            "danificados. Outros formatos aparecem como não verificados.",
            self.integrity_toggle,
        ))
        self.content.addWidget(diagnosis)

        safety = Card(spacing=4)
        safety.body.addWidget(make_label("Segurança", "section"))
        safety.body.addWidget(_setting_row(
            "shield", "Somente leitura",
            "O SpaceLens apenas lê tamanhos, datas e, no diagnóstico, o conteúdo para comparar arquivos. "
            "Ele não exclui, move, renomeia nem altera nada. Links simbólicos e junções não são seguidos.",
            QLabel(""),
        ))
        self.content.addWidget(safety)
        self.content.addStretch()

    def _save(self) -> None:
        self._preferences.sync()

    def _on_animations(self, enabled: bool) -> None:
        self._preferences.animations_enabled = enabled
        self._save()
        self.animations_changed.emit(enabled)

    def _on_hidden(self, enabled: bool) -> None:
        self._preferences.include_hidden_files = enabled
        self._save()

    def _on_large(self) -> None:
        self._preferences.large_file_min_mb = self.large_combo.currentData()
        self._save()

    def _on_old(self) -> None:
        self._preferences.old_file_years = self.old_combo.currentData()
        self._save()

    def _on_duplicate(self) -> None:
        self._preferences.duplicate_min_mb = self.duplicate_combo.currentData()
        self._save()

    def _on_integrity(self, enabled: bool) -> None:
        self._preferences.check_integrity = enabled
        self._save()
