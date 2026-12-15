"""Arquivos duplicados, confirmados pelo CONTEÚDO — em etapas, para ler o mínimo.

1. Tamanho: só arquivos de tamanho igual podem ser iguais (não lê nada).
2. Mesmo arquivo físico: dois caminhos para o mesmo arquivo (hardlink) não
   são cópias — apagar um não libera espaço. São descartados.
3. Hash parcial (primeiros e últimos 64 KB): separa rápido a maioria dos
   falsos candidatos sem ler arquivos inteiros.
4. SHA-256 do conteúdo inteiro: só para quem passou pela etapa 3.
   Conteúdos com o mesmo SHA-256 são considerados idênticos (colisão é
   praticamente impossível).

Nome igual NÃO importa. Hashes ficam num cache (caminho, tamanho, data de
modificação): rodar de novo não lê outra vez arquivos que não mudaram.
Se um arquivo muda durante a verificação, ele sai do grupo e vira
INCONCLUSIVO. Somente leitura: arquivos abertos apenas em modo "rb".
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from typing import Callable

PARTIAL = 64 * 1024
CHUNK = 1024 * 1024


class HashCancelled(Exception):
    pass


@dataclass
class HashCache:
    """Hashes já calculados, válidos enquanto tamanho e data não mudarem."""

    partial: dict[tuple[str, int, int], str] = field(default_factory=dict)
    full: dict[tuple[str, int, int], str] = field(default_factory=dict)
    hits: int = 0

    def clear(self) -> None:
        self.partial.clear()
        self.full.clear()
        self.hits = 0


@dataclass(frozen=True)
class Candidate:
    path: str          # caminho de exibição
    internal: str      # caminho usado para abrir (aceita mais de 260 caracteres no Windows)
    size: int
    mtime_ns: int


@dataclass
class DuplicateResult:
    groups: list[list[Candidate]] = field(default_factory=list)
    digests: list[str] = field(default_factory=list)
    unstable: list[tuple[Candidate, str]] = field(default_factory=list)   # (arquivo, motivo)
    hashed_files: int = 0
    hashed_bytes: int = 0


class _Changed(Exception):
    pass


def _stat_key(c: Candidate) -> tuple[str, int, int]:
    return (c.path, c.size, c.mtime_ns)


def _verify_unchanged(c: Candidate) -> os.stat_result:
    st = os.stat(c.internal)
    if st.st_size != c.size or st.st_mtime_ns != c.mtime_ns:
        raise _Changed()
    return st


def _partial_hash(c: Candidate) -> str:
    digest = hashlib.blake2b(digest_size=16)
    with open(c.internal, "rb") as f:
        digest.update(f.read(PARTIAL))
        if c.size > 2 * PARTIAL:
            f.seek(c.size - PARTIAL)
            digest.update(f.read(PARTIAL))
        elif c.size > PARTIAL:
            digest.update(f.read())
    return digest.hexdigest()


def _full_hash(c: Candidate, should_cancel, on_bytes) -> str:
    digest = hashlib.sha256()
    read = 0
    with open(c.internal, "rb") as f:
        while True:
            if should_cancel():
                raise HashCancelled()
            block = f.read(CHUNK)
            if not block:
                break
            digest.update(block)
            read += len(block)
            on_bytes(len(block))
    if read != c.size:
        raise _Changed()
    return digest.hexdigest()


def _reason(error: OSError) -> str:
    if isinstance(error, PermissionError):
        return "Sem permissão de leitura"
    if isinstance(error, FileNotFoundError):
        return "O arquivo sumiu durante a verificação"
    return error.strerror or str(error)


def find_duplicates(
    candidates: dict[int, list[Candidate]],
    cache: HashCache | None = None,
    should_cancel: Callable[[], bool] = lambda: False,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> DuplicateResult:
    """`candidates`: {tamanho: [arquivos com esse tamanho]}. Grupos de 1 são ignorados."""
    cache = cache if cache is not None else HashCache()
    result = DuplicateResult()
    groups = [files for files in candidates.values() if len(files) > 1]
    position = 0

    def progress(path: str) -> None:
        if on_progress:
            on_progress(position, len(groups), path)

    def add_bytes(n: int) -> None:
        pass

    for position, files in enumerate(groups):
        if should_cancel():
            raise HashCancelled()
        progress(files[0].path)
        # Etapa 2: o mesmo arquivo físico aparece uma vez só.
        physical: dict[tuple[int, int], Candidate] = {}
        unique: list[Candidate] = []
        for c in files:
            try:
                st = _verify_unchanged(c)
            except _Changed:
                result.unstable.append((c, "Mudou depois de listado; verifique de novo"))
                continue
            except OSError as error:
                result.unstable.append((c, _reason(error)))
                continue
            key = (st.st_dev, st.st_ino)
            if st.st_ino and key in physical:
                continue
            physical[key] = c
            unique.append(c)
        if len(unique) < 2:
            continue

        # Etapa 3: hash parcial.
        by_partial: dict[str, list[Candidate]] = {}
        for c in unique:
            if should_cancel():
                raise HashCancelled()
            k = _stat_key(c)
            try:
                if k in cache.partial:
                    cache.hits += 1
                    value = cache.partial[k]
                else:
                    value = _partial_hash(c)
                    cache.partial[k] = value
            except OSError as error:
                result.unstable.append((c, _reason(error)))
                continue
            by_partial.setdefault(value, []).append(c)

        # Etapa 4: SHA-256 completo, só para quem ainda empata.
        for same in by_partial.values():
            if len(same) < 2:
                continue
            by_full: dict[str, list[Candidate]] = {}
            for c in same:
                progress(c.path)
                k = _stat_key(c)
                try:
                    if k in cache.full:
                        cache.hits += 1
                        value = cache.full[k]
                        add_bytes(c.size)
                    else:
                        value = _full_hash(c, should_cancel, add_bytes)
                        _verify_unchanged(c)      # mudou enquanto era lido?
                        cache.full[k] = value
                        result.hashed_files += 1
                        result.hashed_bytes += c.size
                except _Changed:
                    result.unstable.append((c, "Mudou durante a verificação; verifique de novo"))
                    continue
                except OSError as error:
                    result.unstable.append((c, _reason(error)))
                    continue
                by_full.setdefault(value, []).append(c)
            for digest, members in by_full.items():
                if len(members) > 1:
                    result.groups.append(sorted(members, key=lambda m: m.path.lower()))
                    result.digests.append(digest)
    position = len(groups)
    progress("")
    return result
