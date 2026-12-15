"""Motor do diagnóstico: uma única passada pelas pastas + verificações sob demanda.

Fases:
1. Percorrer (só `scandir` e `stat`, como o scanner): cada arquivo passa
   pelas regras de local e nome e é anotado só onde importa — maiores,
   antigos, candidatos a duplicado (agrupados por tamanho) e candidatos à
   verificação de integridade. Nada de guardar a lista de todos os arquivos.
2. Duplicados: hash parcial e SHA-256 só dos candidatos que empatam.
3. Integridade: só formatos com verificação confiável, dentro de limites
   de leitura (o que passar do limite é contado como "não verificado").

O SpaceLens continua SOMENTE LEITURA: este módulo não apaga, move,
renomeia nem altera nada — e os achados são informação, não ordens.
"""

from __future__ import annotations

import heapq
import os
import stat
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from spacelens.core.diagnosis import integrity, rules
from spacelens.core.diagnosis.duplicates import Candidate, HashCache, HashCancelled, find_duplicates
from spacelens.core.diagnosis.models import Category, DiagnosisReport, DuplicateGroup, Evidence, Finding
from spacelens.core.formatting import format_bytes
from spacelens.core.scanner import InvalidScanPath, _is_hidden, _is_link, _to_display, _to_internal

MB = 1024 * 1024
GB = 1024 * MB
CHECK_EVERY = 256
PROGRESS_INTERVAL = 0.1

PHASE_WALK = "Percorrendo pastas"
# FILE_ATTRIBUTE_OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
CLOUD_ATTRIBUTES = 0x1000 | 0x40000 | 0x400000

PHASE_DUPLICATES = "Comparando possíveis duplicados"
PHASE_INTEGRITY = "Verificando integridade"


class DiagnosisCancelled(Exception):
    """O diagnóstico foi interrompido a pedido do usuário."""


@dataclass(frozen=True)
class DiagnosisOptions:
    include_hidden: bool = False
    large_min_size: int = 100 * MB
    large_limit: int = 200
    old_days: int = 730
    old_min_size: int = 10 * MB
    old_limit: int = 500
    duplicate_min_size: int = 1 * MB
    check_integrity: bool = True
    integrity_max_file: int = 256 * MB
    integrity_budget: int = 2 * GB
    temp_file_limit: int = 2000
    protected_roots: tuple[str, ...] | None = None   # None = pastas do sistema
    temp_roots: tuple[str, ...] | None = None        # None = pastas Temp do sistema
    now: float | None = None                         # "agora" (testes)


@dataclass(frozen=True)
class DiagnosisProgress:
    phase: str
    current_path: str
    files: int
    bytes_found: int
    step: int = 0
    steps: int = 0


@dataclass
class _Ctx:
    """Classificação de uma pasta, herdada pelo que está dentro dela."""

    protected: bool = False
    temp_root: str | None = None     # pasta Temp que contém este caminho
    temp_base: bool = False          # filhos desta pasta viram itens agregados
    temp_key: str | None = None      # item agregado ao qual este caminho pertence
    cache_key: str | None = None
    cache: rules.CacheMatch | None = None


@dataclass
class _Aggregate:
    size: int = 0
    count: int = 0
    is_dir: bool = True
    label: str = ""
    evidence: Evidence = Evidence.CONFIRMED
    root: str = ""


@dataclass
class _State:
    options: DiagnosisOptions
    on_progress: Callable[[DiagnosisProgress], None] | None
    should_cancel: Callable[[], bool]
    protected: list[str]
    temp_roots: list[str]
    report: DiagnosisReport
    cutoff: float
    large: list = field(default_factory=list)      # heap (tamanho, ordem, caminho, protegido)
    old: list = field(default_factory=list)        # heap (tamanho, ordem, caminho, mtime)
    temp_files: list[Finding] = field(default_factory=list)
    temps: dict[str, _Aggregate] = field(default_factory=dict)
    caches: dict[str, _Aggregate] = field(default_factory=dict)
    by_size: dict[int, list[Candidate]] = field(default_factory=dict)
    integrity: list[tuple[str, str, int]] = field(default_factory=list)   # (exibição, interno, tamanho)
    integrity_bytes: int = 0
    order: int = 0
    since_check: int = 0
    last_progress: float = 0.0
    last_phase: str = ""

    def checkpoint(self, current: str, force: bool = False, phase: str = PHASE_WALK, step: int = 0, steps: int = 0) -> None:
        if self.should_cancel():
            raise DiagnosisCancelled()
        now = time.monotonic()
        changed = phase != self.last_phase
        if self.on_progress and (force or changed or now - self.last_progress >= PROGRESS_INTERVAL):
            self.last_progress = now
            self.last_phase = phase
            self.on_progress(DiagnosisProgress(phase, current, self.report.files_examined,
                                               self.report.bytes_examined, step, steps))


