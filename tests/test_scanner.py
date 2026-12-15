"""Testes do motor de análise (core/scanner.py) com arquivos REAIS em pastas temporárias.

Nada aqui toca nos arquivos do usuário: tudo é criado dentro de `tmp_path`,
que o pytest apaga sozinho depois.
"""

import os
import subprocess
import sys

import pytest

from spacelens.core import scanner
from spacelens.core.scanner import (
    MAX_FILES_PER_FOLDER,
    InvalidScanPath,
    ScanCancelled,
    ScanOptions,
    ScanProgress,
    scan,
)
from spacelens.core.treemap import Rect, squarify

IS_WINDOWS = os.name == "nt"


def write(path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


@pytest.fixture
def tree(tmp_path):
    """Árvore conhecida:

    raiz/
      a.bin (100)
      docs/ b.txt (250), c.txt (50)
      docs/fotos/ d.jpg (1000)
      vazia/
    """
    root = tmp_path / "raiz"
    write(root / "a.bin", 100)
    write(root / "docs" / "b.txt", 250)
    write(root / "docs" / "c.txt", 50)
    write(root / "docs" / "fotos" / "d.jpg", 1000)
    (root / "vazia").mkdir()
    return root


def child(node, name):
    return next(c for c in node.children if c.name == name)


# ---- tamanhos e contagens ---------------------------------------------------
def test_file_sizes_are_real(tree):
    result = scan(str(tree))
    assert child(result.root, "a.bin").size == 100
    docs = child(result.root, "docs")
    assert child(docs, "b.txt").size == 250
    assert child(docs, "c.txt").size == 50


def test_folder_sizes_are_sum_of_contents(tree):
    result = scan(str(tree))
    docs = child(result.root, "docs")
    assert child(docs, "fotos").size == 1000
    assert docs.size == 250 + 50 + 1000
    assert result.root.size == result.total_size == 100 + 1300
    # Confere com uma soma independente feita pelo próprio teste.
    expected = sum(f.stat().st_size for f in tree.rglob("*") if f.is_file())
    assert result.total_size == expected


def test_counts_files_and_folders(tree):
    result = scan(str(tree))
    assert result.file_count == 4
    assert result.folder_count == 3          # docs, fotos, vazia (a raiz não conta)
    assert result.issue_count == 0


def test_empty_root_folder(tmp_path):
    result = scan(str(tmp_path))
    assert (result.file_count, result.folder_count, result.total_size) == (0, 0, 0)
    assert result.root.is_folder and result.root.children == []


def test_empty_subfolder_is_still_a_folder(tree):
    result = scan(str(tree))
    empty = child(result.root, "vazia")
    assert empty.is_folder and empty.size == 0 and empty.children == []


def test_zero_byte_files_are_counted(tmp_path):
    write(tmp_path / "vazio.txt", 0)
    result = scan(str(tmp_path))
    assert result.file_count == 1 and result.total_size == 0


def test_large_file(tmp_path):
    big = 48 * 1024 * 1024
    write(tmp_path / "grande.iso", big)
    write(tmp_path / "pequeno.txt", 10)
    result = scan(str(tmp_path))
    assert result.total_size == big + 10
    assert result.largest_files[0].path.endswith("grande.iso")
    assert result.largest_files[0].size == big


def test_largest_items_are_sorted(tree):
    result = scan(str(tree))
    sizes = [item.size for item in result.largest_files]
    assert sizes == sorted(sizes, reverse=True) == [1000, 250, 100, 50]
    folders = [(os.path.basename(i.path), i.size) for i in result.largest_folders]
    assert folders[:2] == [("docs", 1300), ("fotos", 1000)]
    assert str(tree) not in [i.path for i in result.largest_folders]  # a raiz não entra


def test_many_small_files_are_grouped_without_losing_bytes(tmp_path):
    count = MAX_FILES_PER_FOLDER + 10
    for i in range(count):
        write(tmp_path / f"f{i:03}.dat", i + 1)
    result = scan(str(tmp_path))
    assert result.file_count == count
    assert result.total_size == sum(range(1, count + 1))
    assert len(result.root.children) == MAX_FILES_PER_FOLDER + 1
    group = next(c for c in result.root.children if c.name.endswith("arquivos menores"))
    assert group.name == "10 arquivos menores"
    assert group.size == sum(range(1, 11))   # os 10 menores
    assert sum(c.size for c in result.root.children) == result.total_size


def test_deep_and_long_paths(tmp_path):
    """Mais de 260 caracteres: o limite clássico do Windows não pode atrapalhar."""
    deep = tmp_path
    for _ in range(40):
        deep = deep / "pasta_com_nome_longo"
    long_target = deep / "fundo.txt"
    # Cria com o prefixo \\?\ no Windows (o próprio teste também precisa dele).
    target = scanner._to_internal(str(long_target)) if IS_WINDOWS else str(long_target)
    os.makedirs(os.path.dirname(target))
    with open(target, "wb") as handle:
        handle.write(b"y" * 77)
    assert len(str(long_target)) > 300
    result = scan(str(tmp_path))
    assert result.file_count == 1 and result.folder_count == 40 and result.total_size == 77


def test_scan_is_read_only(tree):
    """Nada muda na pasta analisada: mesmos itens, tamanhos e datas."""
    def snapshot():
        return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in tree.rglob("*")}

    before = snapshot()
    scan(str(tree))
    assert snapshot() == before


