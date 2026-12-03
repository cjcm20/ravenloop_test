# Arquitectura

## 1. Visión general

Plataforma modular que ingiere documentos de fuentes abiertas (noticias, informes, feeds de amenazas), extrae entidades y relaciones, y responde preguntas citando sus fuentes. Garantías principales:

- **Permisos por documento**: cada documento tiene una lista de grupos con permiso de lectura. El filtro se aplica en la propia consulta SQL de búsqueda, **antes** de llamar al modelo: el modelo nunca ve texto que el grupo no puede leer (ADR-001).
- **Trazabilidad**: toda respuesta indica los `doc_id` y la frase que la respaldan, o marca `no_support: true`. Cada entidad y relación conserva el documento del que sale.
- **Modelo intercambiable**: el proveedor de modelo y el de embeddings se eligen por configuración, detrás de interfaces únicas.
- **Continuidad**: si el modelo falla, se responde con una línea base extractiva sin LLM y el servicio se declara `degraded`.
- **Sin conexión por defecto**: con el mock y el embedder `hashing` todo funciona sin red.

Este documento distingue lo que **implementa esta entrega** (prueba de concepto, PoC) de la **evolución propuesta**, que no está implementada.

## 2. Diagrama de componentes

```mermaid
flowchart LR
    C[Cliente] -->|POST /documents| API
    C -->|POST /query| API
    C -->|GET /health| API

    subgraph Servicio
      API[API FastAPI<br/>validación del contrato<br/>errores uniformes]
      ING[Ingesta<br/>idempotencia id + hash]
      ORQ[Orquestador<br/>permisos → búsqueda → generación → validación]
      IDX[Búsqueda híbrida<br/>texto completo + pgvector<br/>filtro de grupo en SQL]
      EMB[Embedder<br/>hashing]
      MAL[Acceso a modelos<br/>ModelProvider<br/>timeout y reintentos]
      FB[Línea base extractiva<br/>sin LLM]
      OBS[Observabilidad<br/>logs JSON + request_id]
    end

    DB[(PostgreSQL + pgvector<br/>documentos, permisos, fragmentos,<br/>entidades, relaciones)]
    M[Modelo<br/>mock, HTTP o API compatible OpenAI<br/>p. ej. Ollama local]

    API --> ING
    ING --> MAL
    ING --> EMB
    ING --> DB
    API --> ORQ
    ORQ --> EMB
    ORQ --> IDX --> DB
    ORQ --> MAL --> M
    ORQ -.si el modelo falla.-> FB
    API -.-> OBS
    ORQ -.-> OBS
```

| Componente | Esta entrega (PoC) | Evolución (no implementado) |
|---|---|---|
| API | FastAPI async + pydantic; errores con el esquema del contrato | Detrás de una pasarela con autenticación (OIDC) que fija el grupo del usuario |
| Ingesta | Síncrona dentro de la petición | Cola + workers (ver §3.2) |
| Almacenamiento | PostgreSQL 17 + pgvector en docker compose; SQLAlchemy Core sobre asyncpg; migraciones con Alembic (servicio `migrate`) | PostgreSQL gestionado o en alta disponibilidad, con réplicas de lectura |
| Indexación | Texto completo (`tsvector`, español) + similitud vectorial, fusionados con RRF en una consulta SQL con el filtro de grupo | Fragmentación adaptada a documentos largos; ajuste de la búsqueda vectorial filtrada a gran escala |
| Embeddings | `hashing` (sin dependencias, determinista) | `minilm` (MiniLM en ONNX dentro de la imagen); modelo de embeddings servido aparte |
| Orquestación | Función `answer()` propia | Igual; Pydantic AI si el flujo crece hacia agentes con herramientas |
| Modelos | `mock` (en proceso), `http` (contrato del mock) y `openai_compatible` (probado con Ollama local) | LiteLLM en modo proxy; streaming para medir y reducir el TTFT |
| Observabilidad | Logs JSON con `request_id`, cabecera `X-Answer-Mode`, `/health` | Métricas y alertas (EVALUATION.md §5); Langfuse alojado en local |

## 3. Decisiones clave

### 3.1 Almacenamiento vectorial / grafo
- **Elegido**: PostgreSQL con `pgvector`, también en la PoC. Documentos, permisos, fragmentos con su vector, entidades y relaciones en la misma base.
- **Por qué**:
  - Un único sistema que operar on-premise y en la nube.
  - El filtro de permisos y la búsqueda ocurren en la misma consulta (ADR-001).
  - Transacciones e `INSERT ... ON CONFLICT` para la idempotencia.
  - Con el volumen esperado, las relaciones caben como tabla de aristas.
