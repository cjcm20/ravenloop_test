FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/srv/src:/srv/mock-model

WORKDIR /srv

COPY requirements/ requirements/
RUN pip install -r requirements/base.txt

COPY mock-model/ mock-model/
COPY src/ src/
COPY alembic.ini .
COPY migrations/ migrations/

RUN useradd --system --uid 10001 app
USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]


# Imagen de tests: la misma base más pytest y los tests.
FROM base AS test

USER root
RUN pip install -r requirements/dev.txt
COPY data/ data/
COPY openapi.yaml .
COPY tests/ tests/
COPY evaluation/ evaluation/
USER app

CMD ["pytest", "-q", "-p", "no:cacheprovider"]
