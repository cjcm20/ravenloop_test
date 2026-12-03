"""Errores esperados del dominio. No conocen HTTP: core/errors.py decide el código de respuesta."""


class DomainError(Exception):
    """Base de los errores que el cliente puede provocar o que el servicio comunica a propósito."""


class GroupNotAuthorized(DomainError):
    def __init__(self, group: str) -> None:
        super().__init__(f"Grupo no autorizado: {group}")
        self.group = group


class UnknownGroups(DomainError):
    def __init__(self, groups: list[str]) -> None:
        super().__init__(f"Grupos desconocidos: {', '.join(groups)}")
        self.groups = groups


class AnswerUnavailable(DomainError):
    """El modelo no está disponible y el respaldo está desactivado (FALLBACK_ENABLED=false)."""

    def __init__(self) -> None:
        super().__init__("El modelo no está disponible")


class InvalidDocument(DomainError):
    """El documento incumple sus reglas (campos vacíos, sin grupos, texto demasiado largo)."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Documento inválido: " + "; ".join(problems))
        self.problems = problems
