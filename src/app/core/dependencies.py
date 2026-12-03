"""Dependencias de las rutas. Los routers las declaran como parámetros y los tests las sustituyen
con app.dependency_overrides, sin tocar el estado de la aplicación."""

from typing import Annotated

from fastapi import Depends, Request

from app.domain.ports import Embedder, HealthProbe, ModelProvider
from app.repositories.documents import DocumentRepository
from app.repositories.search import SearchRepository


def get_database_probe(request: Request) -> HealthProbe:
    return request.app.state.database_probe


def get_documents(request: Request) -> DocumentRepository:
    return request.app.state.documents


def get_search(request: Request) -> SearchRepository:
    return request.app.state.search


def get_model(request: Request) -> ModelProvider:
    return request.app.state.model


def get_embedder(request: Request) -> Embedder:
    return request.app.state.embedder


DatabaseProbeDep = Annotated[HealthProbe, Depends(get_database_probe)]
DocumentsDep = Annotated[DocumentRepository, Depends(get_documents)]
SearchDep = Annotated[SearchRepository, Depends(get_search)]
ModelDep = Annotated[ModelProvider, Depends(get_model)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
