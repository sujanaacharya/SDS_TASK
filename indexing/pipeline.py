"""End-to-end ingest orchestration: chunk -> embed -> index. Wired to `cli.py ingest`."""

from __future__ import annotations

from config import Settings, get_settings
from indexing.embed import embed_documents
from indexing.store import index_chunks
from ingestion.chunker import chunk_document
from ingestion.models import save_chunks


def run_ingest(settings: Settings | None = None) -> int:
    """Extract + chunk the PDF, embed every chunk, and index into Chroma. Returns chunk count."""
    settings = settings or get_settings()
    chunks = chunk_document(settings)
    save_chunks(chunks, settings.chunks_path)

    embeddings = embed_documents([c.text for c in chunks], settings)
    index_chunks(chunks, embeddings, settings)
    return len(chunks)


if __name__ == "__main__":
    settings = get_settings()
    count = run_ingest(settings)
    print(f"Indexed {count} chunks into {settings.chroma_dir} (collection: {settings.chroma_collection_name})")