# ---- caminhos inválidos -----------------------------------------------------
@pytest.mark.parametrize("bad", ["", "   ", "nao_existe_123"])
def test_invalid_paths(tmp_path, bad):
    path = str(tmp_path / bad) if bad == "nao_existe_123" else bad
    with pytest.raises(InvalidScanPath):
        scan(path)


def test_file_is_not_a_valid_root(tmp_path):
    write(tmp_path / "arquivo.txt", 5)
    with pytest.raises(InvalidScanPath):
        scan(str(tmp_path / "arquivo.txt"))


# ---- erros durante a análise --------------------------------------------------
def test_unreadable_folder_is_reported_and_scan_continues(tree, monkeypatch):
    real_scandir = os.scandir
    blocked = str(tree / "docs" / "fotos")

    def fake_scandir(path):
        if scanner._to_display(str(path)) == blocked:
            raise PermissionError(13, "Acesso negado", path)
        return real_scandir(path)

    monkeypatch.setattr(scanner.os, "scandir", fake_scandir)
    result = scan(str(tree))
    assert result.issue_count == 1
    assert result.issues[0].path == blocked
    assert "permissão" in result.issues[0].reason
    assert result.total_size == 100 + 250 + 50        # o resto foi analisado
    assert child(child(result.root, "docs"), "fotos").size == 0


@pytest.mark.skipif(not IS_WINDOWS, reason="usa permissões NTFS (icacls)")
def test_real_permission_denied_folder(tree):
    """Permissão negada DE VERDADE (só na pasta temporária do teste)."""
    locked = tree / "trancada"
    write(locked / "segredo.txt", 999)
    everyone = "*S-1-1-0"
    denied = subprocess.run(["icacls", str(locked), "/deny", f"{everyone}:(RD)"], capture_output=True)
    if denied.returncode != 0:
        pytest.skip("não foi possível alterar permissões neste ambiente")
    try:
        result = scan(str(tree))
    finally:
        subprocess.run(["icacls", str(locked), "/remove:d", everyone], capture_output=True)
    assert result.issue_count == 1
    assert result.issues[0].path == str(locked)
    assert result.total_size == 1400                 # o arquivo trancado ficou de fora


class _VanishingEntry:
    """Imita um DirEntry cujo arquivo some entre a listagem e a leitura do tamanho."""

    def __init__(self, entry):
        self._entry = entry
        self.name, self.path = entry.name, entry.path

    def stat(self, follow_symlinks=True):
        raise FileNotFoundError(2, "sumiu", self.path)

    def is_symlink(self):
        return False


