"""Informações reais das unidades de armazenamento (somente leitura).

`shutil.disk_usage` funciona igual no Windows e no Linux; a única diferença
entre os sistemas é qual caminho representa o "disco do sistema".
"""

import os
import shutil

from spacelens.core.models import DiskUsage


def system_drive_path() -> str:
    """Raiz do disco onde o sistema está instalado: "C:\\" no Windows, "/" no Linux."""
    if os.name == "nt":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def get_disk_usage(path: str | None = None) -> DiskUsage:
    """Lê o espaço total, usado e livre. Pode lançar OSError se o caminho não existir."""
    path = path or system_drive_path()
    usage = shutil.disk_usage(path)
    return DiskUsage(path=path, total=usage.total, used=usage.used, free=usage.free)
