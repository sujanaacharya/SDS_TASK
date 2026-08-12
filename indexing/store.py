"""Local persistent vector store (Chroma) — see docs/01-architecture.md "6. Vector store"."""

from __future__ import annotations

import chromadb
from chromadb.api.models.Collection import Collection

from config import Settings, get_settings
from ingestion.models import Chunk


def get_collection(settings: Settings | None = None) -> Collection:
    settings = settings or get_settings()
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir),
        settings=chromadb.config.Settings(anonymized_telemetry=False),
    )
    return client.get_or_create_collection(name=settings.chroma_collection_name)


def _metadata(chunk: Chunk) -> dict[str, str | int]:
    # Chroma metadata values must be primitives — None isn't accepted, so a missing
    # fiscal_period is stored as "" and mapped back to None on the way out (see retrieval/dense.py).
    return {
        "page": chunk.page,
        "section": chunk.section,
        "element_type": chunk.element_type,
        "fiscal_period": chunk.fiscal_period or "",
    }


def index_chunks(
    chunks: list[Chunk], embeddings: list[list[float]], settings: Settings | None = None
) -> None:
    """Upsert chunks and their embeddings into the persistent Chroma collection.

    Upsert (not add) so re-running ingest on the same document overwrites in place rather than
    accumulating duplicates.
    """
    assert len(chunks) == len(embeddings)
    collection = get_collection(settings)
    collection.upsert(
        ids=[c.id for c in chunks],
        embeddings=embeddings,
        documents=[c.text for c in chunks],
        metadatas=[_metadata(c) for c in chunks],
    )
