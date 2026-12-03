# Plataforma de análisis documental con IA (prueba técnica)

> **Aviso**: solución a una prueba técnica de un proceso de selección. Es un proyecto personal de evaluación: no es un producto ni código oficial de ninguna empresa, ni está afiliado a ella. Todos los datos son sintéticos y entregados con la prueba, y los riesgos descritos en SECURITY.md se refieren únicamente a esta prueba de concepto.

Servicio que ingiere documentos de fuentes abiertas, extrae entidades y relaciones, y responde preguntas citando sus fuentes, con permisos por documento y grupo. Cumple el contrato de `openapi.yaml` y funciona sin conexión con el modelo simulado de la prueba.

| Documento | Contenido |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Componentes, decisiones, cambio de modelo, riesgos y ADR-001 |
| [EVALUATION.md](EVALUATION.md) | Suite de 12 casos, línea base, métricas, observabilidad y continuidad |
| [SECURITY.md](SECURITY.md) | Amenazas, pruebas, mitigaciones y riesgo residual |
| [REVIEW.md](REVIEW.md) | Revisión crítica del PR generado por IA |

## Puesta en marcha

Requisitos: Docker con Compose 2.24 o posterior (Linux, macOS con Intel o Apple Silicon, o Windows con Docker Desktop). Python 3.12+ solo para el script de carga (sin dependencias); en Linux y macOS suele llamarse `python3`.

```bash
docker compose up --build          # API en http://localhost:8000 (PostgreSQL, migraciones, mock y API)
python scripts/load_data.py        # carga data/ (se puede repetir: los ya cargados dan 409)
```

El servicio `migrate` aplica las migraciones de Alembic antes de que arranque la API. El rol de base de datos de la API (`POSTGRES_APP_USER`) se crea al inicializar el volumen de PostgreSQL: si vienes de una versión anterior, borra el volumen una vez con `docker compose down -v`.

Ejemplos:

```bash
curl -s localhost:8000/health
curl -s localhost:8000/query -H 'Content-Type: application/json' \
  -d '{"user": "ana", "group": "soc", "question": "¿Qué IP está asociada a Zorro Plata?"}'
```

La documentación interactiva de la API está en `http://localhost:8000/docs`.

## Tests y evaluación

```bash
docker compose run --rm --build tests   # 128 tests, base de datos propia y mock en proceso
docker compose run --rm --build eval    # suite de evaluación (EVALUATION.md)
```

Los dos usan su propia base de datos dentro del mismo PostgreSQL, le aplican las migraciones al empezar y no tocan los datos de la API.

## Configuración

`docker compose` carga siempre `.env/.example` (versionado, valores solo para desarrollo local) y, si existe, `.env/.dev` (no versionado), que lo sobrescribe. Fuera de Docker, la aplicación lee `.env/.dev`.

| Variable | Por defecto | Uso |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` | ver `.env/.example` | Propietario de la base: migraciones y mantenimiento. La contraseña no tiene valor por defecto en el código |
| `POSTGRES_APP_USER` / `POSTGRES_APP_PASSWORD` | ver `.env/.example` | Rol de la API: solo lee y escribe filas (no borra, no actualiza, no crea tablas). Sin ellas, la API usa el propietario |
| `DB_POOL_SIZE` / `DB_POOL_TIMEOUT_S` | `10` / `5` | Conexiones del pool y espera máxima por una libre; después, 503 `database_busy` |
| `MODEL_PROVIDER` | `http` | `mock` (en proceso), `http` (servicio con el contrato del mock) u `openai_compatible` (Ollama, vLLM, nube…) |
| `MODEL_URL` | `http://mock-model:9000` | URL del modelo (para `openai_compatible`, la base de la API, p. ej. `…/v1`) |
| `MODEL_NAME` / `MODEL_API_KEY` | vacío | Modelo y clave para `openai_compatible`. La clave, solo en `.env/.dev` o en el entorno |
| `MODEL_TEMPERATURE` | `0` | Temperatura para `openai_compatible`; `null` para no enviarla (modelos que solo aceptan su valor por defecto) |
| `MODEL_TIMEOUT_S` / `MODEL_RETRIES` | `2.0` / `1` | Timeout por llamada y reintentos adicionales (solo errores transitorios: red, 5xx, 408, 429) |
| `EMBEDDER` | `hashing` | Embedder de la búsqueda vectorial |
| `RETRIEVAL_TOP_K` / `CONTEXT_MAX_DOCS` / `CONTEXT_MAX_CHARS` | `8` / `5` / `12000` | Fragmentos buscados y tamaño del contexto del modelo |
| `FALLBACK_ENABLED` | `true` | Si el modelo falla: `true` responde la línea base; `false` devuelve 503 |
| `LOG_LEVEL` | `INFO` | Nivel de los logs JSON |

