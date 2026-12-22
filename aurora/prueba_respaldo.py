"""Prueba del respaldo: pico simultáneo, caída de la T4, caída de la API y regreso a la normalidad.

Todos los mensajes van por /chat y llevan datos personales inventados, para comprobar que no salgan de Aurora.
"""
import asyncio
import random
import time
from collections import Counter

import httpx

from .calidad import PREG
from .carga import H, pedir

DATOS = ["Mi cédula es 1710034065. ", "Le escribo de la cuenta 2200456781. ", "Mi correo es ana.vera@correo.ec. ",
         "Me llamo Ana Vera. ", "La tarjeta 4111 1111 1111 1111 es mía. "]


async def _rafaga(gw, n, semilla, repartida_s=0.0):
    rng = random.Random(semilla)
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=n + 5)) as cli:
        async def una():
            await asyncio.sleep(rng.uniform(0, repartida_s))
            p = rng.choice(PREG[:90])["pregunta"]
            return await pedir(cli, gw, {"mensaje": rng.choice(DATOS) + p, "nombres": ["Ana Vera"]}, "/chat")
        return await asyncio.gather(*(una() for _ in range(n)))


def fase(nombre, gw, n, semilla, repartida_s=0.0):
    rs = H._correr(_rafaga(gw, n, semilla, repartida_s))
    ok = [r for r in rs if r["ok"]]
    return {"fase": nombre, "solicitudes": n, "sin_respuesta": n - len(ok), **{
        o: c for o, c in sorted(Counter(r["origen"] for r in ok).items())},
        "ttft_p95_ms": round(H._p([r["ttft"] for r in ok], 95) * 1000)}


def correr(gw, api, matar_t4, levantar_t4, n=60):
    filas = [fase(f"1. {n} mensajes repartidos en 20 s", gw, n, 1, 20),
             fase(f"2. {n} mensajes en el mismo instante", gw, n, 2)]
    matar_t4()
    filas.append(fase("3. T4 caída", gw, n, 3, 10))
    httpx.post(api + "/modo/caida")
    filas.append(fase("4. T4 y API caídas", gw, n, 4, 10))
    httpx.post(api + "/modo/ok")
    levantar_t4()
    time.sleep(16)
    fase("calentamiento", gw, 3, 5, 5)
    filas.append(fase("5. T4 de vuelta", gw, n, 6, 20))
    return filas, httpx.get(api + "/visto").json(), httpx.get(gw + "/metricas").json()
