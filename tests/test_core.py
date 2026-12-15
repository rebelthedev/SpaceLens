"""Testes da lógica pura (sem interface): treemap, formatação e serviço de disco."""

import pytest

from spacelens.core.formatting import format_bytes, format_count, format_percent
from spacelens.core.models import StorageNode
from spacelens.core.treemap import Rect, squarify
from spacelens.services.storage import get_disk_usage, system_drive_path


# ---- treemap --------------------------------------------------------------
def test_squarify_preserves_total_area_and_order():
    values = [500, 300, 120, 50, 30]
    area = Rect(0, 0, 400, 300)
    rects = squarify(values, area)
    assert len(rects) == len(values)
    total = sum(values)
    for value, r in zip(values, rects):
        assert r.w * r.h == pytest.approx(value / total * 400 * 300, rel=1e-6)


def test_squarify_rects_stay_inside_area():
    area = Rect(10, 20, 300, 180)
    for r in squarify([7, 6, 6, 4, 3, 2, 2, 1], area):
        assert r.x >= area.x - 1e-6 and r.y >= area.y - 1e-6
        assert r.x + r.w <= area.x + area.w + 1e-6
        assert r.y + r.h <= area.y + area.h + 1e-6


def test_squarify_edge_cases():
    assert squarify([], Rect(0, 0, 100, 100)) == []
    assert squarify([5], Rect(0, 0, 0, 100)) == []
    with pytest.raises(ValueError):
        squarify([3, 0], Rect(0, 0, 100, 100))


def test_largest_children_sorted_and_without_zero():
    node = StorageNode("raiz", 10, children=[StorageNode("a", 2), StorageNode("b", 0), StorageNode("c", 8)])
    assert [c.name for c in node.largest_children()] == ["c", "a"]
    assert node.is_folder and not node.children[0].is_folder


# ---- formatação -----------------------------------------------------------
@pytest.mark.parametrize(
    "size, expected",
    [(0, "0 B"), (1023, "1023 B"), (1536, "1,5 KB"), (10 * 1024**2, "10,0 MB"), (500 * 1024**3, "500 GB")],
)
def test_format_bytes(size, expected):
    assert format_bytes(size) == expected


def test_format_percent_and_count():
    assert format_percent(72.46) == "72%"
    assert format_percent(3.26) == "3,3%"
    assert format_percent(0.04) == "<0,1%"
    assert format_count(1234567) == "1.234.567"


# ---- serviço de disco (leitura real, somente leitura) ---------------------
def test_get_disk_usage_reads_system_drive():
    usage = get_disk_usage()
    assert usage.path == system_drive_path()
    assert usage.total > 0
    assert 0 <= usage.used <= usage.total
    assert 0 <= usage.percent_used <= 100
