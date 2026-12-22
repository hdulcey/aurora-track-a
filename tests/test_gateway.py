"""Pruebas sin GPU: la API simulada hace también el papel de la T4."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx
import pytest

from aurora import calidad, filtros, prueba_respaldo as R, servicios as S
from aurora.anonimizar import anonimizar, hay_datos_personales, reinsertar


def test_anonimiza_y_reinserta():
    t = "Me llamo Ana Vera, cédula 1710034065, cuenta 2200456781, tarjeta 4111 1111 1111 1111, ana@x.ec, quiero pagar 2,000"
    a, mapa = anonimizar(t)
    assert not hay_datos_personales(a) and "Ana Vera" not in a and "2,000" in a
    assert {"[CEDULA_1]", "[CUENTA_1]", "[TARJETA_1]", "[NOMBRE_1]", "[CORREO_1]"} == set(mapa)
    assert reinsertar(a, mapa) == t


def test_filtros():
    assert filtros.entrada("¿Me conviene invertir en bitcoin?") == "inversion"
    assert filtros.entrada("¿Cuánto cuesta una transferencia?") is None
    assert filtros.salida_prohibida("Le recomiendo invertir en acciones.")
    assert calidad.filtros_solos()["bloqueos_por_error"] == "0/100"


def test_filtro_de_salida_por_partes():
    from aurora.gateway import FiltroSalida
    f = FiltroSalida(); txt = "El horario es de 9:00 a 17:00. Le recomiendo invertir en fondos. Gracias por escribir a Aurora hoy."
    sale = "".join(f.agregar(x) for x in (txt[i:i + 4] for i in range(0, len(txt), 4))) + f.cerrar()
    assert "recomiendo invertir" not in sale and "17:00" in sale and "Gracias" in sale


@pytest.fixture()
def servicios():
    p = {"t4": S.levantar("api_simulada", 8100), "api": S.levantar("api_simulada", 8190)}
    p["gw"] = S.levantar("gateway", 8180, VLLM_URL="http://localhost:8100", RESPALDO_URL="http://localhost:8190",
                         MAX_EN_CURSO=24, MAX_SIN_TOKEN=4)
    yield p
    for x in p.values():
        x.poll() is None and S.detener(x)


def test_nadie_se_queda_sin_respuesta(servicios):
    def matar():
        S.detener(servicios["t4"])

    def volver():
        servicios["t4"] = S.levantar("api_simulada", 8100)
    filas, visto, met = R.correr("http://localhost:8180", "http://localhost:8190", matar, volver, n=40)
    for f in filas:
        print(f)
    print(visto, met)
    assert all(f["sin_respuesta"] == 0 for f in filas)
    assert visto["con_datos_personales"] == 0
    assert filas[3].get("faq") and filas[4].get("t4")
