"""Splash Screen: a janela de entrada do SpaceLens.

Ela é uma janela SEPARADA e temporária. Fluxo:
1. `start()` mostra a splash e inicia a entrada: os quatro lotes do
   logotipo se assentam um a um (o próprio treemap se montando).
2. Quem está carregando o app chama `set_progress()` a cada etapa REAL.
   O carregamento começa no sinal `ready_for_work`, quando a marca já está
   aparecendo (assim a splash nunca fica vazia).
3. Ao terminar, chama `finish(janela)`.
4. Quando o carregamento E a entrada acabaram, a splash some com um fade e
   a janela principal aparece com outro.

Não existe espera artificial nem brilho em loop: se o carregamento for
rápido, a splash dura só o tempo da entrada (menos de 1 segundo).
"""

from PySide6.QtCore import Property, QPointF, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from spacelens import __version__
from spacelens.ui import motion, theme

INTRO_MS = 820
FADE_MS = 220
READY_AT = 0.35  # fração da entrada em que o carregamento pode começar

# Os lotes do logotipo (em unidades de 44×44) e suas cores.
_PARCELS = [
    (QRectF(0, 0, 26, 44), "#8DB063"),
    (QRectF(29, 0, 15, 21), "#EDEDED"),
    (QRectF(29, 24, 15, 9), "#8E8E93"),
    (QRectF(29, 36, 15, 8), "#5A5A5F"),
]


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


