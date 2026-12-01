from fastapi import APIRouter, Request, Response

from app.schemas.error import Error
from app.schemas.query import QueryIn, QueryOut
from app.services.query import answer

router = APIRouter()


@router.post(
    "/query",
    response_model=QueryOut,
    responses={400: {"model": Error}, 403: {"model": Error}, 503: {"model": Error}},
)
async def query(body: QueryIn, request: Request, response: Response) -> QueryOut:
    state = request.app.state
    result = await answer(state.pool, state.model, state.embedder, body)
    # Fuera del esquema del contrato: indica si respondió el modelo o la línea base.
    response.headers["X-Answer-Mode"] = result.mode
    return result.out
