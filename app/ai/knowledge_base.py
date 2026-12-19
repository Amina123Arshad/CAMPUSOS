from __future__ import annotations

import hashlib
import re
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import KnowledgeChunk, KnowledgeDocument

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"
SOURCE_SPECS = {
    "character_certificate.md": (
        "character-certificate-procedure",
        "Character Certificate Procedure",
        "character_certificate",
    ),
    "leave_application.md": (
        "leave-application-procedure",
        "Leave Application Procedure",
        "leave",
    ),
    "general_document_request.md": (
        "general-document-request-procedure",
        "General Document Request Procedure",
        "document_request",
    ),
    "academic_administration.md": (
        "academic-administration-guidelines",
        "Academic Administration Guidelines",
        "academic_administration",
    ),
    "student_services.md": (
        "student-services-and-administrative-support",
        "Student Services and Administrative Support",
        "student_services",
    ),
}


def clean_markdown(text: str) -> str:
    """Strip basic Markdown formatting while preserving plain policy text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_`>]", "", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def chunk_text(
    text: str, target_words: int = 500, overlap_words: int = 75
) -> list[tuple[str, int, int]]:
    """Split text into overlapping word windows paired with character offsets."""
    if target_words <= overlap_words or overlap_words < 0:
        raise ValueError("target_words must exceed overlap_words")
    matches = list(re.finditer(r"\S+", text))
    if not matches:
        return []
    chunks: list[tuple[str, int, int]] = []
    start = 0
    step = target_words - overlap_words
    while start < len(matches):
        end = min(start + target_words, len(matches))
        chunk_matches = matches[start:end]
        chunks.append(
            (
                " ".join(match.group(0) for match in chunk_matches),
                chunk_matches[0].start(),
                chunk_matches[-1].end(),
            )
        )
        if end == len(matches):
            break
        start += step
    return chunks


def ingest_knowledge_base(
    session_factory: sessionmaker[Session],
    knowledge_dir: Path = KNOWLEDGE_DIR,
) -> dict[str, int]:
    """Ingest or refresh local demonstration policy Markdown files into SQLite."""
    report = {"ingested": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    with session_factory.begin() as db:
        for filename, (slug, title, category) in SOURCE_SPECS.items():
            path = knowledge_dir / filename
            try:
                raw = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                report["skipped"] += 1
                continue
            content = clean_markdown(raw)
            if not content:
                report["skipped"] += 1
                continue
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            document = db.scalar(
                select(KnowledgeDocument).where(KnowledgeDocument.slug == slug)
            )
            if document and document.content_sha256 == digest:
                report["unchanged"] += 1
                continue

            if document is None:
                document = KnowledgeDocument(
                    slug=slug,
                    title=title,
                    category=category,
                    source_reference=filename,
                    content=content,
                    content_sha256=digest,
                    is_active=True,
                )
                db.add(document)
                db.flush()
                report["ingested"] += 1
            else:
                document.title = title
                document.category = category
                document.source_reference = filename
                document.content = content
                document.content_sha256 = digest
                document.is_active = True
                db.execute(
                    delete(KnowledgeChunk).where(
                        KnowledgeChunk.document_id == document.id
                    )
                )
                report["updated"] += 1

            db.add_all(
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=index,
                    text=chunk,
                    start_offset=start,
                    end_offset=end,
                )
                for index, (chunk, start, end) in enumerate(chunk_text(content))
            )
    return report
