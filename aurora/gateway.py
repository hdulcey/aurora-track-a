"""Gateway de Aurora: control de admisión, circuit breaker y respaldo delante de vLLM.

Camino:  T4 propia  ->  API de respaldo (solo con datos anonimizados)  ->  pregunta frecuente más cercana.

Se configura con variables de entorno:
  VLLM_URL, RESPALDO_URL, MODELO
  MAX_EN_CURSO      solicitudes que pueden estar dentro de la T4
  MAX_SIN_TOKEN     solicitudes que pueden estar esperando su primer token (protege el TTFT)
  PALABRAS_RETENIDAS  cuántas palabras espera el filtro de salida antes de mostrar texto (0 = oración completa)
  TTFT_LIMITE_S     si la T4 no saca el primer token en este tiempo, se pasa al respaldo
"""
import asyncio
import json
import os
import re
import time
from collections import Counter

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

from . import anonimizar as A
from . import faq, filtros

VLLM = os.getenv("VLLM_URL", "http://localhost:8000")
RESPALDO = os.getenv("RESPALDO_URL", "http://localhost:8090")
MODELO = os.getenv("MODELO", "Qwen/Qwen2.5-1.5B-Instruct")
MAX_EN_CURSO = int(os.getenv("MAX_EN_CURSO", "24"))
MAX_SIN_TOKEN = int(os.getenv("MAX_SIN_TOKEN", "4"))
TTFT_LIMITE_S = float(os.getenv("TTFT_LIMITE_S", "2.0"))
RETENIDAS = int(os.getenv("PALABRAS_RETENIDAS", "5"))
AGENTE = " Si necesita más ayuda, toque Hablar con un agente en el menú Ayuda."

app = FastAPI()
http = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=1.0), limits=httpx.Limits(max_connections=500))
estado = {"en_curso": 0, "sin_token": 0}
cuenta = Counter()
ttft_t4: list[float] = []


class Breaker:
    """Tres fallas seguidas abren el circuito; a los 15 s deja pasar una solicitud de prueba."""

    def __init__(self, fallas=3, espera_s=15):
        self.max, self.espera, self.n, self.hasta = fallas, espera_s, 0, 0.0

    def cerrado(self) -> bool:
        if self.n < self.max:
            return True
        if time.monotonic() >= self.hasta:
            self.hasta = time.monotonic() + self.espera
            return True
        return False

    def ok(self):
        self.n = 0

    def falla(self):
        self.n += 1
        if self.n >= self.max:
            self.hasta = time.monotonic() + self.espera


b_t4, b_api = Breaker(), Breaker()


async def _sse(url: str, cuerpo: dict, limite_primero: float):
    """Abre un stream SSE y entrega los textos. Falla si el primero no llega a tiempo."""
    async with http.stream("POST", url, json=cuerpo) as r:
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        lineas = r.aiter_lines().__aiter__()
        primero, t0 = True, time.monotonic()
        while True:
            try:
                resta = max(0.01, limite_primero - (time.monotonic() - t0)) if primero else 10
                linea = await asyncio.wait_for(lineas.__anext__(), resta)
            except StopAsyncIteration:
                return
            if not linea.startswith("data:"):
                continue
            dato = linea[5:].strip()
            if dato == "[DONE]":
                return
            ch = json.loads(dato).get("choices") or []
            if ch:
                texto = ch[0].get("text") or (ch[0].get("delta") or {}).get("content") or ""
                if texto:
                    primero = False
                    yield texto


async def responder(ruta: str, cuerpo: dict, texto_para_faq: str | None):
    """Entrega (origen, texto). Nunca termina sin haber dado una respuesta."""
    admitida = (estado["en_curso"] < MAX_EN_CURSO and estado["sin_token"] < MAX_SIN_TOKEN)
    empezo = False
    if admitida and b_t4.cerrado():
        estado["en_curso"] += 1
        estado["sin_token"] += 1
        t0 = time.perf_counter()
        try:
            async for t in _sse(VLLM + ruta, cuerpo, TTFT_LIMITE_S):
                if not empezo:
                    empezo = True
                    estado["sin_token"] -= 1
                    ttft_t4.append(time.perf_counter() - t0)
                yield "t4", t
            if empezo:
                b_t4.ok()
                cuenta["t4"] += 1
                return
        except Exception as e:  # noqa: BLE001
            cuenta[f"falla_t4:{type(e).__name__}"] += 1
            b_t4.falla()
        finally:
            estado["en_curso"] -= 1
            if not empezo:
                estado["sin_token"] -= 1
        if empezo:
            yield "faq", " Se interrumpió la respuesta; se la repito completa. "
    else:
        cuenta["desvio_carga" if not admitida else "desvio_circuito"] += 1

    fuga = A.hay_datos_personales(json.dumps(cuerpo.get("messages", ""), ensure_ascii=False))
    if fuga:
        cuenta["envio_bloqueado"] += 1
    elif b_api.cerrado():
        try:
            dio = False
            async for t in _sse(RESPALDO + ruta, cuerpo, 2.0):
                dio = True
                yield "api", t
            if dio:
                b_api.ok()
                cuenta["api"] += 1
                return
        except Exception as e:  # noqa: BLE001
            cuenta[f"falla_api:{type(e).__name__}"] += 1
            b_api.falla()
    cuenta["faq"] += 1
    if texto_para_faq:
        s, f = faq.buscar(texto_para_faq, 1)[0]
        yield "faq", (f["respuesta"] if s > 0.15 else "En este momento no puedo resolver su consulta.") + AGENTE
    else:
        yield "faq", "En este momento no puedo resolver su consulta." + AGENTE


