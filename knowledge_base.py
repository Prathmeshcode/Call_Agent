"""
KNOWLEDGE BASE (RAG)

This module provides two capabilities:

1. INGESTION  — Load your company documents (PDFs, Word docs, plain text,
                URLs) into a Pinecone vector store so they can be searched.

2. RETRIEVAL  — At the start of every call and on every caller turn,
                query Pinecone for the most relevant policy/FAQ chunks
                and inject them into the OpenAI Realtime session prompt.

Why RAG for a voice agent?
──────────────────────────
OpenAI Realtime has a fixed context window per session.
We can't stuff every company document in at startup.
Instead we:
  a) At call start   → inject ~3 broad context chunks about the company.
  b) Mid-call        → after each caller utterance is transcribed, query
                       the KB for chunks relevant to what was just said,
                       then update the session instructions in real-time.

The agent never hallucinates company policy because it always has the
ground-truth text sitting right in front of it.

Directory layout expected:
  knowledge_base/
  ├── policies/      ← refund policy, SLA docs, legal, etc.
  ├── products/      ← product descriptions, FAQs, pricing
  ├── procedures/    ← how-to guides, troubleshooting scripts
  └── urls.txt       ← one URL per line (scraped and indexed)

Pinecone index:
  • Dimension : 1536  (text-embedding-3-small)
  • Metric    : cosine
  • Namespace : "call-agent"
"""

from __future__ import annotations

import os
import json
import hashlib
import asyncio
import logging
from pathlib import Path
from typing import List, Dict, Optional
from google import genai
from google.genai import types
from functools import partial

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# ── Config ─────────────────────────────────────────────────────────────────────
GOOGLE_API_KEY   = os.getenv("GOOGLE_API_KEY", "")
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY", "")
PINECONE_HOST    = os.getenv("PINECONE_HOST", "")        # e.g. https://xxx.pinecone.io
PINECONE_INDEX   = os.getenv("PINECONE_INDEX", "call-agent-kb")
PINECONE_NS      = os.getenv("PINECONE_NAMESPACE", "call-agent")

# Google Embedding Config
EMBED_MODEL      = "models/gemini-embedding-001"
EMBED_DIM        = 768        # Google standard
TOP_K            = 4          # chunks returned per query
CHUNK_SIZE       = 400        # words per chunk
CHUNK_OVERLAP    = 60         # words overlap between chunks

KB_DIR           = Path(os.getenv("KB_DIR", "knowledge_base"))

genai_client = genai.Client(api_key=GOOGLE_API_KEY)


# ══════════════════════════════════════════════════════════════════════════════
# EMBEDDING — Google Generative AI
# ══════════════════════════════════════════════════════════════════════════════

async def embed(texts: List[str], client: Optional[httpx.AsyncClient] = None) -> List[List[float]]:
    """
    Return embeddings for a list of strings using Google Gemini.
    """
    if not texts:
        return []

    try:
        response = await genai_client.aio.models.embed_content(
            model=EMBED_MODEL,
            contents=texts,
            config=types.EmbedContentConfig(
                output_dimensionality=EMBED_DIM,
                task_type="RETRIEVAL_DOCUMENT"
            )
        )
        embeddings = [e.values for e in response.embeddings]
        return embeddings
    except Exception as e:
        logger.error("Embed error: %s", e)
        return []


# ══════════════════════════════════════════════════════════════════════════════
# PINECONE  — REST helpers (no SDK dependency)
# ══════════════════════════════════════════════════════════════════════════════

def _pc_headers() -> dict:
    return {
        "Api-Key": PINECONE_API_KEY,
        "Content-Type": "application/json",
    }


