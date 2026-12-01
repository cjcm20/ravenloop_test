# Revisión crítica: PR #42 "Asistente documental con RAG y consulta de tickets"

**Veredicto: cambios obligatorios antes de fusionar.** Hay un secreto de producción expuesto y una fuga de información entre grupos; además, la evaluación no sostiene la afirmación de "listo para producción".

La revisión se hace sobre el diff incluido en `review/pr_ia.md`. La descripción del PR está generada por IA, así que cada afirmación se contrasta con el código y no se da por buena.

## Escala de gravedad

| Gravedad | Significado |
|---|---|
| **Crítica** | Daño inmediato si se fusiona (fuga de datos o credenciales). Bloquea el merge y puede exigir respuesta a incidente. |
| **Alta** | Incumple un requisito (contrato, permisos, legal) o invalida una decisión. Bloquea el merge. |
| **Media** | Defecto real con impacto acotado. Debe corregirse en este PR o con tarea comprometida. |
| **Baja** | Mejora o higiene. |

## Resumen

| # | Problema | Gravedad |
|---|---|---|
| 1 | Clave de API de producción en el código | Crítica |
| 2 | Filtro de permisos después de generar: la respuesta filtra contenido de documentos no autorizados | Crítica |
| 3 | Dependencia AGPL-3.0 de origen no verificado | Alta |
| 4 | Reintentos de tickets que duplican efectos y bloquean hasta ~56 s | Alta |
| 5 | Evaluación sobre los mismos datos usados para ajustar el prompt | Alta |
| 6 | "Listo para producción" con cinco pruebas manuales | Alta |
| 7 | La respuesta incumple el contrato (`sources` y `no_support`) | Alta |
| 8 | La descripción no coincide con el diff | Alta |
| 9 | Proveedor externo fijado en el código: soberanía y configuración | Media |
| 10 | `group` sin validar y `user` sin uso | Media |
| 11 | Sin manejo de errores, timeouts ni trazas en `answer()` | Media |
| 12 | Búsqueda global con `k=5`: los documentos ajenos desplazan a los autorizados | Media |
| 13 | URL interna de tickets en el código | Baja |

## Detalle

### 1. Clave de API de producción en el código — Crítica
- **Evidencia**: `app/config.py`, `MODEL_API_KEY = "sk-live-9f3a..."`. El prefijo `sk-live` indica una clave real de producción.
- **Riesgo**: cualquiera con acceso al repositorio (o a una copia, un fork o un log de CI) puede usar la cuenta del proveedor: coste, abuso y acceso a lo que la cuenta permita. Borrarla en un commit posterior no la elimina del historial.
- **Cómo verificarlo**: `gitleaks detect` o `trufflehog git` sobre todo el historial; revisar en el panel del proveedor el uso de la clave desde la fecha del commit.
- **Corrección**: rotar la clave **de inmediato** (es lo único que cierra el riesgo); leerla de una variable de entorno o de un gestor de secretos; añadir un escáner de secretos en pre-commit y en CI. Purgar el historial (`git filter-repo`) es secundario: la clave ya debe considerarse comprometida.

### 2. Filtro de permisos después de generar — Crítica
- **Evidencia**: `app/query.py`. `index.search(question, k=5)` busca en **todos** los documentos; el contexto completo va al modelo; solo después se quitan de `sources` los documentos que el grupo no puede leer.
- **Riesgo**: `result["answer"]` se redacta con texto de documentos no autorizados y se devuelve igualmente. Quitar la fuente oculta la procedencia, no el contenido. Peor aún: cuando todas las fuentes se filtran, la respuesta se devuelve con `no_support: true`, es decir, el contenido sale marcado como "sin respaldo".
- **Cómo verificarlo**: test de API con el grupo `externo` preguntando "¿Qué IP está asociada a Zorro Plata?" (dato solo en D12, del SOC). La respuesta no debe contener `198.51.100.77`. Con este código y el modelo simulado de la prueba, la contiene: el mock elige la frase de D12 y la devuelve con `no_support: true`. Complementar con un modelo simulado que registre el contexto recibido y comprobar que solo incluye documentos del grupo.
- **Corrección**: filtrar **antes** de buscar, dentro de la propia consulta al índice, para que el modelo nunca reciba texto no autorizado; además, descartar cualquier `doc_id` devuelto por el modelo que no estuviera en el contexto. Es la decisión central de nuestra solución (ver ADR-001 en `ARCHITECTURE.md` y `tests/test_query.py`).

