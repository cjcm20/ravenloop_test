from fastapi import APIRouter, Request, Response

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
async def create_document(doc: DocumentIn, request: Request, response: Response) -> DocumentOut:
    state = request.app.state
    result, created = await ingest_document(state.pool, state.model, state.embedder, doc)
    if not created:
        response.status_code = 409
    return result
