"""Movimento da interface: uma curva, poucas durações e um interruptor global.

Regras (metodologia unslop):
- Uma única curva de aceleração para tudo (`EASE`, equivalente ao
  cubic-bezier(0.22, 1, 0.36, 1) da web).
- Retorno rápido para hover e clique; um pouco mais longo para entradas.
- Só opacidade, cor e deslocamento de poucos pixels. Nada pisca em loop,
  exceto indicadores de atividade REAL (análise em andamento).

Tudo aqui respeita a preferência "Animações da interface": com ela
desligada, `enabled()` devolve False e os componentes vão direto ao
estado final — nenhuma função depende de a animação terminar.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    Qt,
    QTimer,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QWidget

# Durações (ms)
FEEDBACK = 140     # hover, clique, chaves
MENU = 180         # menus, dicas, troca de indicador
ENTER = 320        # entradas de página e de conteúdo
TREEMAP = 380      # entrar/sair de pastas no treemap
STAGGER = 45       # atraso entre itens de uma entrada em sequência
RISE = 8           # deslocamento (px) de uma entrada

_enabled = True


def enabled() -> bool:
    return _enabled


def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = bool(value)


def ease() -> QEasingCurve:
    """cubic-bezier(0.22, 1, 0.36, 1): sai rápido e assenta suave, sem quicar."""
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.22, 1.0), QPointF(0.36, 1.0), QPointF(1.0, 1.0))
    return curve


EASE = ease()


def ease_value(t: float) -> float:
    return EASE.valueForProgress(max(0.0, min(1.0, t)))


def mix(a, b, t: float):
    """Interpola duas QColor (ou números) em `t` (0..1)."""
    if isinstance(a, (int, float)):
        return a + (b - a) * t
    from PySide6.QtGui import QColor

    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def _keep(owner: QWidget, animation: QAbstractAnimation, key: str) -> None:
    """Guarda a animação no widget (evita coleta de lixo) e para a anterior."""
    old = getattr(owner, key, None)
    if old is not None and old is not animation:
        try:
            old.stop()
        except RuntimeError:
            pass
    setattr(owner, key, animation)


def fade_in(widget: QWidget, delay: int = 0, duration: int = ENTER, rise: int = RISE) -> None:
    """Entrada discreta: o widget aparece e sobe alguns pixels.

    O deslocamento é feito com um efeito de opacidade + `move` temporário:
    o layout devolve a posição certa no fim (ou no próximo redimensionamento).
    """
    if not _enabled or not widget.isVisible():
        widget.setGraphicsEffect(None)
        return
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    final = widget.pos()
    if rise:
        widget.move(final + QPoint(0, rise))

    opacity = QPropertyAnimation(effect, b"opacity", widget)
    opacity.setDuration(duration)
    opacity.setStartValue(0.0)
    opacity.setEndValue(1.0)
    opacity.setEasingCurve(EASE)
    group = QParallelAnimationGroup(widget)
    group.addAnimation(opacity)
    if rise:
        pos = QPropertyAnimation(widget, b"pos", widget)
        pos.setDuration(duration)
        pos.setStartValue(final + QPoint(0, rise))
        pos.setEndValue(final)
        pos.setEasingCurve(EASE)
        group.addAnimation(pos)

    def done() -> None:
        try:
            widget.setGraphicsEffect(None)
            if rise:
                widget.move(final)
                # Se a janela mudou de tamanho durante a entrada, o layout
                # recoloca o widget na posição correta.
                parent = widget.parentWidget()
                layout = parent.layout() if parent is not None else None
                if layout is not None:
                    layout.invalidate()
                    layout.activate()
        except RuntimeError:  # widget já destruído
            pass

    group.finished.connect(done)
    if delay:
        sequence = QSequentialAnimationGroup(widget)
        sequence.addPause(delay)
        sequence.addAnimation(group)
        sequence.finished.connect(done)
        _keep(widget, sequence, "_motion_fade")
        sequence.start()
    else:
        _keep(widget, group, "_motion_fade")
        group.start()


def stagger_in(widgets: list[QWidget], duration: int = ENTER) -> None:
    """Entrada em sequência curta (no máximo seis passos de atraso)."""
    for index, widget in enumerate(widgets):
        fade_in(widget, delay=min(index, 5) * STAGGER, duration=duration)


def crossfade_out(container: QWidget, duration: int = MENU) -> None:
    """Saída discreta: congela a imagem atual de `container` e a desvanece por cima.

    Usado antes de trocar o conteúdo de uma pilha: o conteúdo novo entra
    por baixo enquanto a "foto" do antigo some — nada é desenhado duas vezes.
    """
    if not _enabled or not container.isVisible() or container.width() <= 0:
        return
    snapshot = QLabel(container)
    snapshot.setObjectName("FadeSnapshot")
    snapshot.setPixmap(container.grab())
    snapshot.setGeometry(container.rect())
    # A "foto" nunca rouba cliques: o conteúdo novo já funciona por baixo dela.
    snapshot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    effect = QGraphicsOpacityEffect(snapshot)
    snapshot.setGraphicsEffect(effect)
    snapshot.show()
    snapshot.raise_()
    animation = QPropertyAnimation(effect, b"opacity", snapshot)
    animation.setDuration(duration)
    animation.setStartValue(1.0)
    animation.setEndValue(0.0)
    animation.setEasingCurve(EASE)
    animation.finished.connect(snapshot.deleteLater)
    animation.start()
    snapshot._animation = animation


def later(msec: int, callback) -> None:
    QTimer.singleShot(msec, callback)
