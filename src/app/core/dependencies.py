"""Dependencias de las rutas. Los routers las declaran como parámetros y los tests las sustituyen
con app.dependency_overrides, sin tocar el estado de la aplicación."""

from typing import Annotated

import asyncpg
from fastapi import Depends, Request

from app.embedders.base import Embedder
from app.providers.base import ModelProvider


def get_pool(request: Request) -> asyncpg.Pool:
    return request.app.state.pool


def get_model(request: Request) -> ModelProvider:
    return request.app.state.model


def get_embedder(request: Request) -> Embedder:
    return request.app.state.embedder


PoolDep = Annotated[asyncpg.Pool, Depends(get_pool)]
ModelDep = Annotated[ModelProvider, Depends(get_model)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