def test_file_that_disappears_during_scan(tree, monkeypatch):
    real_scandir = os.scandir

    class Wrapper:
        def __init__(self, path):
            self._it = real_scandir(path)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._it.close()

        def __iter__(self):
            return self

        def __next__(self):
            entry = next(self._it)
            return _VanishingEntry(entry) if entry.name == "b.txt" else entry

    monkeypatch.setattr(scanner.os, "scandir", Wrapper)
    result = scan(str(tree))
    assert result.issue_count == 1
    assert "removido" in result.issues[0].reason
    assert result.file_count == 3 and result.total_size == 1150


def test_issue_details_are_capped(tmp_path, monkeypatch):
    for i in range(12):
        (tmp_path / f"d{i}").mkdir()
    monkeypatch.setattr(scanner, "MAX_ISSUES", 5)
    real_scandir = os.scandir

    def fake_scandir(path):
        if os.path.basename(str(path)).startswith("d"):
            raise PermissionError(13, "negado", path)
        return real_scandir(path)

    monkeypatch.setattr(scanner.os, "scandir", fake_scandir)
    result = scan(str(tmp_path))
    assert result.issue_count == 12 and len(result.issues) == 5


# ---- links simbólicos e junções ----------------------------------------------
def _try_symlink(target, link, is_dir):
    try:
        os.symlink(target, link, target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        pytest.skip("este sistema não permite criar links simbólicos sem privilégios")


def test_symlink_to_folder_is_not_followed(tree, tmp_path):
    outside = tmp_path / "fora"
    write(outside / "enorme.bin", 5000)
    _try_symlink(outside, tree / "link_para_fora", True)
    result = scan(str(tree))
    assert result.total_size == 1400            # o conteúdo de fora não foi somado
    assert result.skipped_links == 1
    assert all(c.name != "link_para_fora" for c in result.root.children)


def test_symlink_cycle_does_not_loop(tree):
    _try_symlink(tree, tree / "docs" / "volta_para_raiz", True)
    result = scan(str(tree))
    assert result.total_size == 1400 and result.skipped_links == 1


def test_symlink_to_file_is_not_counted_twice(tree):
    _try_symlink(tree / "docs" / "fotos" / "d.jpg", tree / "atalho.jpg", False)
    result = scan(str(tree))
    assert result.file_count == 4 and result.total_size == 1400 and result.skipped_links == 1


@pytest.mark.skipif(not IS_WINDOWS, reason="junções existem só no Windows")
def test_windows_junction_cycle_is_not_followed(tree):
    junction = tree / "docs" / "juncao"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(tree)], capture_output=True)
    if made.returncode != 0:
        pytest.skip("não foi possível criar junção")
    result = scan(str(tree))
    assert result.total_size == 1400
    assert result.folder_count == 3
    assert result.skipped_links == 1


# ---- arquivos ocultos ---------------------------------------------------------
def _make_hidden(path):
    if IS_WINDOWS:
        subprocess.run(["attrib", "+h", str(path)], check=True, capture_output=True)


def test_hidden_files_follow_the_option(tmp_path):
    name = "oculto.dat" if IS_WINDOWS else ".oculto.dat"
    write(tmp_path / name, 300)
    _make_hidden(tmp_path / name)
    write(tmp_path / "visivel.dat", 20)
    without = scan(str(tmp_path), ScanOptions(include_hidden=False))
    assert (without.total_size, without.file_count, without.skipped_hidden) == (20, 1, 1)
    with_hidden = scan(str(tmp_path), ScanOptions(include_hidden=True))
    assert (with_hidden.total_size, with_hidden.file_count, with_hidden.skipped_hidden) == (320, 2, 0)


