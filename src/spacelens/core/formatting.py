"""Funções que transformam números em textos fáceis de ler (padrão brasileiro)."""

_UNITS = ["B", "KB", "MB", "GB", "TB", "PB"]


def format_bytes(size: int) -> str:
    """Converte bytes em texto. Ex.: 1536 -> "1,5 KB"; 500_000_000_000 -> "466 GB".

    Usa base 1024, a mesma que o Windows Explorer usa ao mostrar tamanhos.
    """
    if size < 0:
        raise ValueError("O tamanho não pode ser negativo.")
    value = float(size)
    unit = 0
    while value >= 1024 and unit < len(_UNITS) - 1:
        value /= 1024
        unit += 1
    if unit == 0:
        return f"{size} B"
    text = f"{value:.0f}" if value >= 100 else f"{value:.1f}"
    return f"{text.replace('.', ',')} {_UNITS[unit]}"


def format_percent(value: float) -> str:
    """Ex.: 72.46 -> "72%"; 3.25 -> "3,3%"; 0.04 -> "<0,1%"."""
    if 0 < value < 0.1:
        return "<0,1%"
    text = f"{value:.0f}" if value >= 10 else f"{value:.1f}"
    return f"{text.replace('.', ',')}%"


def format_count(value: int) -> str:
    """Ex.: 1234567 -> "1.234.567" (separador de milhar brasileiro)."""
    return f"{value:,}".replace(",", ".")
