"""Abrir localização no Explorador (serviço e interface) e ícone do aplicativo."""

import os
import struct
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtTest import QTest

from conftest import wait_until
from spacelens.core.models import AnalysisResult, StorageNode
from spacelens.services import file_locator
from spacelens.services.file_locator import LocationUnavailable
from spacelens.ui import icons
from spacelens.ui.main_window import ANALYSIS, CHARTS, MainWindow

ROOT = Path(__file__).resolve().parent.parent
IS_WINDOWS = os.name == "nt"


def write(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "Raiz com espaço, e vírgula"
    write(root / "fotos" / "viagem.jpg", 4000)
    write(root / "fotos" / "praia.png", 1000)
    write(root / "solto.txt", 500)
    return root


# ---- serviço (sem interface) ------------------------------------------------------
def test_reveal_file_selects_it_and_folder_opens_it(tree, launched):
    file_path = tree / "fotos" / "viagem.jpg"
    action = file_locator.reveal(str(file_path))
    assert action.kind == "select_file" and action.path == str(file_path)
    folder_action = file_locator.reveal(str(tree / "fotos"))
    assert folder_action.kind == "open_folder" and folder_action.path == str(tree / "fotos")
    assert len(launched) == 2
    if IS_WINDOWS:
        assert launched[0] == ["explorer.exe", f"/select,{file_path}"]
        assert launched[1] == ["explorer.exe", str(tree / "fotos")]


@pytest.mark.skipif(not IS_WINDOWS, reason="formato da linha de comando do Explorador")
def test_explorer_command_line_quotes_paths_with_spaces_and_commas(tree):
    path = str(tree / "solto.txt")
    line = file_locator.command_line(["explorer.exe", f"/select,{path}"])
    assert line == f'explorer.exe /select,"{path}"'
    assert file_locator.command_line(["explorer.exe", str(tree)]) == f'explorer.exe "{tree}"'


def test_open_containing_folder_uses_parent_of_file(tree, launched):
    action = file_locator.open_containing_folder(str(tree / "fotos" / "praia.png"))
    assert action.kind == "open_folder" and action.path == str(tree / "fotos")


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_empty_path_is_rejected(bad, launched):
    with pytest.raises(LocationUnavailable):
        file_locator.reveal(bad)
    assert launched == []


def test_missing_path_is_reported_and_nothing_is_opened(tree, launched):
    gone = tree / "fotos" / "apagado.jpg"
    with pytest.raises(LocationUnavailable, match="não existe mais"):
        file_locator.reveal(str(gone))
    with pytest.raises(LocationUnavailable):
        file_locator.open_containing_folder(str(tree / "pasta_inexistente" / "x.txt"))
    assert launched == []


def test_inaccessible_path_is_reported(tree, launched, monkeypatch):
    def denied(path, *args, **kwargs):
        raise PermissionError(13, "Acesso negado")

    monkeypatch.setattr(file_locator.os, "stat", denied)
    with pytest.raises(LocationUnavailable, match="Sem permissão"):
        file_locator.reveal(str(tree / "solto.txt"))
    assert launched == []


def test_launcher_failure_becomes_friendly_error(tree, monkeypatch):
    def broken(command):
        raise FileNotFoundError(2, "explorer não encontrado")

    monkeypatch.setattr(file_locator, "launcher", broken)
    with pytest.raises(LocationUnavailable, match="gerenciador de arquivos"):
        file_locator.reveal(str(tree))


def test_locator_never_modifies_files(tree):
    before = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in tree.rglob("*") if p.is_file()}
    for p in before:
        file_locator.reveal(str(p))
        file_locator.open_containing_folder(str(p))
    after = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in tree.rglob("*") if p.is_file()}
    assert before == after


# ---- interface: treemap da seção Gráficos ---------------------------------------
@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()


def scan(window, path):
    window.choose_folder = lambda: str(path)
    window.home_page.start_button.click()
    assert wait_until(lambda: not window.is_scanning, timeout=15)


def test_treemap_selection_shows_full_path_of_nested_file(qapp, window, tree, launched):
    scan(window, tree)
    window.show_page(CHARTS, animated=False)
    panel = window.charts_page.treemap
    view = panel.view
    fotos = next(b for b in view._blocks if b.depth == 0 and b.node.name == "fotos")
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=fotos.rect.topLeft().toPoint() + QPoint(12, 10))
    assert view.current.name == "fotos"
    assert wait_until(lambda: not view.animating, timeout=3)
    viagem = next(b for b in view._blocks if b.node.name == "viagem.jpg")
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=viagem.rect.center().toPoint())
    expected = str(tree / "fotos" / "viagem.jpg")
    assert view.selection.path == expected and not view.selection.is_dir
    assert panel.details.path.text() == expected                  # caminho completo visível
    assert panel.details.reveal_button.text() == "Mostrar no Explorador"
    panel.details.reveal_button.click()
    assert launched and launched[-1][-1].endswith("viagem.jpg")
    if IS_WINDOWS:
        assert launched[-1] == ["explorer.exe", f"/select,{expected}"]
    # Não é a raiz da análise: é o caminho do próprio item.
    assert str(tree) != expected