### 3. Dependencia AGPL-3.0 de origen no verificado — Alta
- **Evidencia**: la descripción añade `aglpdf` (AGPL-3.0) para `app/pdf.py`, justificada con "mejora la calidad frente a las alternativas".
- **Riesgo legal**: la AGPL obliga a ofrecer el código fuente a quien use el software **a través de la red** si se modifica (sección 13). Para un servicio que se despliega para terceros puede ser incompatible con la política de licencias de la organización.
- **Riesgo de cadena de suministro**: es un nombre poco conocido y muy parecido a otros; puede ser un paquete abandonado o un *typosquatting*.
- **Cómo verificarlo**: `pip-licenses` sobre el entorno; revisar en PyPI el mantenedor, la antigüedad, las descargas y el repositorio de origen; pedir el benchmark que respalda "mejora la calidad" (no lo hay en el PR); consulta al equipo legal.
- **Corrección**: alternativa con licencia permisiva (por ejemplo `pypdf`, BSD) salvo aprobación legal explícita; si se mantiene, fijar versión y hash. La mejora de calidad debe demostrarse con datos.

### 4. Reintentos de tickets que duplican efectos — Alta
- **Evidencia**: `app/tickets.py`.
- **Problemas**:
  - **Duplicados**: si el servidor crea el ticket pero la respuesta llega tarde (timeout), el bucle lo vuelve a crear. Hasta 5 tickets por incidencia. No hay clave de idempotencia.
  - **Reintenta lo que no debe**: cualquier respuesta no OK, incluidos 400/401/403/422 que nunca van a funcionar, se reintenta al instante y sin espera.
  - **No reintenta lo que debe**: `requests.ConnectionError` no se captura y aborta en el primer intento.
  - **Bloqueo**: en el peor caso, 5 × 5 s de timeout + 1+2+4+8+16 s de espera ≈ **56 s**, muy por encima del objetivo de 5 s. `time.sleep` además bloquea el hilo (o el bucle de eventos si el servidor es asíncrono).
- **Cómo verificarlo**: servidor de tickets simulado que crea el ticket y responde tras 6 s → contar tickets creados (esperado 1, real hasta 5). Otro que responde 400 → contar intentos (esperado 1).
- **Corrección**: cabecera `Idempotency-Key` estable por incidencia (o búsqueda previa por clave externa); reintentar solo errores transitorios (timeout, conexión, 429, 5xx) con espera exponencial y *jitter*; límite de tiempo total; crear el ticket de forma asíncrona (cola) fuera de la petición del usuario.

### 5. Evaluación sobre los datos de ajuste — Alta
- **Evidencia**: `eval/run_eval.py` usa `labeled_40.json`, "mismos ejemplos usados para ajustar el prompt".
- **Riesgo**: es medir sobre el conjunto de entrenamiento: el 92 % mide cuánto se ha adaptado el prompt a esos 40 casos, no cómo generaliza. Además:
  - Con n = 40, el intervalo de confianza del 95 % para 37/40 va aproximadamente del 80 % al 97 %, incluso sin el sesgo anterior.
  - Se llama "precisión" a lo que es una tasa de acierto, y `answer_ok` no está definido: no se sabe qué cuenta como correcto.
  - "La calidad mejora un 30 %" no indica respecto a qué, con qué métrica ni sobre qué datos.
  - No mide lo que más riesgo tiene: fugas entre grupos, preguntas sin respaldo y fuera de alcance.
- **Cómo verificarlo**: separar un conjunto de prueba que no se use para ajustar; publicar `answer_ok`; comparar con una línea base; repetir con varias semillas o versiones de prompt.
- **Corrección**: evaluación con conjunto reservado, casos de seguridad y línea base, con intervalos de confianza. Ver `EVALUATION.md`.

### 6. "Listo para producción" con cinco pruebas manuales — Alta
- **Evidencia**: sección "Pruebas".
- **Riesgo**: no hay tests automatizados de permisos, contrato, errores del modelo ni reintentos. Ninguno de los problemas 1, 2, 4 y 7 lo habría detectado una prueba manual de "respuesta coherente".
- **Cómo verificarlo**: la propia ausencia de tests en el diff; ejecutar los tests descritos en este documento.
- **Corrección**: tests automatizados en CI como condición de merge, empezando por los de permisos entre grupos.

### 7. La respuesta incumple el contrato — Alta
- **Evidencia**: `sources` es una lista de cadenas (`["D01"]`), pero el contrato exige `[{"doc_id", "snippet"}]`. `no_support` se calcula a partir de las fuentes filtradas y se ignora el `no_support` que devuelve el modelo: si el modelo dice "sin respaldo" pero cita un documento, se responde `no_support: false`.
- **Cómo verificarlo**: validar respuestas contra `openapi.yaml` (por ejemplo con `schemathesis`); test con un modelo simulado que devuelva `no_support: true` con un `doc_id`.
- **Corrección**: construir la respuesta con el esquema del contrato y respetar la señal de "sin respaldo" del modelo.

### 8. La descripción no coincide con el diff — Alta
- **Evidencia**:
  - Se anuncia `app/pdf.py`, que no aparece en el diff.
  - El resumen dice que `/query` "crea un ticket de seguimiento si procede", pero `answer()` no llama a `create_ticket`.
