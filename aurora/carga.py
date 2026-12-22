"""Carga con forma de conversación: N clientes que mandan un turno cada 20 s en promedio.

Complementa al harness, no lo reemplaza. El harness manda todo de golpe (peor caso); aquí cada conversación
empieza en un momento distinto y hace pausas, que es como llega el tráfico a la app.
"""
import asyncio
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import harness_a as H  # noqa: E402


async def pedir(cli, url, cuerpo, ruta="/v1/completions"):
    r = {"ok": False, "ttft": None, "itl": [], "origen": None, "texto": "", "error": ""}
    t0 = time.perf_counter(); ultimo = None
    try:
        async with cli.stream("POST", url + ruta, json=cuerpo) as resp:
            async for l in resp.aiter_lines():
                if not l.startswith("data:") or l[5:].strip() == "[DONE]":
                    continue
                m = json.loads(l[5:])
                if not m.get("choices") or not m["choices"][0].get("text"):
                    continue
                ahora = time.perf_counter()
                if ultimo is None:
                    r["ttft"] = ahora - t0
                else:
                    r["itl"].append(ahora - ultimo)
                ultimo = ahora
                r["origen"] = m.get("origen", "t4"); r["texto"] += m["choices"][0]["text"]
        r["ok"] = r["ttft"] is not None
    except Exception as e:  # noqa: BLE001
        r["error"] = repr(e)[:150]
    r["e2e"] = time.perf_counter() - t0
    return r


async def _conversaciones(url, n, duracion, semilla, ciclo, prefijo, modelo):
    rng = random.Random(semilla)
    prompts = H.construir_prompts(int(n * duracion / ciclo * 2) + n, prefijo_compartido=prefijo, semilla=semilla)
    res = []
    async with httpx.AsyncClient(timeout=120, limits=httpx.Limits(max_connections=n + 10)) as cli:
        # una solicitud previa deja caliente el prefijo, como lo estaría el system prompt en producción
        await pedir(cli, url, _cuerpo(modelo, prompts.pop()))
        fin = time.perf_counter() + duracion

        async def conv():
            await asyncio.sleep(rng.uniform(0, ciclo))
            while time.perf_counter() < fin:
                turno = rng.uniform(0.5 * ciclo, 1.5 * ciclo)
                r = await pedir(cli, url, _cuerpo(modelo, prompts.pop()))
                res.append(r)
                await asyncio.sleep(max(0, turno - r["e2e"]))
        await asyncio.gather(*(conv() for _ in range(n)))
    return res


def _cuerpo(modelo, prompt):
    return {"model": modelo, "prompt": prompt, "max_tokens": H.TOKENS_SALIDA, "temperature": 0, "stream": True,
            "ignore_eos": True}


def resumen(res, slo=0.5):
    t4 = [r for r in res if r["ok"] and r["origen"] == "t4"]
    todas = [r for r in res if r["ok"]]
    itl = [x for r in t4 for x in r["itl"]]
    ms = lambda v, q: round(H._p(v, q) * 1000, 1)  # noqa: E731
    return {"solicitudes": len(res), "sin_respuesta": len(res) - len(todas),
            "ttft_t4_p50_ms": ms([r["ttft"] for r in t4], 50), "ttft_t4_p95_ms": ms([r["ttft"] for r in t4], 95),
            "ttft_todas_p95_ms": ms([r["ttft"] for r in todas], 95),
            "itl_p50_ms": ms(itl, 50), "itl_p95_ms": ms(itl, 95),
            "pct_t4_en_slo": round(100 * sum(r["ttft"] <= slo for r in t4) / max(1, len(t4)), 1),
            "pct_desvio": round(100 * (1 - len(t4) / max(1, len(todas))), 1),
            "origen": dict(Counter(r["origen"] for r in todas))}


def conversaciones(nombre, n, url=H.URL_BASE, duracion=90, corridas=3, ciclo=20.0, prefijo=800, modelo=H.MODELO, slo=0.5,
                   semilla=500):
    """Mediana de `corridas`, igual que el harness. Devuelve una fila lista para el CSV.

    Ojo: hay que cambiar `semilla` cada vez que se repite contra el mismo servidor. Si se repite, la caché reconoce
    los prompts completos (no solo el prefijo) y la latencia sale mejor de lo que es.
    """
    import statistics as st
    rs = []
    for k in range(corridas):
        t0 = time.perf_counter()
        res = H._correr(_conversaciones(url, n, duracion, semilla + 100 * n + k, ciclo, prefijo, modelo))
        s = resumen(res, slo); s["sol_s"] = round(len(res) / duracion, 2); rs.append(s)
        print(f"  {nombre} · {n} conv · corrida {k + 1}: TTFT p95 T4 {s['ttft_t4_p95_ms']} ms · ITL p95 {s['itl_p95_ms']} ms · "
              f"desvío {s['pct_desvio']}% · {time.perf_counter() - t0:.0f} s", flush=True)
    fila = {"nombre": nombre, "conversaciones": n}
    for c in rs[0]:
        fila[c] = sum((Counter(r[c]) for r in rs), Counter()) if c == "origen" else round(st.median(r[c] for r in rs), 2)
    fila["origen"] = dict(fila["origen"])
    fila["ttft_t4_p95_corridas"] = " / ".join(f"{r['ttft_t4_p95_ms']:.0f}" for r in rs)
    return fila


async def _rafaga(url, n, semilla, modelo, prefijo):
    prompts = H.construir_prompts(n + 1, prefijo_compartido=prefijo, semilla=semilla)
    async with httpx.AsyncClient(timeout=120, limits=httpx.Limits(max_connections=n + 10)) as cli:
        await pedir(cli, url, _cuerpo(modelo, prompts.pop()))
        return await asyncio.gather(*(pedir(cli, url, _cuerpo(modelo, p)) for p in prompts))


def rafaga(n, semilla, url=H.URL_BASE, modelo=H.MODELO, prefijo=800, slo=0.5):
    """n solicitudes en el mismo instante, con el prefijo ya en caché y prompts que el servidor no ha visto."""
    return resumen(H._correr(_rafaga(url, n, semilla, modelo, prefijo)), slo)
