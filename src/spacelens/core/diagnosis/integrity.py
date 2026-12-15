"""Verificações de integridade — SÓ para formatos com verificação confiável.

Não existe teste universal de "arquivo corrompido". Por isso:
- ZIP (e DOCX, XLSX, PPTX, ODT, EPUB, JAR, APK, que são ZIP por dentro) e
  GZIP têm somas de verificação (CRC-32) de todo o conteúdo: uma falha é
  evidência CONFIRMADA.
- PNG tem CRC em cada bloco: falha ou fim abrupto também é CONFIRMADO.
- JPEG e PDF não têm soma de verificação geral; só conferimos início e fim.
  A falta do marcador de fim indica arquivo incompleto, mas é SUSPEITA.
- Arquivo inteiro zerado (todos os bytes 0) num desses formatos é CONFIRMADO.
- Arquivo protegido por senha, compressão não suportada ou erro de leitura
  → INCONCLUSIVO. Qualquer outro formato não é verificado (e não aparece
  como corrompido).

Somente leitura: os arquivos são abertos apenas em modo "rb".
"""

from __future__ import annotations

import gzip
import os
import struct
import zipfile
import zlib
from dataclasses import dataclass
from typing import Callable

from spacelens.core.diagnosis.models import Evidence

CHUNK = 1024 * 1024

ZIP_EXTS = {".zip", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".epub", ".jar", ".apk", ".xpi", ".nupkg"}
GZIP_EXTS = {".gz", ".tgz"}
PNG_EXTS = {".png"}
JPEG_EXTS = {".jpg", ".jpeg", ".jfif"}
PDF_EXTS = {".pdf"}
SUPPORTED_EXTS = ZIP_EXTS | GZIP_EXTS | PNG_EXTS | JPEG_EXTS | PDF_EXTS

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SIGNATURES = {
    b"\x89PNG": "PNG", b"GIF8": "GIF", b"PK\x03\x04": "ZIP", b"%PDF": "PDF", b"RIFF": "RIFF/WebP",
    b"\xff\xd8\xff": "JPEG", b"BM": "BMP",
}


@dataclass(frozen=True)
class IntegrityResult:
    ok: bool
    evidence: Evidence | None = None   # None quando ok
    reason: str = ""


OK = IntegrityResult(True)


class _Cancelled(Exception):
    pass


def is_supported(name: str) -> bool:
    # "._nome.png" são metadados AppleDouble do macOS (pastas __MACOSX), não imagens.
    if name.startswith("._"):
        return False
    return os.path.splitext(name)[1].lower() in SUPPORTED_EXTS


def _all_zero(path: str, size: int, should_cancel) -> bool:
    if size == 0:
        return False
    with open(path, "rb") as f:
        while True:
            if should_cancel():
                raise _Cancelled()
            block = f.read(CHUNK)
            if not block:
                return True
            if block.count(0) != len(block):
                return False


def _check_zip(path: str, should_cancel) -> IntegrityResult:
    try:
        with zipfile.ZipFile(path, "r") as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if info.flag_bits & 0x1:
                    return IntegrityResult(False, Evidence.INCONCLUSIVE,
                                           "Conteúdo protegido por senha: não dá para verificar sem abri-lo")
                # Ler cada membro até o fim faz o zipfile conferir o CRC-32.
                with archive.open(info, "r") as member:
                    while member.read(CHUNK):
                        if should_cancel():
                            raise _Cancelled()
    except zipfile.BadZipFile as error:
        text = str(error)
        if "CRC" in text:
            return IntegrityResult(False, Evidence.CONFIRMED, f"Falha na soma de verificação (CRC-32): {text}")
        return IntegrityResult(False, Evidence.CONFIRMED, f"Estrutura ZIP inválida: {text}")
    except NotImplementedError as error:
        return IntegrityResult(False, Evidence.INCONCLUSIVE, f"Método de compressão não suportado: {error}")
    except (RuntimeError, EOFError, zlib.error, struct.error) as error:
        return IntegrityResult(False, Evidence.CONFIRMED, f"Conteúdo ZIP danificado: {error}")
    return OK


def _check_gzip(path: str, should_cancel) -> IntegrityResult:
    try:
        with gzip.open(path, "rb") as stream:
            while stream.read(CHUNK):
                if should_cancel():
                    raise _Cancelled()
    except (gzip.BadGzipFile, EOFError, zlib.error) as error:
        return IntegrityResult(False, Evidence.CONFIRMED, f"GZIP danificado ou incompleto: {error}")
    return OK