### Con un modelo local (Ollama)

Con Ollama en el equipo anfitrión, añade a `.env/.dev` y reinicia la API (`docker compose up -d api`):

```
MODEL_PROVIDER=openai_compatible
MODEL_URL=http://host.docker.internal:11434/v1
MODEL_NAME=llama3.2:3b
MODEL_TIMEOUT_S=60
```

En Linux, Ollama escucha por defecto solo en `127.0.0.1`: para que el contenedor llegue a él, arráncalo con `OLLAMA_HOST=0.0.0.0` (el compose ya declara `host.docker.internal`).

Cualquier otro modelo con API compatible OpenAI (vLLM, LM Studio, un proveedor en la nube o LiteLLM) se usa igual, cambiando solo estas variables.

## API

| Endpoint | Respuestas |
|---|---|
| `POST /documents` | 201 ingerido; 409 ya ingerido (mismo cuerpo `DocumentOut`); 400 entrada inválida o grupo desconocido |
| `POST /query` | 200 con `answer`, `sources` (`doc_id` + `snippet`) y `no_support`; 400 entrada inválida; 403 grupo desconocido |
| `GET /health` | 200 con `status` (`ok`, `degraded` sin modelo, `down` sin base de datos) y `model` |

Fuera del esquema del contrato, sin romperlo:
- `X-Answer-Mode` en `/query`: `model`, `fallback` (respondió la línea base sin modelo) o `no_context` (ningún documento autorizado era relevante).
- `X-Request-ID` en todas las respuestas, para cruzarlas con los logs.
- 503 `model_unavailable` solo si `FALLBACK_ENABLED=false`, y 503 `database_busy` si no queda ninguna conexión libre en el pool tras `DB_POOL_TIMEOUT_S`.

## Estructura

```
src/app/
  main.py            app, ciclo de vida, rutas y middleware
  api/               routers (health, documents, query) y mappers.py: contrato HTTP ↔ dominio
  core/              lo transversal: config, errores (traducción a HTTP), dependencias, middleware y logs
  domain/            modelos, errores y puertos (ModelProvider, Embedder, HealthProbe) del dominio y tratamiento de texto, sin frameworks
  schemas/           modelos pydantic del contrato HTTP (solo los usa api/)
  providers/         adaptadores de modelo (mock, http, openai_compatible), prompts y reintentos
  embedders/         embedder hashing y su fábrica
  services/          ingesta, consulta, extracción, fragmentación y línea base
  repositories/      motor de SQLAlchemy, tablas (tables.py) y acceso a datos de documentos y de búsqueda
migrations/          migraciones de Alembic (las aplica el servicio migrate)
tests/               tests de API, permisos, validación, errores, middleware, logs y respaldo
evaluation/          casos y script de evaluación
scripts/load_data.py carga de data/ a través de la API
```

## Decisiones principales

El detalle y las alternativas descartadas están en [ARCHITECTURE.md](ARCHITECTURE.md).

- **Permisos antes de buscar y generar** (ADR-001): el filtro de grupo está dentro de la consulta SQL; el modelo nunca recibe texto que el grupo no puede leer.
- **PostgreSQL + pgvector** para todo: documentos, permisos, fragmentos con su vector, entidades y relaciones. Búsqueda híbrida (texto completo + vectores) fusionada con RRF en una sola consulta.
- **Idempotencia**: si el id ya existe se responde 409 sin volver a llamar al modelo; `INSERT ... ON CONFLICT` resuelve las peticiones simultáneas.
- **La salida del modelo no se da por buena**: se descartan entidades que no aparecen en el texto y citas a documentos que no estaban en el contexto.
- **Continuidad**: si el modelo falla, responde una línea base extractiva sin LLM y `/health` pasa a `degraded`.
- **Orquestación propia** en lugar de LangChain u otros frameworks: seis pasos explícitos y fáciles de auditar.

## Supuestos

- Los grupos válidos son `soc` y `externo` (tabla `groups`). Un grupo desconocido da 403 en `/query` y 400 en la ingesta.
- No hay registro de usuarios: se confía en el grupo que llega en la petición y `user` solo se registra para auditoría (ver limitaciones).
- Mismo `id` con otro contenido: gana la primera versión (409 sin modificar nada, con aviso en el log). Actualizar sería otra operación que el contrato no define.
- Entrada inválida, JSON mal formado o UTF-8 inválido: 400 `invalid_request` (no el 422 por defecto de FastAPI).
- Límites propios: texto de documento hasta 1 000 000 de caracteres; la pregunta, hasta 4000 como fija el contrato.
- Si el modelo falla durante la ingesta, el documento se guarda con las entidades de unas expresiones regulares (IP, hash, dominio) y queda marcado `extraction_status = fallback`.