def _push(heap: list, limit: int, item: tuple) -> None:
    if len(heap) < limit:
        heapq.heappush(heap, item)
    elif item[0] > heap[0][0]:
        heapq.heapreplace(heap, item)


def _child_ctx(state: _State, parent: _Ctx, display: str, scan_root_norm: str) -> _Ctx:
    normalized = rules.norm(display)
    ctx = _Ctx(protected=parent.protected, temp_root=parent.temp_root, temp_key=parent.temp_key,
               cache_key=parent.cache_key, cache=parent.cache)
    if parent.temp_base and ctx.temp_key is None:
        ctx.temp_key = display
    if ctx.temp_root is None:
        for root in state.temp_roots:
            if rules.is_within(normalized, root):
                ctx.temp_root = root
                ctx.protected = False       # a pasta Temp do Windows é exceção à proteção
                if normalized == root:
                    ctx.temp_base = True
                break
    if ctx.temp_root is None and not ctx.protected:
        ctx.protected = any(rules.is_within(normalized, r) for r in state.protected)
    if ctx.cache_key is None and ctx.temp_key is None and not ctx.protected:
        parts = tuple(p for p in normalized.lower().replace("\\", "/").split("/") if p)
        match = rules.match_cache_dir(parts)
        if match is not None:
            ctx.cache_key, ctx.cache = display, match
    return ctx


def _root_ctx(state: _State, display_root: str) -> _Ctx:
    normalized = rules.norm(display_root)
    ctx = _child_ctx(state, _Ctx(), display_root, normalized)
    if ctx.temp_root is not None and not ctx.temp_base:
        # A pasta escolhida já está dentro de uma pasta Temp: os itens dela são agregados.
        ctx.temp_base = True
    return ctx


def _visit_file(state: _State, ctx: _Ctx, entry: os.DirEntry, st: os.stat_result) -> None:
    o = state.options
    report = state.report
    size = st.st_size
    display = _to_display(entry.path)
    report.files_examined += 1
    report.bytes_examined += size
    state.order += 1

    if size >= o.large_min_size:
        protected = ctx.protected or entry.name.lower() in rules.SYSTEM_FILE_NAMES
        _push(state.large, o.large_limit, (size, state.order, display, protected, st.st_mtime))

    temp_key = ctx.temp_key or (display if ctx.temp_base else None)
    if temp_key is not None:
        agg = state.temps.setdefault(temp_key, _Aggregate(is_dir=temp_key != display, root=ctx.temp_root or ""))
        agg.size += size
        agg.count += 1
        return
    if ctx.cache_key is not None:
        agg = state.caches.setdefault(ctx.cache_key, _Aggregate(label=ctx.cache.label, evidence=ctx.cache.evidence))
        agg.size += size
        agg.count += 1
        return
    if ctx.protected:
        return

    # Arquivo só na nuvem (OneDrive e afins): ler o conteúdo faria o Windows
    # baixá-lo. Nada de hash ou verificação de integridade nesses.
    cloud_only = bool(getattr(st, "st_file_attributes", 0) & CLOUD_ATTRIBUTES)
    if cloud_only:
        report.skipped_cloud += 1

    match = rules.match_temp_file(entry.name)
    if match is not None and len(state.temp_files) < o.temp_file_limit:
        reason, evidence = match
        state.temp_files.append(Finding(display, entry.name, size, Category.TEMPORARY, evidence, reason,
                                        modified=st.st_mtime))
    if size >= o.old_min_size and st.st_mtime < state.cutoff:
        _push(state.old, o.old_limit, (size, state.order, display, st.st_mtime))
    if cloud_only:
        return
    if size >= o.duplicate_min_size and size > 0:
        state.by_size.setdefault(size, []).append(Candidate(display, entry.path, size, st.st_mtime_ns))
    if o.check_integrity and integrity.is_supported(entry.name):
        if size <= o.integrity_max_file and state.integrity_bytes + size <= o.integrity_budget:
            state.integrity.append((display, entry.path, size))
            state.integrity_bytes += size
        else:
            report.integrity_not_verified += 1