def test_treemap_folder_and_current_folder_open_their_own_path(qapp, window, tree, launched):
    scan(window, tree)
    window.show_page(CHARTS, animated=False)
    panel = window.charts_page.treemap
    view = panel.view
    assert panel.details.path.text() == str(tree)                # nada selecionado: pasta atual
    fotos = next(b for b in view._blocks if b.depth == 0 and b.node.name == "fotos")
    view.select_block(fotos)
    assert view.selection.is_dir and view.selection.path == str(tree / "fotos")
    assert panel.details.reveal_button.text() == "Abrir pasta"
    panel.details.reveal_button.click()
    assert launched and launched[-1][-1] == str(tree / "fotos")


def test_grouped_block_opens_containing_folder_not_a_fake_path(qapp, window, launched):
    folder = StorageNode("pasta", 300, path=str(Path.cwd()), is_dir=True,
                         children=[StorageNode("12 arquivos menores", 300)])
    window.set_analysis_result(AnalysisResult(root=folder, file_count=12, folder_count=0))
    window.show_page(CHARTS, animated=False)
    panel = window.charts_page.treemap
    grouped = next(b for b in panel.view._blocks if b.node.name == "12 arquivos menores")
    assert grouped.grouped and grouped.path == ""
    panel.view.select_block(grouped)
    assert panel.details.reveal_button.text() == "Abrir pasta que contém"
    panel.details.reveal_button.click()
    assert launched and launched[-1][-1] == str(Path.cwd())


def test_missing_item_shows_warning_in_footer(qapp, window, tree, launched):
    scan(window, tree)
    (tree / "solto.txt").unlink()            # some depois da análise
    window.show_page(CHARTS, animated=False)
    panel = window.charts_page.treemap
    solto = next(b for b in panel.view._blocks if b.node.name == "solto.txt")
    panel.view.select_block(solto)
    panel.details.reveal_button.click()
    assert launched == []
    assert "não existe mais" in window.footer.message.text()


def test_context_menu_offers_open_and_copy(qapp, window, tree):
    from spacelens.ui.locate import context_menu

    file_menu = [a.text() for a in context_menu(window, str(tree / "solto.txt"), False).actions() if a.text()]
    assert file_menu == ["Mostrar no Explorador", "Abrir pasta que contém", "Copiar caminho"]
    folder_menu = [a.text() for a in context_menu(window, str(tree), True).actions() if a.text()]
    assert folder_menu == ["Abrir pasta no Explorador", "Copiar caminho"]
    context_menu(window, str(tree / "solto.txt"), False).actions()[-1].trigger()
    from PySide6.QtGui import QGuiApplication

    assert QGuiApplication.clipboard().text() == str(tree / "solto.txt")


def test_analysis_rank_rows_reveal_their_own_items(qapp, window, tree, launched):
    scan(window, tree)
    window.show_page(ANALYSIS, animated=False)
    row = window.analysis_page.largest_files.rows.itemAt(0).widget()
    assert row.item.path == str(tree / "fotos" / "viagem.jpg")
    row.reveal_button.click()
    assert launched and launched[-1][-1].endswith("viagem.jpg")


# ---- ícone ------------------------------------------------------------------------
def _ico_sizes(path: Path) -> list[int]:
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1)
    sizes = []
    for i in range(count):
        w, h, *_ , length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"
        sizes.append(w or 256)
    return sizes


def test_ico_file_has_all_sizes_for_windows():
    sizes = _ico_sizes(ROOT / "assets" / "spacelens.ico")
    for needed in (16, 24, 32, 48, 256):
        assert needed in sizes


def test_window_icon_has_crisp_small_and_large_sizes(qapp, window):
    available = window.windowIcon().availableSizes()
    for size in (16, 32, 48, 256):
        assert QSize(size, size) in available
    assert not icons.logo_pixmap(16).isNull() and not icons.mark_pixmap(18).isNull()


@pytest.mark.skipif(not IS_WINDOWS, reason="AppUserModelID só existe no Windows")
def test_app_user_model_id_is_set_for_taskbar():
    from spacelens.services.windows_integration import (
        APP_USER_MODEL_ID,
        get_app_user_model_id,
        set_app_user_model_id,
    )

    assert set_app_user_model_id() is True
    assert get_app_user_model_id() == APP_USER_MODEL_ID


EXE = ROOT / "dist" / "SpaceLens.exe"


@pytest.mark.skipif(not (IS_WINDOWS and EXE.exists()), reason="executável ainda não gerado")
def test_built_exe_embeds_icon_and_version_info():
    import ctypes
    from ctypes import wintypes

    count = ctypes.windll.shell32.ExtractIconExW(str(EXE), -1, None, None, 0)
    assert count >= 1, "o .exe não tem ícone embutido"

    version = ctypes.windll.version
    size = version.GetFileVersionInfoSizeW(str(EXE), None)
    assert size, "o .exe não tem recurso de versão"
    buffer = ctypes.create_string_buffer(size)
    assert version.GetFileVersionInfoW(str(EXE), 0, size, buffer)
    value = ctypes.c_void_p()
    length = wintypes.UINT()
    assert version.VerQueryValueW(buffer, r"\StringFileInfo\041604B0\ProductName",
                                  ctypes.byref(value), ctypes.byref(length))
    assert ctypes.wstring_at(value, length.value - 1) == "SpaceLens"