def _check_png(path: str, size: int, should_cancel) -> IntegrityResult:
    with open(path, "rb") as f:
        if f.read(8) != _PNG_SIGNATURE:
            return _wrong_signature(path, "PNG")
        first = True
        while True:
            if should_cancel():
                raise _Cancelled()
            header = f.read(8)
            if not header:
                return IntegrityResult(False, Evidence.CONFIRMED, "Arquivo termina antes do bloco final (IEND)")
            if len(header) < 8:
                return IntegrityResult(False, Evidence.CONFIRMED, "Arquivo truncado no meio de um bloco")
            length, kind = struct.unpack(">I4s", header)
            if first and kind != b"IHDR":
                return IntegrityResult(False, Evidence.CONFIRMED, "O primeiro bloco não é IHDR")
            first = False
            if length > size:
                return IntegrityResult(False, Evidence.CONFIRMED, "Tamanho de bloco impossível (dados danificados)")
            crc = zlib.crc32(kind)
            remaining = length
            while remaining:
                block = f.read(min(CHUNK, remaining))
                if not block:
                    return IntegrityResult(False, Evidence.CONFIRMED,
                                           f"Arquivo truncado dentro do bloco {kind.decode('latin-1')}")
                crc = zlib.crc32(block, crc)
                remaining -= len(block)
            stored = f.read(4)
            if len(stored) < 4:
                return IntegrityResult(False, Evidence.CONFIRMED, "Arquivo truncado (falta o CRC do último bloco)")
            if struct.unpack(">I", stored)[0] != crc & 0xFFFFFFFF:
                return IntegrityResult(False, Evidence.CONFIRMED,
                                       f"Falha na soma de verificação (CRC) do bloco {kind.decode('latin-1')}")
            if kind == b"IEND":
                return OK


def _wrong_signature(path: str, expected: str) -> IntegrityResult:
    with open(path, "rb") as f:
        head = f.read(8)
    for signature, kind in _SIGNATURES.items():
        if head.startswith(signature) and kind != expected:
            return IntegrityResult(False, Evidence.INCONCLUSIVE,
                                   f"O conteúdo é {kind}, não {expected}: extensão trocada, não necessariamente danificado")
    return IntegrityResult(False, Evidence.SUSPECTED, f"Não começa com a assinatura de um arquivo {expected}")


def _check_jpeg(path: str, size: int) -> IntegrityResult:
    with open(path, "rb") as f:
        head = f.read(3)
        if head != b"\xff\xd8\xff":
            return _wrong_signature(path, "JPEG")
        f.seek(max(0, size - 64 * 1024))
        tail = f.read()
    if b"\xff\xd9" not in tail:
        return IntegrityResult(False, Evidence.SUSPECTED,
                               "Sem o marcador de fim do JPEG (FFD9): provavelmente incompleto")
    return OK


def _check_pdf(path: str, size: int) -> IntegrityResult:
    with open(path, "rb") as f:
        head = f.read(1024)
        if b"%PDF-" not in head:
            return _wrong_signature(path, "PDF")
        f.seek(max(0, size - 2048))
        tail = f.read()
    if b"%%EOF" not in tail:
        return IntegrityResult(False, Evidence.SUSPECTED,
                               "Sem o marcador de fim do PDF (%%EOF): provavelmente incompleto")
    return OK


def check_file(path: str, size: int, should_cancel: Callable[[], bool] = lambda: False) -> IntegrityResult | None:
    """Verifica `path`. Devolve None se o formato não tem verificação suportada.

    Lança `_Cancelled` (interno) se `should_cancel()` virar True no meio.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED_EXTS:
        return None
    try:
        if size == 0:
            return IntegrityResult(False, Evidence.CONFIRMED, "Arquivo vazio (0 bytes)")
        if _all_zero(path, size, should_cancel):
            return IntegrityResult(False, Evidence.CONFIRMED, "Todo o conteúdo é zerado (bytes 0)")
        if ext in ZIP_EXTS:
            return _check_zip(path, should_cancel)
        if ext in GZIP_EXTS:
            return _check_gzip(path, should_cancel)
        if ext in PNG_EXTS:
            return _check_png(path, size, should_cancel)
        if ext in JPEG_EXTS:
            return _check_jpeg(path, size)
        return _check_pdf(path, size)
    except _Cancelled:
        raise
    except OSError as error:
        return IntegrityResult(False, Evidence.INCONCLUSIVE, f"Não foi possível ler: {error.strerror or error}")


Cancelled = _Cancelled
