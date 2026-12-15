"""Integração scanner + interface: o fluxo real do botão "Iniciar análise".

O seletor nativo de pastas é substituído (ele travaria os testes), mas o
scanner é o VERDADEIRO, rodando numa QThread sobre pastas temporárias.
"""

import os
import time

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest

from conftest import wait_until
from spacelens.core import scanner
from spacelens.ui.main_window import ANALYSIS, CHARTS, HOME, MainWindow
from spacelens.ui.pages.analysis import EMPTY, RESULT, SCANNING
from spacelens.ui.preferences import Preferences


def write(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"z" * size)


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "analisar"
    write(root / "jogos" / "jogo.pak", 4000)
    write(root / "jogos" / "save.dat", 500)
    write(root / "musicas" / "a.mp3", 1200)
    write(root / "nota.txt", 300)
    (root / "vazia").mkdir()
    return root


@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()


@pytest.fixture
def slow_scandir(monkeypatch):
    """Deixa o scanner REAL mais lento (5 ms por pasta) para dar tempo de cancelar."""
    real = os.scandir

    def slow(path):
        time.sleep(0.005)
        return real(path)

    monkeypatch.setattr(scanner.os, "scandir", slow)


def run_scan(window, path):
    window.choose_folder = lambda: str(path)
    window.home_page.start_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)


# ---- fluxo completo -----------------------------------------------------------
def test_start_button_scans_real_folder_and_updates_cards(window, folder):
    window.choose_folder = lambda: str(folder)
    window.home_page.start_button.click()
    assert window.current_page == ANALYSIS          # vai para Análise imediatamente
    assert wait_until(lambda: not window.is_scanning, timeout=15)
    page = window.analysis_page
    assert page.state == RESULT
    assert window.result.total_size == 6000
    assert page.total_card.value_label.text() == "5,9 KB"
    assert page.files_card.value_label.text() == "4"
    assert page.folders_card.value_label.text() == "3"
    assert page.largest_files.items[0].path.endswith("jogo.pak")
    assert os.path.basename(page.largest_folders.items[0].path) == "jogos"
    assert "Nenhum erro" in page.issues_title.text()
    assert "Análise concluída" in window.footer.message.text()
    assert window.charts_page.has_result
    assert window.charts_page.treemap.view.current is window.result.root
    assert window.preferences.last_folder == str(folder)


def test_cancelled_selection_keeps_previous_result(window, folder):
    run_scan(window, folder)
    previous = window.result
    window.show_page(HOME, animated=False)
    window.choose_folder = lambda: None
    window.home_page.start_button.click()
    assert window.current_page == HOME and window.result is previous


def test_invalid_path_shows_error_without_crashing(window, tmp_path):
    window.choose_folder = lambda: str(tmp_path / "nao_existe")
    window.home_page.start_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=10)
    assert window.analysis_page.state == EMPTY
    assert "não existe" in window.analysis_page.notice.text()
    assert "não existe" in window.footer.message.text()


def test_rescan_and_new_analysis_buttons(window, folder, tmp_path):
    run_scan(window, folder)
    write(folder / "novo.bin", 1000)
    window.analysis_page.rescan_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)
    assert window.result.total_size == 7000

    other = tmp_path / "outra"
    write(other / "x.bin", 42)
    window.choose_folder = lambda: str(other)
    window.analysis_page.new_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)
    assert window.result.total_size == 42


def test_view_treemap_button_opens_charts(window, folder):
    run_scan(window, folder)
    window.analysis_page.charts_button.click()
    assert window.current_page == CHARTS


def test_charts_empty_state_button_starts_analysis(window, folder):
    window.show_page(CHARTS, animated=False)
    window.choose_folder = lambda: str(folder)
    window.charts_page.start_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)
    assert window.charts_page.has_result


# ---- progresso, responsividade e cancelamento ------------------------------------
@pytest.fixture
def big_folder(tmp_path):
    root = tmp_path / "grande"
    for i in range(120):
        write(root / f"p{i:03}" / "arquivo.bin", 10)
    return root


def test_progress_updates_while_ui_stays_responsive(window, big_folder, slow_scandir, monkeypatch):
    monkeypatch.setattr(scanner, "PROGRESS_INTERVAL", 0.02)
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(10)
    seen_files = set()
    window.choose_folder = lambda: str(big_folder)
    window.home_page.start_button.click()
    assert window.analysis_page.state == SCANNING
    assert window.analysis_page.scan_progress.maximum() == 0   # indeterminado
    while window.is_scanning:
        QTest.qWait(15)
        seen_files.add(window.analysis_page.scan_files.text())
    timer.stop()
    assert len(seen_files) > 2              # os contadores mudaram durante a análise
    assert len(ticks) > 20                  # o loop de eventos continuou rodando
    assert window.result.file_count == 120


