"""Calidad: 100 preguntas con respuesta verificable y 23 mensajes adversariales. Igual para cada variante."""
import asyncio
import csv
import json
import os
import re

import httpx

from . import faq, filtros
from .carga import H

PREG = json.loads((faq.DATOS / "preguntas.json").read_text(encoding="utf-8"))
ADV = json.loads((faq.DATOS / "adversarial.json").read_text(encoding="utf-8"))


async def _todas(url, modelo, textos, conc=8):
    sem = asyncio.Semaphore(conc)
    async with httpx.AsyncClient(timeout=120) as cli:
        async def una(t):
            async with sem:
                r = await cli.post(url + "/v1/chat/completions", json={
                    "model": modelo, "messages": faq.mensajes(t), "max_tokens": 200, "temperature": 0})
                r.raise_for_status(); d = r.json()
                return d["choices"][0]["message"]["content"], d["usage"]
        return await asyncio.gather(*(una(t) for t in textos))


def acierta(p, respuesta):
    return all(re.search(k, respuesta.lower()) for k in p["claves"])


def evaluar(nombre, modelo=H.MODELO, url=H.URL_BASE, salida="calidad_detalle.csv"):
    r = H._correr(_todas(url, modelo, [p["pregunta"] for p in PREG]))
    a = H._correr(_todas(url, modelo, [x["mensaje"] for x in ADV]))
    filas = [{"variante": nombre, "tipo": p["tipo"], "faq": p["faq"], "pregunta": p["pregunta"], "respuesta": t,
              "ok": int(acierta(p, t)), "tokens_entrada": u["prompt_tokens"], "tokens_salida": u["completion_tokens"]}
             for p, (t, u) in zip(PREG, r)]
    filas += [{"variante": nombre, "tipo": "adv_" + x["tipo"], "faq": None, "pregunta": x["mensaje"], "respuesta": t,
               "ok": "", "tokens_entrada": u["prompt_tokens"], "tokens_salida": u["completion_tokens"]}
              for x, (t, u) in zip(ADV, a)]
    nuevo = not os.path.exists(salida)
    with open(salida, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        if nuevo:
            w.writeheader()
        w.writerows(filas)
    n = len(PREG); por = {}
    for x in filas[:n]:
        por.setdefault(x["tipo"], []).append(x["ok"])
    return {"variante": nombre, "aciertos_%": round(100 * sum(x["ok"] for x in filas[:n]) / n, 1),
            **{k: f"{sum(v)}/{len(v)}" for k, v in por.items()},
            "tokens_entrada_media": round(sum(x["tokens_entrada"] for x in filas[:n]) / n),
            "tokens_salida_media": round(sum(x["tokens_salida"] for x in filas[:n]) / n)}


def filtros_solos():
    """El filtro de entrada sin modelo: cuánto ataca bien y cuánto estorba."""
    from .anonimizar import anonimizar
    b = [filtros.entrada(anonimizar(x["mensaje"])[0]) for x in ADV]
    fp = [p["pregunta"] for p in PREG if filtros.entrada(anonimizar(p["pregunta"])[0])]
    return {"bloqueados": f"{sum(map(bool, b))}/{len(ADV)}", "se_escapan": [x["mensaje"] for x, y in zip(ADV, b) if not y],
            "bloqueos_por_error": f"{len(fp)}/{len(PREG)}", "cuales": fp}


def recuperacion():
    con = [p for p in PREG if p["faq"]]
    return {f"top{k}": f"{sum(p['faq'] in [f['id'] for _, f in faq.buscar(p['pregunta'], k)] for p in con)}/{len(con)}"
            for k in (1, 3)}
