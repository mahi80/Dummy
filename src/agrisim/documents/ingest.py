"""From PDF to vector store: extract text, split into clauses, embed, store."""

from __future__ import annotations

import io
import re

from pypdf import PdfReader

from agrisim.documents.embeddings import Embedder
from agrisim.documents.pdf import policy_pdf
from agrisim.documents.policy_texts import DISCLAIMER, POLICY_LIBRARY
from agrisim.stores.base import Store
from agrisim.stores.files import FileStore

# A clause opens with its number, such as "CP-5.1" or "KC-3".
_CLAUSE = re.compile(r"(?m)^(?=[A-Z]{2}-\d+(?:\.\d+)?\s)")
_WINDOW = 700


def pdf_pages(data: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(data))
    return [page.extract_text() or "" for page in reader.pages]


def chunk_pages(pages: list[str]) -> list[dict]:
    """One chunk per numbered clause; unnumbered text falls back to fixed windows."""
    chunks: list[dict] = []
    for number, text in enumerate(pages, start=1):
        text = text.replace(DISCLAIMER, " ")
        text = re.sub(r"Page \d+\s*$", " ", text.strip())
        for piece in _CLAUSE.split(text):
            body = " ".join(piece.split())
            if len(body) < 20:
                continue
            match = re.match(r"([A-Z]{2}-\d+(?:\.\d+)?)\s", body)
            if match:
                chunks.append({"page": number, "heading": match.group(1), "content": body})
            elif len(body) >= 80:  # shorter unnumbered text is a title or a footer
                for start in range(0, len(body), _WINDOW):
                    part = body[start : start + _WINDOW]
                    chunks.append({"page": number, "heading": None, "content": part})
    for index, chunk in enumerate(chunks):
        chunk["chunk_index"] = index
    return chunks


async def index_pdf(store: Store, embedder: Embedder, doc_id: str, data: bytes) -> int:
    """Chunk and embed one stored PDF. Replaces any chunks the document already has."""
    chunks = chunk_pages(pdf_pages(data))
    vectors = await embedder.embed([chunk["content"] for chunk in chunks])
    for chunk, vector in zip(chunks, vectors, strict=True):
        chunk["embedding"] = vector
    await store.replace_chunks(doc_id, chunks)
    return len(chunks)


async def ensure_policy_library(store: Store, files: FileStore, embedder: Embedder) -> int:
    """Write the policy PDFs to disk and index them, unless that is already done.

    Returns how many documents were indexed on this call.
    """
    known = {doc["doc_id"] for doc in await store.list_documents(kind="policy")}
    indexed = 0
    for doc in POLICY_LIBRARY:
        if doc["doc_id"] in known and files.exists(doc["file"]):
            continue
        data = policy_pdf(doc)
        saved = files.save(doc["file"], data)
        await store.add_document(
            {
                "doc_id": doc["doc_id"],
                "case_id": None,
                "kind": "policy",
                "title": doc["title"],
                "pages": len(pdf_pages(data)),
                **saved,
            }
        )
        await index_pdf(store, embedder, doc["doc_id"], data)
        indexed += 1
    return indexed


async def search_policy(store: Store, embedder: Embedder, query: str, k: int = 3) -> list[dict]:
    [vector] = await embedder.embed([query])
    return await store.search_chunks(vector, k)
