"""Cálculo do treemap (mapa em blocos).

Um treemap divide um retângulo em blocos menores, cada um com ÁREA
proporcional ao tamanho de um item. Usamos o algoritmo "squarified"
(Bruls, Huizing e van Wijk, 2000), que tenta deixar os blocos o mais
quadrados possível — blocos finos e compridos são difíceis de ler.

Este módulo só faz contas; quem desenha é `ui/treemap_view.py`.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


def _worst_ratio(row: list[float], side: float) -> float:
    """Pior proporção (lado maior / lado menor) dos blocos de uma linha.

    Quanto mais perto de 1, mais quadrados os blocos.
    """
    total = sum(row)
    if side <= 0 or total <= 0:
        return float("inf")
    biggest, smallest = max(row), min(row)
    return max(side * side * biggest / (total * total), total * total / (side * side * smallest))


def squarify(values: list[float], area: Rect) -> list[Rect]:
    """Distribui `values` dentro de `area` e devolve um Rect para cada valor.

    Regras: os valores devem ser positivos e, para melhor resultado,
    ordenados do maior para o menor. A ordem dos Rects segue a de `values`.
    """
    if any(v <= 0 for v in values):
        raise ValueError("Todos os valores do treemap devem ser positivos.")
    total = sum(values)
    if not values or area.w <= 0 or area.h <= 0:
        return []

    # Converte cada valor na área (em pixels²) que o bloco deve ocupar.
    scale = area.w * area.h / total
    areas = [v * scale for v in values]

    result: list[Rect] = []
    x, y, w, h = area.x, area.y, area.w, area.h
    i = 0
    while i < len(areas):
        # Monta uma "faixa" ao longo do lado menor, adicionando blocos
        # enquanto isso deixar a faixa mais quadrada.
        side = min(w, h)
        row = [areas[i]]
        i += 1
        while i < len(areas) and _worst_ratio(row + [areas[i]], side) <= _worst_ratio(row, side):
            row.append(areas[i])
            i += 1

        row_total = sum(row)
        if w >= h:  # faixa vertical, encostada à esquerda
            col_w = row_total / h
            cy = y
            for a in row:
                rh = a / col_w
                result.append(Rect(x, cy, col_w, rh))
                cy += rh
            x += col_w
            w = max(w - col_w, 0.0)
        else:  # faixa horizontal, encostada no topo
            row_h = row_total / w
            cx = x
            for a in row:
                rw = a / row_h
                result.append(Rect(cx, y, rw, row_h))
                cx += rw
            y += row_h
            h = max(h - row_h, 0.0)
    return result
