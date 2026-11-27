r"""Synthesize the demo document sets under demos/ (fictional companies, no real data).

Default (render) mode, deterministic and offline:
  * demos/procurement/docs/parts_catalogue.csv  -- generated from a fixed seed (spec:
    forgeai/prompts/demo_synthesis/procurement_catalogue.md)
  * demos/procurement/docs/supplier_terms.pdf, delivery_warranty.pdf -- rendered with fpdf2 from
    the frozen markdown in demos/procurement/sources/

--llm mode regenerates the prose documents (HR markdown + procurement sources) from the prompts in
forgeai/prompts/demo_synthesis/ with the configured LLM, then renders. The committed prose was
written by an LLM (Claude) from exactly these prompts and frozen for reproducible demo runs.

Usage:
  .venv\Scripts\python scripts/synthesize_demo_docs.py            # render CSV + PDFs
  .venv\Scripts\python scripts/synthesize_demo_docs.py --llm      # regenerate prose, then render
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "forgeai" / "prompts" / "demo_synthesis"
HR_DOCS = ROOT / "demos" / "hr" / "docs"
PROC_DOCS = ROOT / "demos" / "procurement" / "docs"
PROC_SRC = ROOT / "demos" / "procurement" / "sources"

SEED = 20261127
N_ROWS = 160

# category -> (code, supplier, components, sizes, price range EUR, lead time range days)
CATEGORIES: dict[str, tuple] = {
    "main engine": ("MEN", "Baltic Marine Parts",
                    ["fuel injector", "cylinder liner", "piston ring set", "exhaust valve",
                     "turbocharger cartridge", "connecting rod bearing"],
                    ["MAN 6S50", "Wartsila 6L32", "MAN 7S60", "Wartsila 8L46"], (180, 9500), (10, 60)),
    "auxiliary engine": ("AUX", "Baltic Marine Parts",
                         ["fuel filter element", "water pump impeller", "starter motor",
                          "governor actuator", "cylinder head gasket"],
                         ["Yanmar 6EY18", "Cummins KTA19", "Caterpillar 3512"], (25, 2400), (5, 35)),
    "pumps": ("PMP", "Nordhavn Engineering",
              ["centrifugal pump", "mechanical seal kit", "gear pump", "bilge pump", "pump shaft sleeve"],
              ["DN50", "DN80", "DN100", "DN150"], (60, 6200), (7, 40)),
    "valves": ("VLV", "Nordhavn Engineering",
               ["butterfly valve", "globe valve", "check valve", "ball valve", "pressure relief valve"],
               ["DN25", "DN50", "DN80", "DN125"], (40, 1900), (5, 30)),
    "hvac": ("HVC", "Nordhavn Engineering",
             ["air handling filter", "compressor contactor", "expansion valve", "fan motor",
              "condenser coil"],
             ["5 kW", "12 kW", "25 kW"], (20, 3100), (6, 45)),
    "electrical": ("ELE", "Kestrel Industrial",
                   ["circuit breaker", "motor starter", "LED floodlight", "battery charger",
                    "shore power cable"],
                   ["16 A", "32 A", "63 A", "125 A"], (30, 2800), (3, 30)),
    "navigation": ("NAV", "Kestrel Industrial",
                   ["GPS antenna", "radar magnetron", "AIS transponder", "gyro compass sensor",
                    "echo sounder transducer"],
                   ["standard", "marine grade", "type B"], (150, 7800), (7, 50)),
    "deck": ("DCK", "Portside Spares",
             ["mooring rope", "winch brake lining", "shackle", "hatch cover seal", "fairlead roller"],
             ["24 mm", "32 mm", "40 mm", "48 mm"], (15, 2200), (2, 25)),
    "safety": ("SAF", "Portside Spares",
               ["lifejacket", "immersion suit", "fire extinguisher", "smoke detector",
                "SCBA cylinder"],
               ["adult", "6 kg", "9 kg", "standard"], (18, 1400), (2, 20)),
}

FIELDS = ["part_number", "description", "category", "supplier", "unit_price_eur",
          "lead_time_days", "stock_qty", "min_order_qty"]


def make_catalogue(seed: int = SEED, n_rows: int = N_ROWS) -> list[dict[str, object]]:
    """Return ``n_rows`` deterministic catalogue rows (unique part numbers and descriptions)."""
    rng = random.Random(seed)
    names = list(CATEGORIES)
    rows: list[dict[str, object]] = []
    seen_desc: set[str] = set()
    used_numbers: set[str] = set()
    combos = {c: [f"{comp} {size}" for comp in CATEGORIES[c][2] for size in CATEGORIES[c][3]]
              for c in names}
    for c in names:
        rng.shuffle(combos[c])
    if n_rows > sum(len(v) for v in combos.values()):
        raise ValueError("not enough distinct descriptions for the requested row count")
    turn = 0
    while len(rows) < n_rows:
        cat = names[turn % len(names)]
        turn += 1
        if not combos[cat]:
            continue                                   # category exhausted
        code, supplier, components, sizes, (plo, phi), (llo, lhi) = CATEGORIES[cat]
        desc = combos[cat].pop()
        number = f"{code}-{rng.randint(1000, 9999)}"
        if number in used_numbers:
            continue
        seen_desc.add(desc)
        used_numbers.add(number)
        price = round(rng.uniform(plo, phi), 2)
        stock = 0 if rng.random() < 0.15 else rng.randint(1, 120)
        moq = 1 if price > 200 else rng.choice([1, 2, 5, 10])
        rows.append({
            "part_number": number, "description": desc, "category": cat, "supplier": supplier,
            "unit_price_eur": f"{price:.2f}", "lead_time_days": rng.randint(llo, lhi),
            "stock_qty": stock, "min_order_qty": moq,
        })
    return rows


def write_catalogue(path: Path) -> int:
    """Write the catalogue CSV; returns the number of rows."""
    rows = make_catalogue()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def render_pdf(md_path: Path, pdf_path: Path) -> None:
    """Render simple markdown (# / ## headings, paragraphs) to a text PDF with fpdf2."""
    from fpdf import FPDF  # lazy: only needed for rendering

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    paragraphs = md_path.read_text(encoding="utf-8").split("\n\n")
    for para in paragraphs:
        text = " ".join(line.strip() for line in para.strip().splitlines())
        if not text:
            continue
        text = text.encode("latin-1", "replace").decode("latin-1")
        if text.startswith("## "):
            pdf.set_font("Helvetica", "B", 13)
            pdf.multi_cell(0, 8, text[3:])
        elif text.startswith("# "):
            pdf.set_font("Helvetica", "B", 16)
            pdf.multi_cell(0, 10, text[2:])
        else:
            pdf.set_font("Helvetica", "", 11)
            pdf.multi_cell(0, 6, text)
        pdf.ln(2)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(pdf_path))


