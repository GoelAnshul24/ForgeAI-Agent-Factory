"""Document processing: loading, chunking, embedding/indexing and folder inventory.

Heavy dependencies (pypdf, python-docx, chromadb, sentence-transformers) are imported
lazily inside the functions that need them.
"""

from forgeai.docproc.chunking import chunk_document, chunk_documents
from forgeai.docproc.inventory import DocumentInventory, FileInventory, build_inventory
from forgeai.docproc.loaders import load_folder
from forgeai.docproc.models import (
    Chunk,
    Document,
    LoadResult,
    RetrievedChunk,
    SkippedFile,
    TableData,
)

__all__ = [
    "Chunk", "Document", "LoadResult", "RetrievedChunk", "SkippedFile", "TableData",
    "DocumentInventory", "FileInventory", "build_inventory",
    "chunk_document", "chunk_documents", "load_folder",
]
