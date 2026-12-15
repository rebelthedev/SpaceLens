"""Peças visuais reutilizáveis: painéis, botões, régua, chave liga/desliga...

Cada página monta sua tela combinando estas peças, em vez de repetir
estilos. Cores e medidas vêm de `theme.py`; o movimento, de `motion.py`.

Os botões são desenhados à mão (QSS não tem transições): o fundo muda de
cor suavemente no hover e o botão encolhe 2% no clique. Com as animações
desligadas, as mudanças são instantâneas e tudo continua funcionando.
"""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from spacelens.ui import icons, motion, theme


def make_label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    """Cria um QLabel com um "papel" visual (título, legenda...) definido no tema."""
    label = QLabel(text)
    if role:
        label.setProperty("role", role)
    label.setWordWrap(wrap)
    return label


def elide_label(label: QLabel) -> QLabel:
    """Deixa o rótulo encolher na largura disponível (texto longo não empurra o layout)."""
    label.setMinimumWidth(40)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class Card(QFrame):
    """Painel com fundo, linha fina e cantos arredondados."""

    def __init__(self, parent: QWidget | None = None, padding: int = 24, spacing: int = 12) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(spacing)


# ---- botões -------------------------------------------------------------------
class _Button(QPushButton):
    """Botão com fundo animado. As subclasses definem só as cores."""

    HEIGHT = 36
    PAD_X = 16
    RADIUS = theme.RADIUS_CONTROL
    ICON = 16

    def __init__(self, text: str = "", icon_name: str | None = None) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._icon_name = icon_name
        self._hover = 0.0
        self._press = 0.0
        self._keyboard_focus = False
        self._hover_anim = self._make_anim("_set_hover")
        self._press_anim = self._make_anim("_set_press")
        if icon_name:
            self.setIconSize(QSize(self.ICON, self.ICON))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    # -- cores (sobrescritas nas variantes) --
    def colors(self) -> tuple[QColor, QColor, QColor, QColor | None]:
        """(fundo, fundo no hover, texto, borda)."""
        return QColor(theme.RAISED), QColor(theme.RAISED_HOVER), QColor(theme.TEXT), QColor(theme.HAIRLINE_SOLID)

    def _make_anim(self, setter: str) -> QVariantAnimation:
        anim = QVariantAnimation(self)
        anim.setDuration(motion.FEEDBACK)
        anim.setEasingCurve(motion.EASE)
        anim.valueChanged.connect(getattr(self, setter))
        return anim

    def _set_hover(self, value: float) -> None:
        self._hover = float(value)
        self.update()

    def _set_press(self, value: float) -> None:
        self._press = float(value)
        self.update()

    def _animate(self, anim: QVariantAnimation, current: float, target: float, setter) -> None:
        anim.stop()
        if not motion.enabled() or not self.isVisible():
            setter(target)
            return
        anim.setStartValue(current)
        anim.setEndValue(target)
        anim.start()

    def enterEvent(self, event) -> None:
        self._animate(self._hover_anim, self._hover, 1.0, self._set_hover)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._animate(self._hover_anim, self._hover, 0.0, self._set_hover)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._animate(self._press_anim, self._press, 1.0, self._set_press)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._animate(self._press_anim, self._press, 0.0, self._set_press)
        super().mouseReleaseEvent(event)

    def focusInEvent(self, event) -> None:
        self._keyboard_focus = event.reason() in (
            Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason,
        )
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._keyboard_focus = False
        super().focusOutEvent(event)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if not self.isEnabled():
            self._set_hover(0.0)
            self._set_press(0.0)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        width = fm.horizontalAdvance(self.text()) + self.PAD_X * 2
        if self._icon_name:
            width += self.ICON + (8 if self.text() else 0)
        if not self.text():
            width = self.HEIGHT
        return QSize(width, self.HEIGHT)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def setText(self, text: str) -> None:
        super().setText(text)
        self.updateGeometry()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg, bg_hover, fg, border = self.colors()
        enabled = self.isEnabled()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        scale = 1.0 - 0.02 * self._press
        if scale != 1.0:
            c = rect.center()
            p.translate(c)
            p.scale(scale, scale)
            p.translate(-c)
        fill = motion.mix(bg, bg_hover, self._hover)
        if not enabled:
            fill = QColor(theme.RAISED)
            fg = QColor(theme.TEXT_MUTED)
            border = QColor(theme.HAIRLINE_SOLID)
        p.setPen(QPen(border, 1) if border is not None and border.alpha() else Qt.PenStyle.NoPen)
        p.setBrush(fill)
        if fill.alpha() or border is not None:
            p.drawRoundedRect(rect, self.RADIUS, self.RADIUS)
        if self._keyboard_focus and self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT), 1.5))
            p.drawRoundedRect(rect.adjusted(-0.5, -0.5, 0.5, 0.5), self.RADIUS, self.RADIUS)

        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(self.text())
        has_icon = bool(self._icon_name)
        gap = 8 if has_icon and self.text() else 0
        content_w = text_w + (self.ICON if has_icon else 0) + gap
        x = rect.center().x() - content_w / 2
        if has_icon:
            pm = icons.pixmap(self._icon_name, fg.name(), self.ICON)
            p.drawPixmap(QPointF(round(x), round(rect.center().y() - self.ICON / 2)), pm)
            x += self.ICON + gap
        if self.text():
            p.setPen(fg)
            p.setFont(self.font())
            p.drawText(QRectF(x, rect.top(), text_w + 2, rect.height()), Qt.AlignmentFlag.AlignVCenter, self.text())


