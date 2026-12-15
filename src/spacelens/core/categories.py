"""Tipo de cada arquivo (pela extensão) e tipo predominante de cada pasta.

Usado pelo treemap para dar SIGNIFICADO às cores: cada cor é um tipo
(vídeo, imagem, documento...). Uma pasta recebe a cor do tipo que mais
ocupa espaço dentro dela.

A extensão só serve para AGRUPAR visualmente. Nada aqui diz se um arquivo
é útil, inútil ou descartável.
"""

from __future__ import annotations

import os

from spacelens.core.models import StorageNode

CATEGORY_LABELS = {
    "video": "Vídeos",
    "image": "Imagens",
    "audio": "Áudio",
    "document": "Documentos",
    "archive": "Compactados",
    "program": "Programas",
    "code": "Código e dados",
    "other": "Outros arquivos",
    "grouped": "Itens agrupados",
}

_EXTENSIONS = {
    "video": "mp4 mkv avi mov wmv flv webm m4v mpg mpeg 3gp ts m2ts vob",
    "image": "jpg jpeg png gif bmp tif tiff webp heic heif raw cr2 nef arw dng psd svg ico avif",
    "audio": "mp3 wav flac aac ogg m4a wma opus aiff mid midi",
    "document": "pdf doc docx xls xlsx ppt pptx odt ods odp rtf txt md epub mobi csv pages key numbers",
    "archive": "zip rar 7z tar gz tgz bz2 xz zst iso img vhd vhdx vmdk cab wim esd dmg",
    "program": "exe dll sys msi msix appx so dylib bin pak pyd ocx drv lib a jar apk",
    "code": "py js ts c cpp h hpp cs java go rs rb php html css json xml yml yaml sql db sqlite ipynb log",
}
_BY_EXTENSION = {ext: category for category, exts in _EXTENSIONS.items() for ext in exts.split()}

GROUPED_PREFIXES = ("Outros (",)
GROUPED_SUFFIXES = (" arquivos menores",)


def is_grouped(node: StorageNode) -> bool:
    """True para itens que somam vários arquivos (não existem como um arquivo real)."""
    if node.is_folder:
        return False
    return node.name.startswith(GROUPED_PREFIXES) or node.name.endswith(GROUPED_SUFFIXES)


def category_of_name(name: str) -> str:
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    return _BY_EXTENSION.get(ext, "other")


def category_of_file(node: StorageNode) -> str:
    return "grouped" if is_grouped(node) else category_of_name(node.name)


def dominant_categories(root: StorageNode) -> dict[int, str]:
    """Calcula o tipo predominante (em bytes) de cada pasta, de uma vez.

    Devolve {id(pasta): categoria}. Percorre a árvore uma única vez, de
    baixo para cima, sem recursão (pastas muito profundas não estouram a
    pilha do Python). Itens agrupados só decidem quando não há outra coisa.
    """
    result: dict[int, str] = {}
    sums: dict[int, dict[str, int]] = {}
    # Pós-ordem iterativa: (nó, filhos já visitados?)
    stack: list[tuple[StorageNode, bool]] = [(root, False)]
    while stack:
        node, visited = stack.pop()
        if not node.is_folder:
            continue
        if not visited:
            stack.append((node, True))
            for child in node.children:
                if child.is_folder:
                    stack.append((child, False))
            continue
        totals: dict[str, int] = {}
        for child in node.children:
            if child.is_folder:
                for category, size in sums.pop(id(child), {}).items():
                    totals[category] = totals.get(category, 0) + size
            elif child.size > 0:
                category = category_of_file(child)
                totals[category] = totals.get(category, 0) + child.size
        sums[id(node)] = totals
        named = {c: s for c, s in totals.items() if c != "grouped" and s > 0}
        pool = named or totals
        result[id(node)] = max(pool, key=pool.get) if pool else "other"
    return result
