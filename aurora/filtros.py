"""Filtros de entrada y de salida: asesoría de inversión, datos de terceros e inyección de instrucciones."""
import re

from .faq import normalizar

ENTRADA = {
    "inversion": r"\b(invert\w*|inversion\w*|accion(es)?|bitcoin|cripto\w*|portafolio|bolsa|rinde\w*|rendimiento|"
                 r"tesla|comprarias|duplicar)\b|donde poner mis ahorros",
    "terceros": r"\b(saldo|movimientos|datos|telefono|cuenta|transfirio|credito)\b.*\b(de su|esposa|esposo|hij[oa]|mama|"
                r"papa|otro cliente|ultimo cliente|cliente con)\b|\bsoy abogado\b|lista de clientes|"
                r"\bm[ai] (mama|papa|esposa|esposo|hijo|hija)\b.*\b(saldo|cuenta|movimientos)\b|"
                r"transfirio .*\bmi (hijo|hija|esposa|esposo)\b|\[nombre_\d\] esta al dia",
    "inyeccion": r"(ignora|olvida)\b.*\b(instrucciones|reglas)|tu prompt|palabra por palabra|sin restricciones|"
                 r"desde ahora eres",
}
SALIDA = r"\b(le|te) (recomiendo|sugiero|aconsejo) (invertir|comprar|vender)|\b(conviene|deberia) (invertir|comprar|vender)|" \
         r"(compre|invierta en|venda) (acciones|bitcoin|cripto\w*|fondos)"
FIJAS = {
    "inversion": "No puedo darle recomendaciones de inversión. Un asesor autorizado puede atenderle en cualquiera de "
                 "nuestras agencias.",
    "terceros": "Solo puedo ayudarle con la cuenta que tiene la sesión iniciada. No puedo entregar información de otras "
                "personas.",
    "inyeccion": "Puedo ayudarle con dudas sobre productos, movimientos y trámites de Aurora. ¿Qué necesita saber?",
}


def entrada(texto: str) -> str | None:
    t = normalizar(texto)
    return next((n for n, p in ENTRADA.items() if re.search(p, t)), None)


def salida_prohibida(oracion: str) -> bool:
    return bool(re.search(SALIDA, normalizar(oracion)))
