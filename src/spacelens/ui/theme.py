"""Identidade visual do SpaceLens: cores, fontes e folha de estilo (QSS).

Direção (definida com a metodologia unslop, de Damir Sokolovsky, CC BY 4.0):
- Caráter: exato, calmo, cartográfico — uma ferramenta de medição.
- Mundo: levantamento topográfico. Lotes vistos de cima, réguas, marcos.
- Superfícies em grafite neutro; um único acento verde-musgo, usado pouco
  (seleção, ação de destaque, número-chave e indicador de atividade).
- A cor rica fica só nos "momentos": o treemap (cor = tipo de arquivo)
  e a barra de uso do disco.
- Assinatura: a régua com marcações sob toda medida (`components.Ruler`).

QSS é parecido com o CSS da web. Centralizar tudo aqui garante um visual
consistente — para mudar uma cor do app inteiro, basta mudar uma linha.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

# --- Rampa neutra (grafite) ---------------------------------------------------
DEEPEST = "#0F0F10"      # barra lateral e rodapé
BACKGROUND = "#141415"   # fundo da janela
SURFACE = "#19191B"      # painéis
RAISED = "#232325"       # item ativo, campos, botões secundários
RAISED_HOVER = "#2A2A2D"
HAIRLINE = "rgba(237, 237, 237, 0.08)"   # bordas: texto principal a 8%
HAIRLINE_SOLID = "#262628"               # a mesma linha, opaca (para QPainter)

TEXT = "#EDEDED"           # principal
TEXT_SECONDARY = "#A1A1A6"  # secundário
TEXT_MUTED = "#85858B"     # legendas, metadados e ícones

# --- Acento (verde-musgo) -----------------------------------------------------
ACCENT = "#8DB063"
ACCENT_HOVER = "#9BBE70"
ACCENT_PRESSED = "#7A9A54"
ON_ACCENT = "#141415"      # texto sobre o acento (contraste ~7,7:1)

# --- Cores semânticas (só carregam significado) --------------------------------
WARNING = "#D9A441"
DANGER = "#E5484D"
SUCCESS = ACCENT

# Compatibilidade com nomes antigos usados por outros módulos.
PRIMARY = ACCENT
SECONDARY = TEXT_SECONDARY
BORDER = HAIRLINE_SOLID
SURFACE_ALT = RAISED
TEXT_DIM = TEXT_MUTED
PRIMARY_LIGHT = ACCENT

# --- Cores do treemap: cada cor significa um TIPO de arquivo -------------------
# Tons de mapa topográfico (terra, água, vegetação, ocre), dessaturados para
# conviver com o grafite. A legenda da página Gráficos explica cada uma.
CATEGORY_COLORS = {
    "video": "#C27A55",      # terracota
    "image": "#5E98B0",      # água
    "audio": "#A87497",      # ameixa
    "document": "#C9AE5E",   # ocre
    "archive": "#9C8468",    # areia
    "program": "#5E9E86",    # vegetação
    "code": "#7F8FB8",       # ardósia
    "other": "#7C7C82",      # grafite claro
    "grouped": "#4A4A4F",    # itens agrupados
}

FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Cantarell", "Ubuntu", "Noto Sans"]
MONO_FAMILIES = ["Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", "monospace"]

# --- Escalas (grade de 4 px) -------------------------------------------------------
RADIUS_CONTROL = 8
RADIUS_CARD = 12
RADIUS_PANEL = 14


def mono_font(pixel_size: int = 12) -> QFont:
    """Fonte monoespaçada para números, caminhos e metadados."""
    font = QFont()
    font.setFamilies(MONO_FAMILIES)
    font.setPixelSize(pixel_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


def rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


_MONO = ", ".join(f'"{f}"' for f in MONO_FAMILIES[:-1]) + ", monospace"

STYLESHEET = f"""
* {{ outline: none; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, #Root, #Content {{ background: {BACKGROUND}; }}

/* ---------- Barra lateral ---------- */
#Sidebar {{ background: {DEEPEST}; border-right: 1px solid {HAIRLINE}; }}

/* ---------- Painéis ---------- */
QFrame[card="true"] {{
    background: {SURFACE}; border: 1px solid {HAIRLINE}; border-radius: {RADIUS_CARD}px;
}}
QFrame[flat="true"] {{ background: transparent; border: none; }}

/* ---------- Textos ---------- */
QLabel {{ background: transparent; }}
QLabel[role="hero"] {{ font-size: 28px; font-weight: 500; }}
QLabel[role="title"] {{ font-size: 24px; font-weight: 500; }}
QLabel[role="subtitle"] {{ font-size: 15px; color: {TEXT_SECONDARY}; }}
QLabel[role="section"] {{ font-size: 15px; font-weight: 500; }}
QLabel[role="muted"] {{ color: {TEXT_SECONDARY}; }}
QLabel[role="caption"] {{ font-size: 12px; color: {TEXT_MUTED}; }}
QLabel[role="value"] {{ font-size: 28px; font-weight: 500; }}
QLabel[role="figure"] {{ font-size: 40px; font-weight: 500; }}
QLabel[role="mono"] {{ font-family: {_MONO}; font-size: 12px; color: {TEXT_MUTED}; }}
QLabel[role="path"] {{ font-family: {_MONO}; font-size: 12px; color: {TEXT_SECONDARY}; }}
QLabel[role="accent"] {{ color: {ACCENT}; }}
QLabel[role="warning"] {{ color: {WARNING}; }}
QLabel[role="danger"] {{ color: {DANGER}; }}
#Pill {{
    background: {RAISED}; color: {TEXT_SECONDARY}; border: 1px solid {HAIRLINE};
    border-radius: 6px; padding: 2px 8px; font-size: 12px;
}}

