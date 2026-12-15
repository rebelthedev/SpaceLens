"""Barra lateral: marca e navegação entre as seções do app.

O item ativo é um degrau de superfície com o ícone em verde-musgo, e uma
barrinha de 2 px desliza até ele a cada troca de página — o movimento
mostra de onde para onde você foi.
"""

from PySide6.QtCore import QPoint, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from spacelens import __version__
from spacelens.ui import icons, motion, theme
from spacelens.ui.components import _Button, make_label


class NavButton(_Button):
    HEIGHT = 36
    ICON = 18

    def __init__(self, text: str, icon_name: str) -> None:
        super().__init__(text, icon_name)
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.toggled.connect(lambda _: self.update())

    def colors(self):
        return QColor(0, 0, 0, 0), QColor(theme.SURFACE), QColor(theme.TEXT_SECONDARY), None

    def sizeHint(self) -> QSize:
        return QSize(200, self.HEIGHT)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        checked = self.isChecked()
        bg, bg_hover, fg, _ = self.colors()
        fill = QColor(theme.RAISED) if checked else motion.mix(bg, bg_hover, self._hover)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(rect, self.RADIUS, self.RADIUS)
        if self._keyboard_focus and self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT), 1.5))
            p.drawRoundedRect(rect.adjusted(0.75, 0.75, -0.75, -0.75), self.RADIUS, self.RADIUS)
        text_color = QColor(theme.TEXT) if checked else motion.mix(fg, QColor(theme.TEXT), self._hover)
        icon_color = theme.ACCENT if checked else text_color.name()
        p.drawPixmap(QPoint(12, round(rect.center().y() - self.ICON / 2)), icons.pixmap(self._icon_name, icon_color, self.ICON))
        p.setPen(text_color)
        p.setFont(self.font())
        p.drawText(rect.adjusted(40, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


class _Indicator(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(2, 16)
        self.setStyleSheet(f"background: {theme.ACCENT}; border-radius: 1px;")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class Sidebar(QFrame):
    page_selected = Signal(int)

    def __init__(self, pages: list[tuple[str, str]]) -> None:
        """`pages` é uma lista de (texto, nome do ícone), na ordem das páginas."""
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(240)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 20, 12, 16)
        layout.setSpacing(0)

        brand = QHBoxLayout()
        brand.setContentsMargins(12, 0, 0, 0)
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.mark_pixmap(18))
        brand.addWidget(logo)
        name = QLabel("SpaceLens")
        name.setStyleSheet("font-size: 16px; font-weight: 600;")
        brand.addWidget(name)
        brand.addStretch()
        layout.addLayout(brand)
        layout.addSpacing(24)

        self._nav = QWidget()
        nav_layout = QVBoxLayout(self._nav)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)
        self.buttons: list[NavButton] = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, (text, icon_name) in enumerate(pages):
            button = NavButton(text, icon_name)
            self._group.addButton(button, index)
            self.buttons.append(button)
            nav_layout.addWidget(button)
        self._group.idClicked.connect(self.page_selected)
        layout.addWidget(self._nav)

        self._indicator = _Indicator(self._nav)
        self._indicator_anim = QPropertyAnimation(self._indicator, b"pos", self)
        self._indicator_anim.setDuration(motion.MENU + 60)
        self._indicator_anim.setEasingCurve(motion.EASE)
        self._current = 0

        layout.addStretch()
        footer = make_label(f"v{__version__} · código aberto", "mono")
        footer.setContentsMargins(12, 0, 0, 0)
        layout.addWidget(footer)

        self.select(0)

    def _indicator_target(self, index: int) -> QPoint:
        button = self.buttons[index]
        return QPoint(0, button.y() + (button.height() - self._indicator.height()) // 2)

    def select(self, index: int) -> None:
        """Marca o botão da página `index` (sem emitir o sinal)."""
        self.buttons[index].setChecked(True)
        self._current = index
        target = self._indicator_target(index)
        self._indicator.raise_()
        self._indicator_anim.stop()
        if motion.enabled() and self.isVisible() and self._indicator.isVisible():
            self._indicator_anim.setStartValue(self._indicator.pos())
            self._indicator_anim.setEndValue(target)
            self._indicator_anim.start()
        else:
            self._indicator.move(target)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._indicator_anim.state() != QPropertyAnimation.State.Running:
            self._indicator.move(self._indicator_target(self._current))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._indicator.move(self._indicator_target(self._current))
