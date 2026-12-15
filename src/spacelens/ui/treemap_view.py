"""Treemap interativo: desenha um StorageNode como lotes proporcionais.

- A cor de cada bloco é o TIPO de arquivo (a de uma pasta, o tipo que mais
  ocupa dentro dela). A legenda ao lado explica as cores.
- Passar o mouse destaca o bloco; clicar numa pasta entra nela (com zoom a
  partir do bloco clicado); Voltar sobe um nível (o zoom faz o caminho
  inverso). Clicar num arquivo o seleciona.
- Clique direito: abrir a pasta ou mostrar o arquivo no Explorador e copiar
  o caminho. O caminho completo do item selecionado aparece abaixo do mapa.

O cálculo das posições vem de `core/treemap.py`; aqui só desenhamos.
As animações apenas interpolam o desenho: a estrutura (`_blocks`) já está
no estado final, então cliques e testes funcionam com ou sem animação.
"""

from __future__ import annotations

import html
import os
from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from spacelens.core.categories import CATEGORY_LABELS, category_of_file, dominant_categories, is_grouped
from spacelens.core.formatting import format_bytes, format_percent
from spacelens.core.models import StorageNode
from spacelens.core.treemap import Rect, squarify
from spacelens.ui import motion, theme
from spacelens.ui.components import Card, GhostButton, IconButton, SecondaryButton, elide_label, make_label
from spacelens.ui.locate import context_menu, locator

MAX_BLOCKS = 30        # acima disso, os menores viram um bloco "Outros"
MAX_SUB_BLOCKS = 24    # filhos desenhados dentro de cada bloco
GAP = 2                # espaço entre lotes, em pixels
HEADER = 22            # faixa do nome no topo de blocos que mostram filhos
ENTER_MS = 520         # entrada inicial (com pequena sequência entre blocos)


@dataclass
class _Block:
    rect: QRectF
    node: StorageNode
    color: QColor
    depth: int                 # 0 = bloco principal, 1 = filho desenhado dentro dele
    top: StorageNode           # bloco principal ao qual pertence
    category: str = "other"
    path: str = ""             # caminho completo ("" para itens agrupados)
    grouped: bool = False
    index: int = 0             # ordem do bloco principal (para a entrada em sequência)


@dataclass(frozen=True)
class Selection:
    node: StorageNode
    path: str
    is_dir: bool
    grouped: bool
    parent_path: str


def _limit(children: list[StorageNode], limit: int) -> list[StorageNode]:
    """Mantém os `limit` maiores e junta o resto num item "Outros"."""
    if len(children) <= limit:
        return children
    kept, rest = children[: limit - 1], children[limit - 1 :]
    others = StorageNode(f"Outros ({len(rest)} itens)", sum(c.size for c in rest))
    return kept + [others]


def kind_of(node: StorageNode) -> str:
    """Texto do tipo do bloco: pasta, arquivo ou grupo de itens pequenos."""
    if node.is_folder:
        return "Pasta"
    if is_grouped(node):
        return "Vários itens agrupados"
    return "Arquivo"


def category_color(category: str) -> QColor:
    return QColor(theme.CATEGORY_COLORS.get(category, theme.CATEGORY_COLORS["other"]))