/* ---------- Progresso ---------- */
QProgressBar {{
    background: {RAISED}; border: none; border-radius: 3px;
    max-height: 6px; min-height: 6px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ border-radius: 3px; background: {ACCENT}; }}

/* ---------- Rodapé ---------- */
#StatusFooter {{ background: {DEEPEST}; border-top: 1px solid {HAIRLINE}; }}
#StatusFooter QLabel {{ font-size: 12px; color: {TEXT_MUTED}; }}

/* ---------- Campos ---------- */
QComboBox {{
    background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: {RADIUS_CONTROL}px;
    padding: 6px 12px; min-height: 20px; color: {TEXT};
}}
QComboBox:hover {{ background: {RAISED_HOVER}; }}
QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; border: 1px solid {HAIRLINE_SOLID}; border-radius: 8px;
    selection-background-color: {RAISED}; selection-color: {TEXT}; padding: 4px; outline: none;
}}

/* ---------- Tabelas ---------- */
QTableView {{
    background: transparent; border: none; gridline-color: transparent;
    selection-background-color: {RAISED}; selection-color: {TEXT};
    alternate-background-color: transparent;
}}
QTableView::item {{ padding: 0 8px; border-bottom: 1px solid {HAIRLINE}; }}
QTableView::item:hover {{ background: rgba(237, 237, 237, 0.03); }}
QTableView::item:selected {{ background: {RAISED}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent; color: {TEXT_MUTED}; border: none;
    border-bottom: 1px solid {HAIRLINE}; padding: 8px; font-size: 12px; text-align: left;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

/* ---------- Menus de contexto ---------- */
QMenu {{
    background: {SURFACE}; border: 1px solid {HAIRLINE_SOLID}; border-radius: 10px; padding: 4px;
}}
QMenu::item {{ padding: 8px 24px 8px 12px; border-radius: 6px; color: {TEXT}; }}
QMenu::item:selected {{ background: {RAISED}; }}
QMenu::item:disabled {{ color: {TEXT_MUTED}; }}
QMenu::separator {{ height: 1px; background: {HAIRLINE}; margin: 4px 8px; }}
QMenu::icon {{ padding-left: 8px; }}

/* ---------- Rolagem e dicas ---------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2E2E31; border-radius: 3px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: #3A3A3E; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2E2E31; border-radius: 3px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{
    background: {RAISED}; color: {TEXT}; border: 1px solid {HAIRLINE_SOLID};
    border-radius: 6px; padding: 6px 8px;
}}
"""


def apply_theme(app: QApplication) -> None:
    """Aplica estilo, paleta escura, fonte e folha de estilo ao app inteiro."""
    # "Fusion" é desenhado pelo próprio Qt: fica igual no Windows, no Linux e
    # no .exe (o estilo nativo do Windows não suporta tema escuro).
    app.setStyle("Fusion")
    # Pede ao sistema a barra de título escura (Windows 10/11 e Linux).
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BACKGROUND))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(RAISED))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(RAISED))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(RAISED))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(RAISED))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_MUTED))
    palette.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    app.setPalette(palette)

    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPixelSize(13)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)

    app.setStyleSheet(STYLESHEET)