- **Descartado**:
  - Base de grafos dedicada (Neo4j): otro sistema más que operar y licencia comercial para clustering. Se reconsidera si aparecen consultas multi-salto frecuentes.
  - Base vectorial gestionada (Pinecone y similares): no permite on-premise y plantea problemas de soberanía.
  - Base vectorial dedicada (Qdrant, Milvus): válida, pero innecesaria con este volumen. Es la siguiente opción si `pgvector` no escala.
  - Elasticsearch: licencia no OSI. OpenSearch es la alternativa si hace falta búsqueda de texto a gran escala.
  - SQLite o índices en memoria: no soportan varias réplicas del servicio ni búsqueda vectorial nativa.

### 3.2 Mensajería
- **PoC**: ingesta síncrona. Con el mock se ingieren unos 4200 documentos por minuto en secuencial (EVALUATION.md).
- **Evolución**: con un LLM real la extracción tarda segundos por documento y llegar a 500 por minuto exige paralelizar: cola con entrega al menos una vez (NATS JetStream o Redis Streams) y workers de extracción. La idempotencia por `id` hace que una reentrega no duplique efectos.
- **Descartado**: Kafka, por el peso operativo para este volumen.

### 3.3 Modelo de datos
**Capas**: `domain/` (modelos y errores, sin dependencias de frameworks), `services/` (casos de uso sobre el dominio), `repositories/` (guardan y devuelven modelos de dominio) y `api/` (contrato HTTP de `schemas/` y su traducción al dominio en `api/mappers.py`). `tests/test_architecture.py` comprueba estas reglas leyendo los imports.

**Puertos** (`domain/ports.py`): `ModelProvider`, `Embedder` y `HealthProbe` son lo que el dominio necesita del exterior. `services/` y `api/` dependen de ellos, nunca de `providers/`, `embedders/` ni SQLAlchemy; las implementaciones se montan en `main.py` y llegan por las dependencias de `core/dependencies.py`. Por ejemplo, `/health` recibe una comprobación de la base de datos ya preparada (`repositories/db.py::database_probe`) en lugar del motor de SQLAlchemy.

**Validación en dos niveles**: `schemas/` valida la forma del contrato (tipos, campos obligatorios, longitudes) y devuelve 400 antes de entrar al dominio. Las reglas del documento (campos no vacíos, al menos un grupo, grupos sin duplicados y ordenados, texto de hasta 1 000 000 caracteres) las aplica el propio `Document` al construirse, así que se cumplen también si el documento llega por otra entrada, como un worker de cola. Si las incumple, `InvalidDocument` → 400 `invalid_request`.

**Contrato independiente del dominio**: `schemas/` escribe sus enums y límites de forma literal, sin importarlos del dominio. `tests/test_contract.py` comprueba que coinciden con `openapi.yaml` (enums de `Entity.type`, `DocumentOut.status`, `Health` y el `maxLength` de la pregunta) y con el dominio (tipos de entidad y límite de texto). Así, añadir un tipo de entidad en el dominio no cambia el contrato público en silencio: el test falla hasta que se decide de forma explícita.

El esquema está en `repositories/tables.py` (SQLAlchemy Core) y se aplica con migraciones de Alembic (`migrations/`), que ejecuta el servicio `migrate` con el usuario propietario antes de arrancar la API. `tests/test_migrations.py` comprueba que las tablas y las migraciones describen el mismo esquema. La búsqueda híbrida se escribe en SQL (`text()` con parámetros con nombre): en el lenguaje de SQLAlchemy sería más difícil de leer.

- `groups(name, description)`: grupos válidos. Un grupo desconocido recibe 403 en `/query` y 400 en la ingesta.
- `documents(id, title, text, content_hash, extraction_status, created_at)`: `extraction_status` es `model` o `fallback` (entidades de las regex de respaldo).
- `document_groups(doc_id, group_name)`: permisos, una fila por grupo con permiso de lectura.
- `chunks(doc_id, position, text, tsv, embedding vector(384), embedder)`: el título (posición 0) y una frase por fragmento. `tsv` es la columna de texto completo; `embedder` indica con qué embedder se generó el vector.
- `entities(doc_id, text, type)` y `relations(doc_id, source, predicate, target)`: cada entidad y relación conserva su `doc_id` para la trazabilidad.
- La unidad de multi-tenancy es el grupo. Toda lectura de contenido pasa por un `JOIN` con `document_groups`.
- **Roles**: la API se conecta con un rol (`POSTGRES_APP_USER`) que solo puede leer `groups` y leer e insertar en las demás tablas; no actualiza, no borra ni crea tablas. Migrar y limpiar en tests y evaluación lo hace el propietario. Lo comprueba `tests/test_migrations.py`.

