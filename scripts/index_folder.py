"""Inspect, index and query any document folder.

Examples:
    .venv\\Scripts\\python scripts/index_folder.py tests/fixtures/docs
    .venv\\Scripts\\python scripts/index_folder.py C:/path/to/folder --strategy sentence_window --top-k 3
    .venv\\Scripts\\python scripts/index_folder.py tests/fixtures/docs --no-llm -q "water recycling"

Without -q it opens an interactive prompt: type a query, get top-k chunks with scores.
An empty line or Ctrl+C exits.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.docproc.indexer import build_index, collection_name_for, retrieve  # noqa: E402
from forgeai.docproc.inventory import build_inventory  # noqa: E402
from forgeai.docproc.loaders import load_folder  # noqa: E402
from forgeai.llm import LLMError, get_llm  # noqa: E402
from forgeai.schemas.agent_config import ChunkingParams  # noqa: E402


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("folder", type=Path, help="Folder of documents (searched recursively)")
    p.add_argument("--run-id", default="adhoc", help="Namespace for the Chroma collection")
    p.add_argument("--agent", default="index_folder", help="Agent name part of the namespace")
    p.add_argument("--strategy", choices=["fixed", "paragraph", "sentence_window"],
                   default="paragraph")
    p.add_argument("--chunk-size", type=int, default=800)
    p.add_argument("--overlap", type=int, default=120)
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--min-score", type=float, default=0.0)
    p.add_argument("--no-llm", action="store_true", help="Skip LLM topic summaries")
    p.add_argument("-q", "--query", action="append",
                   help="Run this query and exit (repeatable); omit for interactive mode")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args()


def _show_results(query: str, collection: str, top_k: int, min_score: float) -> None:
    t0 = time.perf_counter()
    hits = retrieve(query, collection, top_k=top_k, min_score=min_score)
    print(f"\nQuery: {query!r}  ({len(hits)} hits, {time.perf_counter() - t0:.2f}s)")
    if not hits:
        print("  (no chunk above min-score)")
    for rank, h in enumerate(hits, 1):
        c = h.chunk
        loc = f"p{c.page}" if c.page else (
            f"rows {c.meta['row_start']}-{c.meta['row_end']}" if "row_start" in c.meta else "")
        section = f" | section: {c.section}" if c.section else ""
        print(f"  {rank}. score={h.score:.3f}  {c.source} {loc}{section}  [{c.chunk_id}]")
        snippet = " ".join(c.text.split())
        print(f"     {snippet[:240]}{'...' if len(snippet) > 240 else ''}")


def main() -> int:
    """Print the inventory, build the index, then answer queries."""
    args = _parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        params = ChunkingParams(strategy=args.strategy, chunk_size=args.chunk_size,
                                chunk_overlap=args.overlap)
    except ValueError as exc:
        print(f"Invalid chunking parameters: {exc}")
        return 2
    if not args.folder.is_dir():
        print(f"Not a folder: {args.folder}")
        return 2

    loaded = load_folder(args.folder)
    llm = None
    if not args.no_llm:
        llm = get_llm()
        if not llm.ping():
            print("LLM not reachable; continuing without topic summaries (use --no-llm to skip).")
            llm = None
    print("Building inventory...")
    inv = build_inventory(args.folder, chunking=params, llm=llm, loaded=loaded)
    print("\n=== Document inventory ===")
    print(inv.to_text())
    if llm is not None:
        print(f"(LLM usage: {llm.usage.summary()})")
    if not loaded.documents:
        print("\nNothing to index.")
        return 1

    collection = collection_name_for(args.run_id, args.agent)
    print(f"\nIndexing into collection '{collection}' (first run downloads the embedding model)...")
    t0 = time.perf_counter()
    stats = build_index(loaded.documents, params, collection)
    print(f"Indexed {stats.chunks} chunks from {stats.documents} documents "
          f"with {stats.embedding_model} in {time.perf_counter() - t0:.1f}s")

    if args.query:
        for q in args.query:
            _show_results(q, collection, args.top_k, args.min_score)
        return 0
    print("\nType a query (empty line to quit).")
    while True:
        try:
            q = input("\nquery> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            break
        _show_results(q, collection, args.top_k, args.min_score)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except LLMError as exc:
        print(f"LLM error: {exc}")
        raise SystemExit(1)
