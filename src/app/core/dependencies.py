"""Dependencias de las rutas. Los routers las declaran como parámetros y los tests las sustituyen
con app.dependency_overrides, sin tocar el estado de la aplicación."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from app.embedders.base import Embedder
from app.providers.base import ModelProvider


def get_engine(request: Request) -> AsyncEngine:
    return request.app.state.engine


def get_model(request: Request) -> ModelProvider:
    return request.app.state.model


def get_embedder(request: Request) -> Embedder:
    return request.app.state.embedder


EngineDep = Annotated[AsyncEngine, Depends(get_engine)]
ModelDep = Annotated[ModelProvider, Depends(get_model)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
