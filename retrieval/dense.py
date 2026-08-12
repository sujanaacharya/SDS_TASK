"""Dense (embedding) search over the Chroma collection — the conceptual-query half of hybrid
retrieval. See docs/01-architecture.md "7. Retrieval".
"""

from __future__ import annotations

from config import Settings, get_settings
from indexing.embed import embed_query
from indexing.store import get_collection
from ingestion.models import Chunk


def dense_search(query: str, top_k: int, settings: Settings | None = None) -> list[Chunk]:
    settings = settings or get_settings()
    collection = get_collection(settings)
    query_embedding = embed_query(query, settings)
    result = collection.query(query_embeddings=[query_embedding], n_results=top_k)

    chunks: list[Chunk] = []
    ids = result["ids"][0]
    documents = result["documents"][0]
    metadatas = result["metadatas"][0]
    for chunk_id, text, meta in zip(ids, documents, metadatas):
        chunks.append(
            Chunk(
                id=chunk_id,
                page=meta["page"],
                section=meta["section"],
                element_type=meta["element_type"],
                text=text,
                fiscal_period=meta["fiscal_period"] or None,
            )
        )
    return chunks
