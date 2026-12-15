"""Ícones e logotipo do SpaceLens, desenhados em SVG dentro do próprio código.

Vantagens de guardar os ícones como texto SVG aqui:
- não dependem de arquivos externos (funcionam igual no .exe e no Linux);
- podem ser pintados em qualquer cor (`{c}` é trocado pela cor pedida);
- ficam nítidos em telas de alta resolução (SVG é vetorial).

Logotipo: um treemap mínimo — o próprio produto. Quatro "lotes" num
quadrado grafite; o maior, em verde-musgo, é o que ocupa mais espaço.
Sem gradientes nem brilho: lê bem de 16 px (barra de tarefas) a 256 px.
"""

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from spacelens.ui import theme

# Todos os ícones usam a mesma grade de 24×24 e traço de 1,5 px.
_ICON_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
    "{body}</svg>"
)

_ICONS = {
    "home": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1V9.5"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "chart": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M11 3v18"/><path d="M11 12h10"/>'
        '<path d="M16 12v9"/>'
    ),
    "settings": (
        '<path d="M4 6h10"/><path d="M18 6h2"/><circle cx="16" cy="6" r="2"/>'
        '<path d="M4 12h4"/><path d="M12 12h8"/><circle cx="10" cy="12" r="2"/>'
        '<path d="M4 18h12"/><path d="M20 18h0"/><circle cx="18" cy="18" r="2"/>'
    ),
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.5h.01"/>',
    "help": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.4"/><path d="M12 17h.01"/>'
    ),
    "refresh": '<path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v4h-4"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z"/>',
    "drive": (
        '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M5 13 7.5 5h9L19 13"/>'
        '<path d="M7 16.5h.01"/><path d="M10 16.5h.01"/>'
    ),
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "folder-open": (
        '<path d="M3 18V7a2 2 0 0 1 2-2h4l2 2.5h6a2 2 0 0 1 2 2V11"/>'
        '<path d="M3 18 6 11.5a1 1 0 0 1 .9-.5H21l-3.2 7.4a1 1 0 0 1-.9.6H4a1 1 0 0 1-1-1z"/>'
    ),
    "reveal": (
        '<path d="M14 4h6v6"/><path d="M20 4 11 13"/>'
        '<path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>'
    ),
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "pie": '<path d="M21 12a9 9 0 1 1-9-9v9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/>',
    "treemap": (
        '<rect x="3" y="3" width="10" height="18" rx="1.5"/>'
        '<rect x="15" y="3" width="6" height="8" rx="1.5"/><rect x="15" y="13" width="6" height="8" rx="1.5"/>'
    ),
    "back": '<path d="m15 18-6-6 6-6"/>',
    "chevron": '<path d="m9 18 6-6-6-6"/>',
    "shield": '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "theme": '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "motion": '<path d="M4 12h3"/><path d="M4 7h7"/><path d="M4 17h5"/><path d="M14 7l5 5-5 5"/>',
    "diagnosis": (
        '<path d="M9 4H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2"/>'
        '<rect x="9" y="3" width="6" height="3" rx="1"/><path d="m9 13 2 2 4-4"/>'
    ),
    "copies": '<rect x="4" y="4" width="11" height="11" rx="2"/><rect x="9" y="9" width="11" height="11" rx="2"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "alert": '<path d="M12 4 3 20h18z"/><path d="M12 10v4"/><path d="M12 17h.01"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    "weight": '<path d="M6 8h12l2 12H4z"/><circle cx="12" cy="5" r="2"/>',
    "trash-off": '<path d="M4 7h16"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M6 7l1 13h10l1-13"/>',
}

# Logotipo completo (32 px ou mais).
LOGO_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect x="1" y="1" width="62" height="62" rx="14" fill="#141415" stroke="#2A2A2D" stroke-width="2"/>
  <rect x="10" y="10" width="26" height="44" rx="3" fill="#8DB063"/>
  <rect x="39" y="10" width="15" height="21" rx="3" fill="#EDEDED"/>
  <rect x="39" y="34" width="15" height="9" rx="2" fill="#8E8E93"/>
  <rect x="39" y="46" width="15" height="8" rx="2" fill="#5A5A5F"/>
</svg>
"""

# Versão para 16–24 px: três lotes, alinhados à grade de pixels.
LOGO_SMALL_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect x="0" y="0" width="16" height="16" rx="3" fill="#141415"/>
  <rect x="2" y="2" width="7" height="12" rx="1" fill="#8DB063"/>
  <rect x="10" y="2" width="4" height="6" rx="1" fill="#EDEDED"/>
  <rect x="10" y="9" width="4" height="5" rx="1" fill="#8E8E93"/>
</svg>
"""

# Só os lotes, sem o quadrado de fundo (barra lateral e splash).
MARK_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 44 44">
  <rect x="0" y="0" width="26" height="44" rx="3" fill="#8DB063"/>
  <rect x="29" y="0" width="15" height="21" rx="3" fill="#EDEDED"/>
  <rect x="29" y="24" width="15" height="9" rx="2" fill="#8E8E93"/>
  <rect x="29" y="36" width="15" height="8" rx="2" fill="#5A5A5F"/>
</svg>
"""

ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def _render(svg: str, width: int, height: int, dpr: float) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(round(width * dpr), round(height * dpr))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, pixmap.width(), pixmap.height()))
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def pixmap(name: str, color: str = theme.TEXT_MUTED, size: int = 18, dpr: float = 2.0) -> QPixmap:
    """Desenha o ícone `name` na cor e no tamanho pedidos."""
    svg = _ICON_TEMPLATE.replace("{body}", _ICONS[name]).replace("{c}", color)
    return _render(svg, size, size, dpr)


def icon(name: str, color: str = theme.TEXT_MUTED, active_color: str | None = None, size: int = 18) -> QIcon:
    """QIcon pronto para botões. `active_color` é usado quando o botão está marcado."""
    result = QIcon()
    result.addPixmap(pixmap(name, color, size), QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(pixmap(name, active_color or color, size), QIcon.Mode.Normal, QIcon.State.On)
    result.addPixmap(pixmap(name, theme.rgba(theme.TEXT_MUTED, 0.5), size), QIcon.Mode.Disabled, QIcon.State.Off)
    return result


def logo_svg(size: int) -> str:
    """SVG do logotipo ideal para o tamanho final em pixels."""
    return LOGO_SMALL_SVG if size <= 24 else LOGO_SVG


def logo_pixmap(size: int, dpr: float = 2.0) -> QPixmap:
    return _render(logo_svg(size), size, size, dpr)


def mark_pixmap(size: int, dpr: float = 2.0) -> QPixmap:
    return _render(MARK_SVG, size, size, dpr)


def app_icon() -> QIcon:
    """Ícone da janela e da barra de tarefas, com cada tamanho desenhado à parte."""
    result = QIcon()
    for size in ICON_SIZES:
        result.addPixmap(_render(logo_svg(size), size, size, 1.0))
    return result


def logo_image_sizes() -> list[QSize]:
    return [QSize(s, s) for s in ICON_SIZES]


def names() -> list[str]:
    return list(_ICONS)
