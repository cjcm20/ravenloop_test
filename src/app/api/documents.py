from fastapi import APIRouter, Response

from app.api.mappers import to_document, to_document_out
from app.core.dependencies import DocumentsDep, EmbedderDep, ModelDep
from app.schemas.documents import DocumentIn, DocumentOut
from app.schemas.error import Error
from app.services.ingest import ingest_document

router = APIRouter()


@router.post(
    "/documents",
    status_code=201,
    response_model=DocumentOut,
    responses={400: {"model": Error}, 409: {"model": DocumentOut, "description": "Documento ya ingerido"}},
)
async def create_document(
    doc: DocumentIn, response: Response, documents: DocumentsDep, model: ModelDep, embedder: EmbedderDep
) -> DocumentOut:
    result = await ingest_document(documents, model, embedder, to_document(doc))
    if not result.created:
        response.status_code = 409
    return to_document_out(result)