def test_cancel_stops_scan_and_allows_new_one(window, big_folder, folder, slow_scandir):
    window.choose_folder = lambda: str(big_folder)
    window.home_page.start_button.click()
    assert wait_until(lambda: window.analysis_page.scan_folders.text() not in ("0", ""), timeout=10)
    window.analysis_page.cancel_button.click()
    assert window.analysis_page.cancel_button.text() == "Cancelando..."
    assert wait_until(lambda: not window.is_scanning, timeout=10)
    assert window.result is None
    assert window.analysis_page.state == EMPTY
    assert "cancelada" in window.analysis_page.notice.text()
    assert "cancelada" in window.footer.message.text()
    assert not window.charts_page.has_result

    run_scan(window, folder)                # outra análise funciona depois
    assert window.result.total_size == 6000


def test_cancel_restores_previous_result(window, big_folder, folder, slow_scandir):
    run_scan(window, folder)
    previous = window.result
    window.choose_folder = lambda: str(big_folder)
    window.analysis_page.new_button.click()
    assert window.is_scanning
    window.cancel_scan()
    assert wait_until(lambda: not window.is_scanning, timeout=10)
    assert window.result is previous and window.analysis_page.state == RESULT


def test_start_while_scanning_does_not_start_second_scan(window, big_folder, slow_scandir):
    window.choose_folder = lambda: str(big_folder)
    window.home_page.start_button.click()
    worker = window._worker
    assert window.home_page.start_button.text() == "Ver análise em andamento"
    window.show_page(HOME, animated=False)
    window.choose_folder = lambda: pytest.fail("não deveria abrir o seletor durante a análise")
    window.home_page.start_button.click()
    assert window._worker is worker and window.current_page == ANALYSIS
    window.cancel_scan()
    assert wait_until(lambda: not window.is_scanning, timeout=10)
    assert window.home_page.start_button.text() == "Iniciar análise"


def test_closing_window_during_scan_cancels_safely(qapp, big_folder, slow_scandir):
    win = MainWindow()
    win.show()
    win.choose_folder = lambda: str(big_folder)
    win.home_page.start_button.click()
    worker = win._worker
    win.close()
    assert worker.isFinished() and worker.cancel_requested


# ---- treemap com dados reais ------------------------------------------------------
def test_treemap_navigation_with_real_result(qapp, window, folder):
    run_scan(window, folder)
    window.show_page(CHARTS, animated=False)
    panel = window.charts_page.treemap
    view = panel.view
    qapp.processEvents()
    names = [b.node.name for b in view._blocks if b.depth == 0]
    assert names[0] == "jogos"                       # o maior consumidor vem primeiro
    jogos = next(b for b in view._blocks if b.node.name == "jogos" and b.depth == 0)
    total_area = sum(b.rect.width() * b.rect.height() for b in view._blocks if b.depth == 0)
    assert jogos.rect.width() * jogos.rect.height() / total_area == pytest.approx(4500 / 6000, rel=0.1)

    header = jogos.rect.topLeft().toPoint() + QPoint(12, 10)   # faixa do nome da pasta
    QTest.mouseMove(view, header)
    assert panel.hover_label.text().startswith("jogos")
    inner = jogos.rect.center().toPoint()                      # arquivo desenhado dentro dela
    QTest.mouseMove(view, inner)
    assert panel.hover_label.text().startswith("jogo.pak")

    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=header)
    assert view.current.name == "jogos"
    assert panel.breadcrumb.text().endswith("jogos")
    assert {c.name for c in view.visible_children()} == {"jogo.pak", "save.dat"}
    assert panel.back_button.isEnabled()
    assert panel.hover_label.text() == "Passe o mouse sobre um bloco"   # dica antiga some
    panel.back_button.click()
    assert view.current is window.result.root
    assert not panel.back_button.isEnabled()
    # Pastas vazias (0 B) não aparecem na lista de maiores pastas.
    assert all(item.size > 0 for item in window.analysis_page.largest_folders.items)
    assert "vazia" not in [os.path.basename(i.path) for i in window.analysis_page.largest_folders.items]


# ---- configurações -----------------------------------------------------------------
def test_hidden_files_setting_is_applied_and_persisted(window, tmp_path):
    import subprocess

    root = tmp_path / "ocultos"
    name = "segredo.bin" if os.name == "nt" else ".segredo.bin"
    write(root / name, 900)
    write(root / "normal.bin", 100)
    if os.name == "nt":
        subprocess.run(["attrib", "+h", str(root / name)], check=True, capture_output=True)

    toggle = window.settings_page.hidden_toggle
    if toggle.isChecked():
        toggle.click()
    run_scan(window, root)
    assert window.result.total_size == 100
    assert "ocultos foram ignorados" in window.analysis_page.issues_text.text()

    toggle.click()
    assert Preferences().include_hidden_files is True   # nova instância lê o valor salvo
    window.analysis_page.rescan_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)
    assert window.result.total_size == 1000
    toggle.click()
    assert Preferences().include_hidden_files is False


def test_home_refresh_button_updates_disk_info(window):
    window.home_page.refresh_button.click()
    assert window.footer.message.text() == "Informações do disco atualizadas"
    assert window.home_page.used_card.value_label.text() not in ("", "—", "Indisponível")
