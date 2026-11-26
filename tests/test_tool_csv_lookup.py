"""csv_lookup on the fixture CSV and on arbitrary generated tables."""

from __future__ import annotations

from pathlib import Path

import pytest

from forgeai.docproc.models import TableData
from forgeai.tools.csv_lookup import CsvLookupTool

CSV = Path(__file__).parent / "fixtures" / "docs" / "instruments.csv"


@pytest.fixture
def tool() -> CsvLookupTool:
    return CsvLookupTool.from_paths([CSV])


def test_exact_key_match(tool: CsvLookupTool) -> None:
    r = tool.run(key_column="item_id", key_value="ins-003", match="exact")
    assert r.ok and r.output["total_matches"] == 1
    row = r.output["rows"][0]
    assert row["name"] == "Water salinity probe" and row["unit_cost_eur"] == "410"
    assert row["_row"] == 3


def test_fuzzy_match_tolerates_typos(tool: CsvLookupTool) -> None:
    r = tool.run(key_column="name", key_value="salinty probe", columns=["name", "unit_cost_eur"])
    assert r.ok
    best = r.output["rows"][0]
    assert best["name"] == "Water salinity probe"
    assert set(best) == {"_row", "_score", "name", "unit_cost_eur"}


def test_contains_and_filters(tool: CsvLookupTool) -> None:
    r = tool.run(filters={"Category": "WEATHER"}, columns=["name"])  # case-insensitive col+value
    assert r.ok and [x["name"] for x in r.output["rows"]] == [
        "Digital barometer", "Anemometer cup set", "Rain gauge"]
    r2 = tool.run(key_column="name", key_value="gauge", match="contains",
                  filters={"category": "weather"})
    assert [x["name"] for x in r2.output["rows"]] == ["Rain gauge"]


def test_limit_and_truncation_flag(tool: CsvLookupTool) -> None:
    r = tool.run(filters={"category": "weather"}, limit=2)
    assert r.output["returned"] == 2 and r.output["total_matches"] == 3
    assert r.output["truncated"] is True


def test_no_match_is_ok_and_empty(tool: CsvLookupTool) -> None:
    r = tool.run(key_column="name", key_value="spaceship", match="exact")
    assert r.ok and r.output["rows"] == [] and r.output["total_matches"] == 0


@pytest.mark.parametrize("kwargs, msg", [
    ({"key_column": "colour", "key_value": "red"}, "unknown column"),
    ({"key_value": "x"}, "without key_column"),
    ({}, "refusing to dump"),
    ({"table": "other.csv", "filters": {"name": "x"}}, "unknown table"),
    ({"filters": {"name": "x"}, "limit": 500}, "invalid arguments"),
])
def test_errors_are_actionable(tool: CsvLookupTool, kwargs: dict, msg: str) -> None:
    r = tool.run(**kwargs)
    assert not r.ok and msg in r.error


def test_works_on_any_csv_and_guards_huge_output() -> None:
    cols = ["Ref", "Long Text"]
    rows = [{"Ref": f"R{i}", "Long Text": "lorem ipsum " * 40} for i in range(200)]
    tool = CsvLookupTool([TableData(source="data/big.csv", columns=cols, rows=rows)])
    r = tool.run(key_column="ref", key_value="R", match="contains", limit=50)
    assert r.ok
    assert r.output["total_matches"] == 200
    assert 0 < r.output["returned"] < 50 and r.output["truncated"] is True
    assert tool.run(table="big", filters={"Ref": "R7"}).output["returned"] == 1


def test_multiple_tables_need_a_name_and_default_key_column() -> None:
    a = TableData(source="a.csv", columns=["id"], rows=[{"id": "1"}])
    b = TableData(source="b.csv", columns=["code", "label"], rows=[{"code": "X1", "label": "y"}])
    tool = CsvLookupTool([a, b], key_columns={"b.csv": "code"})
    assert "several tables" in tool.run(key_column="id", key_value="1").error
    r = tool.run(table="b.csv", key_value="x1", match="exact")
    assert r.ok and r.output["rows"][0]["label"] == "y"
    assert "default key column: code" in tool.context_note()


def test_no_tables_loaded() -> None:
    r = CsvLookupTool().run(filters={"a": "b"})
    assert not r.ok and "no CSV tables" in r.error