# ---- progresso e cancelamento ---------------------------------------------------
def test_progress_reports_real_counts(tree):
    reports: list[ScanProgress] = []
    result = scan(str(tree), on_progress=reports.append)
    assert len(reports) >= 2                      # início e fim, no mínimo
    files = [r.files for r in reports]
    assert files == sorted(files)                 # nunca volta para trás
    last = reports[-1]
    assert (last.files, last.folders, last.bytes_found) == (result.file_count, result.folder_count, result.total_size)
    assert last.current_path == str(tree)


def test_progress_is_frequent_on_bigger_trees(tmp_path, monkeypatch):
    monkeypatch.setattr(scanner, "PROGRESS_INTERVAL", 0)
    for i in range(30):
        write(tmp_path / f"p{i}" / "x.bin", 10)
    reports = []
    scan(str(tmp_path), on_progress=reports.append)
    assert len(reports) >= 30
    assert any(str(tmp_path / "p") in r.current_path for r in reports)


def test_cancel_before_start(tree):
    with pytest.raises(ScanCancelled):
        scan(str(tree), should_cancel=lambda: True)


def test_cancel_in_the_middle(tmp_path):
    for i in range(50):
        write(tmp_path / f"p{i:02}" / "x.bin", 10)
    visited = []

    def should_cancel():
        return len(visited) >= 10

    def on_progress(progress):
        visited.append(progress.folders)

    scanner_interval = scanner.PROGRESS_INTERVAL
    scanner.PROGRESS_INTERVAL = 0
    try:
        with pytest.raises(ScanCancelled):
            scan(str(tmp_path), on_progress=on_progress, should_cancel=should_cancel)
    finally:
        scanner.PROGRESS_INTERVAL = scanner_interval
    assert 0 < visited[-1] < 50                   # parou antes de terminar


def test_scan_can_run_again_after_cancel(tree):
    with pytest.raises(ScanCancelled):
        scan(str(tree), should_cancel=lambda: True)
    assert scan(str(tree)).total_size == 1400


# ---- dados do treemap -------------------------------------------------------------
def test_result_feeds_the_treemap(tree):
    result = scan(str(tree))
    root = result.root
    assert sum(c.size for c in root.children) == root.size
    children = root.largest_children()
    assert [c.name for c in children] == ["docs", "a.bin"]      # pasta vazia (0 B) fica de fora
    area = Rect(0, 0, 400, 300)
    rects = squarify([c.size for c in children], area)
    for node, rect in zip(children, rects):
        assert rect.w * rect.h == pytest.approx(node.size / root.size * 400 * 300)
    docs = children[0]
    assert docs.is_folder and docs.path == str(tree / "docs")
    assert [c.name for c in docs.largest_children()] == ["fotos", "b.txt", "c.txt"]


def test_scanner_has_no_qt_dependency():
    assert "PySide6" not in scanner.__dict__
    code = open(scanner.__file__, encoding="utf-8").read()
    assert "PySide6" not in code
    assert sys.modules["spacelens.core.scanner"] is scanner


def test_symlink_entries_are_skipped_even_where_links_cannot_be_created(tree, monkeypatch):
    """Sempre roda: marca a pasta "docs" como link e confere que ela não é seguida."""
    real_scandir = os.scandir

    class LinkEntry:
        def __init__(self, entry):
            self._entry, self.name, self.path = entry, entry.name, entry.path

        def stat(self, follow_symlinks=True):
            return self._entry.stat(follow_symlinks=follow_symlinks)

        def is_symlink(self):
            return True

    class Wrapper:
        def __init__(self, path):
            self._it = real_scandir(path)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._it.close()

        def __iter__(self):
            return self

        def __next__(self):
            entry = next(self._it)
            return LinkEntry(entry) if entry.name == "docs" else entry

    monkeypatch.setattr(scanner.os, "scandir", Wrapper)
    result = scan(str(tree))
    assert result.skipped_links == 1
    assert result.total_size == 100 and result.folder_count == 1   # só "vazia"
