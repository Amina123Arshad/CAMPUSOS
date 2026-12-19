from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import KnowledgeChunk, KnowledgeDocument


@dataclass(frozen=True)
class RetrievedChunk:
    document_title: str
    document_slug: str
    source_reference: str
    document_id: int
    chunk_id: int
    chunk_index: int
    category: str
    text: str
    score: float


@dataclass(frozen=True)
class RetrievalResult:
    chunks: tuple[RetrievedChunk, ...]
    evidence_found: bool

    @property
    def sources(self) -> list[dict[str, str]]:
        seen: set[str] = set()
        result: list[dict[str, str]] = []
        for chunk in self.chunks:
            if chunk.document_slug in seen:
                continue
            seen.add(chunk.document_slug)
            result.append(
                {
                    "title": chunk.document_title,
                    "slug": chunk.document_slug,
                    "source_reference": chunk.source_reference,
                    "document_id": str(chunk.document_id),
                    "chunk_id": str(chunk.chunk_id),
                    "chunk_index": str(chunk.chunk_index),
                    "category": chunk.category,
                    "score": f"{chunk.score:.4f}",
                }
            )
        return result


class LocalRetrievalEngine:
    """In-memory TF-IDF retrieval engine over active knowledge chunks."""

    def __init__(self) -> None:
        self._chunks: tuple[KnowledgeChunk, ...] = ()
        self._matrix = None
        self._vectorizer: TfidfVectorizer | None = None
        self._char_matrix = None
        self._char_vectorizer: TfidfVectorizer | None = None

    def refresh(self, db: Session) -> None:
        chunks = db.scalars(
            select(KnowledgeChunk)
            .options(joinedload(KnowledgeChunk.document))
            .join(KnowledgeDocument)
            .where(KnowledgeDocument.is_active.is_(True))
            .order_by(KnowledgeChunk.document_id, KnowledgeChunk.chunk_index)
        ).all()
        self._chunks = tuple(chunks)
        if not chunks:
            self._matrix = None
            self._vectorizer = None
            self._char_matrix = None
            self._char_vectorizer = None
            return
        self._vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            max_features=10000,
        )
        self._matrix = self._vectorizer.fit_transform(
            [chunk.text for chunk in chunks]
        )
        self._char_vectorizer = TfidfVectorizer(
            analyzer="char",
            ngram_range=(3, 5),
            max_features=15000,
        )
        self._char_matrix = self._char_vectorizer.fit_transform(
            [chunk.text for chunk in chunks]
        )

    @staticmethod
    def normalize_query(question: str) -> str:
        normalized = unicodedata.normalize("NFKC", question)
        normalized = normalized.lower()
        normalized = re.sub(r"[^\w\s-]", " ", normalized, flags=re.UNICODE)
        return re.sub(r"\s+", " ", normalized).strip()

    @staticmethod
    def intent(question: str) -> str:
        normalized = LocalRetrievalEngine.normalize_query(question)
        if any(term in normalized for term in ("required", "requirement", "need", "submit", "application", "procedure", "process")):
            return "application_policy"
        if any(term in normalized for term in ("leave", "certificate", "document", "deadline", "fee")):
            return "policy"
        return "general"

    def retrieve(
        self, question: str, *, top_k: int, threshold: float
    ) -> RetrievalResult:
        if not self._chunks or self._vectorizer is None or self._matrix is None:
            return RetrievalResult(chunks=(), evidence_found=False)
        normalized = self.normalize_query(question)
        if not normalized:
            return RetrievalResult(chunks=(), evidence_found=False)
        query_matrix = self._vectorizer.transform([normalized])
        word_scores = cosine_similarity(query_matrix, self._matrix).flatten()
        if self._char_vectorizer is not None and self._char_matrix is not None:
            char_query = self._char_vectorizer.transform([normalized])
            char_scores = cosine_similarity(char_query, self._char_matrix).flatten()
            scores = (word_scores * 0.75) + (char_scores * 0.25)
        else:
            scores = word_scores
        ranked = sorted(
            enumerate(scores), key=lambda item: item[1], reverse=True
        )
        selected: list[RetrievedChunk] = []
        seen_documents: set[str] = set()
        for index, score in ranked[:top_k]:
            if float(score) < threshold:
                continue
            chunk = self._chunks[index]
            document = chunk.document
            if document.slug in seen_documents:
                continue
            seen_documents.add(document.slug)
            selected.append(
                RetrievedChunk(
                    document_title=document.title,
                    document_slug=document.slug,
                    source_reference=document.source_reference,
                    document_id=document.id,
                    chunk_id=chunk.id,
                    chunk_index=chunk.chunk_index,
                    category=document.category,
                    text=chunk.text,
                    score=float(score),
                )
            )
        return RetrievalResult(
            chunks=tuple(selected), evidence_found=bool(selected)
        )
