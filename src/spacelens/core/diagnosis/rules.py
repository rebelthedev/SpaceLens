"""Regras de classificação por LOCAL e por NOME (sem ler conteúdo).

Princípios:
- Pastas do Windows e de programas são PROTEGIDAS: nada dentro delas é
  chamado de temporário, cache ou antigo. (Uma exceção documentada: a
  pasta Temp do próprio Windows, feita para arquivos temporários.)
- Uma extensão sozinha nunca torna um arquivo pessoal "lixo": nomes e
  extensões geram no máximo uma SUSPEITA, com o motivo explicado.
- Caches só são identificados em locais conhecidos de programas
  conhecidos (CONFIRMADO) ou por nome típico dentro de AppData (SUSPEITA).
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass

from spacelens.core.diagnosis.models import Evidence

_IS_WINDOWS = os.name == "nt"


def long_path(path: str) -> str:
    """No Windows, troca nomes curtos 8.3 (``JOOPED~1``) pelo nome longo.

    O %TEMP% costuma vir no formato curto, enquanto a varredura enxerga o
    nome longo; sem isso as duas formas nunca seriam reconhecidas como a
    mesma pasta. Caminhos inexistentes voltam como vieram.
    """
    if not _IS_WINDOWS or "~" not in path:
        return path
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetLongPathNameW(str(path), buffer, len(buffer))
        return buffer.value if 0 < length < len(buffer) else path
    except (OSError, AttributeError, ValueError):
        return path


def norm(path: str) -> str:
    """Forma comparável de um caminho (nome longo, maiúsculas/minúsculas e barras)."""
    return os.path.normcase(os.path.normpath(long_path(path)))


def is_within(path: str, root: str) -> bool:
    """`path` é `root` ou está dentro dele (ambos já normalizados)."""
    if path == root:
        return True
    return path.startswith(root.rstrip("\\/") + os.sep)


# ---- locais do sistema -------------------------------------------------------------
def default_protected_roots() -> list[str]:
    if _IS_WINDOWS:
        env = os.environ
        roots = [
            env.get("SystemRoot") or env.get("windir") or r"C:\Windows",
            env.get("ProgramFiles") or r"C:\Program Files",
            env.get("ProgramFiles(x86)") or r"C:\Program Files (x86)",
            env.get("ProgramW6432") or "",
            env.get("ProgramData") or r"C:\ProgramData",
            os.path.join(env.get("SystemDrive", "C:") + "\\", "$Recycle.Bin"),
            os.path.join(env.get("SystemDrive", "C:") + "\\", "System Volume Information"),
            os.path.join(env.get("SystemDrive", "C:") + "\\", "Recovery"),
        ]
    else:
        roots = ["/bin", "/boot", "/etc", "/lib", "/lib64", "/opt", "/sbin", "/snap", "/usr", "/var/lib", "/proc", "/sys"]
    return sorted({norm(r) for r in roots if r})


def default_temp_roots() -> list[str]:
    roots = {tempfile.gettempdir()}
    if _IS_WINDOWS:
        for key in ("TEMP", "TMP"):
            if os.environ.get(key):
                roots.add(os.environ[key])
        system_root = os.environ.get("SystemRoot") or os.environ.get("windir")
        if system_root:
            roots.add(os.path.join(system_root, "Temp"))
    else:
        roots.update({"/tmp", "/var/tmp"})
    return sorted({norm(r) for r in roots if r})


# Arquivos do sistema que aparecem como "grandes" mas são indispensáveis.
SYSTEM_FILE_NAMES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log.tmp"}


# ---- caches conhecidos ----------------------------------------------------------------
@dataclass(frozen=True)
class CacheMatch:
    label: str          # ex.: "Cache do Google Chrome"
    evidence: Evidence


_CHROMIUM_CACHE_DIRS = {"cache", "code cache", "gpucache", "grshadercache", "shadercache", "dawncache",
                        "dawngraphitecache", "dawnwebgpucache"}
_CHROMIUM_VENDORS = [
    (("google", "chrome"), "Google Chrome"),
    (("microsoft", "edge"), "Microsoft Edge"),
    (("bravesoftware", "brave-browser"), "Brave"),
    (("opera software",), "Opera"),
    (("vivaldi",), "Vivaldi"),
]


def match_cache_dir(parts: tuple[str, ...]) -> CacheMatch | None:
    """Recebe os componentes (minúsculos) do caminho de uma PASTA e diz se ela é um cache.

    Só a pasta que É o cache combina (não as subpastas), para o achado ser
    agregado nela.
    """
    if not parts:
        return None
    name = parts[-1]
    parents = parts[:-1]
    if name == "__pycache__":
        return CacheMatch("Cache de bytecode do Python (recriado automaticamente)", Evidence.CONFIRMED)
    # Navegadores baseados em Chromium: ...\User Data\<perfil>\Cache
    if name in _CHROMIUM_CACHE_DIRS and "user data" in parents:
        for keys, vendor in _CHROMIUM_VENDORS:
            if all(k in parents for k in keys):
                return CacheMatch(f"Cache do {vendor} (o navegador recria quando precisa)", Evidence.CONFIRMED)
        return CacheMatch("Cache de navegador baseado em Chromium", Evidence.CONFIRMED)
    # Firefox: ...\Mozilla\Firefox\Profiles\<perfil>\cache2
    if name == "cache2" and "firefox" in parents and "profiles" in parents:
        return CacheMatch("Cache do Firefox (o navegador recria quando precisa)", Evidence.CONFIRMED)
    if name == "inetcache" and parents[-2:] == ("microsoft", "windows"):
        return CacheMatch("Cache de internet do Windows (INetCache)", Evidence.CONFIRMED)
    if name == "cache" and parents[-1:] == ("pip",):
        return CacheMatch("Cache de pacotes do pip", Evidence.CONFIRMED)
    if name == "npm-cache" or (name == "_cacache" and ".npm" in parents):
        return CacheMatch("Cache de pacotes do npm", Evidence.CONFIRMED)
    if name == "cache" and parents[-1:] == ("yarn",):
        return CacheMatch("Cache de pacotes do Yarn", Evidence.CONFIRMED)
    if not _IS_WINDOWS and parents[-1:] == (".cache",) and len(parents) >= 2:
        return CacheMatch("Cache de aplicativo (pasta ~/.cache)", Evidence.CONFIRMED)
    # Apps Electron e outros: ...\AppData\<Local|Roaming>\<app>\Cache — só pelo nome.
    if name in ("cache", "code cache", "gpucache") and "appdata" in parents:
        return CacheMatch("Pasta chamada Cache dentro de AppData (identificada só pelo nome)", Evidence.SUSPECTED)
    return None


# ---- arquivos temporários por nome ---------------------------------------------------
_OFFICE_EXTS = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf", ".odt", ".ods", ".odp"}


def match_temp_file(name: str) -> tuple[str, Evidence] | None:
    """Arquivo com nome ou extensão típica de temporário (fora das pastas Temp).

    Sempre SUSPEITA: o nome é só um indício.
    """
    lower = name.lower()
    ext = os.path.splitext(lower)[1]
    if lower in SYSTEM_FILE_NAMES:
        return None
    if lower.startswith("~$") and ext in _OFFICE_EXTS:
        return ("Arquivo de bloqueio do Office; costuma sumir quando o documento é fechado", Evidence.SUSPECTED)
    if ext in (".tmp", ".temp"):
        return (f"Extensão de arquivo temporário ({ext})", Evidence.SUSPECTED)
    if ext in (".crdownload", ".part", ".partial", ".download"):
        return ("Download incompleto; pode estar em andamento", Evidence.SUSPECTED)
    if ext == ".dmp":
        return ("Despejo de memória gerado após uma falha de programa", Evidence.SUSPECTED)
    return None
