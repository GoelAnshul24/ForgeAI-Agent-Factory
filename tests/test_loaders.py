"""Folder loading: supported types, CSV table + row groups, and graceful skipping."""

from __future__ import annotations

from pathlib import Path

import pytest

from forgeai.docproc.loaders import csv_row_groups, load_csv_table, load_folder

FIXTURES = Path(__file__).parent / "fixtures" / "docs"


def test_fixture_folder_loads() -> None:
    res = load_folder(FIXTURES)
    assert [f.source for f in res.files] == ["instruments.csv", "station_handbook.md",
                                             "visitor_guide.md"]
    assert res.skipped == []
    md = [d for d in res.documents if d.file_type == "md"]
    assert {d.source for d in md} == {"station_handbook.md", "visitor_guide.md"}
    assert all(d.page is None and d.text.strip() for d in res.documents)


def test_csv_kept_as_table_and_row_groups() -> None:
    res = load_folder(FIXTURES, rows_per_group=2)
    (table,) = res.tables
    assert table.columns == ["item_id", "name", "category", "unit_cost_eur", "in_stock"]
    assert table.row_count == 5 and table.rows[0]["name"] == "Digital barometer"
    csv_docs = [d for d in res.documents if d.file_type == "csv"]
    schema, groups = csv_docs[0], csv_docs[1:]
    assert schema.meta == {"table_schema": True}
    assert schema.text.startswith("Table instruments.csv (5 rows). Columns: item id, name, "
                                  "category, unit cost eur, in stock.")
    assert "name values include: Digital barometer, Anemometer cup set" in schema.text
    assert "unit cost eur values" not in schema.text  # numeric columns are not sampled
    assert [(g.meta["row_start"], g.meta["row_end"]) for g in groups] == [(1, 2), (3, 4), (5, 5)]
    assert "name: Digital barometer" in groups[0].text


def test_csv_semicolon_dialect_and_duplicate_headers(tmp_path: Path) -> None:
    p = tmp_path / "t.csv"
    p.write_text("a;a;\n1;2;3\n", encoding="utf-8")
    t = load_csv_table(p, "t.csv")
    assert t.columns == ["a", "a_2", "column_3"]
    assert csv_row_groups(t, 10)[0].text == "a: 1; a_2: 2; column_3: 3"


def test_bad_files_are_skipped_not_fatal(tmp_path: Path) -> None:
    (tmp_path / "empty.md").write_text("", encoding="utf-8")
    (tmp_path / "blank.txt").write_text("   \n\n  ", encoding="utf-8")
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 this is not really a pdf")
    (tmp_path / "broken.docx").write_bytes(b"not a zip")
    (tmp_path / "image.png").write_bytes(b"\x89PNG")
    (tmp_path / "header_only.csv").write_text("a,b\n", encoding="utf-8")
    (tmp_path / ".hidden.md").write_text("secret", encoding="utf-8")
    (tmp_path / "good.txt").write_text("Caf\xe9 hours are 9 to 5.", encoding="cp1252")

    res = load_folder(tmp_path)
    assert [d.source for d in res.documents] == ["good.txt"]
    assert res.documents[0].text == "Café hours are 9 to 5."
    skipped = {s.source: s.reason for s in res.skipped}
    assert set(skipped) == {"empty.md", "blank.txt", "broken.pdf", "broken.docx",
                            "image.png", "header_only.csv"}
    assert "unsupported" in skipped["image.png"]


def test_huge_file_skipped(tmp_path: Path) -> None:
    (tmp_path / "big.txt").write_text("x" * 3000, encoding="utf-8")
    res = load_folder(tmp_path, max_file_mb=0.001)
    assert res.documents == [] and "too large" in res.skipped[0].reason


def test_scanned_pdf_without_text_is_skipped(tmp_path: Path) -> None:
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    with open(tmp_path / "scan.pdf", "wb") as fh:
        w.write(fh)
    res = load_folder(tmp_path)
    assert res.documents == []
    assert "no extractable text" in res.skipped[0].reason


def test_docx_headings_become_markdown(tmp_path: Path) -> None:
    import docx

    d = docx.Document()
    d.add_heading("Opening Hours", level=2)
    d.add_paragraph("The lab is open from 9 to 5.")
    d.save(tmp_path / "info.docx")
    (doc,) = load_folder(tmp_path).documents
    assert doc.file_type == "docx"
    assert doc.text == "## Opening Hours\n\nThe lab is open from 9 to 5."


def test_nested_folders_use_posix_relative_sources(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.md").write_text("hello world", encoding="utf-8")
    assert load_folder(tmp_path).documents[0].source == "sub/a.md"


def test_missing_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        load_folder(tmp_path / "nope")