def _luminance(color: QColor) -> float:
    def channel(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(color.red()) + 0.7152 * channel(color.green()) + 0.0722 * channel(color.blue())


def _text_on(color: QColor) -> QColor:
    return QColor(theme.ON_ACCENT) if _luminance(color) > 0.32 else QColor(theme.TEXT)


def _join(parent: str, name: str) -> str:
    return os.path.join(parent, name) if parent else name


def _lerp_rect(a: QRectF, b: QRectF, t: float) -> QRectF:
    return QRectF(
        a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t,
        a.width() + (b.width() - a.width()) * t, a.height() + (b.height() - a.height()) * t,
    )


class TreemapView(QWidget):
    """Widget que desenha o treemap e reage ao mouse."""

    current_changed = Signal(object)    # StorageNode exibido agora
    hovered_changed = Signal(object)    # StorageNode sob o mouse (ou None)
    selection_changed = Signal(object)  # Selection (ou None)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(240, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._stack: list[StorageNode] = []
        self._paths: list[str] = []       # caminho completo de cada nível de `_stack`
        self._blocks: list[_Block] = []
        self._hovered: _Block | None = None
        self._selected: Selection | None = None
        self._categories: dict[int, str] = {}
        # Animação: 0..1, modo ("enter", "in", "out") e o retângulo de foco do zoom.
        self._t = 1.0
        self._mode: str | None = None
        self._focus = QRectF()
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim)
        self._anim.finished.connect(self._on_anim_finished)
        self._pending_enter = False   # entrada adiada até o mapa aparecer na tela

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._pending_enter:
            self._pending_enter = False
            self._relayout()
            self._start_animation("enter", QRectF())

    # ---- navegação -------------------------------------------------------
    @property
    def current(self) -> StorageNode | None:
        return self._stack[-1] if self._stack else None

    @property
    def current_path(self) -> str:
        return self._paths[-1] if self._paths else ""

    @property
    def path(self) -> list[StorageNode]:
        return list(self._stack)

    @property
    def selection(self) -> Selection | None:
        return self._selected

    @property
    def animating(self) -> bool:
        return self._anim.state() == QVariantAnimation.State.Running

    def set_root(self, root: StorageNode | None, categories: dict[int, str] | None = None) -> None:
        self._stack = [root] if root else []
        self._paths = [root.path or root.name] if root else []
        if root is None:
            self._categories = {}
        else:
            self._categories = categories if categories else dominant_categories(root)
        self._changed(mode="enter")

    def open(self, node: StorageNode) -> None:
        if node.is_folder:
            self._push([node], QRectF())

    def go_up(self) -> None:
        if len(self._stack) <= 1:
            return
        leaving = self._stack.pop()
        self._paths.pop()
        self._changed(mode="out", leaving=leaving)

    def _push(self, nodes: list[StorageNode], focus: QRectF) -> None:
        for node in nodes:
            self._paths.append(node.path or _join(self.current_path, node.name))
            self._stack.append(node)
        self._changed(mode="in", focus=focus)

    def _changed(self, mode: str | None = None, focus: QRectF | None = None, leaving: StorageNode | None = None) -> None:
        self._hovered = None
        self._set_selection(None)
        self._relayout()
        if mode == "out" and leaving is not None:
            block = next((b for b in self._blocks if b.depth == 0 and b.node is leaving), None)
            focus = block.rect if block else QRectF()
        self._start_animation(mode, focus or QRectF())
        self.update()
        self.current_changed.emit(self.current)

    def visible_children(self) -> list[StorageNode]:
        return _limit(self.current.largest_children(), MAX_BLOCKS) if self.current else []

    # ---- animação -----------------------------------------------------------
    def _start_animation(self, mode: str | None, focus: QRectF) -> None:
        self._anim.stop()
        self._pending_enter = mode == "enter" and not self.isVisible() and motion.enabled()
        usable_focus = mode == "enter" or (focus.width() > 2 and focus.height() > 2)
        if not mode or not usable_focus or not motion.enabled() or not self.isVisible() or not self._blocks:
            self._mode, self._t = None, 1.0
            return
        self._mode = mode
        self._focus = QRectF(focus)
        self._t = 0.0
        self._anim.setDuration(ENTER_MS if mode == "enter" else motion.TREEMAP)
        # A entrada usa uma curva linear: cada bloco aplica a curva no próprio trecho.
        self._anim.setEasingCurve(motion.EASE if mode != "enter" else QEasingCurve(QEasingCurve.Type.Linear))
        self._anim.start()

    def _on_anim(self, value: float) -> None:
        self._t = float(value)
        self.update()

    def _on_anim_finished(self) -> None:
        self._mode, self._t = None, 1.0
        self.update()

    def _animated_rect(self, block: _Block) -> tuple[QRectF, float]:
        """Retângulo e opacidade de um bloco no instante atual da animação."""
        r = block.rect
        if self._mode is None:
            return r, 1.0
        t = self._t
        w, h = max(1.0, self.width()), max(1.0, self.height())
        f = self._focus
        if self._mode == "enter":
            total = 1.0
            delay = min(block.index, 10) * 0.035
            p = motion.ease_value((t - delay) / (total - 0.35)) if t > delay else 0.0
            c = r.center()
            s = 0.94 + 0.06 * p
            scaled = QRectF(c.x() - r.width() * s / 2, c.y() - r.height() * s / 2, r.width() * s, r.height() * s)
            return scaled, p
        if self._mode == "in":
            # Os blocos novos nascem dentro do bloco clicado e se expandem.
            start = QRectF(f.x() + r.x() * f.width() / w, f.y() + r.y() * f.height() / h,
                           r.width() * f.width() / w, r.height() * f.height() / h)
            return _lerp_rect(start, r, t), 0.25 + 0.75 * t
        # "out": o nível de cima começa "ampliado" no bloco de onde saímos.
        sx, sy = w / f.width(), h / f.height()
        start = QRectF((r.x() - f.x()) * sx, (r.y() - f.y()) * sy, r.width() * sx, r.height() * sy)
        return _lerp_rect(start, r, t), 0.4 + 0.6 * t

    # ---- cálculo das posições -------------------------------------------
    def resizeEvent(self, event) -> None:
        self._relayout()
        super().resizeEvent(event)

    def category_of(self, node: StorageNode) -> str:
        if node.is_folder:
            return self._categories.get(id(node), "other")
        return category_of_file(node)

    def _relayout(self) -> None:
        self._blocks = []
        children = self.visible_children()
        if not children:
            return
        area = Rect(0, 0, self.width(), self.height())
        rects = squarify([c.size for c in children], area)
        parent_path = self.current_path
        for index, (child, r) in enumerate(zip(children, rects)):
            rect = QRectF(r.x, r.y, r.w, r.h).adjusted(GAP / 2, GAP / 2, -GAP / 2, -GAP / 2)
            category = self.category_of(child)
            grouped = is_grouped(child)
            path = "" if grouped else (child.path or _join(parent_path, child.name))
            base = category_color(category)
            color = base.darker(190) if child.is_folder else base
            self._blocks.append(_Block(rect, child, color, 0, child, category, path, grouped, index))
            if child.is_folder:
                self._layout_sub_blocks(child, rect, path, index)

    def _layout_sub_blocks(self, node: StorageNode, rect: QRectF, node_path: str, index: int) -> None:
        sub = _limit(node.largest_children(), MAX_SUB_BLOCKS)
        if not sub or rect.width() < 70 or rect.height() < 64:
            return
        inner = rect.adjusted(4, HEADER + 18, -4, -4)
        if inner.width() < 20 or inner.height() < 16:
            return
        rects = squarify([c.size for c in sub], Rect(inner.x(), inner.y(), inner.width(), inner.height()))
        for child, r in zip(sub, rects):
            sub_rect = QRectF(r.x, r.y, r.w, r.h).adjusted(1, 1, -1, -1)
            category = self.category_of(child)
            grouped = is_grouped(child)
            path = "" if grouped else (child.path or _join(node_path, child.name))
            color = category_color(category)
            if child.is_folder:
                color = color.darker(140)
            self._blocks.append(_Block(sub_rect, child, color, 1, node, category, path, grouped, index))

    # ---- desenho ---------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._blocks:
            painter.setPen(QColor(theme.TEXT_MUTED))
            text = "Pasta sem itens para exibir" if self.current else ""
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
            return
        painter.setClipRect(self.rect())
        for block in self._blocks:
            self._paint_block(painter, block)

        selected = self._selected_block()
        for block, color, width in ((self._hovered, QColor(237, 237, 237, 220), 1.5),
                                    (selected, QColor(theme.ACCENT), 2.0)):
            if block is None:
                continue
            rect, opacity = self._animated_rect(block)
            painter.setOpacity(opacity)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, width))
            radius = 4 if block.depth == 0 else 2
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
        painter.setOpacity(1.0)

    def _selected_block(self) -> _Block | None:
        if self._selected is None:
            return None
        return next((b for b in self._blocks if b.node is self._selected.node), None)

    def _paint_block(self, painter: QPainter, block: _Block) -> None:
        rect, opacity = self._animated_rect(block)
        if rect.width() < 1 or rect.height() < 1 or opacity <= 0.01:
            return
        painter.setOpacity(opacity)
        hovered = self._hovered is block
        fill = block.color.lighter(116) if hovered else block.color
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        radius = 4 if block.depth == 0 else 2
        painter.drawRoundedRect(rect, radius, radius)
        if block.depth == 0:
            # Rótulos só depois que os blocos assentam (texto não "estica").
            label_opacity = opacity if self._mode in (None, "enter") else max(0.0, (self._t - 0.55) / 0.45)
            if label_opacity > 0:
                painter.setOpacity(label_opacity)
                self._paint_label(painter, block, rect)
        painter.setOpacity(1.0)

    def _paint_label(self, painter: QPainter, block: _Block, rect: QRectF) -> None:
        if rect.width() < 56 or rect.height() < 34:
            return
        total = self.current.size if self.current else 0
        name_font = QFont(self.font())
        name_font.setPixelSize(12)
        name_font.setWeight(QFont.Weight.Medium)
        info_font = theme.mono_font(11)

        text_rect = rect.adjusted(8, 6, -8, -4)
        color = _text_on(block.color)
        painter.setPen(color)
        painter.setFont(name_font)
        name = QFontMetrics(name_font).elidedText(block.node.name, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, name)

        if rect.height() >= 50:
            percent = format_percent(block.node.size / total * 100) if total else ""
            info = f"{format_bytes(block.node.size)}  {percent}"
            painter.setFont(info_font)
            dim = QColor(color)
            dim.setAlpha(190)
            painter.setPen(dim)
            info = QFontMetrics(info_font).elidedText(info, Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.drawText(text_rect.adjusted(0, 17, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, info)

    # ---- mouse -----------------------------------------------------------
    def block_at(self, pos: QPointF) -> _Block | None:
        # Procura de trás para frente: filhos são desenhados por cima.
        for block in reversed(self._blocks):
            if block.rect.contains(pos):
                return block
        return None

    def mouseMoveEvent(self, event) -> None:
        block = self.block_at(event.position())
        if block is not self._hovered:
            self._hovered = block
            self.update()
            self.hovered_changed.emit(block.node if block else None)
            self.setCursor(Qt.CursorShape.PointingHandCursor if block else Qt.CursorShape.ArrowCursor)
        if block and self.current:
            percent = format_percent(block.node.size / self.current.size * 100) if self.current.size else ""
            node = block.node
            kind = kind_of(node)
            category = CATEGORY_LABELS.get(block.category, "")
            if self._target(block):
                extra = "<br>Clique para abrir · clique direito para mais opções"
            else:
                extra = "<br>Clique para selecionar · clique direito para mais opções"
            location = (f"<br><span style='color:{theme.TEXT_MUTED}'>{html.escape(block.path)}</span>"
                        if block.path else "")
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"<b>{html.escape(node.name)}</b><br>{kind} · {category} · {format_bytes(node.size)} · {percent}"
                f"{location}{extra}",
                self,
            )
        else:
            QToolTip.hideText()

    def leaveEvent(self, event) -> None:
        if self._hovered:
            self._hovered = None
            self.update()
            self.hovered_changed.emit(None)
        super().leaveEvent(event)

    def _target(self, block: _Block) -> list[StorageNode]:
        """Pastas a abrir ao clicar: o próprio bloco, ou o principal + o filho."""
        if block.depth == 0:
            return [block.node] if block.node.is_folder else []
        if block.node.is_folder:
            return [block.top, block.node]
        # Arquivo desenhado dentro de uma pasta: o clique abre a pasta (dentro
        # dela, o arquivo vira um bloco principal e pode ser selecionado).
        return [block.top] if block.top.is_folder else []

    def _selection_for(self, block: _Block) -> Selection:
        parent = self.current_path
        if block.depth == 1:
            top = next((b for b in self._blocks if b.depth == 0 and b.node is block.top), None)
            parent = top.path if top else parent
        return Selection(block.node, block.path, block.node.is_folder, block.grouped, parent)

    def _set_selection(self, selection: Selection | None) -> None:
        if selection is self._selected:
            return
        self._selected = selection
        self.update()
        self.selection_changed.emit(selection)

    def select_block(self, block: _Block | None) -> None:
        self._set_selection(self._selection_for(block) if block else None)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            block = self.block_at(event.position())
            targets = self._target(block) if block else []
            if targets:
                self._push(targets, block.rect)
            else:
                self.select_block(block)
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        block = self.block_at(QPointF(event.pos()))
        if block is None:
            if self.current is None:
                return
            menu = context_menu(self, self.current_path, True)
        else:
            self.select_block(block)
            sel = self._selected
            menu = context_menu(self, sel.parent_path if sel.grouped else sel.path, sel.is_dir, sel.grouped)
        menu.exec(event.globalPos())

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Escape) and len(self._stack) > 1:
            self.go_up()
            return
        super().keyPressEvent(event)