### 3.4 Embeddings
- Puerto `Embedder` (`domain/ports.py`), implementación elegida con `EMBEDDER`. Implementado: `hashing`. Cada palabra (en minúsculas, sin tildes ni palabras vacías) se proyecta en una de 384 posiciones con `blake2b` y el vector se normaliza. Sin red ni dependencias y siempre con el mismo resultado, también entre reinicios. Solo encuentra palabras compartidas, no sinónimos.
- Previsto: `minilm`, modelo MiniLM en ONNX con `fastembed` (sin PyTorch) metido en la imagen al construirla, preferiblemente multilingüe porque los documentos están en español, siempre que la imagen quede por debajo de 500 MB. También produce 384 dimensiones.
- Los vectores de embedders distintos no son comparables: se guarda el embedder de cada fragmento y cambiar de embedder exige volver a indexar.
- **Búsqueda híbrida**: el ranking de texto completo (con semántica "alguna palabra", no "todas") y el vectorial se combinan con *Reciprocal Rank Fusion* (k = 60) en SQL. El texto completo compensa las limitaciones de `hashing`; el vector, las de las coincidencias exactas. Una pregunta sin palabras útiles da el vector cero y solo usa el texto completo.

### 3.5 Capa de acceso a modelos
- Puerto `ModelProvider` en `domain/ports.py`, con `extract`, `generate` y `health`: la interfaz del mock, pero asíncrona. Junto a él, `ModelUnavailable`, el único error que los servicios capturan. Los adaptadores de `providers/` lo implementan; servicios y API solo conocen el puerto.
- Adaptadores, elegidos con `MODEL_PROVIDER`:

| Adaptador | Cubre | Estado |
|---|---|---|
| `mock` | El modelo de la prueba, ejecutado dentro del servicio | Implementado |
| `http` | Cualquier servicio con el contrato del mock (`/v1/extract`, `/v1/generate`, `/v1/health`) | Implementado |
| `openai_compatible` | En local: Ollama, vLLM, llama.cpp, LM Studio, TGI. En la nube: cualquier proveedor con API compatible. También LiteLLM proxy | Implementado; probado con `llama3.2:3b` en Ollama (EVALUATION.md) |

- "Compatible OpenAI" es el formato de API que se ha convertido en estándar de facto; no implica usar OpenAI.
- La fábrica envuelve cada adaptador en `ResilientProvider` (`providers/resilience.py`): timeout (`MODEL_TIMEOUT_S`), reintentos con espera creciente (`MODEL_RETRIES`) y cualquier fallo del proveedor convertido en `ModelUnavailable`. Los servicios llaman al modelo sin saber nada de reintentos. Solo afecta a `extract` y `generate`, que no tienen efectos secundarios, y solo reintenta errores transitorios (red, timeout, 5xx, 408, 429): un rechazo 4xx no se repite y su motivo, tomado de la respuesta del proveedor, queda en el log.
- `MODEL_TEMPERATURE` (0 por defecto, `null` para omitirla): algunos modelos solo aceptan su temperatura por defecto. Probado con un modelo de OpenAI que rechazaba `temperature: 0`.
- Toda salida del modelo se valida sea cual sea el proveedor:
  - extracción: tipos desconocidos → `OTHER`; elementos mal formados y entidades o relaciones cuyo texto no aparece en el documento se descartan;
  - generación: los `doc_ids` que no estaban en el contexto autorizado se ignoran; sin citas válidas se devuelve un mensaje fijo de "sin respaldo".

### 3.6 Gestión de la IA sin frameworks de orquestación
El flujo de una consulta lo implementa `services/query.py::answer()`, con pasos explícitos:

