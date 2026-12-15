"""Diagnóstico de armazenamento (núcleo, sem interface), com arquivos REAIS
criados em pastas temporárias."""

import builtins
import gzip
import io
import os
import struct
import time
import zipfile
import zlib
from pathlib import Path

import pytest

from spacelens.core.diagnosis import (
    Category,
    DiagnosisCancelled,
    DiagnosisOptions,
    Evidence,
    HashCache,
    run_diagnosis,
)
from spacelens.core.diagnosis import duplicates as dup_module
from spacelens.core.diagnosis import integrity, rules
from spacelens.core.diagnosis.engine import PHASE_DUPLICATES, PHASE_INTEGRITY, PHASE_WALK
from spacelens.core.scanner import InvalidScanPath

NOW = time.time()
YEAR = 365.25 * 86400


def write(path: Path, data: bytes, age_years: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if age_years is not None:
        stamp = NOW - age_years * YEAR
        os.utime(path, (stamp, stamp))
    return path


def options(**overrides) -> DiagnosisOptions:
    """Sem pastas do sistema: as pastas de teste ficam dentro do %TEMP% real."""
    base = dict(protected_roots=(), temp_roots=(), large_min_size=50_000, old_min_size=100,
                duplicate_min_size=1, old_days=730, now=NOW)
    base.update(overrides)
    return DiagnosisOptions(**base)


def by(report, category, evidence=None):
    return [f for f in report.findings if f.category == category and (evidence is None or f.evidence == evidence)]


def names(findings):
    return sorted(f.name for f in findings)


# ---- arquivos de formatos reais ---------------------------------------------------------
def png_bytes() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def zip_bytes(content: bytes = b"conteudo " * 2000) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a.txt", content)
        archive.writestr("pasta/b.txt", b"segundo arquivo")
    return buffer.getvalue()


def corrupt_zip_crc() -> bytes:
    """Troca um byte do conteúdo comprimido: a estrutura fica válida, o CRC não."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("a.txt", b"A" * 5000)
    data = bytearray(buffer.getvalue())
    index = data.index(b"A" * 100) + 50
    data[index] = ord("B")
    return bytes(data)


# ---- duplicados -------------------------------------------------------------------------
def test_real_duplicates_are_confirmed_by_content(tmp_path):
    content = os.urandom(5000)
    write(tmp_path / "a" / "foto.jpg.bak", content)
    write(tmp_path / "b" / "outro_nome.bin", content)              # nome diferente, conteúdo igual
    report = run_diagnosis(str(tmp_path), options(check_integrity=False))
    found = by(report, Category.DUPLICATE, Evidence.CONFIRMED)
    assert names(found) == ["foto.jpg.bak", "outro_nome.bin"]
    assert len(report.duplicate_groups) == 1
    group = report.duplicate_groups[0]
    assert group.size == 5000 and len(group.digest) == 64       # SHA-256
    # Só a cópia extra entra na estimativa.
    assert sum(f.recoverable for f in found) == 5000 == group.extra_bytes


def test_false_candidates_are_not_duplicates(tmp_path):
    size = 300_000
    base = bytearray(os.urandom(size))
    write(tmp_path / "x" / "mesmo_nome.dat", bytes(base))
    other = bytearray(base)
    other[size // 2] ^= 0xFF                                       # difere só no MEIO (hash parcial empata)
    write(tmp_path / "y" / "mesmo_nome.dat", bytes(other))
    write(tmp_path / "z" / "tamanho_igual.dat", os.urandom(size))  # mesmo tamanho, conteúdo diferente
    write(tmp_path / "w" / "mesmo_nome.dat", os.urandom(1234))      # mesmo nome, tamanho diferente
    report = run_diagnosis(str(tmp_path), options(check_integrity=False))
    assert by(report, Category.DUPLICATE) == []
    assert report.duplicate_groups == []
    assert report.hashed_files == 2       # SHA-256 só para quem empatou no hash parcial


def test_hardlinks_are_not_copies(tmp_path):
    original = write(tmp_path / "original.bin", os.urandom(4000))
    try:
        os.link(original, tmp_path / "link.bin")
    except (OSError, NotImplementedError):
        pytest.skip("sistema de arquivos sem hardlinks")
    report = run_diagnosis(str(tmp_path), options(check_integrity=False))
    assert by(report, Category.DUPLICATE) == []


def test_hash_cache_avoids_rehashing_unchanged_files(tmp_path):
    content = os.urandom(8000)
    write(tmp_path / "a.bin", content)
    b = write(tmp_path / "b.bin", content)
    cache = HashCache()
    first = run_diagnosis(str(tmp_path), options(check_integrity=False), hash_cache=cache)
    assert first.hashed_files == 2
    second = run_diagnosis(str(tmp_path), options(check_integrity=False), hash_cache=cache)
    assert second.hashed_files == 0 and second.hash_cache_hits > 0
    assert len(second.duplicate_groups) == 1
    write(b, os.urandom(8000))            # mudou: o cache não pode ser usado para ele
    os.utime(b, (NOW + 5, NOW + 5))
    hits_before = cache.hits
    third = run_diagnosis(str(tmp_path), options(check_integrity=False), hash_cache=cache)
    assert third.duplicate_groups == []
    assert cache.hits - hits_before == 1          # só o a.bin veio do cache; o b.bin foi lido de novo


def test_file_changing_during_check_becomes_inconclusive(tmp_path, monkeypatch):
    content = os.urandom(6000)
    write(tmp_path / "a.bin", content)
    target = write(tmp_path / "b.bin", content)
    real = dup_module._full_hash

    def hash_then_modify(candidate, *args):
        digest = real(candidate, *args)
        if candidate.path.endswith("b.bin"):
            with open(target, "ab") as f:      # outro programa escrevendo no arquivo
                f.write(b"novo")
        return digest

    monkeypatch.setattr(dup_module, "_full_hash", hash_then_modify)
    report = run_diagnosis(str(tmp_path), options(check_integrity=False))
    assert report.duplicate_groups == []
    inconclusive = by(report, Category.DUPLICATE, Evidence.INCONCLUSIVE)
    assert names(inconclusive) == ["b.bin"] and "Mudou" in inconclusive[0].reason


def test_read_errors_do_not_stop_the_diagnosis(tmp_path, monkeypatch):
    content = os.urandom(3000)
    for name in ("a.bin", "b.bin", "c.bin"):
        write(tmp_path / name, content)
    real = dup_module._partial_hash

    def denied(candidate):
        if candidate.path.endswith("c.bin"):
            raise PermissionError(13, "Acesso negado")
        return real(candidate)

    monkeypatch.setattr(dup_module, "_partial_hash", denied)
    report = run_diagnosis(str(tmp_path), options(check_integrity=False))
    assert names(by(report, Category.DUPLICATE, Evidence.CONFIRMED)) == ["a.bin", "b.bin"]
    errors = by(report, Category.DUPLICATE, Evidence.INCONCLUSIVE)
    assert names(errors) == ["c.bin"] and "permissão" in errors[0].reason
    assert report.read_errors >= 1


def test_small_files_below_threshold_are_not_hashed(tmp_path):
    write(tmp_path / "a.txt", b"igual")
    write(tmp_path / "b.txt", b"igual")
    report = run_diagnosis(str(tmp_path), options(duplicate_min_size=1024, check_integrity=False))
    assert by(report, Category.DUPLICATE) == [] and report.hashed_files == 0


# ---- grandes e antigos ------------------------------------------------------------------
def test_large_files_are_listed_but_never_counted_as_recoverable(tmp_path):
    write(tmp_path / "grande.iso", b"\x01" * 80_000)
    write(tmp_path / "medio.mkv", b"\x02" * 60_000)
    write(tmp_path / "pequeno.txt", b"\x03" * 100)
    report = run_diagnosis(str(tmp_path), options(check_integrity=False, duplicate_min_size=10**9))
    large = by(report, Category.LARGE)
    assert [f.name for f in large] == ["grande.iso", "medio.mkv"]         # do maior para o menor
    assert all(f.recoverable == 0 and f.evidence == Evidence.CONFIRMED for f in large)
    assert "não quer dizer desnecessário" in large[0].reason


def test_old_files_use_modification_date(tmp_path):
    write(tmp_path / "relatorio_2019.pdf", b"%PDF-1.4 velho %%EOF", age_years=6)
    write(tmp_path / "recente.pdf", b"%PDF-1.4 novo %%EOF", age_years=0.1)
    write(tmp_path / "velho_pequeno.txt", b"x", age_years=6)              # abaixo do tamanho mínimo
    report = run_diagnosis(str(tmp_path), options(old_min_size=10, check_integrity=False))
    old = by(report, Category.OLD)
    assert names(old) == ["relatorio_2019.pdf"]
    assert old[0].recoverable == 0 and "não quer dizer inútil" in old[0].reason
    assert "6 anos" in old[0].reason


# ---- temporários, caches e pastas protegidas -----------------------------------------------
def test_temporary_files_by_name_are_only_suspected(tmp_path):
    write(tmp_path / "dados.tmp", b"t" * 10)
    write(tmp_path / "~$relatorio.docx", b"lock")
    write(tmp_path / "video.mp4.crdownload", b"d" * 10)
    write(tmp_path / "relatorio.docx", zip_bytes())                      # arquivo pessoal: nunca
    write(tmp_path / "foto.jpg", b"\xff\xd8\xff fim \xff\xd9")
    report = run_diagnosis(str(tmp_path), options())
    temps = by(report, Category.TEMPORARY)
    assert names(temps) == ["dados.tmp", "video.mp4.crdownload", "~$relatorio.docx"]
    assert all(f.evidence == Evidence.SUSPECTED and f.recoverable == 0 for f in temps)


def test_files_in_temp_folder_are_confirmed_and_aggregated(tmp_path):
    temp = tmp_path / "Temp"
    write(temp / "instalador_abc" / "parte1.bin", b"a" * 1000)
    write(temp / "instalador_abc" / "parte2.bin", b"b" * 500)
    write(temp / "solto.log", b"c" * 200)
    write(tmp_path / "Documentos" / "tese.docx", zip_bytes())
    report = run_diagnosis(str(tmp_path), options(temp_roots=(str(temp),)))
    temps = by(report, Category.TEMPORARY, Evidence.CONFIRMED)
    assert [(f.name, f.size, f.file_count, f.is_dir) for f in temps] == [
        ("instalador_abc", 1500, 2, True), ("solto.log", 200, 1, False),
    ]
    assert report.recoverable_estimate == 1700
    assert all("tese.docx" not in f.path for f in report.findings if f.category != Category.LARGE)


def test_protected_folders_are_never_called_disposable(tmp_path):
    windows = tmp_path / "Windows"
    write(windows / "System32" / "driver.tmp", b"x" * 10)
    write(windows / "Logs" / "antigo.log", b"x" * 500, age_years=8)
    write(windows / "Temp" / "update.tmp", b"y" * 300)                    # a pasta Temp é a exceção
    write(windows / "System32" / "a.dll", b"same" * 100)
    write(windows / "SysWOW64" / "a.dll", b"same" * 100)
    report = run_diagnosis(str(tmp_path), options(protected_roots=(str(windows),),
                                                  temp_roots=(str(windows / "Temp"),), old_min_size=10))
    flagged = [f.path for f in report.findings if f.category != Category.LARGE]
    assert all("System32" not in p and "SysWOW64" not in p and "Logs" not in p for p in flagged)
    assert names(by(report, Category.TEMPORARY)) == ["update.tmp"]


def test_known_caches_are_confirmed_and_name_only_caches_are_suspected(tmp_path):
    chrome = tmp_path / "AppData" / "Local" / "Google" / "Chrome" / "User Data" / "Default" / "Cache"
    write(chrome / "Cache_Data" / "data_1", b"c" * 4000)
    write(chrome / "Cache_Data" / "f_000001", b"d" * 1000)
    write(tmp_path / "projeto" / "__pycache__" / "mod.cpython-312.pyc", b"p" * 300)
    write(tmp_path / "AppData" / "Roaming" / "AppX" / "Cache" / "blob", b"e" * 700)
    report = run_diagnosis(str(tmp_path), options())
    caches = by(report, Category.CACHE)
    assert len(caches) == 3
    chrome_finding = next(f for f in caches if "Chrome" in f.reason)
    assert chrome_finding.evidence == Evidence.CONFIRMED and chrome_finding.size == 5000
    assert chrome_finding.file_count == 2 and chrome_finding.recoverable == 5000
    assert next(f for f in caches if f.name == "__pycache__").evidence == Evidence.CONFIRMED
    suspected = next(f for f in caches if "AppX" in f.path)
    assert suspected.evidence == Evidence.SUSPECTED and suspected.recoverable == 0


def test_rules_helpers():
    assert rules.match_temp_file("Relatorio.docx") is None
    assert rules.match_temp_file("pagefile.sys") is None
    assert rules.match_cache_dir(("users", "eu", "documentos", "cache")) is None   # fora de AppData
    assert rules.is_within(rules.norm("C:/a/b"), rules.norm("C:/a")) or os.name != "nt"
    assert not rules.is_within(rules.norm("/a/bc"), rules.norm("/a/b"))


# ---- integridade -------------------------------------------------------------------------
@pytest.fixture
def formats(tmp_path):
    files = {
        "ok.zip": zip_bytes(),
        "ok.docx": zip_bytes(),
        "crc.zip": corrupt_zip_crc(),
        "cortado.zip": zip_bytes()[:-40],
        "ok.png": png_bytes(),
        "crc.png": png_bytes()[:-5] + b"\x00" + png_bytes()[-4:],
        "cortado.png": png_bytes()[:30],
        "ok.gz": gzip.compress(b"dados " * 500),
        "cortado.gz": gzip.compress(os.urandom(5000))[:-10],
        "ok.jpg": b"\xff\xd8\xff\xe0" + b"\x10" * 100 + b"\xff\xd9",
        "sem_fim.jpg": b"\xff\xd8\xff\xe0" + b"\x10" * 100,
        "png_renomeado.jpg": png_bytes(),
        "ok.pdf": b"%PDF-1.7\n1 0 obj\nendobj\n%%EOF\n",
        "sem_fim.pdf": b"%PDF-1.7\n1 0 obj\n",
        "zerado.pdf": b"\x00" * 4096,
        "texto.txt": b"\x00" * 100,      # formato sem verificação: nunca "corrompido"
    }
    for name, data in files.items():
        write(tmp_path / name, data)
    return tmp_path


def test_integrity_checks_only_report_verifiable_problems(formats):
    report = run_diagnosis(str(formats), options(duplicate_min_size=10**9))
    found = {f.name: f for f in by(report, Category.INTEGRITY)}
    confirmed = {n for n, f in found.items() if f.evidence == Evidence.CONFIRMED}
    suspected = {n for n, f in found.items() if f.evidence == Evidence.SUSPECTED}
    inconclusive = {n for n, f in found.items() if f.evidence == Evidence.INCONCLUSIVE}
    assert confirmed == {"crc.zip", "cortado.zip", "crc.png", "cortado.png", "cortado.gz", "zerado.pdf"}
    assert suspected == {"sem_fim.jpg", "sem_fim.pdf"}
    assert inconclusive == {"png_renomeado.jpg"}
    assert "texto.txt" not in found                       # sem verificação compatível
    assert not any(n.startswith("ok.") for n in found)
    assert report.integrity_checked == 15 and report.integrity_ok == 6
    assert all(f.recoverable == 0 for f in found.values())
    assert "CRC" in found["crc.zip"].reason


def test_integrity_limits_mark_files_as_not_verified(formats):
    report = run_diagnosis(str(formats), options(integrity_max_file=50, duplicate_min_size=10**9))
    assert report.integrity_not_verified > 0
    assert all(f.size <= 50 for f in by(report, Category.INTEGRITY))


def test_integrity_can_be_turned_off(formats):
    report = run_diagnosis(str(formats), options(check_integrity=False))
    assert by(report, Category.INTEGRITY) == [] and report.integrity_checked == 0


def test_check_file_returns_none_for_unsupported_format(tmp_path):
    path = write(tmp_path / "planilha.csv", b"a,b")
    assert integrity.check_file(str(path), 3) is None


def test_encrypted_zip_member_is_inconclusive(tmp_path):
    data = bytearray(zip_bytes(b"segredo"))
    # Liga o bit "criptografado" no cabeçalho local e no diretório central.
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        start = 0
        while (index := data.find(signature, start)) != -1:
            data[index + offset] |= 0x01
            start = index + 4
    path = write(tmp_path / "senha.zip", bytes(data))
    result = integrity.check_file(str(path), path.stat().st_size)
    assert not result.ok and result.evidence == Evidence.INCONCLUSIVE


# ---- cancelamento, progresso, caminhos e somente leitura ------------------------------------
def test_cancel_during_walk(tmp_path):
    for i in range(600):
        write(tmp_path / f"p{i % 20}" / f"f{i}.bin", b"x")
    calls = {"n": 0}

    def cancel_soon():
        calls["n"] += 1
        return calls["n"] > 2

    with pytest.raises(DiagnosisCancelled):
        run_diagnosis(str(tmp_path), options(), should_cancel=cancel_soon)


def test_cancel_during_hashing(tmp_path):
    content = os.urandom(3 * 1024 * 1024)
    write(tmp_path / "a.bin", content)
    write(tmp_path / "b.bin", content)
    phases = []

    def on_progress(p):
        phases.append(p.phase)

    def cancel_when_hashing():
        return PHASE_DUPLICATES in phases

    with pytest.raises(DiagnosisCancelled):
        run_diagnosis(str(tmp_path), options(check_integrity=False), on_progress, cancel_when_hashing)


def test_progress_reports_phases_in_order(formats):
    seen = []
    run_diagnosis(str(formats), options(), lambda p: seen.append(p.phase))
    order = [p for i, p in enumerate(seen) if i == 0 or seen[i - 1] != p]
    assert order[0] == PHASE_WALK and order[-1] == PHASE_INTEGRITY


def test_invalid_paths(tmp_path):
    with pytest.raises(InvalidScanPath):
        run_diagnosis(str(tmp_path / "nao_existe"), options())
    file_path = write(tmp_path / "arquivo.txt", b"x")
    with pytest.raises(InvalidScanPath):
        run_diagnosis(str(file_path), options())
    with pytest.raises(InvalidScanPath):
        run_diagnosis("", options())


def test_diagnosis_never_writes_or_modifies_files(formats, monkeypatch):
    content = os.urandom(5000)
    write(formats / "dup1.bin", content)
    write(formats / "dup2.bin", content)
    write(formats / "x.tmp", b"t")

    def snapshot():
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in formats.rglob("*") if p.is_file()}

    before = snapshot()
    modes = []
    real_open, real_io_open = builtins.open, io.open

    def spy(open_function):
        def wrapper(file, mode="r", *args, **kwargs):
            modes.append(mode)
            return open_function(file, mode, *args, **kwargs)
        return wrapper

    monkeypatch.setattr(builtins, "open", spy(real_open))
    monkeypatch.setattr(io, "open", spy(real_io_open))
    report = run_diagnosis(str(formats), options())
    monkeypatch.undo()
    assert report.findings
    assert modes and all(set(m) <= {"r", "b"} for m in modes), modes
    assert snapshot() == before
    assert sorted(p.name for p in formats.iterdir()) == sorted(p.name for p in before)


@pytest.mark.skipif(os.name != "nt", reason="nomes curtos 8.3 só existem no Windows")
def test_short_8dot3_temp_root_matches_long_scan_path(tmp_path):
    import ctypes

    temp = tmp_path / "Pasta Temporaria Longa"
    write(temp / "sobra.bin", b"x" * 100)
    buffer = ctypes.create_unicode_buffer(32768)
    ctypes.windll.kernel32.GetShortPathNameW(str(temp), buffer, len(buffer))
    short = buffer.value
    if not short or "~" not in short:
        pytest.skip("volume sem nomes curtos 8.3")
    report = run_diagnosis(str(tmp_path), options(temp_roots=(short,)))
    assert [(f.name, f.evidence) for f in by(report, Category.TEMPORARY)] == [("sobra.bin", Evidence.CONFIRMED)]


def test_macos_appledouble_files_are_not_checked_as_images(tmp_path):
    write(tmp_path / "__MACOSX" / "._foto.png", b"\x00\x05\x16\x07\x00\x02\x00\x00" * 8)
    report = run_diagnosis(str(tmp_path), options())
    assert by(report, Category.INTEGRITY) == [] and report.integrity_checked == 0


def test_cloud_only_files_are_never_read(tmp_path, monkeypatch):
    """OneDrive: abrir um arquivo só-na-nuvem faria o Windows baixá-lo."""
    from spacelens.core.diagnosis import engine

    content = os.urandom(4000)
    write(tmp_path / "nuvem_a.zip", content)
    write(tmp_path / "nuvem_b.zip", content)
    real_scandir = os.scandir

    class CloudEntry:
        def __init__(self, entry):
            self._entry = entry
            self.name, self.path = entry.name, entry.path

        def __getattr__(self, name):
            return getattr(self._entry, name)

        def stat(self, follow_symlinks=True):
            st = self._entry.stat(follow_symlinks=follow_symlinks)
            if self.name.startswith("nuvem"):
                class Fake:
                    def __getattr__(_, attr):
                        return getattr(st, attr)
                    st_file_attributes = getattr(st, "st_file_attributes", 0) | 0x400000
                return Fake()
            return st

    class Wrapper:
        def __init__(self, path):
            self._it = real_scandir(path)

        def __enter__(self):
            return self

        def __iter__(self):
            return self

        def __next__(self):
            return CloudEntry(next(self._it))

        def __exit__(self, *exc):
            self._it.close()

    monkeypatch.setattr(engine.os, "scandir", Wrapper)
    opened = []
    real_open = builtins.open
    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: (opened.append(str(f)), real_open(f, *a, **k))[1])
    report = run_diagnosis(str(tmp_path), options())
    monkeypatch.undo()
    assert report.skipped_cloud == 2
    assert by(report, Category.DUPLICATE) == [] and report.integrity_checked == 0
    assert not any("nuvem" in p for p in opened)