class _DetailsBar(QWidget):
    """Item selecionado (ou a pasta atual): nome, tamanho, caminho completo e ações."""

    def __init__(self, view: TreemapView) -> None:
        super().__init__()
        self._view = view
        self._target: tuple[str, bool, bool] = ("", True, False)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = elide_label(make_label("", None))
        self.path = elide_label(make_label("", "path"))
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        texts.addWidget(self.title)
        texts.addWidget(self.path)
        row.addLayout(texts, 1)
        self.reveal_button = SecondaryButton("Abrir pasta", "folder-open")
        self.reveal_button.clicked.connect(self._reveal)
        self.copy_button = GhostButton("Copiar caminho", "copy")
        self.copy_button.clicked.connect(lambda: locator.copy_path(self._target[0]))
        row.addWidget(self.reveal_button)
        row.addWidget(self.copy_button)

    def _reveal(self) -> None:
        path, _, grouped = self._target
        if grouped:
            locator.open_containing_folder(path)
        else:
            locator.reveal(path)

    def show_current(self) -> None:
        node = self._view.current
        path = self._view.current_path
        if node is None:
            self.title.setText("")
            self.path.setText("")
            self.reveal_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            return
        self._target = (path, True, False)
        self.title.setText(f"Pasta atual  ·  {format_bytes(node.size)}")
        self.path.setText(path)
        self.path.setToolTip(path)
        self.reveal_button.setText("Abrir pasta")
        self.reveal_button._icon_name = "folder-open"
        self.reveal_button.setEnabled(True)
        self.copy_button.setEnabled(True)

    def show_selection(self, selection: Selection | None) -> None:
        if selection is None:
            self.show_current()
            return
        node = selection.node
        if selection.grouped:
            self._target = (selection.parent_path, True, True)
            self.title.setText(f"{node.name}  ·  {format_bytes(node.size)}")
            self.path.setText(f"{selection.parent_path}  (vários arquivos pequenos somados)")
            self.reveal_button.setText("Abrir pasta que contém")
            self.reveal_button._icon_name = "folder-open"
        else:
            self._target = (selection.path, selection.is_dir, False)
            kind = "Pasta" if selection.is_dir else "Arquivo"
            self.title.setText(f"{node.name}  ·  {kind}  ·  {format_bytes(node.size)}")
            self.path.setText(selection.path)
            self.reveal_button.setText("Abrir pasta" if selection.is_dir else "Mostrar no Explorador")
            self.reveal_button._icon_name = "folder-open" if selection.is_dir else "reveal"
        self.path.setToolTip(self.path.text())
        self.reveal_button.setEnabled(True)
        self.copy_button.setEnabled(True)
        self.reveal_button.update()