1. Validar la entrada (400) y el grupo (403).
2. Buscar en SQL con el filtro de permisos y recuperar el texto completo de los documentos autorizados.
3. Montar el contexto con un límite (`CONTEXT_MAX_DOCS`, `CONTEXT_MAX_CHARS`). Si no hay documentos relevantes, no se llama al modelo.
4. Generar con timeout y reintentos.
5. Validar la salida: forma, citas dentro del contexto y frase del documento que respalda la respuesta (`snippet`).
6. Si el modelo falla o su salida no es válida, responder con la línea base extractiva. La cabecera `X-Answer-Mode` indica `model`, `fallback` o `no_context`.

- Con modelos reales (`openai_compatible`): prompts versionados en ficheros (`providers/prompts/*.v1.txt`), mensaje de sistema separado de los datos, documentos delimitados con `<documento id="…">` y la orden de ignorar instrucciones dentro de ellos, `temperature: 0` y salida JSON (`response_format: json_object`). Pendiente: registrar la versión del prompt en cada log y usar esquemas JSON estrictos donde el proveedor los soporte.
- **Descartado**: LangChain, LlamaIndex y Haystack. Añaden muchas capas y dependencias que cambian a menudo para un flujo de seis pasos, y ocultan el paso crítico: en qué momento se filtran los permisos. Pydantic AI (ligero, tipado, independiente del proveedor) es la opción si el flujo crece hacia agentes con herramientas.

### 3.7 Observabilidad
- **PoC**: logs JSON de una línea con `request_id` por petición (devuelto en `X-Request-ID`), usuario, grupo, `doc_ids`, modo de respuesta y latencia. Nunca el texto de preguntas ni documentos. `/health` con el estado de la base y del modelo.
- **Evolución**: métricas y alertas (tasa de respaldo, de "sin respaldo", latencia p95; ver EVALUATION.md §5) y trazas por paso con OpenTelemetry o Langfuse alojado en local. Langfuse se descartó en la PoC por su peso (unos seis contenedores).
- Las trazas contendrían texto de documentos restringidos: el acceso a la herramienta debe limitarse o el contenido enmascararse.
- La observabilidad nunca debe romper una petición: los envíos deben ser no bloqueantes y sus fallos ignorarse.

### 3.8 Uso de conexiones a la base de datos
**Regla**: nunca se mantiene una conexión abierta durante trabajo lento (llamada al LLM, embeddings, fragmentación). Los accesos a la base son cortos: una lectura previa para rechazar pronto y una única transacción al final para guardarlo todo de golpe.

| Paso | Ingesta (`services/ingest.py`) | Consulta (`services/query.py`) |
|---|---|---|
| Lectura corta | `precheck`: grupos desconocidos (400) e id existente (409 sin llamar al modelo) | – |
| Trabajo lento, **0 conexiones** | Extracción con el LLM, fragmentación y embeddings | Embedding de la pregunta |
| Base de datos | `save_ingested`: una transacción con documento, grupos, fragmentos, entidades y relaciones | `read()`: una sola conexión para grupo (403), búsqueda y textos autorizados |
| Trabajo lento, **0 conexiones** | – | Generación con el LLM |

- **Los servicios no ven conexiones**: `DocumentRepository` y `SearchRepository` (`repositories/`) abren y devuelven la conexión dentro de cada método o bloque `read()`, así que un servicio no puede retenerla durante el LLM aunque quiera.
- **Lecturas sin transacción** (`AUTOCOMMIT`, mismo pool): SQLAlchemy abriría `BEGIN` y `ROLLBACK` también al leer, dos viajes a la base por conexión. La API nunca actualiza ni borra filas, así que una lectura no necesita aislarse. Las escrituras siguen en una transacción.
- **`pool_pre_ping` activado**: comprueba cada conexión al sacarla del pool (~1 ms). Se mantiene porque, si PostgreSQL se reinicia, descarta las conexiones muertas sin que falle ninguna petición.
- **Coste medido de SQLAlchemy** (mock, mediana de `/query` en la evaluación): ~11,7 ms con asyncpg directo, ~16,3 ms con SQLAlchemy sin ajustes y ~13,8 ms con lecturas sin transacción y una sola conexión por consulta.