LLM_TARGETS = {
    "hr_leave_policy.md": HR_DOCS / "leave_policy.md",
    "hr_code_of_conduct.md": HR_DOCS / "code_of_conduct.md",
    "hr_travel_expense.md": HR_DOCS / "travel_expense_policy.md",
    "procurement_supplier_terms.md": PROC_SRC / "supplier_terms.md",
    "procurement_delivery_warranty.md": PROC_SRC / "delivery_warranty.md",
}


def regenerate_prose() -> None:
    """Rewrite the prose documents from the synthesis prompts with the configured LLM."""
    sys.path.insert(0, str(ROOT))
    from forgeai.llm import get_llm  # lazy

    llm = get_llm()
    for prompt_name, target in LLM_TARGETS.items():
        prompt = (PROMPTS / prompt_name).read_text(encoding="utf-8")
        text = llm.chat([{"role": "user", "content": prompt}])
        target.write_text(text.strip() + "\n", encoding="utf-8")
        print(f"regenerated {target.relative_to(ROOT)}")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--llm", action="store_true", help="regenerate prose with the LLM first")
    args = parser.parse_args(argv)
    if args.llm:
        regenerate_prose()
    n = write_catalogue(PROC_DOCS / "parts_catalogue.csv")
    print(f"wrote parts_catalogue.csv ({n} rows)")
    for name in ("supplier_terms", "delivery_warranty"):
        render_pdf(PROC_SRC / f"{name}.md", PROC_DOCS / f"{name}.pdf")
        print(f"rendered {name}.pdf")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
