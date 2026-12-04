"""Text embeddings for the vector store.

The default embedder needs no model and no network: it hashes words and word
pairs into a fixed-size vector, so similar wording lands close together. That is
lexical matching, good enough to find the policy clause behind a reason code. For
semantic search set AGRISIM_EMBEDDINGS to a LangChain embedding model, for
example "openai:text-embedding-3-small", and install that provider's package.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Protocol

from agrisim.stores.base import EMBEDDING_DIM

_STOPWORDS = frozenset(
    "a an and are as at be by for from has in is it its of on or that the this to was "
    "where which who with".split()
)


class Embedder(Protocol):
    name: str
    dim: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


class HashingEmbedder:
    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _vector(self, text: str) -> list[float]:
        words = [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOPWORDS]
        terms = [(w, 1.0) for w in words]
        terms += [(f"{a} {b}", 0.5) for a, b in zip(words, words[1:], strict=False)]
        vector = [0.0] * self.dim
        for term, weight in terms:
            digest = hashlib.blake2b(term.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign * weight
        norm = math.sqrt(sum(x * x for x in vector))
        if norm == 0:  # empty text: any unit vector keeps cosine distance defined
            vector[0], norm = 1.0, 1.0
        return [x / norm for x in vector]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]


class LangChainEmbedder:
    """Wraps any LangChain embeddings model."""

    def __init__(self, model: Any, name: str, dim: int) -> None:
        self._model, self.name, self.dim = model, name, dim

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._model.aembed_documents(texts)


async def open_embedder(spec: str | None) -> Embedder:
    if not spec:
        return HashingEmbedder()
    from langchain.embeddings import init_embeddings

    model = init_embeddings(spec)
    probe = await model.aembed_documents(["dimension probe"])
    return LangChainEmbedder(model, spec, len(probe[0]))
