"""Single source of truth for every tunable value in the pipeline.

No other module should hardcode a path, model name, or size/threshold constant — read it from
a `Settings` instance instead. Values are overridable via environment variables or a `.env` file
in the repo root; see README.md for the required `GEMINI_API_KEY` and `GROQ_API_KEY`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="RAG_", extra="ignore")

    # --- source document & on-disk storage -------------------------------------------------
    pdf_path: Path = Path("2022 Q3 AAPL.pdf")
    data_dir: Path = Path("data")

    # --- embedding ---------------------------------------------------------------------------
    # Gemini is the only provider available to this project with an embeddings endpoint (Groq is
    # LLM inference only) — see docs/01-architecture.md "5. Embedding".
    embedding_provider: Literal["gemini"] = "gemini"
    embedding_model: str = "gemini-embedding-001"

    # --- generation --------------------------------------------------------------------------
    # Switchable via config only — see docs/01-architecture.md "9. Generation". Defaults chosen
    # per provider in generation/llm.py if llm_model is left unset.
    llm_provider: Literal["groq", "gemini"] = "groq"
    llm_model: str | None = None

    # Standard, unprefixed env var names so "set API keys" is just
    # `export GEMINI_API_KEY=... GROQ_API_KEY=...`.
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    groq_api_key: str | None = Field(default=None, validation_alias="GROQ_API_KEY")

    # --- chunking ------------------------------------------------------------------------------
    # Character-based (not token-based) to avoid a tokenizer dependency; ~4 chars/token, so
    # 1800 chars is roughly 450 tokens.
    chunk_max_chars: int = 1800
    chunk_overlap_chars: int = 200

    # --- retrieval -----------------------------------------------------------------------------
    retrieval_top_k: int = 5
    # Each of dense/lexical search is run out to this many candidates before RRF fusion narrows
    # down to retrieval_top_k — fusing from a wider pool than the final k gives a signal that's
    # weak in one ranking but strong in the other a chance to still surface after combination.
    retrieval_candidate_pool_k: int = 20
    rrf_k: int = 60  # standard Reciprocal Rank Fusion constant
    use_reranker: bool = False  # off by default; see docs/01-architecture.md

    chroma_collection_name: str = "aapl_10q_q3_2022"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def chunks_path(self) -> Path:
        return self.data_dir / "chunks.jsonl"

    @property
    def extracted_raw_path(self) -> Path:
        return self.data_dir / "extracted_raw.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
