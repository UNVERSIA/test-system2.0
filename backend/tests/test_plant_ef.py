from statistics import median

import openpyxl
import pytest

from research.plant_ef_benchmark import HEADER, group, predict, evaluate, report


def sheet():
    ws = openpyxl.Workbook().active
    ws.append(HEADER)
    for d, y in [(20240301, .1), (20240101, .01), (20240101, .03)]:
        ws.append(["A", "city", d, y, "AAO,AO"])
    ws.merge_cells("A2:A4")
    return ws


def test_site_day_sorted_and_grouped():
    assert group(sheet()) == [("A", "city", "AAO,AO", [.02, .1])]


@pytest.mark.parametrize("cell,value", [("E3", "OD"), ("B3", "other"), ("C3", 20240230),
                                        ("D3", -1), ("D3", float("inf")), ("A2", None)])
def test_invalid(cell, value):
    ws = sheet()
    ws[cell] = value
    with pytest.raises(ValueError):
        group(ws)


def test_no_implicit_fill():
    ws = sheet()
    ws.unmerge_cells("A2:A4")
    with pytest.raises(ValueError):
        group(ws)


def test_holdout_independence_and_fallback():
    rows = [(i, "train", "a" if i < 6 else "b", i) for i in range(12)]
    test = [(12, "held", "a", 3), (13, "held", "c", 2)]
    preds = predict(rows + test, "held")
    assert preds == predict(rows + [(s, c, p, 999) for s, c, p, y in test], "held")
    assert preds[13] == (5.5, 5.5, 5.5, True)
    assert preds[12][1] == 2.5


def test_equal_site_weights():
    sites = [(1, "A", "a", [1] * 4), (2, "B", "a", [2]), (3, "B", "a", [4])]
    result = evaluate(sites, median)
    assert result["plant_weighted"]["pooled"]["mae"] == 2
    assert result["plant_weighted"]["pooled"]["bias"] == pytest.approx(-2 / 3)


def test_pin(tmp_path):
    path = tmp_path / "wrong.xlsx"
    path.write_bytes(b"test")
    with pytest.raises(ValueError, match="Zenodo"):
        report(path)
