"""Página Diagnóstico: fluxo real (núcleo + QThread) sobre pastas temporárias."""

import dataclasses
import os
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from conftest import wait_until
from spacelens.core.diagnosis import Category, Evidence, engine
from spacelens.ui import main_window as main_window_module
from spacelens.ui.diagnosis_worker import options_from_preferences
from spacelens.ui.main_window import ANALYSIS, DIAGNOSIS, MainWindow
from spacelens.ui.pages.diagnosis import COL_ACTION, COL_SIZE, EMPTY, RESULT, RUNNING
from spacelens.ui.preferences import Preferences

IS_WINDOWS = os.name == "nt"
YEAR = 365.25 * 86400


def write(path, data: bytes, age_years: float | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if age_years is not None:
        stamp = time.time() - age_years * YEAR
        os.utime(path, (stamp, stamp))
    return path


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "diagnosticar"
    same = os.urandom(2 * 1024 * 1024)
    write(root / "fotos" / "viagem.raw", same)
    write(root / "backup" / "viagem (1).raw", same)
    write(root / "baixando.crdownload", b"d" * 100)
    write(root / "velho.iso", b"v" * (11 * 1024 * 1024), age_years=4)
    write(root / "quebrado.zip", b"PK\x03\x04" + b"\x00" * 60)
    return root


@pytest.fixture
def window(qapp, monkeypatch):
    # As pastas de teste ficam dentro do %TEMP% real: sem pastas do sistema aqui.
    def options(prefs):
        return dataclasses.replace(options_from_preferences(prefs), temp_roots=(), protected_roots=())

    monkeypatch.setattr(main_window_module, "options_from_preferences", options)
    win = MainWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()


def run(window, path):
    window.choose_folder = lambda: str(path)
    window.diagnosis_page.start_button.click()
    assert wait_until(lambda: not window.is_diagnosing, timeout=20)


def test_sidebar_has_diagnosis_page_with_empty_state(window):
    window.sidebar.buttons[DIAGNOSIS].click()
    assert window.current_page == DIAGNOSIS and window.page_title.text() == "Diagnóstico"
    assert window.diagnosis_page.state == EMPTY


def test_full_flow_shows_categories_estimate_and_details(window, folder, launched):
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
    window.choose_folder = lambda: str(folder)
    window.diagnosis_page.start_button.click()
    assert window.current_page == DIAGNOSIS and window.diagnosis_page.state == RUNNING
    assert wait_until(lambda: not window.is_diagnosing, timeout=20)
    page = window.diagnosis_page
    assert page.state == RESULT
    report = window.diagnosis_report
    cats = {(f.name, f.category, f.evidence) for f in report.findings}
    assert ("viagem (1).raw", Category.DUPLICATE, Evidence.CONFIRMED) in cats
    assert ("baixando.crdownload", Category.TEMPORARY, Evidence.SUSPECTED) in cats
    assert ("velho.iso", Category.OLD, Evidence.CONFIRMED) in cats
    assert ("quebrado.zip", Category.INTEGRITY, Evidence.CONFIRMED) in cats
    # Estimativa = só a cópia extra do duplicado; o resto não entra.
    assert report.recoverable_estimate == 2 * 1024 * 1024
    assert page.estimate_card.value_label.text() == "2,0 MB"
    assert "não garantia" in page.estimate_card.detail_label.text()
    assert page.proxy.rowCount() == len(report.findings)
    assert "Nada foi apagado" in page.notes.text()
    assert "Diagnóstico concluído" in window.footer.message.text()

    # Tabela ordenada por tamanho (maior primeiro).
    sizes = [page.finding_at(r).size for r in range(page.proxy.rowCount())]
    assert sizes == sorted(sizes, reverse=True)

    # Filtro por categoria e por verificação.
    index = page.category_filter.findData(Category.DUPLICATE)
    page.category_filter.setCurrentIndex(index)
    assert {page.finding_at(r).category for r in range(page.proxy.rowCount())} == {Category.DUPLICATE}
    assert page.proxy.rowCount() == 2 and "2 itens" in page.shown_label.text()
    page.category_filter.setCurrentIndex(0)
    page.evidence_filter.setCurrentIndex(page.evidence_filter.findData(Evidence.SUSPECTED))
    assert [page.finding_at(r).name for r in range(page.proxy.rowCount())] == ["baixando.crdownload"]
    page.evidence_filter.setCurrentIndex(0)

    # Selecionar mostra o caminho completo; o botão revela no Explorador.
    page.table.selectRow(0)
    first = page.finding_at(0)
    assert page.details.path.text() == first.path and first.reason in page.details.reason.text()
    page.details.reveal_button.click()
    assert launched
    if IS_WINDOWS:
        assert launched[-1] == ["explorer.exe", f"/select,{first.path}"]

    # O ícone da última coluna também revela, linha a linha.
    count = len(launched)
    rect = page.table.visualRect(page.proxy.index(1, COL_ACTION))
    QTest.mouseClick(page.table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    assert len(launched) == count + 1
    if IS_WINDOWS:
        assert launched[-1] == ["explorer.exe", f"/select,{page.finding_at(1).path}"]

    # Somente leitura: nada mudou na pasta diagnosticada.
    after = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
    assert after == before


def test_removed_item_shows_warning_and_never_opens_another_path(window, folder, launched):
    run(window, folder)
    page = window.diagnosis_page
    row = next(r for r in range(page.proxy.rowCount()) if page.finding_at(r).name == "baixando.crdownload")
    page.table.selectRow(row)
    os.remove(folder / "baixando.crdownload")
    page.details.reveal_button.click()
    assert launched == []
    assert "não existe mais" in window.footer.message.text()


def test_context_menu_offers_reveal_and_copy(window, folder):
    run(window, folder)
    page = window.diagnosis_page
    rect = page.table.visualRect(page.proxy.index(0, COL_SIZE))
    texts = [a.text() for a in page.menu_at(rect.center()).actions() if a.text()]
    assert texts[0] in ("Mostrar no Explorador", "Abrir pasta no Explorador") and "Copiar caminho" in texts
    assert page.menu_at(QPoint(5, page.table.viewport().height() + 500)) is None


def test_diagnose_button_on_analysis_uses_analyzed_folder(window, folder):
    window.choose_folder = lambda: str(folder)
    window.home_page.start_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)
    assert window.current_page == ANALYSIS
    window.analysis_page.diagnosis_button.click()
    assert window.current_page == DIAGNOSIS
    assert wait_until(lambda: not window.is_diagnosing, timeout=20)
    assert window.diagnosis_report.root == str(folder)


def test_rerun_uses_hash_cache(window, folder):
    run(window, folder)
    assert window.diagnosis_report.hashed_files == 2
    window.diagnosis_page.rerun_button.click()
    assert wait_until(lambda: not window.is_diagnosing, timeout=20)
    assert window.diagnosis_report.hashed_files == 0 and window.diagnosis_report.hash_cache_hits >= 2


def test_cancel_keeps_interface_responsive_and_previous_result(window, folder, monkeypatch):
    run(window, folder)
    previous = window.diagnosis_report
    real = os.scandir

    def slow(path):
        time.sleep(0.05)
        return real(path)

    monkeypatch.setattr(engine.os, "scandir", slow)
    for i in range(40):
        (folder / f"extra{i}").mkdir()
    window.diagnosis_page.rerun_button.click()
    assert window.is_diagnosing
    window.diagnosis_page.cancel_button.click()
    assert window.diagnosis_page.cancel_button.text() == "Cancelando..."
    assert wait_until(lambda: not window.is_diagnosing, timeout=20)
    assert window.diagnosis_report is previous
    assert window.diagnosis_page.state == RESULT
    assert "cancelado" in window.footer.message.text()


def test_missing_folder_reports_error(window, tmp_path):
    window.start_diagnosis(str(tmp_path / "nao_existe"))
    assert wait_until(lambda: not window.is_diagnosing, timeout=10)
    assert window.diagnosis_page.state == EMPTY
    assert window.diagnosis_page.notice.isVisible()
    assert "não existe" in window.footer.message.text()


def test_diagnosis_settings_persist_and_feed_options(qapp):
    prefs = Preferences()
    prefs.large_file_min_mb = 500
    prefs.old_file_years = 5
    prefs.duplicate_min_mb = 10
    prefs.check_integrity = False
    again = Preferences()
    assert (again.large_file_min_mb, again.old_file_years, again.duplicate_min_mb, again.check_integrity) == \
        (500, 5, 10, False)
    options = options_from_preferences(again)
    assert options.large_min_size == 500 * 1024 * 1024 and options.old_days == 5 * 365
    assert options.duplicate_min_size == 10 * 1024 * 1024 and options.check_integrity is False
    prefs.large_file_min_mb, prefs.old_file_years, prefs.duplicate_min_mb, prefs.check_integrity = 100, 2, 1, True


def test_works_with_animations_off(qapp, monkeypatch, folder):
    from spacelens.ui import motion

    monkeypatch.setattr(main_window_module, "options_from_preferences",
                        lambda p: dataclasses.replace(options_from_preferences(p), temp_roots=(), protected_roots=()))
    prefs = Preferences()
    prefs.animations_enabled = False
    win = MainWindow(prefs)
    win.show()
    try:
        assert not motion.enabled()
        run(win, folder)
        assert win.diagnosis_page.state == RESULT
        assert win.diagnosis_page.states.currentIndex() == RESULT
    finally:
        win.close()
        prefs.animations_enabled = True
        motion.set_enabled(True)
