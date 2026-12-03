from fastapi import APIRouter, Response

from app.core.dependencies import EmbedderDep, EngineDep, ModelDep
from app.schemas.error import Error
from app.schemas.query import QueryIn, QueryOut
from app.services.query import answer

router = APIRouter()


@router.post(
    "/query",
    response_model=QueryOut,
    responses={400: {"model": Error}, 403: {"model": Error}, 503: {"model": Error}},
)
async def query(body: QueryIn, response: Response, engine: EngineDep, model: ModelDep, embedder: EmbedderDep) -> QueryOut:
    result = await answer(engine, model, embedder, body)
    # Fuera del esquema del contrato: indica si respondió el modelo o la línea base.
    response.headers["X-Answer-Mode"] = result.mode
    return result.out