async def pinecone_upsert(
    vectors: List[Dict],          # [{"id": str, "values": [...], "metadata": {...}}]
    client: httpx.AsyncClient,
) -> None:
    """Upsert a batch of vectors into Pinecone."""
    if not vectors:
        return
    url = f"{PINECONE_HOST}/vectors/upsert"
    resp = await client.post(
        url,
        headers=_pc_headers(),
        json={"vectors": vectors, "namespace": PINECONE_NS},
        timeout=30,
    )
    if resp.status_code != 200:
        logger.error(f"Pinecone Upsert Error ({resp.status_code}): {resp.text}")
    resp.raise_for_status()


async def pinecone_query(
    vector: List[float],
    top_k: int,
    client: httpx.AsyncClient,
    filter: Optional[Dict] = None,
) -> List[Dict]:
    """Query Pinecone and return matching metadata dicts."""
    url = f"{PINECONE_HOST}/query"
    body: Dict = {
        "vector": vector,
        "topK": top_k,
        "namespace": PINECONE_NS,
        "includeMetadata": True,
    }
    if filter:
        body["filter"] = filter

    resp = await client.post(
        url,
        headers=_pc_headers(),
        json=body,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json().get("matches", [])


# ══════════════════════════════════════════════════════════════════════════════
# CHUNKING  — split text into overlapping windows
# ══════════════════════════════════════════════════════════════════════════════

def chunk_text(text: str, source: str) -> List[Dict]:
    """
    Split *text* into overlapping word-level chunks.

    Returns a list of dicts:
        {
          "id":       str,          # stable hash of (source, chunk_index)
          "text":     str,          # chunk content
          "source":   str,          # file/url origin
          "chunk_no": int,
        }
    """
    words = text.split()
    chunks = []
    step = CHUNK_SIZE - CHUNK_OVERLAP
    i = 0
    chunk_no = 0

    while i < len(words):
        window = words[i : i + CHUNK_SIZE]
        chunk_text_str = " ".join(window)
        uid = hashlib.md5(f"{source}::{chunk_no}".encode()).hexdigest()
        chunks.append({
            "id":       uid,
            "text":     chunk_text_str,
            "source":   source,
            "chunk_no": chunk_no,
        })
        i += step
        chunk_no += 1

    return chunks


# ══════════════════════════════════════════════════════════════════════════════
# LOADERS  — read different file formats into plain text
# ══════════════════════════════════════════════════════════════════════════════

def load_txt(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def load_pdf(path: Path) -> str:
    """Extract text from a PDF using pdfminer (no OCR)."""
    try:
        from pdfminer.high_level import extract_text
        return extract_text(str(path))
    except ImportError:
        logger.warning("pdfminer.six not installed — skipping %s", path)
        return ""


def load_docx(path: Path) -> str:
    """Extract text from a Word document."""
    try:
        import docx
        doc = docx.Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
    except ImportError:
        logger.warning("python-docx not installed — skipping %s", path)
        return ""


async def load_url(url: str, client: httpx.AsyncClient) -> str:
    """Fetch a webpage and return its visible text (very simple extraction)."""
    try:
        resp = await client.get(url, timeout=15, follow_redirects=True)
        resp.raise_for_status()
        raw = resp.text
        # Strip HTML tags naively — good enough for FAQs/policy pages
        import re
        text = re.sub(r"<[^>]+>", " ", raw)
        text = re.sub(r"\s+", " ", text)
        return text.strip()
    except Exception as e:
        logger.warning("Failed to fetch %s: %s", url, e)
        return ""


def load_file(path: Path) -> str:
    """Dispatch to the correct loader based on file extension."""
    ext = path.suffix.lower()
    if ext in (".txt", ".md"):
        return load_txt(path)
    if ext == ".pdf":
        return load_pdf(path)
    if ext in (".docx", ".doc"):
        return load_docx(path)
    logger.warning("Unsupported file type %s — skipping", path)
    return ""


# ══════════════════════════════════════════════════════════════════════════════
# INGESTION  — walk KB_DIR, embed chunks, upsert to Pinecone
# ══════════════════════════════════════════════════════════════════════════════

async def ingest_knowledge_base(
    kb_dir: Path = KB_DIR,
    batch_size: int = 50,
) -> int:
    """
    Walk *kb_dir*, load every supported file, chunk it, embed the chunks,
    and upsert into Pinecone.

    Also reads *kb_dir/urls.txt* (one URL per line) and indexes each page.

    Returns total number of vectors upserted.
    """
    async with httpx.AsyncClient() as client:
        all_chunks: List[Dict] = []

        # ── 1. Files ──────────────────────────────────────────────────────────
        if not kb_dir.exists():
            logger.warning("KB directory %s does not exist — creating it", kb_dir)
            kb_dir.mkdir(parents=True, exist_ok=True)

        for path in sorted(kb_dir.rglob("*")):
            if path.is_dir() or path.name == "urls.txt":
                continue
            logger.info("Loading file: %s", path)
            text = load_file(path)
            if not text.strip():
                continue
            chunks = chunk_text(text, source=str(path.relative_to(kb_dir)))
            all_chunks.extend(chunks)
            logger.info("  → %d chunks", len(chunks))

        # ── 2. URLs ───────────────────────────────────────────────────────────
        urls_file = kb_dir / "urls.txt"
        if urls_file.exists():
            urls = [u.strip() for u in urls_file.read_text().splitlines() if u.strip()]
            for url in urls:
                logger.info("Fetching URL: %s", url)
                text = await load_url(url, client)
                if not text.strip():
                    continue
                chunks = chunk_text(text, source=url)
                all_chunks.extend(chunks)
                logger.info("  → %d chunks", len(chunks))

        if not all_chunks:
            logger.warning("No content found in KB directory. Add files to %s", kb_dir)
            return 0

        logger.info("Total chunks to embed & upsert: %d", len(all_chunks))

        # ── 3. Embed & Upsert in batches ──────────────────────────────────────
        total_upserted = 0

        for i in range(0, len(all_chunks), batch_size):
            batch = all_chunks[i : i + batch_size]
            texts = [c["text"] for c in batch]

            embeddings = await embed(texts, client)

            vectors = [
                {
                    "id":     chunk["id"],
                    "values": emb,
                    "metadata": {
                        "text":     chunk["text"],
                        "source":   chunk["source"],
                        "chunk_no": chunk["chunk_no"],
                    },
                }
                for chunk, emb in zip(batch, embeddings)
            ]

            await pinecone_upsert(vectors, client)
            total_upserted += len(vectors)
            logger.info(
                "Upserted batch %d/%d (%d vectors)",
                i // batch_size + 1,
                (len(all_chunks) + batch_size - 1) // batch_size,
                len(vectors),
            )

        logger.info("✅ Ingestion complete. Total vectors: %d", total_upserted)
        return total_upserted


# ══════════════════════════════════════════════════════════════════════════════
# RETRIEVAL  — query Pinecone and format chunks for injection
# ══════════════════════════════════════════════════════════════════════════════

async def retrieve(
    query: str,
    top_k: int = TOP_K,
    client: Optional[httpx.AsyncClient] = None,
) -> str:
    """
    Embed *query*, search Pinecone, return formatted context string.

    The returned string is ready to be injected into the system prompt:

        RELEVANT KNOWLEDGE BASE:
        [Source: policies/refund.txt]
        Refunds are processed within 5-7 business days...

        [Source: products/premium.txt]
        Premium plan includes unlimited storage...
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient()

    try:
        embeddings = await embed([query], client)
        if not embeddings:
            return ""

        matches = await pinecone_query(embeddings[0], top_k=top_k, client=client)

        if not matches:
            return ""

        sections = []
        for match in matches:
            meta = match.get("metadata", {})
            source = meta.get("source", "unknown")
            text   = meta.get("text", "")
            score  = match.get("score", 0)
            if score < 0.30:        # skip low-relevance matches
                continue
            sections.append(f"[Source: {source}]\n{text}")

        if not sections:
            return ""

        return "RELEVANT KNOWLEDGE BASE:\n\n" + "\n\n".join(sections)

    except Exception as e:
        logger.error("KB retrieval error: %s", e)
        return ""

    finally:
        if own_client:
            await client.aclose()


# ══════════════════════════════════════════════════════════════════════════════
# KNOWLEDGE BASE MANAGER  — used by main_live.py
# ══════════════════════════════════════════════════════════════════════════════

class KnowledgeBaseManager:
    """
    Stateful helper that keeps a single httpx client alive for the
    lifetime of a call session and caches the last retrieval result to
    avoid redundant embeddings when the query hasn't changed meaningfully.
    """

    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None
        self._last_query:   str = ""
        self._last_context: str = ""

    async def start(self):
        """Open the HTTP client. Call once per call session."""
        self._client = httpx.AsyncClient(timeout=15.0)

    async def stop(self):
        """Close the HTTP client. Call when the call ends."""
        if self._client:
            await self._client.aclose()
            self._client = None

    async def get_context(self, query: str) -> str:
        """
        Return the RAG context string for *query*.

        Cached: if the same query is received twice (e.g. a caller
        repeating themselves) we return the cached result immediately.
        """
        if not query.strip():
            return self._last_context

        # Simple de-duplication: if the new query is very similar to the
        # last one, reuse the cached context rather than making a network
        # call.  "Similar" here = shares 80%+ of words.
        if self._is_similar(query, self._last_query):
            return self._last_context

        context = await retrieve(query, client=self._client)
        self._last_query   = query
        self._last_context = context
        return context

    async def get_startup_context(self) -> str:
        """
        Retrieve broad context at call startup before the caller says
        anything.  Uses a generic query so the agent starts with the most
        commonly needed policy chunks pre-loaded.
        """
        return await self.get_context(
            "company overview products pricing support policies refund"
        )

    # ── helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _is_similar(a: str, b: str, threshold: float = 0.80) -> bool:
        if not a or not b:
            return False
        words_a = set(a.lower().split())
        words_b = set(b.lower().split())
        if not words_a or not words_b:
            return False
        overlap = len(words_a & words_b) / max(len(words_a), len(words_b))
        return overlap >= threshold

    @staticmethod
    def build_enhanced_system_prompt(base_prompt: str, kb_context: str) -> str:
        """
        Combine the static system prompt with the retrieved KB context.

        The KB context is inserted just before the end of the prompt so
        the agent sees it immediately before generating a response.
        """
        if not kb_context:
            return base_prompt

        return (
            f"{base_prompt}\n\n"
            f"{'─' * 60}\n"
            f"{kb_context}\n"
            f"{'─' * 60}\n\n"
            "Use the above knowledge base context to answer accurately. "
            "If the answer is not in the context, say you'll check with the team."
        )


# ══════════════════════════════════════════════════════════════════════════════
# CLI — run standalone to ingest documents
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    if len(sys.argv) < 2:
        print(
            "Usage:\n"
            "  python knowledge_base.py ingest [kb_dir]   — index all documents\n"
            "  python knowledge_base.py query  <question> — test retrieval\n"
        )
        sys.exit(0)

    command = sys.argv[1]

    if command == "ingest":
        kb_path = Path(sys.argv[2]) if len(sys.argv) > 2 else KB_DIR
        print(f"Ingesting from: {kb_path}")
        count = asyncio.run(ingest_knowledge_base(kb_path))
        print(f"Done. {count} vectors upserted.")

    elif command == "query":
        if len(sys.argv) < 3:
            print("Usage: python knowledge_base.py query <question>")
            sys.exit(1)
        question = " ".join(sys.argv[2:])
        print(f"Query: {question}\n")
        result = asyncio.run(retrieve(question))
        print(result if result else "(no relevant context found)")

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)