- **Por qué la lectura previa en la ingesta y no "nada antes del LLM"**: sin ella, cada reintento o duplicado pagaría la llamada al modelo (segundos y, en la nube, dinero) para acabar en un 409, y un grupo desconocido también. Son milisegundos y la conexión se devuelve antes de llamar al modelo. En la consulta, en cambio, el embedding va primero y un grupo desconocido lo calcula antes de su 403: con `hashing` no cuesta nada, y ahorra una conexión por consulta.
- **Consecuencia**: con el pool por defecto (10 conexiones), las conexiones solo limitan la parte de base de datos de cada petición, que dura milisegundos; las peticiones que esperan al modelo no ocupan ninguna.
- **Verificación**: `tests/test_pool.py` ejecuta 10 ingestas y 10 consultas a la vez con un pool de **una** conexión y un modelo que tarda 0,3 s. Si alguna retuviera la conexión durante el modelo, irían de una en una (≈ 3 s) y el test falla; cumpliendo la regla tardan lo que una sola llamada.
- **Pool agotado**: el pool de SQLAlchemy tiene un tamaño fijo (`DB_POOL_SIZE`) y una espera máxima (`DB_POOL_TIMEOUT_S`); si no queda ninguna conexión libre responde 503 `database_busy` en lugar de esperar sin límite.
- **Pendiente**: con un embedder pesado (`minilm`), los embeddings deben ejecutarse en un hilo aparte (`asyncio.to_thread`) para no bloquear el servidor aunque no usen conexión.

## 4. Cambiar de modelo o proveedor

1. Variables de entorno: `MODEL_PROVIDER`, `MODEL_URL`, `MODEL_NAME`, `MODEL_API_KEY`, `MODEL_TIMEOUT_S`, `MODEL_RETRIES` y `EMBEDDER`. La clave solo llega desde el entorno o un gestor de secretos, nunca desde el repositorio.
2. Una fábrica (`providers/factory.py`, `embedders/factory.py`) crea los adaptadores al arrancar. El resto del código solo conoce `ModelProvider` y `Embedder`.
3. Un servicio con el contrato del mock (`MODEL_PROVIDER=http`) o cualquier modelo con API compatible OpenAI (`MODEL_PROVIDER=openai_compatible`, probado con Ollama) se usa sin escribir código. Para el resto (Anthropic, Gemini, Bedrock…), dos vías:
   - un adaptador nuevo más su registro en la fábrica, sin tocar la API ni el orquestador;
   - LiteLLM en modo proxy delante, sin tocar código: el servicio sigue usando `openai_compatible`.
4. Antes de cambiar de modelo se pasa la suite de evaluación (`docker compose run --rm eval`) y se comparan calidad, latencia p95 y coste.

## 5. Modos de despliegue

| Modo | Modelo | Embeddings | Observabilidad |
|---|---|---|---|
| Sin conexión (obligatorio) | mock u Ollama/vLLM local | `hashing` (o `minilm` dentro de la imagen) | Logs JSON; Langfuse local en el futuro |
| Con conexión (opcional) | Proveedores en la nube con su clave | Igual, o un servicio externo | Plataformas en la nube |

Si falta la red en el modo con conexión, el servicio pasa al respaldo en lugar de fallar. Usar proveedores en la nube implica enviar documentos a terceros (ver §6, soberanía).

## 6. Riesgos y mitigaciones

| Riesgo | Descripción | Mitigación |
|---|---|---|
| **Licencias** | Una dependencia copyleft de red (AGPL) obligaría a publicar el código del servicio; algunos modelos tienen licencias que restringen el uso comercial o el número de usuarios. | Todas las dependencias actuales son permisivas (MIT, BSD, Apache-2.0; ver SECURITY.md S3). Revisión de licencia antes de añadir dependencias o modelos. PostgreSQL y pgvector usan la licencia PostgreSQL. |
| **Dependencias** | Paquetes comprometidos o vulnerables; imágenes base que cambian bajo la misma etiqueta; frameworks de LLM que cambian rápido. | 8 dependencias directas con versión exacta, sin frameworks de orquestación; `pip-audit` sin vulnerabilidades conocidas. Pendiente: hashes, imágenes por digest y auditoría en CI (SECURITY.md S1-S4). |
| **Dependencia de proveedor** | Un proveedor de modelo cambia precios, condiciones o comportamiento, o deja de dar servicio. | Interfaz `ModelProvider` y adaptadores; modelo local como alternativa; evaluación repetible para comparar antes de cambiar; respaldo sin modelo. |
| **Soberanía** | Enviar documentos restringidos a un modelo en la nube los saca del perímetro de la organización y de su jurisdicción. | El modo por defecto no tiene red. Un proveedor en la nube requiere configuración explícita; recomendación: solo con contrato sin retención ni entrenamiento, o solo para grupos con documentos públicos. Todo el almacenamiento es PostgreSQL on-premise o en la nube elegida. |
| **Coste** | El coste del modelo crece con el tamaño del contexto y el volumen; los reintentos lo multiplican. | Límite de contexto (`CONTEXT_MAX_CHARS`); sin documentos relevantes no se llama al modelo; un solo reintento; coste por respuesta correcta medido en la evaluación (≈ 0,044 USD por 1000 con el precio supuesto). Modelo local para volumen alto. |
| **Calidad** | Un modelo que responde con falso respaldo (C10 en EVALUATION.md) o inventa entidades. | Validación de citas y de entidades contra el texto; línea base como referencia; repetir la evaluación con el modelo real antes de sustituir el mock. |
| **Autenticación** | El contrato recibe el grupo en el cuerpo sin autenticación (SECURITY.md A2, A7). | Pasarela con OIDC que fija el grupo a partir de un token firmado; ingesta solo con credenciales de servicio. |
| **Escala** | La búsqueda vectorial con filtro puede perder resultados relevantes cuando el grupo solo puede leer una fracción pequeña de los fragmentos. | Con este volumen no aplica. A escala: escaneo iterativo del índice HNSW de pgvector, o particionar por grupo si los grupos son muy desiguales. |

