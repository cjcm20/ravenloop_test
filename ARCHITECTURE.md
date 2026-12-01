# Arquitectura

> Estado: borrador. Los riesgos y el ADR se completan al final.

## 1. Visión general

Plataforma modular que ingiere documentos de fuentes abiertas (noticias, informes, feeds de amenazas), extrae entidades y relaciones, y responde preguntas citando sus fuentes. Garantías principales:

- **Permisos por documento**: cada documento tiene una lista de grupos con permiso de lectura. El filtro se aplica en la propia consulta SQL de búsqueda, **antes** de llamar al modelo: el modelo nunca ve texto que el grupo no puede leer.
- **Trazabilidad**: toda respuesta indica los `doc_id` y el fragmento que la respaldan, o marca `no_support: true`.
- **Modelo intercambiable**: el proveedor de modelo y el de embeddings se eligen por configuración, detrás de interfaces únicas.
- **Continuidad**: si el modelo falla, se responde con una línea base extractiva sin LLM y el servicio se declara `degraded`.
- **Sin conexión por defecto**: con el mock y el embedder `hashing` todo funciona sin red. Los proveedores en la nube son opcionales.

Este documento distingue lo que **implementa esta entrega** (prueba de concepto, PoC) de la **evolución propuesta**, que no está implementada.

## 2. Diagrama de componentes