class PrimaryButton(_Button):
    """Ação principal: branco-gelo com texto escuro (no máximo uma por tela)."""

    HEIGHT = 40
    PAD_X = 20

    def __init__(self, text: str, icon_name: str | None = None) -> None:
        super().__init__(text, icon_name)
        self.setObjectName("PrimaryButton")
        font = self.font()
        font.setWeight(font.Weight.Medium)
        self.setFont(font)

    def colors(self):
        return QColor(theme.TEXT), QColor("#FFFFFF"), QColor(theme.ON_ACCENT), None


class AccentButton(PrimaryButton):
    """Variante com o acento — só para a ação que inicia uma medição."""

    def colors(self):
        return QColor(theme.ACCENT), QColor(theme.ACCENT_HOVER), QColor(theme.ON_ACCENT), None


class SecondaryButton(_Button):
    def __init__(self, text: str, icon_name: str | None = None) -> None:
        super().__init__(text, icon_name)
        self.setObjectName("SecondaryButton")


class GhostButton(_Button):
    """Sem fundo até o hover (ações discretas em linhas e cabeçalhos)."""

    PAD_X = 12

    def colors(self):
        return QColor(0, 0, 0, 0), QColor(theme.RAISED), QColor(theme.TEXT_SECONDARY), None


class IconButton(_Button):
    """Botão quadrado só com ícone (com dica ao passar o mouse)."""

    def __init__(self, icon_name: str, tooltip: str, size: int = 18) -> None:
        super().__init__("", icon_name)
        self.ICON = size
        self.HEIGHT = size + 14
        self.setIconSize(QSize(size, size))
        self.setObjectName("IconButton")
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)

    def colors(self):
        return QColor(0, 0, 0, 0), QColor(theme.RAISED), QColor(theme.TEXT_SECONDARY), None


class IconTile(QLabel):
    """Ícone numa caixa neutra (mesma largura em todas as linhas)."""

    def __init__(self, icon_name: str, color: str = theme.TEXT_SECONDARY, size: int = 32) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background: {theme.RAISED}; border: 1px solid {theme.HAIRLINE}; border-radius: {theme.RADIUS_CONTROL}px;"
        )
        self.setPixmap(icons.pixmap(icon_name, theme.TEXT_SECONDARY, 16))