- **Riesgo**: quien revisa se fía de la descripción y aprueba algo distinto de lo que se fusiona. O falta código en el diff, o la descripción describe cambios que no existen.
- **Cómo verificarlo**: comparar la lista de ficheros cambiados (`git diff --stat`) con la sección "Cambios", y cada afirmación del resumen con el código.
- **Corrección**: el autor revisa y corrige la descripción; si `/query` debe crear tickets, hay que decidir cuándo y hacerlo fuera de la petición de lectura (una consulta no debería tener efectos secundarios).

### 9. Proveedor externo fijado en el código — Media
- **Evidencia**: `MODEL_PROVIDER = "externo"` y `MODEL_URL` fijos en `app/config.py`.
- **Riesgo**: todos los documentos del contexto, incluidos los internos, se envían a un tercero (soberanía de datos y cumplimiento). Cambiar de modelo exige tocar código, en contra del requisito de modelos intercambiables por configuración, y no es posible el modo sin conexión.
- **Cómo verificarlo**: revisar el flujo de datos con el responsable de protección de datos; comprobar que el servicio arranca con otro proveedor cambiando solo variables de entorno.
- **Corrección**: proveedor, URL y clave por variables de entorno; adaptador por proveedor detrás de una interfaz; posibilidad de modelo local.

### 10. `group` sin validar y `user` sin uso — Media
- **Evidencia**: `answer(user, group, question)` no comprueba que `group` exista ni usa `user`.
- **Riesgo**: un grupo inexistente o mal escrito no produce el 403 del contrato, sino una respuesta vacía indistinguible de "no hay información". Sin `user` no hay auditoría de quién consultó qué.
- **Cómo verificarlo**: test con `group: "admin"` → se espera 403.
- **Corrección**: validar el grupo contra una lista de grupos conocidos; registrar usuario, grupo y documentos citados. A medio plazo, tomar el grupo de un token firmado (OIDC) en lugar del cuerpo.

### 11. Sin manejo de errores, timeouts ni trazas — Media
- **Evidencia**: `model.generate` no tiene timeout ni captura de errores; `result["answer"]` y `result["doc_ids"]` se leen sin validar.
- **Riesgo**: un modelo lento o caído deja la petición colgada o devuelve 500; una respuesta mal formada provoca `KeyError`. No hay forma de saber qué pasó.
- **Cómo verificarlo**: test con un modelo simulado que tarda 10 s, lanza una excepción o devuelve `{}`.
- **Corrección**: timeout y reintentos acotados (la generación es una lectura y se puede repetir), validación del esquema de salida, respaldo sin modelo y logs estructurados con identificador de petición.

### 12. Búsqueda global con `k=5` — Media
- **Evidencia**: `index.search(question, k=5)` sobre todos los documentos.
- **Riesgo**: además de la fuga (problema 2), si los 5 mejores resultados son de documentos no autorizados, el grupo `externo` se queda sin contexto aunque existan documentos públicos relevantes: peor calidad para los grupos con menos permisos.
- **Cómo verificarlo**: pregunta que coincida con muchos documentos del SOC y con uno público; comprobar que el público llega al contexto de `externo`.
- **Corrección**: se resuelve con el filtro previo del problema 2.

### 13. URL interna de tickets en el código — Baja
- **Evidencia**: `TICKETS_URL = "https://tickets.interno.example/api"`.
- **Riesgo**: revela infraestructura interna y obliga a tocar código para cada entorno.
- **Corrección**: variable de entorno.

## Qué no delegaría en una IA

La IA es útil para redactar código repetitivo, proponer tests, resumir un diff o hacer una primera pasada de revisión, **siempre que una persona verifique el resultado**. Este PR muestra justo lo contrario: una descripción generada que afirma cosas que el código no hace. No delegaría:

- **El diseño y la revisión del control de acceso.** Dónde se aplica el filtro de permisos es la decisión que separa un sistema seguro de uno con fugas (problema 2). Una persona debe entenderla, justificarla y revisar cada cambio que la toque.
- **La gestión de secretos y la respuesta a incidentes.** Decidir si una clave está comprometida, rotarla y evaluar el impacto.
- **Las decisiones legales y de licencias**, como aceptar una dependencia AGPL.
- **La definición de la evaluación y la lectura de sus resultados.** Qué es una respuesta correcta, qué datos se reservan y qué umbral es aceptable. Una IA que ajusta y evalúa sobre los mismos datos produce exactamente el 92 % de este PR.
- **La afirmación de que algo está listo para producción** y la aprobación final del merge. La responsabilidad es de una persona.
- **La descripción final del PR.** Puede redactarla una IA, pero quien la firma debe contrastarla con el diff.