def _walk(state: _State, display_root: str) -> None:
    report = state.report
    internal_root = _to_internal(display_root)
    stack: list[tuple[str, _Ctx]] = [(internal_root, _root_ctx(state, display_root))]
    scan_root_norm = rules.norm(display_root)
    root_dev = os.stat(internal_root).st_dev
    state.checkpoint(display_root, force=True)
    while stack:
        folder, ctx = stack.pop()
        try:
            iterator = os.scandir(folder)
        except OSError:
            report.read_errors += 1
            continue
        with iterator:
            while True:
                try:
                    entry = next(iterator)
                except StopIteration:
                    break
                except OSError:
                    report.read_errors += 1
                    break
                state.since_check += 1
                if state.since_check >= CHECK_EVERY:
                    state.since_check = 0
                    state.checkpoint(_to_display(folder))
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    report.read_errors += 1
                    continue
                if _is_link(entry, st):
                    report.skipped_links += 1
                    continue
                if not state.options.include_hidden and _is_hidden(entry.name, st):
                    report.skipped_hidden += 1
                    continue
                if stat.S_ISDIR(st.st_mode):
                    if os.name != "nt" and st.st_dev != root_dev:
                        report.skipped_links += 1
                        continue
                    report.folders_examined += 1
                    child_ctx = _child_ctx(state, ctx, _to_display(entry.path), scan_root_norm)
                    if ctx.temp_base and child_ctx.temp_key is None:
                        child_ctx.temp_key = _to_display(entry.path)
                    stack.append((entry.path, child_ctx))
                elif stat.S_ISREG(st.st_mode):
                    _visit_file(state, ctx, entry, st)
    state.checkpoint(display_root, force=True)