## Limitaciones

- **Sin autenticación**: el grupo viene del cuerpo de la petición, así que cualquiera puede declararse `soc`; la ingesta tampoco está protegida. Es el principal riesgo (SECURITY.md A2 y A7).
- **Calidad**: con el mock (que no es un LLM) y con la línea base, 11/12; el caso sin respaldo (C10) falla porque contar palabras en común no distingue "habla del tema" de "responde a la pregunta". Con `llama3.2:3b` local también 11/12: resuelve C10, pero falla C04 por un criterio de evaluación demasiado literal.
- **Latencia con un LLM local**: con `llama3.2:3b` en un portátil, el p95 de `/query` es 15,5 s (objetivo: 5 s) y la ingesta, 5 documentos por minuto (referencia: 500). Requiere GPU o un proveedor más rápido, y paralelizar la ingesta.
- **Extracción**: el mock no extrae organizaciones ni lugares; el respaldo con expresiones regulares solo extrae IP, hashes y dominios. No hay tarea de re-extracción para los documentos marcados como `fallback`.
- **Embeddings**: solo `hashing`, que encuentra palabras compartidas, no sinónimos.
- **Modelo colgado**: cada consulta espera unos 4 s antes de pasar al respaldo; no hay cortocircuito.
- **Ingesta síncrona**: suficiente con el mock; con un LLM real haría falta una cola con workers para llegar a 500 documentos por minuto.

### Pendiente

- Evaluación con un proveedor en la nube (el adaptador ya lo admite) y streaming para el TTFT.
- `bootstrap.py`: sacar del `lifespan` de `main.py` la construcción de las piezas (motor, repositorios, proveedor, embedder), para que un worker de cola o la evaluación las monten sin arrancar FastAPI.
- Embedder `minilm` (MiniLM en ONNX).
- Autenticación (OIDC), seguridad a nivel de fila en PostgreSQL, métricas y alertas, cortocircuito del modelo.

## Uso de IA

He usado **Claude Code** (Anthropic) como única herramienta de IA, como asistente durante todo el desarrollo. No he usado otras.

**Qué le pedí**
- Analizar el enunciado y proponer un plan y una arquitectura antes de escribir código.
- Implementar el servicio por pasos, con tests en cada uno, y proponer los mensajes de commit.
- Implementar el adaptador `openai_compatible` y probarlo con mi Ollama local (`llama3.2:3b`).
- Redactar los borradores de ARCHITECTURE.md, EVALUATION.md, SECURITY.md, REVIEW.md y este README, y el script de evaluación.

**Qué corregí o decidí yo**
- **Base de datos**: propuso SQLite para la prueba de concepto; lo cambié por PostgreSQL + pgvector.
- **Modelos**: la propuesta inicial se centraba en adaptadores de OpenAI y Llama; pedí que el diseño sirviera para cualquier modelo y propuse LiteLLM como pasarela futura.
- **Observabilidad**: propuse Langfuse y lo descarté para la prueba por su peso en mi equipo; queda como evolución alojada en local.
- **Embeddings**: decidí tener dos (`hashing` y MiniLM) y elegir durante las pruebas.
- **Estructura del proyecto**: reorganicé el código en `core/`, `schemas/` y `requirements/`, y la configuración en `.env/`.
- **Comportamiento**: elegí responder con la línea base si el modelo falla (en lugar de un 503), que gane la primera versión con un mismo id, y el mismo orden de entidades en las respuestas 201 y 409.
- Revisé cada cambio antes de hacer yo mismo los commits.

**Qué descarté**
- Makefile (uso `docker compose` directamente), Langfuse en la prueba de concepto, LangChain y frameworks similares, actualizar documentos con el mismo id, y SQLite.

**Errores detectados durante el trabajo**
- Un import con el prefijo `src.` (autocompletado del editor) que rompía el contenedor; se corrigió y se añadió `pyproject.toml` para evitarlo.
- Un cuerpo con UTF-8 inválido devolvía un código de error incoherente; se detectó en una prueba manual y se corrigió con un test.
- Un test suponía `no_support` donde el mock responde con un documento público relacionado; se corrigió el test para comprobar lo que importa (que no haya fuga).
- El borrador de arquitectura describía funciones no implementadas; se alineó con el código antes de entregar.

**Qué no delegué**: las decisiones de diseño y de seguridad (dónde se aplican los permisos, qué hacer si el modelo falla, qué riesgos se aceptan), la revisión de los cambios y la responsabilidad de la entrega. Ver también REVIEW.md, "Qué no delegaría en una IA".