# ---- régua (assinatura do SpaceLens) --------------------------------------------
class Ruler(QWidget):
    """Barra de medida com marcações a cada 10% — como uma régua de agrimensor.

    API compatível com QProgressBar (`setRange`, `setValue`, `value`).
    O preenchimento desliza até o valor novo (ou pula, sem animações).
    """

    def __init__(self, parent: QWidget | None = None, thickness: int = 8, color: str = theme.ACCENT) -> None:
        super().__init__(parent)
        self._min, self._max = 0, 1000
        self._value = 0
        self._shown = 0.0   # fração desenhada agora (0..1)
        self._thickness = thickness
        self._color = QColor(color)
        self.setFixedHeight(thickness + 10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._anim = QPropertyAnimation(self, b"shown", self)
        self._anim.setDuration(motion.ENTER + 200)
        self._anim.setEasingCurve(motion.EASE)

    def _get_shown(self) -> float:
        return self._shown

    def _set_shown(self, value: float) -> None:
        self._shown = value
        self.update()

    shown = Property(float, _get_shown, _set_shown)

    def setRange(self, minimum: int, maximum: int) -> None:
        self._min, self._max = minimum, maximum

    def maximum(self) -> int:
        return self._max

    def value(self) -> int:
        return self._value

    def setColor(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def setValue(self, value: int) -> None:
        self._value = max(self._min, min(self._max, int(value)))
        span = (self._max - self._min) or 1
        target = (self._value - self._min) / span
        self._anim.stop()
        if motion.enabled() and self.isVisible():
            self._anim.setStartValue(self._shown)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._set_shown(target)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Ao aparecer pela primeira vez, a medida "corre" até o valor real.
        span = (self._max - self._min) or 1
        target = (self._value - self._min) / span
        if motion.enabled() and abs(self._shown - target) > 1e-3 and self._anim.state() != QPropertyAnimation.State.Running:
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(target)
            self._anim.start()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        t = self._thickness
        track = QRectF(0, 0, w, t)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(track, 3, 3)
        if self._shown > 0:
            p.setBrush(self._color)
            p.drawRoundedRect(QRectF(0, 0, max(t, w * self._shown), t), 3, 3)
        # Marcações: maiores em 0, 50 e 100%; menores a cada 10%.
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for i in range(11):
            x = min(w - 1, round(i * (w - 1) / 10))
            major = i in (0, 5, 10)
            p.setPen(QColor("#5A5A5F") if major else QColor("#3A3A3E"))
            p.drawLine(x, t + 3, x, t + (9 if major else 6))


class RulerActivity(QProgressBar):
    """Indicador de atividade em forma de régua: um trecho varre as marcações.

    Herda de QProgressBar (faixa 0–0 = "indeterminado") para manter a API.
    Só se move enquanto há trabalho real; sem animações, fica parado e os
    contadores ao lado continuam mostrando o progresso.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRange(0, 0)
        self.setTextVisible(False)
        self.setFixedHeight(18)
        self.setStyleSheet("QProgressBar { background: transparent; max-height: 18px; min-height: 18px; }")
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1600)
        self._anim.setLoopCount(-1)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.valueChanged.connect(self._on_phase)

    def _on_phase(self, value: float) -> None:
        self._phase = float(value)
        self.update()

    @property
    def running(self) -> bool:
        return self._anim.state() == QVariantAnimation.State.Running

    def start(self) -> None:
        if motion.enabled() and self.isVisible():
            self._anim.start()
        else:
            self._anim.stop()
            self._phase = 0.5
            self.update()

    def stop(self) -> None:
        self._anim.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.start()

    def hideEvent(self, event) -> None:
        self._anim.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        t = 6
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(QRectF(0, 0, w, t), 3, 3)
        seg = w * 0.22
        # Vai e volta (ping-pong) para não "saltar" do fim ao começo.
        phase = self._phase * 2 if self._phase <= 0.5 else (1 - self._phase) * 2
        x = (w - seg) * phase
        p.setBrush(QColor(theme.ACCENT))
        p.drawRoundedRect(QRectF(x, 0, seg, t), 3, 3)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for i in range(21):
            px = min(w - 1, round(i * (w - 1) / 20))
            major = i % 5 == 0
            inside = x <= px <= x + seg
            p.setPen(QColor(theme.ACCENT) if inside else QColor("#5A5A5F" if major else "#3A3A3E"))
            p.drawLine(px, t + 3, px, t + (10 if major else 6))


class StatCard(Card):
    """Cartão de número: rótulo, número grande, detalhe e régua opcional."""

    def __init__(self, title: str, icon_name: str | None = None, color: str | None = None,
                 with_progress: bool = False) -> None:
        super().__init__(padding=20, spacing=4)
        self.title_label = make_label(title, "muted")
        self.value_label = make_label("—", "value")
        self.body.addWidget(self.title_label)
        self.body.addWidget(self.value_label)
        self.progress = Ruler()
        self.progress.setVisible(with_progress)
        if with_progress:
            self.body.addSpacing(8)
        self.body.addWidget(self.progress)
        self.detail_label = make_label("", "mono", wrap=True)
        self.body.addWidget(self.detail_label)

    def set_value(self, value: str, detail: str = "", percent: float | None = None) -> None:
        self.value_label.setText(value)
        self.detail_label.setText(detail)
        if percent is not None:
            self.progress.setValue(round(percent * 10))


class EmptyState(QWidget):
    """Convite claro para quando ainda não há dados para mostrar."""

    def __init__(self, icon_name: str, title: str, description: str, button: QPushButton | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        # Margens laterais largas mantêm o texto numa coluna confortável de ler.
        layout.setContentsMargins(64, 24, 64, 24)
        layout.setSpacing(8)
        layout.addStretch()

        tile = QLabel()
        tile.setFixedSize(48, 48)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet(
            f"background: {theme.RAISED}; border: 1px solid {theme.HAIRLINE}; border-radius: 10px;"
        )
        tile.setPixmap(icons.pixmap(icon_name, theme.TEXT_SECONDARY, 20))
        layout.addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(8)

        self.title_label = make_label(title, "section")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)
        self.description_label = make_label(description, "muted", wrap=True)
        self.description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Largura FIXA: centralizado no layout, um rótulo com quebra de linha
        # ganharia a largura mínima e teria as linhas de baixo cortadas.
        self.description_label.setFixedWidth(480)
        layout.addWidget(self.description_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self._fit_description()
        if button is not None:
            layout.addSpacing(16)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()


    def _fit_description(self) -> None:
        """Altura exata do texto quebrado (o layout sozinho não calcula isso aqui)."""
        label = self.description_label
        label.ensurePolished()
        label.setFixedHeight(label.heightForWidth(label.width()))

    def showEvent(self, event) -> None:  # noqa: N802
        self._fit_description()   # o estilo final (tamanho da fonte) já foi aplicado
        super().showEvent(event)


class ToggleSwitch(QAbstractButton):
    """Chave liga/desliga com a bolinha deslizando suavemente."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._offset = 0.0
        self._animation = QPropertyAnimation(self, b"offset", self)
        self._animation.setDuration(motion.FEEDBACK + 40)
        self._animation.setEasingCurve(motion.EASE)
        self.toggled.connect(self._on_toggled)

    def sizeHint(self) -> QSize:
        return QSize(40, 24)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _on_toggled(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        if not self.isVisible() or not motion.enabled():
            self._animation.stop()
            self._set_offset(target)
            return
        self._animation.stop()
        self._animation.setStartValue(self._offset)
        self._animation.setEndValue(target)
        self._animation.start()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        track = motion.mix(QColor("#36363A"), QColor(theme.ACCENT), self._offset)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        knob = rect.height() - 6
        x = rect.x() + 3 + (rect.width() - knob - 6) * self._offset
        painter.setBrush(motion.mix(QColor(theme.TEXT_SECONDARY), QColor(theme.ON_ACCENT), self._offset))
        painter.drawEllipse(QRectF(x, rect.y() + 3, knob, knob))


class FadeStack(QStackedWidget):
    """QStackedWidget que troca de página com saída e entrada discretas.

    A página antiga vira uma "foto" que desvanece; a nova aparece subindo
    8 px. Sem animações (ou fora da tela), a troca é imediata.
    """

    def __init__(self, parent: QWidget | None = None, rise: int = motion.RISE) -> None:
        super().__init__(parent)
        self._animations_enabled = True
        self._rise = rise

    @property
    def animations_enabled(self) -> bool:
        return self._animations_enabled

    @animations_enabled.setter
    def animations_enabled(self, value: bool) -> None:
        self._animations_enabled = bool(value)

    def set_current_index_animated(self, index: int) -> None:
        if index == self.currentIndex():
            return
        animate = self._animations_enabled and motion.enabled() and self.isVisible()
        if animate:
            motion.crossfade_out(self, duration=motion.MENU)
        self.setCurrentIndex(index)
        if animate:
            motion.fade_in(self.widget(index), rise=self._rise)


class Divider(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(1)
        self.setStyleSheet(f"background: {theme.HAIRLINE}; border: none;")
