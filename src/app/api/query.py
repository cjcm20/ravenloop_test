from fastapi import APIRouter, Response

from app.api.mappers import to_query_out, to_question
from app.core.dependencies import EmbedderDep, ModelDep, SearchDep
from app.schemas.error import Error
from app.schemas.query import QueryIn, QueryOut
from app.services.query import answer

router = APIRouter()


@router.post(
    "/query",
    response_model=QueryOut,
    responses={400: {"model": Error}, 403: {"model": Error}, 503: {"model": Error}},
)
async def query(body: QueryIn, response: Response, search: SearchDep, model: ModelDep, embedder: EmbedderDep) -> QueryOut:
    result = await answer(search, model, embedder, to_question(body))
    # Fuera del esquema del contrato: indica si respondió el modelo o la línea base.
    response.headers["X-Answer-Mode"] = result.mode
    return to_query_out(result.answer)
