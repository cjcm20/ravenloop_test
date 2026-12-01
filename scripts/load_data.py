"""Carga los documentos de data/ en el servicio a través de POST /documents.

Uso: python scripts/load_data.py [URL_BASE]        (por defecto http://localhost:8000)

Solo usa la biblioteca estándar. Se puede ejecutar varias veces: los documentos ya cargados
responden 409 y no cuentan como error. Sale con código 1 si algún documento falla.
"""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def post_document(base_url: str, document: dict) -> tuple[int, dict]:
    request = urllib.request.Request(
        f"{base_url}/documents",
        data=json.dumps(document).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def main() -> int:
    base_url = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))

    failures = 0
    for entry in manifest["documents"]:
        document = json.loads((DATA_DIR / entry["file"]).read_text(encoding="utf-8"))
        if sorted(document["groups"]) != sorted(entry["groups"]):
            print(f"{entry['id']}: aviso, los grupos del fichero no coinciden con manifest.json")
        try:
            status, body = post_document(base_url, document)
        except urllib.error.URLError as error:
            print(f"No se puede conectar con {base_url}: {error.reason}")
            return 1
        if status in (201, 409):
            print(f"{entry['id']}: {status} {body['status']}, {len(body.get('entities', []))} entidades")
        else:
            failures += 1
            print(f"{entry['id']}: {status} {body}")

    print(f"{len(manifest['documents']) - failures} de {len(manifest['documents'])} documentos cargados")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