class SplashScreen(QWidget):
    finished = Signal()  # emitido quando a splash fecha e a janela principal aparece
    # Emitido uma vez, quando a marca já está surgindo na tela.
    ready_for_work = Signal()

    def __init__(self, animated: bool = True) -> None:
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(520, 320)
        self.setWindowTitle("SpaceLens")
        self._animated = animated
        self._intro = 0.0
        self._progress = 0.0
        self._message = "Preparando o SpaceLens"
        self._loaded = False
        self._intro_done = False
        self._closing = False
        self._ready_sent = False
        self._window: QWidget | None = None

        self._intro_anim = QPropertyAnimation(self, b"intro", self)
        self._intro_anim.setDuration(INTRO_MS if animated else 0)
        self._intro_anim.setStartValue(0.0)
        self._intro_anim.setEndValue(1.0)
        self._intro_anim.finished.connect(self._on_intro_finished)

        self._progress_anim = QPropertyAnimation(self, b"progress", self)
        self._progress_anim.setDuration(260 if animated else 0)
        self._progress_anim.setEasingCurve(motion.EASE)
        # A régua pode ficar um pouco atrás do carregamento real (a montagem da
        # janela ocupa a thread de interface). Só saímos quando ela chegar ao fim.
        self._progress_anim.finished.connect(self._maybe_close)

    # ---- propriedades animáveis -----------------------------------------
    def _get_intro(self) -> float:
        return self._intro

    def _set_intro(self, value: float) -> None:
        self._intro = value
        self.update()
        if value >= READY_AT and not self._ready_sent:
            self._ready_sent = True
            self.ready_for_work.emit()

    intro = Property(float, _get_intro, _set_intro)

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, value: float) -> None:
        self._progress = value
        self.update()

    progress = Property(float, _get_progress, _set_progress)

    # ---- API pública ------------------------------------------------------
    @property
    def message(self) -> str:
        return self._message

    def start(self) -> None:
        screen = self.screen().availableGeometry()
        self.move(screen.center() - self.rect().center())
        self.show()
        self._intro_anim.start()

    def set_progress(self, percent: int, message: str) -> None:
        """Atualiza a régua (0–100) e a mensagem. Chame a cada etapa real."""
        self._message = message.rstrip(".!… ")
        self._progress_anim.stop()
        self._progress_anim.setStartValue(self._progress)
        self._progress_anim.setEndValue(_clamp(percent / 100))
        self._progress_anim.start()
        self.update()

    def finish(self, window: QWidget) -> None:
        """Avisa que o carregamento acabou; `window` aparece quando a splash sair."""
        self._window = window
        self._loaded = True
        self._maybe_close()

    # ---- transições ---------------------------------------------------------
    def _on_intro_finished(self) -> None:
        self._intro_done = True
        self._maybe_close()

    def _maybe_close(self) -> None:
        if not (self._loaded and self._intro_done) or self._closing:
            return
        if self._progress_anim.state() == QPropertyAnimation.State.Running:
            return  # espera a régua terminar; `finished` chama este método de novo
        self._closing = True
        self._fade_out = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_out.setDuration(FADE_MS if self._animated else 0)
        self._fade_out.setStartValue(1.0)
        self._fade_out.setEndValue(0.0)
        self._fade_out.finished.connect(self._show_main_window)
        self._fade_out.start()

    def _show_main_window(self) -> None:
        self.close()
        window = self._window
        if window is not None:
            if self._animated:
                window.setWindowOpacity(0.0)
            window.show()
            window.raise_()
            window.activateWindow()
            if self._animated:
                fade_in = QPropertyAnimation(window, b"windowOpacity", window)
                fade_in.setDuration(FADE_MS + 80)
                fade_in.setStartValue(0.0)
                fade_in.setEndValue(1.0)
                fade_in.setEasingCurve(motion.EASE)
                fade_in.start()
                window._fade_in_animation = fade_in  # mantém a animação viva
        self.finished.emit()

    # ---- desenho ----------------------------------------------------------
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(self.rect()).adjusted(16, 12, -16, -20)

        # Sombra neutra e suave (a splash flutua sobre a área de trabalho).
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(1, 9):
            p.setBrush(QColor(0, 0, 0, 10))
            p.drawRoundedRect(card.adjusted(-i, -i + 4, i, i + 4), 14 + i, 14 + i)

        p.setBrush(QColor(theme.SURFACE))
        p.setPen(QPen(QColor(theme.HAIRLINE_SOLID), 1))
        p.drawRoundedRect(card, 14, 14)

        intro = self._intro
        left = card.left() + 40
        top = card.top() + 40

        # Marca: cada lote aparece e assenta, um depois do outro.
        scale = 44 / 44
        for index, (rect, color) in enumerate(_PARCELS):
            t = motion.ease_value((intro - index * 0.09) / 0.42)
            if t <= 0:
                continue
            r = QRectF(left + rect.x() * scale, top + rect.y() * scale + (1 - t) * 6,
                       rect.width() * scale, rect.height() * scale)
            p.setOpacity(t)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(r, 3, 3)

        # Nome e descrição entram logo depois da marca.
        text_t = motion.ease_value((intro - 0.35) / 0.55)
        p.setOpacity(text_t)
        title_font = QFont(self.font())
        title_font.setPixelSize(28)
        title_font.setWeight(QFont.Weight.Medium)
        y = top + 44 + 44 + (1 - text_t) * 6
        p.setFont(title_font)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QPointF(left, y), "SpaceLens")
        tagline_font = QFont(self.font())
        tagline_font.setPixelSize(14)
        p.setFont(tagline_font)
        p.setPen(QColor(theme.TEXT_SECONDARY))
        p.drawText(QPointF(left, y + 28), "Mede o espaço ocupado e nunca apaga nada")

        # Régua de progresso (a assinatura do app).
        p.setOpacity(max(text_t, 0.0) if self._animated else 1.0)
        bar = QRectF(left, card.bottom() - 64, card.width() - 80, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(bar, 3, 3)
        if self._progress > 0:
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(6.0, bar.width() * self._progress), bar.height()), 3, 3)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for i in range(11):
            x = round(bar.left() + i * (bar.width() - 1) / 10)
            major = i in (0, 5, 10)
            p.setPen(QColor("#5A5A5F") if major else QColor("#3A3A3E"))
            p.drawLine(x, round(bar.bottom() + 3), x, round(bar.bottom() + (9 if major else 6)))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        meta = theme.mono_font(11)
        p.setFont(meta)
        p.setPen(QColor(theme.TEXT_MUTED))
        p.drawText(QRectF(bar.left(), bar.bottom() + 14, bar.width(), 18),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._message)
        p.drawText(QRectF(bar.left(), bar.bottom() + 14, bar.width(), 18),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"v{__version__}")
        p.setOpacity(1.0)
