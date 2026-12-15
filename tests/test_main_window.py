"""Testes da janela principal, da splash e da inicialização."""

import pytest
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtTest import QTest

from conftest import wait_until
from spacelens import APP_NAME
from spacelens.main import main
from spacelens.ui import icons
from spacelens.ui.main_window import ABOUT, ANALYSIS, CHARTS, HOME, PAGES, SETTINGS, MainWindow
from spacelens.ui.splash import SplashScreen


@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()


# ---- janela e navegação ---------------------------------------------------
def test_window_basic_structure(window):
    assert window.windowTitle() == APP_NAME
    assert len(window.sidebar.buttons) == len(PAGES) == 6   # + Diagnóstico
    assert window.current_page == HOME
    assert window.footer.message.text() == "Pronto para analisar"


def test_sidebar_navigation_changes_page_and_header(window):
    for index, (text, _, title, _) in enumerate(PAGES):
        window.sidebar.buttons[index].click()
        assert window.current_page == index
        assert window.page_title.text() == title
        assert window.sidebar.buttons[index].isChecked()


def test_footer_controls(window):
    window.footer.help_button.click()
    assert window.current_page == ABOUT
    window.footer.settings_button.click()
    assert window.current_page == SETTINGS
    window.footer.refresh_button.click()
    assert window.footer.message.text() == "Informações do disco atualizadas"
    assert "livres" in window.footer.disk_label.text()


def test_home_shows_real_disk_and_no_fake_analysis_data(window):
    assert window.refresh_storage()
    home = window.home_page
    assert home.used_card.value_label.text() not in ("", "—", "Indisponível")
    assert home.free_card.value_label.text() not in ("", "—", "Indisponível")
    # A página inicial mostra só espaço utilizado, espaço livre e o botão.
    assert not hasattr(home, "files_card") and not hasattr(home, "preview_panel")
    assert not window.charts_page.has_result


def test_start_analysis_with_cancelled_selection_stays_put(window):
    """Antes o botão só mostrava um aviso; agora abre o seletor. Cancelar = nada muda."""
    window.choose_folder = lambda: None
    window.home_page.start_button.click()
    assert window.current_page == HOME
    assert not window.is_scanning
    assert window.analysis_page.state == 0
    assert "cancelada" in window.footer.message.text()


def test_analysis_states_progress_and_result(window, sample_result):
    from spacelens.core.scanner import ScanProgress

    window.set_scan_progress(ScanProgress("C:/exemplo", 42, 7, 2048, 1))
    assert window.analysis_page.state == 1
    assert window.analysis_page.scan_files.text() == "42"
    assert window.analysis_page.scan_progress.maximum() == 0  # indeterminado, sem % inventada
    window.set_analysis_result(sample_result)
    assert window.analysis_page.state == 2
    assert window.charts_page.has_result
    assert window.analysis_page.files_card.value_label.text() == "4"
    window.set_analysis_result(None)
    assert window.analysis_page.state == 0
    assert not window.charts_page.has_result
    assert window.footer.message.text() == "Pronto para analisar"


def test_treemap_drill_down_and_back(qapp, window, sample_result):
    window.set_analysis_result(sample_result)
    window.show_page(CHARTS, animated=False)
    view = window.charts_page.treemap.view
    qapp.processEvents()
    assert view.current is sample_result.root
    videos = next(b for b in view._blocks if b.node.name == "Vídeos" and b.depth == 0)
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=videos.rect.center().toPoint())
    assert view.current.name == "Vídeos"
    assert window.charts_page.treemap.back_button.isEnabled()
    window.charts_page.treemap.back_button.click()
    assert view.current is sample_result.root


def test_window_resizes_without_errors(qapp, window):
    for size in [(980, 640), (1920, 1080), (1100, 700)]:
        window.resize(*size)
        qapp.processEvents()
    assert window.width() >= window.minimumWidth()


def test_settings_toggle_saves_preference(window):
    toggle = window.settings_page.animations_toggle
    before = window.preferences.animations_enabled
    toggle.click()
    assert window.preferences.animations_enabled is (not before)
    assert window.stack.animations_enabled is (not before)
    toggle.click()
    assert window.preferences.animations_enabled is before


def test_all_icons_render(qapp):
    for name in icons.names():
        assert not icons.pixmap(name, size=16).isNull()
    assert not icons.logo_pixmap(64).isNull()


# ---- splash -----------------------------------------------------------------
@pytest.mark.parametrize("animated", [True, False])
def test_splash_shows_first_then_opens_window(qapp, animated):
    splash = SplashScreen(animated=animated)
    finished = []
    splash.finished.connect(lambda: finished.append(True))
    splash.start()
    assert splash.isVisible()
    win = MainWindow()
    assert not win.isVisible()
    splash.set_progress(100, "Tudo pronto!")
    splash.finish(win)
    assert wait_until(lambda: bool(finished), timeout=5)
    assert win.isVisible()
    assert not splash.isVisible()
    assert wait_until(lambda: win.windowOpacity() == pytest.approx(1.0), timeout=3)
    win.close()


@pytest.mark.parametrize("animated", [True, False])
def test_splash_signals_ready_once(qapp, animated):
    splash = SplashScreen(animated=animated)
    calls = []
    splash.ready_for_work.connect(lambda: calls.append(True))
    splash.start()
    assert wait_until(lambda: bool(calls), timeout=3)
    QTest.qWait(1000 if animated else 50)
    assert calls == [True]
    splash.close()


def test_window_reports_real_loading_steps(qapp):
    steps = []
    win = MainWindow(on_progress=lambda fraction, message: steps.append((fraction, message)))
    fractions = [f for f, _ in steps]
    assert len(steps) >= 4
    assert fractions == sorted(fractions) and all(0 <= f <= 1 for f in fractions)
    assert all(message for _, message in steps)
    win.close()


def test_main_starts_and_exits_cleanly(qapp):
    # Encerra assim que a janela principal aparecer: main() roda de verdade.
    def quit_when_ready():
        windows = [w for w in qapp.topLevelWidgets() if isinstance(w, MainWindow) and w.isVisible()]
        if windows:
            for w in windows:
                w.close()
            qapp.quit()
        else:
            QTimer.singleShot(20, quit_when_ready)

    QTimer.singleShot(0, quit_when_ready)
    assert main() == 0
