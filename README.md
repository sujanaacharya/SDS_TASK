# AAPL 10-Q RAG

A retrieval-augmented Q&A system over a single SEC filing: Apple Inc.'s Form 10-Q for the fiscal
quarter ended June 25, 2022. Answers are grounded in the filing, cite page numbers, show source
figures for numeric questions, and explicitly say so when the document doesn't contain the answer.

Design rationale, rejected alternatives, and the evaluation methodology live in `docs/` — start
with `docs/01-architecture.md`. The full increment-by-increment build log, including bugs found and
fixed along the way, is in `docs/04-progress.md`.

## Quickstart

```bash
git clone <this-repo>
cd task
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set your API keys in a `.env` file in the repo root (gitignored):

```bash
GEMINI_API_KEY=your-gemini-key   # required — embeddings, and generation if llm_provider=gemini
GROQ_API_KEY=your-groq-key       # required only if llm_provider=groq (the default)
```

Gemini is required regardless of which LLM provider you use, because it's the only one of the two
with an embeddings API (Groq is LLM inference only — see `docs/01-architecture.md` "5. Embedding").

Build the index, then ask a question:

```bash
python cli.py ingest
python cli.py query "What were total net sales for the three months ended June 25, 2022?"
```

`ingest` re-runs the whole pipeline (extract → chunk → embed → index) from the PDF each time and
overwrites the existing index — safe to re-run after a config change.

## Other commands

```bash
# Retrieval only, no LLM call — useful for checking retrieval quality without spending API budget
python cli.py query "..." --retrieve-only

# Override the retrieval top-k for one query
python cli.py query "..." --k 8

# Run the unit test suite (chunking, metadata, retrieval fusion, prompt construction, gold-set
# schema, eval grading — all checkable without an API call)
pytest tests/

# Run the full gold evaluation set through the real retrieve+generate path and report hit-rate@k
# and per-category answer correctness
python -m evaluation.run_eval
```

## Configuration

Every tunable lives in `config/settings.py` (a single `pydantic-settings` class), overridable via
environment variables (prefix `RAG_`, e.g. `RAG_RETRIEVAL_TOP_K=8`) or the `.env` file. Notable
ones:

| Setting | Default | Notes |
|---|---|---|
| `pdf_path` | `2022 Q3 AAPL.pdf` | source document |
| `embedding_provider` / `embedding_model` | `gemini` / `gemini-embedding-001` | see docs/01-architecture.md |
| `llm_provider` / `llm_model` | `groq` / (provider default) | switch to `gemini` to use Gemini for generation too |
| `chunk_max_chars` / `chunk_overlap_chars` | `1800` / `200` | narrative chunk size limit |
| `retrieval_top_k` | `5` | chunks fed to the LLM per query |
| `use_reranker` | `false` | reserved; not built — see docs/04-progress.md increment 11 |

`GEMINI_API_KEY` and `GROQ_API_KEY` are read unprefixed (standard names), not `RAG_`-prefixed.

## Repo layout

```
cli.py                 thin CLI entry point (ingest / query)
config/                single settings source (config/settings.py)
ingestion/              PDF → structured chunks
  extract.py              raw pdfplumber text + table extraction
  tables.py                table header/footnote capture, row normalization
  chunker.py               section-aware chunking (narrative + table)
  fiscal_period.py          parses which fiscal period(s) a table's columns cover
  models.py                 the Chunk dataclass + JSONL persistence
indexing/               chunks → embeddings → vector store
  embed.py                 Gemini embeddings
  store.py                  Chroma persistent collection
  pipeline.py               run_ingest() orchestration
retrieval/              query → ranked chunks
  dense.py                  Chroma similarity search
  lexical.py                BM25
  fusion.py                 Reciprocal Rank Fusion
  pipeline.py                retrieve() orchestration
generation/             chunks → grounded answer
  llm.py                    Groq/Gemini provider dispatch
  answer.py                  prompt construction + generation
evaluation/
  run_eval.py               runs eval/gold_qa.yaml through the real pipeline, reports metrics
eval/
  gold_qa.yaml               20 hand-built Q&A pairs, versioned
  results.json                written by run_eval.py (gitignored)
tests/                  unit tests — everything checkable without an API call
docs/                   design docs, write-up source (see docs/01-architecture.md first)
```

## Status

Code-complete through the full pipeline and unit-tested wherever testable without a live API call
(53 tests passing as of the last update — see `docs/04-progress.md`). Live verification of the
Gemini embedding calls, Chroma-backed search, and both LLM providers — plus the real
`run_eval.py` numbers — is pending a real API key; `docs/04-progress.md`'s later increments record
exactly what's verified vs. still pending.