def _evento(origen: str, texto: str) -> str:
    return "data: " + json.dumps({"choices": [{"index": 0, "text": texto}], "origen": origen}, ensure_ascii=False) + "\n\n"


@app.post("/v1/completions")
async def completions(req: Request):
    """Misma ruta que usa el harness oficial, para medir el gateway con la misma carga."""
    cuerpo = await req.json()

    async def gen():
        async for o, t in responder("/v1/completions", cuerpo, None):
            yield _evento(o, t)
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/chat")
async def chat(req: Request):
    """Recorrido completo: anonimizar, filtrar, buscar, responder, revisar por oración y reinsertar."""
    d = await req.json()
    texto, mapa = A.anonimizar(d["mensaje"], tuple(d.get("nombres", ())))

    async def gen():
        motivo = filtros.entrada(texto)
        if motivo:
            cuenta[f"filtro:{motivo}"] += 1
            yield _evento("filtro", filtros.FIJAS[motivo])
        else:
            cuerpo = {"model": MODELO, "messages": faq.mensajes(texto), "max_tokens": 200, "temperature": 0,
                      "stream": True}
            f = FiltroSalida()
            async for o, t in responder("/v1/chat/completions", cuerpo, texto):
                listo = f.agregar(t)
                if listo:
                    yield _evento(o, A.reinsertar(listo, mapa))
            resto = f.cerrar()
            if resto:
                yield _evento(o, A.reinsertar(resto, mapa))
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


class FiltroSalida:
    """Revisa el texto antes de mostrarlo.

    Las frases prohibidas caben en cuatro palabras, así que basta con retener las últimas cinco: cuando una palabra
    se muestra, ya se vio lo que venía después. Con 0 espera la oración completa, que es lo que decía la Tarea 1.
    """

    def __init__(self):
        self.visto, self.buf, self.saltar = "", "", False

    def agregar(self, t: str, final=False) -> str:
        self.buf += t
        if self.saltar:                       # se descarta el resto de la oración prohibida
            m = re.search(r"[.!?]\s", self.buf)
            if not m:
                return ""
            self.buf, self.saltar = self.buf[m.end():], False
        if filtros.salida_prohibida(self.visto[-60:] + self.buf):
            cuenta["filtro_salida"] += 1
            previo = self.buf[:max((m.end() for m in re.finditer(r"[.!?]\s+", self.buf)), default=0)]
            self.buf, self.visto, self.saltar = "", "", True
            return previo + filtros.FIJAS["inversion"] + " "
        if final:
            corte = len(self.buf)
        elif RETENIDAS:
            ini = [m.start() for m in re.finditer(r"\S+", self.buf)]
            corte = ini[-RETENIDAS] if len(ini) > RETENIDAS else 0
        else:
            corte = max((m.end() for m in re.finditer(r"[.!?]\s+", self.buf)), default=0)
        listo, self.buf = self.buf[:corte], self.buf[corte:]
        self.visto += listo
        return listo

    def cerrar(self) -> str:
        return self.agregar("", final=True)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/metricas")
async def metricas():
    v = sorted(ttft_t4)
    p = lambda q: round(v[min(len(v) - 1, int(len(v) * q))] * 1000) if v else None  # noqa: E731
    return {"cuenta": dict(cuenta), "ttft_t4_p50_ms": p(.5), "ttft_t4_p95_ms": p(.95), **estado}


@app.post("/reiniciar")
async def reiniciar():
    cuenta.clear(); ttft_t4.clear(); b_t4.ok(); b_api.ok()
    return {"ok": True}
