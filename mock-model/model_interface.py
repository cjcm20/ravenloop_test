"""Interfaz minima de proveedor de modelo. Puedes reimplementarla en cualquier lenguaje."""
from abc import ABC, abstractmethod


class ModelProvider(ABC):
    @abstractmethod
    def extract(self, text: str) -> dict:
        """Devuelve {"entities": [{"text","type"}], "relations": [{"source","predicate","target"}]}"""

    @abstractmethod
    def generate(self, question: str, context: list) -> dict:
        """context: [{"doc_id","text"}]. Devuelve {"answer": str, "doc_ids": [str], "no_support": bool}"""

    @abstractmethod
    def health(self) -> bool:
        ...
