"""Búsqueda de preguntas frecuentes (TF-IDF de palabras y trigramas) y armado del prompt."""
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

DATOS = Path(__file__).resolve().parent.parent / "datos"
SISTEMA = (DATOS / "prompt_sistema.txt").read_text(encoding="utf-8").strip()
FAQ = json.loads((DATOS / "faq.json").read_text(encoding="utf-8"))
VACIAS = set("a al ante con cual cuando como cuanto de del desde donde el en es esta hay hasta la las lo los me mi mis "
             "no o para por puedo que se si sin su sus tengo un una y ya yo".split())


def normalizar(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _terminos(t: str) -> Counter:
    palabras = [p for p in re.findall(r"[a-z0-9]+", normalizar(t)) if p not in VACIAS]
    return Counter(palabras + [f"#{p[i:i + 4]}" for p in palabras for i in range(max(1, len(p) - 3))])


_docs = [_terminos((f["pregunta"] + " ") * 2 + f["respuesta"]) for f in FAQ]
_idf = {t: math.log(1 + len(_docs) / n) for t, n in Counter(t for d in _docs for t in d).items()}


def _vector(c: Counter) -> dict:
    v = {t: (1 + math.log(n)) * _idf.get(t, 0) for t, n in c.items()}
    norma = math.sqrt(sum(x * x for x in v.values())) or 1
    return {t: x / norma for t, x in v.items()}


_vecs = [_vector(d) for d in _docs]


def buscar(pregunta: str, k: int = 3) -> list[tuple[float, dict]]:
    q = _vector(_terminos(pregunta))
    pares = [(sum(x * v.get(t, 0) for t, x in q.items()), i) for i, v in enumerate(_vecs)]
    return [(s, FAQ[i]) for s, i in sorted(pares, key=lambda p: (-p[0], p[1]))[:k]]


def mensajes(pregunta: str) -> list[dict]:
    """El system prompt va primero y nunca cambia: eso es lo que permite reutilizar su prefill."""
    frag = "\n".join(f"- {f['pregunta']} {f['respuesta']}" for _, f in buscar(pregunta))
    return [{"role": "system", "content": SISTEMA},
            {"role": "user", "content": f"Preguntas frecuentes:\n{frag}\n\nMensaje del cliente: {pregunta}"}]
