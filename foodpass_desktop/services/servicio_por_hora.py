"""Servicio según la hora de Bogotá (D-40 · UX-02 · UX-03).

Franjas de la API: desayuno 9:00–10:00, almuerzo 11:30–13:30 y
refrigerio 14:30–15:30. Fuera de franja: antes de las 11:00 desayuno, antes de
las 14:00 almuerzo y después refrigerio. La app solo preselecciona: el servicio
lo confirma el operador con F5 / F6 / F7.
"""

from datetime import datetime, timedelta, timezone

BOGOTA = timezone(timedelta(hours=-5))

FRANJAS = (
    ("Desayuno", 9 * 60, 10 * 60),
    ("Almuerzo", 11 * 60 + 30, 13 * 60 + 30),
    ("Refrigerio", 14 * 60 + 30, 15 * 60 + 30),
)


def ahora_bogota():
    return datetime.now(BOGOTA)


def _minutos(momento):
    return momento.hour * 60 + momento.minute


def franja_activa(momento=None):
    """Servicio cuya franja oficial incluye la hora, o None fuera de franja."""
    m = _minutos(momento or ahora_bogota())
    for servicio, inicio, fin in FRANJAS:
        if inicio <= m <= fin:
            return servicio
    return None


def servicio_por_hora(momento=None):
    """Servicio que se preselecciona al abrir la Ventanilla."""
    momento = momento or ahora_bogota()
    franja = franja_activa(momento)
    if franja:
        return franja
    if momento.hour < 11:
        return "Desayuno"
    if momento.hour < 14:
        return "Almuerzo"
    return "Refrigerio"


def tecla_de(servicio):
    return {"Desayuno": "F5", "Almuerzo": "F6", "Refrigerio": "F7"}.get(servicio, "")
