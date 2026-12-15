"""Animações e microinterações: com elas LIGADAS tudo assenta no estado certo;
com elas DESLIGADAS tudo funciona igual, sem movimento."""

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from conftest import wait_until
from spacelens.core.categories import category_of_name, dominant_categories, is_grouped
from spacelens.core.models import StorageNode
from spacelens.ui import motion
from spacelens.ui.components import FadeStack, PrimaryButton, Ruler, RulerActivity, ToggleSwitch
from spacelens.ui.main_window import ANALYSIS, CHARTS, HOME, SETTINGS, MainWindow
from spacelens.ui.preferences import Preferences


@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    motion.set_enabled(True)


@pytest.fixture
def no_motion():
    motion.set_enabled(False)
    yield
    motion.set_enabled(True)


def _snapshots(stack) -> list:
    return [c for c in stack.findChildren(QLabel) if c.objectName() == "FadeSnapshot"]


# ---- preferência -------------------------------------------------------------
def test_animation_toggle_controls_global_motion_and_persists(window):
    toggle = window.settings_page.animations_toggle
    if not toggle.isChecked():
        toggle.click()
    assert motion.enabled()
    toggle.click()
    assert not motion.enabled()
    assert Preferences().animations_enabled is False   # nova instância lê o valor salvo
    assert window.stack.animations_enabled is False
    toggle.click()
    assert motion.enabled() and Preferences().animations_enabled is True


# ---- animações desligadas -------------------------------------------------------
def test_pages_switch_instantly_without_animation(qapp, window, no_motion):
    for index in (ANALYSIS, CHARTS, SETTINGS, HOME):
        window.sidebar.buttons[index].click()
        assert window.current_page == index
        page = window.stack.widget(index)
        assert page.graphicsEffect() is None          # nenhum efeito de opacidade
        assert not _snapshots(window.stack)           # nenhuma "foto" da página anterior


def test_treemap_has_no_animation_when_disabled(qapp, window, sample_result, no_motion):
    window.set_analysis_result(sample_result)
    window.show_page(CHARTS)
    view = window.charts_page.treemap.view
    qapp.processEvents()
    assert not view.animating
    videos = next(b for b in view._blocks if b.node.name == "Vídeos" and b.depth == 0)
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=videos.rect.center().toPoint())
    assert view.current.name == "Vídeos"
    assert not view.animating and view._t == 1.0
    view.go_up()
    assert view.current is sample_result.root and not view.animating


def test_components_jump_to_final_state_without_animation(qapp, no_motion):
    ruler = Ruler()
    ruler.show()
    ruler.setValue(500)
    assert ruler.shown == pytest.approx(0.5)
    switch = ToggleSwitch()
    switch.show()
    switch.setChecked(True)
    assert switch.offset == 1.0
    activity = RulerActivity()
    activity.show()
    activity.start()
    assert not activity.running and activity.maximum() == 0
    button = PrimaryButton("Teste")
    button.show()
    button._animate(button._hover_anim, 0.0, 1.0, button._set_hover)
    assert button._hover == 1.0
    for widget in (ruler, switch, activity, button):
        widget.close()


def test_analysis_states_work_without_animation(window, sample_result, no_motion):
    from spacelens.core.scanner import ScanProgress

    window.set_scan_progress(ScanProgress("C:/x", 1, 1, 1, 0))
    assert window.analysis_page.state == 1
    assert not window.analysis_page.scan_progress.running
    window.set_analysis_result(sample_result)
    assert window.analysis_page.state == 2
    assert all(card.graphicsEffect() is None for card in window.analysis_page._entering)


# ---- animações ligadas ----------------------------------------------------------
def test_page_transition_settles_and_cleans_up(qapp, window):
    window.show_page(ANALYSIS)
    page = window.stack.widget(ANALYSIS)
    assert window.current_page == ANALYSIS          # a troca é imediata; só o desenho anima
    assert wait_until(lambda: page.graphicsEffect() is None and not _snapshots(window.stack), timeout=3)
    assert page.geometry() == window.stack.rect()   # voltou à posição do layout


def test_treemap_drill_animation_runs_and_finishes(qapp, window, sample_result):
    window.set_analysis_result(sample_result)
    window.show_page(CHARTS, animated=False)
    view = window.charts_page.treemap.view
    assert wait_until(lambda: not view.animating, timeout=3)   # entrada inicial
    videos = next(b for b in view._blocks if b.node.name == "Vídeos" and b.depth == 0)
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=videos.rect.center().toPoint())
    assert view.current.name == "Vídeos"
    assert view.animating and view._mode == "in"
    # Durante a animação os blocos já têm a posição final (cliques continuam corretos).
    assert view._blocks and view._blocks[0].rect.width() > 0
    assert wait_until(lambda: not view.animating, timeout=3)
    assert view._t == 1.0 and view._mode is None
    window.charts_page.treemap.back_button.click()
    assert view._mode == "out"
    assert wait_until(lambda: not view.animating, timeout=3)
    assert view.current is sample_result.root


def test_sidebar_indicator_follows_selection(qapp, window):
    window.sidebar.buttons[SETTINGS].click()
    button = window.sidebar.buttons[SETTINGS]
    indicator = window.sidebar._indicator
    target_y = button.y() + (button.height() - indicator.height()) // 2
    assert wait_until(lambda: indicator.y() == target_y, timeout=3)


def test_fade_stack_animation_can_be_turned_off_per_stack(qapp):
    stack = FadeStack()
    stack.addWidget(QLabel("a"))
    stack.addWidget(QLabel("b"))
    stack.show()
    stack.animations_enabled = False
    stack.set_current_index_animated(1)
    assert stack.currentIndex() == 1 and not _snapshots(stack)
    stack.close()


def test_hover_feedback_animates_and_settles(qapp):
    button = PrimaryButton("Teste")
    button.show()
    button._animate(button._hover_anim, 0.0, 1.0, button._set_hover)
    assert wait_until(lambda: button._hover == pytest.approx(1.0), timeout=2)
    button.close()


# ---- categorias (lógica pura) ------------------------------------------------------
@pytest.mark.parametrize("name, category", [
    ("filme.MKV", "video"), ("foto.jpeg", "image"), ("musica.flac", "audio"), ("nota.pdf", "document"),
    ("backup.7z", "archive"), ("Qt6Core.dll", "program"), ("script.py", "code"), ("sem_extensao", "other"),
])
def test_category_by_extension(name, category):
    assert category_of_name(name) == category


def test_dominant_category_is_by_bytes_and_ignores_grouped():
    fotos = StorageNode("Fotos", 0, is_dir=True, children=[StorageNode("a.jpg", 900), StorageNode("b.txt", 100)])
    misto = StorageNode("Misto", 0, is_dir=True, children=[
        StorageNode("12 arquivos menores", 5000), StorageNode("v.mp4", 300),
    ])
    root = StorageNode("raiz", 0, is_dir=True, children=[fotos, misto, StorageNode("filme.mp4", 2000)])
    result = dominant_categories(root)
    assert result[id(fotos)] == "image"
    assert result[id(misto)] == "video"          # itens agrupados não decidem a cor
    assert result[id(root)] == "video"           # 2300 de vídeo > 900 de imagem
    assert is_grouped(misto.children[0]) and not is_grouped(fotos)


def test_dominant_categories_handles_deep_trees_without_recursion():
    node = StorageNode("f.pdf", 10)
    for i in range(5000):
        node = StorageNode(f"p{i}", 10, is_dir=True, children=[node])
    assert dominant_categories(node)[id(node)] == "document"
