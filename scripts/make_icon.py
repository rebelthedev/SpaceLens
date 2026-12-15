"""Gera assets/spacelens.ico (ícone do SpaceLens.exe) a partir do logotipo SVG.

Uso (com o ambiente virtual ativado):  python scripts/make_icon.py
Só é preciso rodar de novo se o logotipo em `ui/icons.py` mudar.

O gravador de ICO do Qt salva UMA imagem só, e o Windows então estica essa
imagem para 16 px (barra de tarefas) ou 256 px (Explorador), deixando o
ícone borrado. Aqui montamos o .ico à mão com vários tamanhos, cada um
desenhado separadamente (16–24 px usam a versão simplificada do logotipo).
"""

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from spacelens.ui.icons import ICON_SIZES, _render, logo_svg  # noqa: E402

OUTPUT = ROOT / "assets" / "spacelens.ico"
PNG_PREVIEW = ROOT / "assets" / "spacelens-256.png"


def png_bytes(size: int) -> bytes:
    pixmap = _render(logo_svg(size), size, size, 1.0)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.toImage().save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def build_ico(sizes=ICON_SIZES) -> bytes:
    """Formato ICO: cabeçalho + uma entrada por tamanho + imagens PNG (Windows Vista ou mais novo)."""
    images = [(size, png_bytes(size)) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, blob in images:
        dim = 0 if size >= 256 else size   # 0 significa 256 no formato ICO
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        blobs += blob
        offset += len(blob)
    return header + entries + blobs


def main() -> int:
    app = QGuiApplication(sys.argv)  # o Qt precisa de um app para desenhar
    OUTPUT.write_bytes(build_ico())
    PNG_PREVIEW.write_bytes(png_bytes(256))
    print(f"Ícone salvo em {OUTPUT} ({len(ICON_SIZES)} tamanhos: {', '.join(map(str, ICON_SIZES))} px)")
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
