"""API de respaldo SIMULADA. Habla el mismo protocolo que la real, con latencia y fallas controladas.

No mide a ningún proveedor: sirve para probar el gateway sin enviar nada a internet ni gastar en llamadas.
Además revisa todo lo que recibe y cuenta los datos personales que hayan llegado sin anonimizar.
"""
import asyncio
import json
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .anonimizar import hay_datos_personales

app = FastAPI()
modo = {"valor": "ok"}
visto = {"solicitudes": 0, "con_datos_personales": 0}
TTFT = float(os.getenv("API_TTFT_S", "0.35"))


@app.post("/modo/{m}")
async def cambiar(m: str):
    modo["valor"] = m
    return modo


@app.get("/visto")
async def ver():
    return visto


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/v1/{ruta:path}")
async def completar(ruta: str, req: Request):
    if modo["valor"] == "caida":
        return JSONResponse({"error": "caída simulada"}, 503)
    c = await req.json()
    visto["solicitudes"] += 1
    visto["con_datos_personales"] += bool(hay_datos_personales(json.dumps(c.get("messages", ""), ensure_ascii=False)))

    async def gen():
        await asyncio.sleep(TTFT)
        for i in range(40):
            yield "data: " + json.dumps({"choices": [{"text": "respuesta simulada " if i else "Respaldo: "}]}) + "\n\n"
            await asyncio.sleep(0.02)
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")
