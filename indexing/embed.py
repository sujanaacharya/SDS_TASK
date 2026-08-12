"""Embedding via the Gemini embeddings API — the only provider available to this project with an
embeddings endpoint (Groq is LLM inference only). See docs/01-architecture.md "5. Embedding".
"""

from __future__ import annotations

import re
import time

from google import genai
from google.genai import errors, types

from config import Settings, get_settings

# Gemini's embed_content accepts a batch of texts per call; keeping batches modest avoids
# hitting request-size limits on the document's larger table chunks.
_BATCH_SIZE = 50

# The free tier's embed_content quota is low enough to hit in normal use (confirmed live: 429
# RESOURCE_EXHAUSTED partway through indexing this ~155-chunk document, with the API itself
# suggesting a ~29s retry delay) — this is expected operating behavior on the free tier, not an
# edge case, so retrying is not optional.
_MAX_RETRIES = 5
_DEFAULT_BACKOFF_SECONDS = 30.0
_RETRY_DELAY_RE = re.compile(r"'retryDelay':\s*'(\d+(?:\.\d+)?)s'")


def _client(settings: Settings) -> genai.Client:
    if not settings.gemini_api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to a .env file in the repo root — see README.md."
        )
    return genai.Client(api_key=settings.gemini_api_key)


def _retry_delay_seconds(error: errors.ClientError) -> float:
    match = _RETRY_DELAY_RE.search(str(error))
    return float(match.group(1)) + 1.0 if match else _DEFAULT_BACKOFF_SECONDS


def _embed_batch_with_retry(client: genai.Client, model: str, batch: list[str], task_type: str):
    for attempt in range(_MAX_RETRIES):
        try:
            return client.models.embed_content(
                model=model,
                contents=batch,
                config=types.EmbedContentConfig(task_type=task_type),
            )
        except errors.ClientError as e:
            if e.code != 429 or attempt == _MAX_RETRIES - 1:
                raise
            delay = _retry_delay_seconds(e)
            print(f"  rate limited, retrying in {delay:.0f}s (attempt {attempt + 1}/{_MAX_RETRIES})...")
            time.sleep(delay)
    raise RuntimeError("unreachable")  # loop always returns or raises


def _embed(texts: list[str], task_type: str, settings: Settings | None) -> list[list[float]]:
    settings = settings or get_settings()
    client = _client(settings)
    vectors: list[list[float]] = []
    for i in range(0, len(texts), _BATCH_SIZE):
        batch = texts[i : i + _BATCH_SIZE]
        response = _embed_batch_with_retry(client, settings.embedding_model, batch, task_type)
        vectors.extend(embedding.values for embedding in response.embeddings)
    return vectors


def embed_documents(texts: list[str], settings: Settings | None = None) -> list[list[float]]:
    """Embed chunk texts for indexing. Uses Gemini's RETRIEVAL_DOCUMENT task type, which
    asymmetrically optimizes the embedding for being searched against (vs. embed_query's
    RETRIEVAL_QUERY, optimized for searching) — Gemini's embeddings are task-type-aware, so
    indexing and querying must each declare their side of the pair."""
    return _embed(texts, task_type="RETRIEVAL_DOCUMENT", settings=settings)


def embed_query(text: str, settings: Settings | None = None) -> list[float]:
    """Embed a user question for retrieval (RETRIEVAL_QUERY task type)."""
    return _embed([text], task_type="RETRIEVAL_QUERY", settings=settings)[0]