## 7. ADR-001: control de acceso antes de la búsqueda y la generación

- **Estado**: aceptada e implementada.
- **Fecha**: 1 de diciembre de 2026.

### Contexto
La plataforma es multi-tenant con permisos por documento: el grupo `externo` solo puede leer documentos públicos y `soc` puede leer todos. Una respuesta se redacta a partir de los documentos que se le dan al modelo. Si el modelo recibe un documento, cualquier parte de ese documento puede acabar en la respuesta, aunque después no se cite. Es justo el fallo del PR revisado (REVIEW.md, problema 2): buscar en todo, generar y quitar las fuentes no autorizadas al final.

### Decisión
El filtro de permisos se aplica **dentro de la consulta SQL de búsqueda**: los fragmentos candidatos solo salen de documentos del grupo (`JOIN` con `document_groups` en las dos ramas de la búsqueda híbrida). El texto completo que se pasa al modelo se vuelve a pedir con el mismo filtro. El modelo no recibe nunca texto que el grupo no puede leer, y cualquier cita a un documento que no estaba en su contexto se descarta.

### Alternativas consideradas
| Alternativa | Por qué se descarta |
|---|---|
| Filtrar las fuentes después de generar (el PR revisado) | El contenido no autorizado ya está en la respuesta. Es una fuga, no un control. |
| Buscar en todo y filtrar en Python antes de generar | No hay fuga, pero un fallo en ese código la produce, y los resultados no autorizados desplazan a los autorizados (con `k` fijo, `externo` puede quedarse sin contexto). |
| Un índice o esquema por grupo | Aislamiento fuerte, pero un documento visible para varios grupos se duplica, y cambiar sus permisos exige reindexar. No escala bien con muchos grupos. |
| Seguridad a nivel de fila de PostgreSQL (RLS) | Válida y complementaria: la base aplicaría el filtro aunque una consulta lo olvidara. No se implementa en la PoC por tiempo; es la siguiente capa de defensa propuesta. |

### Consecuencias
- **Positivas**:
  - La garantía no depende del modelo ni del prompt: aunque una inyección de instrucciones tuviera éxito, el modelo no tiene documentos de otros grupos que revelar.
  - Los grupos con menos permisos reciben los mejores resultados de *sus* documentos.
  - Cambiar los permisos de un documento es actualizar `document_groups`, sin reindexar.
- **Negativas**:
  - Cada consulta de búsqueda debe incluir el filtro; un SQL nuevo sin él sería una fuga (motivo para añadir RLS).
  - La búsqueda vectorial filtrada puede perder resultados a gran escala (ver §6, escala).
  - La garantía solo es tan fuerte como la identificación del grupo: hoy el grupo viene del cuerpo de la petición (SECURITY.md A2).

### Verificación
- `tests/test_query.py`: `test_external_group_never_sees_soc_content` (4 secretos del SOC), `test_model_only_receives_authorized_documents` (registra el contexto que recibe el modelo), `test_model_citing_unauthorized_document_is_ignored` y `test_model_down_still_respects_permissions`.
- Evaluación: casos C11 y C12, sin fugas en el sistema con modelo ni en la línea base.
