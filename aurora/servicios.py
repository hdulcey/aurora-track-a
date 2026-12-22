"""Levanta y detiene el gateway y la API simulada desde el notebook."""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def levantar(modulo: str, puerto: int, **env):
    with socket.socket() as c:       # un servicio viejo en el puerto contestaría /health y falsearía la medición
        if c.connect_ex(("localhost", puerto)) == 0:
            raise RuntimeError(f"El puerto {puerto} ya está ocupado: detengan el servicio anterior.")
    log = open(RAIZ / f"{modulo}.log", "a")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", f"aurora.{modulo}:app", "--port", str(puerto),
                          "--log-level", "warning"], cwd=RAIZ, stdout=log, stderr=log,
                         env={**os.environ, **{k: str(v) for k, v in env.items()}})
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://localhost:{puerto}/health", timeout=1)
            return p
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    raise RuntimeError(f"{modulo} no arrancó; revisar {modulo}.log")


def detener(p):
    p.terminate(); p.wait(20)
