"""Cambia datos personales por marcadores reversibles antes de llamar a cualquier modelo."""
import re

CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
NUMERO = re.compile(r"(?<![\w.,])\d(?:[ -]?\d){8,18}(?![\w])")
NOMBRE = re.compile(r"\b(?i:me llamo|mi nombre es|soy|esposa|esposo|cliente|hijo|hija|mam[aá]|pap[aá])\s+"
                    r"((?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){0,3})")


def cedula_valida(d: str) -> bool:
    """Dígito verificador de la cédula ecuatoriana (módulo 10)."""
    if len(d) != 10 or not (1 <= int(d[:2]) <= 24 or d[:2] == "30") or int(d[2]) > 5:
        return False
    s = 0
    for i, c in enumerate(d[:9]):
        v = int(c) * (2 if i % 2 == 0 else 1)
        s += v - 9 if v > 9 else v
    return (10 - s % 10) % 10 == int(d[9])


def luhn(d: str) -> bool:
    s = 0
    for i, c in enumerate(reversed(d)):
        v = int(c) * (2 if i % 2 else 1)
        s += v - 9 if v > 9 else v
    return s % 10 == 0


def _tipo(d: str) -> str:
    if len(d) == 10 and d.startswith("09") and not cedula_valida(d):
        return "TELEFONO"
    if cedula_valida(d):
        return "CEDULA"
    if 13 <= len(d) <= 19 and luhn(d):
        return "TARJETA"
    return "CUENTA"       # ante la duda, todo número de 9 o más dígitos se tapa


def anonimizar(texto: str, nombres: tuple = ()) -> tuple[str, dict]:
    mapa: dict[str, str] = {}

    def poner(valor, tipo):
        for m, v in mapa.items():
            if v == valor:
                return m
        m = f"[{tipo}_{sum(k.startswith('[' + tipo) for k in mapa) + 1}]"
        mapa[m] = valor
        return m

    texto = CORREO.sub(lambda m: poner(m.group(), "CORREO"), texto)
    texto = NUMERO.sub(lambda m: poner(m.group(), _tipo(re.sub(r"\D", "", m.group()))), texto)
    for n in nombres:
        texto = re.sub(rf"\b{re.escape(n)}\b", lambda m: poner(m.group(), "NOMBRE"), texto, flags=re.I)
    texto = NOMBRE.sub(lambda m: m.group().replace(m.group(1), poner(m.group(1), "NOMBRE")), texto)
    return texto, mapa


def reinsertar(texto: str, mapa: dict) -> str:
    for m, v in mapa.items():
        texto = texto.replace(m, v)
    return texto


def hay_datos_personales(texto: str) -> list[str]:
    """Validador independiente que corre sobre todo lo que va a salir de Aurora."""
    return CORREO.findall(texto) + NUMERO.findall(texto)
