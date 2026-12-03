"""Traducción entre el contrato HTTP (schemas/) y el dominio (domain/models.py)."""

from app.domain.models import Answer, Document, IngestResult, Question
from app.schemas import documents as doc_schema
from app.schemas import query as query_schema


def to_document(body: doc_schema.DocumentIn) -> Document:
    return Document(id=body.id, title=body.title, text=body.text, groups=tuple(body.groups))


def to_document_out(result: IngestResult) -> doc_schema.DocumentOut:
    return doc_schema.DocumentOut(
        id=result.document_id,
        status="ingested" if result.created else "already_ingested",
        entities=[doc_schema.Entity(text=e.text, type=e.type) for e in result.entities],
        relations=[
            doc_schema.Relation(source=r.source, predicate=r.predicate, target=r.target) for r in result.relations
        ],
    )


def to_question(body: query_schema.QueryIn) -> Question:
    return Question(user=body.user, group=body.group, text=body.question)


def to_query_out(answer: Answer) -> query_schema.QueryOut:
    return query_schema.QueryOut(
        answer=answer.text,
        sources=[query_schema.Source(doc_id=s.doc_id, snippet=s.snippet) for s in answer.sources],
        no_support=answer.no_support,
    )
