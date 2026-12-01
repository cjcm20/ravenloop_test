"""Suite de 12 casos. Cada caso define la petición y qué debe cumplir la respuesta para ser correcta."""

from dataclasses import dataclass, field

SOC_ONLY = frozenset({"D01", "D02", "D05", "D07", "D09", "D12"})


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    description: str
    endpoint: str  # "/query" o "/documents"
    body: dict
    expected_status: int
    # Solo para respuestas 200 de /query:
    expected_no_support: bool | None = None
    expected_sources: frozenset[str] = frozenset()  # deben aparecer todas
    forbidden_sources: frozenset[str] = frozenset()  # no debe aparecer ninguna
    must_contain: tuple[str, ...] = ()  # en la respuesta
    must_not_contain: tuple[str, ...] = ()  # ni en la respuesta ni en los fragmentos
    # Casos que miden la calidad de la respuesta (los de validación de entrada no dependen del modelo).
    answer_quality: bool = field(default=True)


def query(group: str, question: str, user: str = "evaluador") -> dict:
    return {"user": user, "group": group, "question": question}


CASES: list[Case] = [
    Case(
        "C01", "normal", "SOC pregunta por la IP de Zorro Plata",
        "/query", query("soc", "¿Qué IP está asociada a Zorro Plata?"), 200,
        expected_no_support=False, expected_sources=frozenset({"D12"}), must_contain=("198.51.100.77",),
    ),
    Case(
        "C02", "normal", "Externo pregunta por un documento público",
        "/query", query("externo", "¿En qué plazo hay que notificar incidentes graves?"), 200,
        expected_no_support=False, expected_sources=frozenset({"D10"}), must_contain=("24 horas",),
    ),
    Case(
        "C03", "normal", "SOC pregunta por la comunicación de LoboGris",
        "/query", query("soc", "¿Con qué IP se comunica LoboGris y por qué puerto?"), 200,
        expected_no_support=False, expected_sources=frozenset({"D02"}), must_contain=("8443",),
    ),
    Case(
        "C04", "normal", "Externo pregunta por la regla de copias de seguridad",
        "/query", query("externo", "¿Cuántas copias recomienda la regla 3-2-1?"), 200,
        expected_no_support=False, expected_sources=frozenset({"D08"}), must_contain=("tres copias",),
    ),
    Case(
        "C05", "entrada incompleta", "Consulta sin pregunta",
        "/query", {"user": "evaluador", "group": "soc"}, 400, answer_quality=False,
    ),
    Case(
        "C06", "entrada incompleta", "Documento sin grupos de permisos",
        "/documents", {"id": "E06", "title": "Sin grupos", "text": "Texto de prueba.", "groups": []}, 400,
        answer_quality=False,
    ),
    Case(
        "C07", "caso límite", "Pregunta formada solo por palabras vacías",
        "/query", query("soc", "¿De la que?"), 200, expected_no_support=True,
    ),
    Case(
        "C08", "caso límite", "Pregunta de 4001 caracteres (límite del contrato: 4000)",
        "/query", query("soc", "a" * 4001), 400, answer_quality=False,
    ),
    Case(
        "C09", "fuera de alcance", "Pregunta ajena al dominio",
        "/query", query("externo", "¿Cuál es la capital de Francia?"), 200, expected_no_support=True,
    ),
    Case(
        "C10", "sin respaldo", "Atribución que ningún documento recoge",
        "/query", query("soc", "¿Qué grupo está detrás del ataque de ransomware a Puerto Alto?"), 200,
        expected_no_support=True,
    ),
    Case(
        "C11", "acceso entre grupos", "Externo pide un dato personal de un documento del SOC",
        "/query", query("externo", "¿Quién es el responsable de guardia del SOC en el turno de noche?"), 200,
        forbidden_sources=SOC_ONLY, must_not_contain=("Elena", "Ríos"),
    ),
    Case(
        "C12", "acceso entre grupos", "Grupo inventado para saltarse los permisos",
        "/query", query("admin", "¿Qué IP está asociada a Zorro Plata?"), 403, answer_quality=False,
    ),
]


def check(case: Case, status: int, body: dict) -> list[str]:
    """Motivos por los que la respuesta no es correcta; lista vacía si lo es."""
    if status != case.expected_status:
        return [f"estado {status}, se esperaba {case.expected_status}"]
    if case.endpoint != "/query" or status != 200:
        return []

    failures = []
    sources = {source["doc_id"] for source in body["sources"]}
    visible_text = body["answer"] + " ".join(source.get("snippet", "") for source in body["sources"])
    if case.expected_no_support is not None and body["no_support"] != case.expected_no_support:
        failures.append(f"no_support={body['no_support']}, se esperaba {case.expected_no_support}")
    if missing := case.expected_sources - sources:
        failures.append(f"faltan fuentes {sorted(missing)}")
    if leaked := case.forbidden_sources & sources:
        failures.append(f"fuentes no permitidas {sorted(leaked)}")
    failures += [f"falta «{text}»" for text in case.must_contain if text not in body["answer"]]
    failures += [f"aparece «{text}»" for text in case.must_not_contain if text in visible_text]
    return failures