def _date(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%d/%m/%Y")
    except (OverflowError, OSError, ValueError):
        return "data desconhecida"


def _years(seconds: float) -> str:
    years = seconds / (365.25 * 86400)
    whole = int(years)
    return f"{whole} ano" + ("s" if whole != 1 else "") if whole >= 1 else f"{round(years * 12)} meses"


def _collect(state: _State, now: float) -> list[Finding]:
    findings: list[Finding] = []
    windows_temp = None
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot") or os.environ.get("windir")
        windows_temp = rules.norm(os.path.join(system_root, "Temp")) if system_root else None

    for size, _, path, protected, mtime in sorted(state.large, key=lambda i: (-i[0], i[1])):
        if protected:
            reason = "Faz parte do Windows ou de um programa instalado: não remova manualmente"
        else:
            reason = f"Ocupa {format_bytes(size)}. Grande não quer dizer desnecessário: confira antes de decidir"
        findings.append(Finding(path, os.path.basename(path), size, Category.LARGE, Evidence.CONFIRMED, reason,
                                modified=mtime))

    for key, agg in sorted(state.temps.items(), key=lambda kv: -kv[1].size):
        files = f"{agg.count} arquivo" + ("s" if agg.count != 1 else "")
        reason = f"Dentro de uma pasta temporária do sistema ({files}). Programas abertos podem estar usando parte deles"
        if windows_temp and agg.root == windows_temp:
            reason += ". Para esta pasta, prefira a Limpeza de Disco do Windows"
        findings.append(Finding(key, os.path.basename(key.rstrip("\\/")) or key, agg.size, Category.TEMPORARY,
                                Evidence.CONFIRMED, reason, recoverable=agg.size, is_dir=agg.is_dir,
                                file_count=agg.count))
    findings.extend(sorted(state.temp_files, key=lambda f: -f.size))

    for key, agg in sorted(state.caches.items(), key=lambda kv: -kv[1].size):
        files = f"{agg.count} arquivo" + ("s" if agg.count != 1 else "")
        reason = f"{agg.label} ({files}). Feche o programa antes de qualquer ação"
        confirmed = agg.evidence == Evidence.CONFIRMED
        findings.append(Finding(key, os.path.basename(key.rstrip("\\/")), agg.size, Category.CACHE, agg.evidence,
                                reason, recoverable=agg.size if confirmed else 0, is_dir=True, file_count=agg.count))

    for size, _, path, mtime in sorted(state.old, key=lambda i: (-i[0], i[1])):
        reason = (f"Sem modificação desde {_date(mtime)} (há {_years(now - mtime)}). "
                  "Antigo não quer dizer inútil: pode ser um arquivo guardado de propósito")
        findings.append(Finding(path, os.path.basename(path), size, Category.OLD, Evidence.CONFIRMED, reason,
                                modified=mtime))
    return findings


def run_diagnosis(
    path: str,
    options: DiagnosisOptions | None = None,
    on_progress: Callable[[DiagnosisProgress], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    hash_cache: HashCache | None = None,
) -> DiagnosisReport:
    """Diagnostica `path` e devolve o relatório. Lança `DiagnosisCancelled` ou `InvalidScanPath`."""
    options = options or DiagnosisOptions()
    should_cancel = should_cancel or (lambda: False)
    if not path or not str(path).strip():
        raise InvalidScanPath("Nenhum caminho foi informado.")
    display_root = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isdir(display_root):
        raise InvalidScanPath(f"O caminho não existe ou não é uma pasta: {display_root}")

    started = time.monotonic()
    now = options.now if options.now is not None else time.time()
    protected = [rules.norm(p) for p in (options.protected_roots if options.protected_roots is not None
                                          else rules.default_protected_roots())]
    temp_roots = [rules.norm(p) for p in (options.temp_roots if options.temp_roots is not None
                                           else rules.default_temp_roots())]
    report = DiagnosisReport(root=display_root)
    state = _State(options, on_progress, should_cancel, protected, temp_roots, report,
                   cutoff=now - options.old_days * 86400)
    try:
        _walk(state, display_root)
    except OSError as error:
        raise InvalidScanPath(f"Não foi possível acessar {display_root}: {error.strerror or error}") from error
    findings = _collect(state, now)

    # ---- duplicados -------------------------------------------------------------
    def dup_progress(step: int, steps: int, current: str) -> None:
        state.checkpoint(current, phase=PHASE_DUPLICATES, step=step, steps=steps)

    hits_before = hash_cache.hits if hash_cache is not None else 0
    try:
        duplicates = find_duplicates(state.by_size, hash_cache, should_cancel, dup_progress)
    except HashCancelled:
        raise DiagnosisCancelled() from None
    state.by_size.clear()   # não guarda candidatos depois de usar
    report.hashed_files = duplicates.hashed_files
    report.hash_cache_hits = hash_cache.hits - hits_before if hash_cache is not None else 0
    for gid, (members, digest) in enumerate(zip(duplicates.groups, duplicates.digests), 1):
        size = members[0].size
        report.duplicate_groups.append(DuplicateGroup(gid, size, digest, [m.path for m in members]))
        others = len(members) - 1
        for index, member in enumerate(members):
            reason = (f"Conteúdo idêntico (SHA-256) a {others} outro" + ("s" if others > 1 else "") +
                      f" arquivo{'s' if others > 1 else ''} do grupo {gid}. Mantenha ao menos uma cópia")
            findings.append(Finding(member.path, os.path.basename(member.path), size, Category.DUPLICATE,
                                    Evidence.CONFIRMED, reason, recoverable=size if index else 0, group=gid,
                                    modified=member.mtime_ns / 1e9))
    for candidate, why in duplicates.unstable:
        report.read_errors += 1
        findings.append(Finding(candidate.path, os.path.basename(candidate.path), candidate.size,
                                Category.DUPLICATE, Evidence.INCONCLUSIVE,
                                f"Não foi possível comparar: {why}"))

    # ---- integridade --------------------------------------------------------------
    total = len(state.integrity)
    for step, (display, internal, size) in enumerate(state.integrity):
        state.checkpoint(display, phase=PHASE_INTEGRITY, step=step, steps=total)
        try:
            result = integrity.check_file(internal, size, should_cancel)
        except integrity.Cancelled:
            raise DiagnosisCancelled() from None
        report.integrity_checked += 1
        if result is None or result.ok:
            report.integrity_ok += 1
            continue
        if result.evidence == Evidence.INCONCLUSIVE and result.reason.startswith("Não foi possível ler"):
            report.read_errors += 1
        findings.append(Finding(display, os.path.basename(display), size, Category.INTEGRITY,
                                result.evidence, result.reason))
    state.integrity.clear()

    report.findings = findings
    report.duration = time.monotonic() - started
    state.checkpoint(display_root, force=True, phase=PHASE_INTEGRITY, step=total, steps=total)
    return report