class TreemapPanel(Card):
    """Painel com o treemap, caminho atual, legenda de tipos e detalhes da seleção."""

    def __init__(self, title: str = "Treemap de armazenamento", with_legend: bool = True) -> None:
        super().__init__(padding=20, spacing=12)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.back_button = IconButton("back", "Voltar para a pasta anterior (Backspace)", 16)
        self.back_button.clicked.connect(lambda: self.view.go_up())
        header.addWidget(self.back_button)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(make_label(title, "section"))
        self.breadcrumb = elide_label(make_label("", "mono"))
        texts.addWidget(self.breadcrumb)
        header.addLayout(texts, 1)
        self.hover_label = make_label("Passe o mouse sobre um bloco", "caption")
        header.addWidget(self.hover_label)
        self.body.addLayout(header)

        content = QHBoxLayout()
        content.setSpacing(20)
        self.view = TreemapView()
        content.addWidget(self.view, 1)
        self.legend: QVBoxLayout | None = None
        if with_legend:
            legend_widget = QWidget()
            legend_widget.setFixedWidth(240)
            self.legend = QVBoxLayout(legend_widget)
            self.legend.setContentsMargins(0, 0, 0, 0)
            self.legend.setSpacing(0)
            content.addWidget(legend_widget)
        self.body.addLayout(content, 1)

        self.details = _DetailsBar(self.view)
        self.body.addWidget(self.details)

        self.view.current_changed.connect(self._on_current_changed)
        self.view.hovered_changed.connect(self._on_hovered)
        self.view.selection_changed.connect(self.details.show_selection)
        self._on_current_changed(None)

    def set_root(self, root: StorageNode | None, categories: dict[int, str] | None = None) -> None:
        self.view.set_root(root, categories)

    def _on_current_changed(self, node: StorageNode | None) -> None:
        path = self.view.path
        self.back_button.setEnabled(len(path) > 1)
        self.breadcrumb.setText("  ›  ".join(n.name for n in path))
        self.breadcrumb.setToolTip(self.view.current_path)
        self._on_hovered(None)   # o bloco que estava sob o mouse não existe mais
        self.details.show_current()
        self._fill_legend()

    def _on_hovered(self, node: StorageNode | None) -> None:
        if node is None:
            self.hover_label.setText("Passe o mouse sobre um bloco")
        else:
            self.hover_label.setText(f"{node.name}  ·  {format_bytes(node.size)}")

    def _fill_legend(self) -> None:
        if self.legend is None:
            return
        while self.legend.count():
            item = self.legend.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        current = self.view.current
        if not current:
            return
        totals: dict[str, int] = {}
        for child in self.view.visible_children():
            category = self.view.category_of(child)
            totals[category] = totals.get(category, 0) + child.size
        self.legend.addWidget(make_label("Tipos neste nível", "muted"))
        self.legend.addSpacing(8)
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for row, (category, size) in enumerate(sorted(totals.items(), key=lambda kv: -kv[1])):
            dot = QLabel()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {theme.CATEGORY_COLORS.get(category)}; border-radius: 2px;")
            grid.addWidget(dot, row, 0, Qt.AlignmentFlag.AlignVCenter)
            name = elide_label(make_label(CATEGORY_LABELS.get(category, category)))
            grid.addWidget(name, row, 1)
            percent = format_percent(size / current.size * 100) if current.size else ""
            value = make_label(f"{format_bytes(size)}  {percent}", "mono")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(value, row, 2)
        grid.setColumnStretch(1, 1)
        self.legend.addWidget(grid_widget)
        self.legend.addSpacing(16)
        self.legend.addWidget(make_label(
            "A cor de uma pasta é o tipo que mais ocupa espaço dentro dela.", "caption", wrap=True,
        ))
        self.legend.addStretch()
