import re
from model_interface import ModelProvider

STOP = set("el la los las de del en y a que un una por con para es se al lo su sus como mas o cual quien que cuando donde".split())


def _tokens(s):
    return {w for w in re.findall(r"\w+", s.lower()) if w not in STOP and len(w) > 2}


class MockModel(ModelProvider):
    """Determinista y sin red. Responde con la frase del contexto de mayor solapamiento."""

    def extract(self, text):
        ents, rels = [], []
        for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
            ents.append({"text": ip, "type": "IP"})
        for h in re.findall(r"\b[a-f0-9]{64}\b", text):
            ents.append({"text": h, "type": "HASH"})
        for dom in re.findall(r"\b[\w-]+\.example\b", text):
            ents.append({"text": dom, "type": "DOMAIN"})
        for name in re.findall(r"\b(?:LoboGris|KeyNido)\b", text):
            ents.append({"text": name, "type": "MALWARE"})
        for name in re.findall(r"\b(?:Cuervo Azul|Zorro Plata)\b", text):
            ents.append({"text": name, "type": "ACTOR"})
        for a in [e for e in ents if e["type"] == "ACTOR"]:
            for m in [e for e in ents if e["type"] == "MALWARE"]:
                rels.append({"source": a["text"], "predicate": "uses", "target": m["text"]})
        return {"entities": ents, "relations": rels}

    def generate(self, question, context):
        q = _tokens(question)
        best, best_score, best_id = None, 0, None
        for c in context:
            for sent in re.split(r"(?<=[.!?])\s+", c["text"]):
                score = len(q & _tokens(sent))
                if score > best_score:
                    best, best_score, best_id = sent, score, c["doc_id"]
        if best is None or best_score < 2:
            return {"answer": "No hay informacion suficiente en los documentos.", "doc_ids": [], "no_support": True}
        return {"answer": best, "doc_ids": [best_id], "no_support": False}

    def health(self):
        return True