```mermaid
flowchart LR
    C[Cliente] -->|POST /documents| API
    C -->|POST /query| API
    C -->|GET /health| API

    subgraph Servicio
      API[API FastAPI<br/>validación del contrato]
      ING[Ingesta<br/>idempotencia id + hash]
      ORQ[Orquestador<br/>permisos → búsqueda → generación → validación]
      IDX[Búsqueda híbrida<br/>texto completo + pgvector<br/>filtro de grupo en SQL]
      EMB[Embedder<br/>hashing / MiniLM ONNX]
      MAL[Acceso a modelos<br/>ModelProvider]
      FB[Línea base extractiva<br/>sin LLM]
      OBS[Observabilidad<br/>logs JSON]
    end

    DB[(PostgreSQL + pgvector<br/>documentos, permisos, fragmentos,<br/>entidades, relaciones)]
    M[Modelo<br/>mock / HTTP / compatible OpenAI]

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
| API | FastAPI async + pydantic | Detrás de una pasarela con autenticación (OIDC) que fija el grupo del usuario |
| Ingesta | Síncrona dentro de la petición | Cola + workers (ver §3.2) |
| Almacenamiento | PostgreSQL + pgvector en docker compose | PostgreSQL gestionado o en alta disponibilidad, con réplicas de lectura |
| Indexación | Texto completo (`tsvector`, español) + similitud vectorial, fusionados en una consulta SQL con el filtro de grupo | Índices HNSW, fragmentación adaptada a documentos largos |
| Embeddings | `hashing` (sin dependencias) y `minilm` (ONNX dentro de la imagen) | Modelo de embeddings servido aparte, compartido entre servicios |
| Orquestación | Función `answer()` propia | Igual; Pydantic AI si el flujo crece hacia agentes con herramientas |
| Modelos | `mock`, `http` y `openai_compatible` | LiteLLM en modo proxy como pasarela hacia cualquier proveedor |
| Observabilidad | Logs JSON estructurados | Langfuse alojado en local (trazas, coste, datasets de evaluación) |

## 3. Decisiones clave

### 3.1 Almacenamiento vectorial / grafo
- **Elegido**: PostgreSQL con `pgvector`, también en la PoC. Documentos, permisos, fragmentos con su vector, entidades y relaciones en la misma base.
- **Por qué**:
  - Un único sistema que operar on-premise y en la nube.
  - El filtro de permisos y la búsqueda ocurren en la misma consulta: aunque el código Python tenga un fallo, la base no devuelve documentos no autorizados.
  - Transacciones e `INSERT ... ON CONFLICT` para la idempotencia.
  - Con el volumen esperado, las relaciones caben como tabla de aristas.
- **Descartado**:
  - Base de grafos dedicada (Neo4j): otro sistema más que operar y licencia comercial para clustering. Se reconsidera si aparecen consultas multi-salto frecuentes.
  - Base vectorial gestionada (Pinecone y similares): no permite on-premise y plantea problemas de soberanía.
  - Base vectorial dedicada (Qdrant, Milvus): válida, pero innecesaria con este volumen. Es la siguiente opción si `pgvector` no escala.
  - Elasticsearch: licencia no OSI. OpenSearch es la alternativa si hace falta búsqueda de texto a gran escala.
  - SQLite o índices en memoria: no soportan varias réplicas del servicio ni búsqueda vectorial nativa.

### 3.2 Mensajería
- **PoC**: ingesta síncrona. 500 docs/min son unos 8 docs/s, asumibles sin cola con el mock.
- **Evolución**: cola con entrega al menos una vez (NATS JetStream o Redis Streams) y workers de extracción. La idempotencia por `id` + hash del contenido hace que una reentrega no duplique efectos.
- **Descartado**: Kafka, por el peso operativo para este volumen.

### 3.3 Modelo de datos
- `documents(id PK, title, text, content_hash, extraction_status, created_at)`
- `document_groups(doc_id, group_name)`: permisos, una fila por grupo con permiso de lectura.
- `chunks(doc_id, position, text, tsv, embedding vector(384), embedder)`: fragmentos indexados. `tsv` es la columna de texto completo; `embedder` indica con qué embedder se generó el vector.
- `entities(doc_id, text, type)` y `relations(doc_id, source, predicate, target)`: cada entidad y relación conserva su `doc_id` para la trazabilidad.
- La unidad de multi-tenancy es el grupo. Toda lectura de contenido pasa por un `JOIN` con `document_groups`.

### 3.4 Embeddings
- Interfaz `Embedder`, elegida con `EMBEDDER`:
  - `hashing`: cada palabra se proyecta en un vector de 384 posiciones y se normaliza. Sin red ni dependencias y siempre con el mismo resultado; es la de los tests. Solo encuentra palabras compartidas, no sinónimos.
  - `minilm`: modelo MiniLM en ONNX con `fastembed` (sin PyTorch), metido en la imagen al construirla para funcionar sin conexión. Preferencia por el modelo multilingüe (los documentos están en español), siempre que la imagen quede por debajo de 500 MB.
- Ambos producen 384 dimensiones: una sola columna `vector(384)`.
- Los vectores de embedders distintos no son comparables. Se guarda el embedder de cada fragmento y cambiar de embedder exige volver a indexar.
- **Búsqueda híbrida**: el ranking de texto completo y el vectorial se combinan con *Reciprocal Rank Fusion* en SQL. El texto completo compensa las limitaciones de `hashing`; el vector, las de las coincidencias exactas.

### 3.5 Capa de acceso a modelos
- Interfaz `ModelProvider` con `extract`, `generate` y `health`, la misma del mock.
- Adaptadores, elegidos con `MODEL_PROVIDER`:

| Adaptador | Cubre |
|---|---|
| `mock` | El modelo de la prueba, ejecutado dentro del servicio |
| `http` | Cualquier servicio con el contrato del mock (`/v1/extract`, `/v1/generate`, `/v1/health`) |
| `openai_compatible` | En local: Ollama, vLLM, llama.cpp, LM Studio, TGI. En la nube: cualquier proveedor con API compatible. También LiteLLM proxy |

- "Compatible OpenAI" es el formato de API que se ha convertido en estándar de facto; no implica usar OpenAI.
- Toda salida del modelo se valida contra el esquema (pydantic) sea cual sea el proveedor: los tipos de entidad desconocidos pasan a `OTHER` y los `doc_ids` que no estaban en el contexto autorizado se ignoran.

### 3.6 Gestión de la IA sin frameworks de orquestación
El flujo de una consulta lo implementa una función `answer()` propia, con pasos explícitos:

1. Validar la entrada y el grupo (403 si el grupo no existe).
2. Buscar en SQL con el filtro de permisos.
3. Montar el contexto con un límite de tamaño, marcando el texto de cada documento como datos y no como instrucciones (defensa contra la inyección de prompts).
4. Generar con el modelo: timeout, reintentos con espera creciente (es una lectura, sin efectos secundarios).
5. Validar la salida: esquema, `doc_ids` dentro del contexto autorizado, y que el fragmento citado exista en el documento.
6. Si el modelo falla, responder con la línea base extractiva y marcar la respuesta con la cabecera `X-Answer-Mode: fallback`.

- Los prompts se guardan versionados en ficheros; la versión queda en los logs de cada respuesta.
- Con modelos reales, `extract` pide JSON conforme a un esquema. Si no lo cumple, se reintenta una vez y después se usan las regex de respaldo.
- **Descartado**: LangChain, LlamaIndex y Haystack. Añaden muchas capas y dependencias que cambian a menudo para un flujo de seis pasos, y ocultan el paso crítico: en qué momento se filtran los permisos. Pydantic AI (ligero, tipado, independiente del proveedor) es la opción si el flujo crece hacia agentes con herramientas.

### 3.7 Observabilidad
- **PoC**: logs JSON por petición con `request_id`, `user`, `group`, `doc_ids`, modo de respuesta (`llm` o `fallback`), latencia y versión del prompt.
- **Evolución**: Langfuse alojado en local (trazas por paso, tokens, coste, datasets de evaluación). Descartado en la PoC por su peso (unos seis contenedores).
- Las trazas contendrían texto de documentos restringidos: el acceso a la herramienta debe limitarse o el contenido enmascararse.
- La observabilidad nunca rompe una petición: los envíos son no bloqueantes y sus fallos se ignoran.

## 4. Cambiar de modelo o proveedor

1. Variables de entorno: `MODEL_PROVIDER`, `MODEL_URL`, `MODEL_NAME`, `MODEL_API_KEY`, `EMBEDDER`. La clave solo llega desde el entorno o un gestor de secretos, nunca desde el repositorio.
2. Una fábrica crea los adaptadores al arrancar. El resto del código solo conoce `ModelProvider` y `Embedder`.
3. Cualquier modelo con API compatible OpenAI se usa sin escribir código. Para el resto (Anthropic, Gemini, Bedrock…), dos vías:
   - un adaptador nuevo más su registro en la fábrica, sin tocar la API ni el orquestador;
   - LiteLLM en modo proxy delante, sin tocar código: el servicio sigue usando `openai_compatible`.
4. Antes de cambiar de modelo se pasa la suite de evaluación (EVALUATION.md) y se comparan calidad, latencia p95 y coste.

## 5. Modos de despliegue

| Modo | Modelo | Embeddings | Observabilidad |
|---|---|---|---|
| Sin conexión (obligatorio) | mock u Ollama/vLLM local | `hashing` o `minilm` dentro de la imagen | Logs JSON; Langfuse local en el futuro |
| Con conexión (opcional) | Proveedores en la nube con su clave | Igual, o un servicio externo | Plataformas en la nube |

Si falta la red en el modo con conexión, el servicio pasa al respaldo en lugar de fallar. Usar proveedores en la nube implica enviar documentos a terceros (ver riesgos de soberanía).

## 6. Riesgos y mitigaciones

_Pendiente: licencias, dependencias, soberanía y coste._

## 7. ADR-001: control de acceso antes de la búsqueda y la generación

_Pendiente._
