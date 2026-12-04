"""Resumen del día (RF-ES01, RF-ES11 · CU-02 · UX-13).

Contadores con EP-12; raciones previstas y alertas con el .env del equipo.
Las alertas nunca bloquean el canje (RN03). El resumen no se guarda.
"""

from foodpass_desktop.api.escritorio import api_escritorio
from foodpass_desktop.core.config import porcentaje_alerta, raciones_previstas

SERVICIOS = ("Desayuno", "Almuerzo", "Refrigerio")


def obtener_resumen(api=None) -> dict:
    data = (api or api_escritorio).resumen()
    por_servicio = data.get("por_servicio") or {}
    por_origen = data.get("por_origen") or {}
    return {
        "fecha": data.get("fecha", ""),
        "total": int(data.get("total", 0)),
        "por_servicio": {s: int(por_servicio.get(s, 0)) for s in SERVICIOS},
        "por_origen": {k: int(por_origen.get(k, 0)) for k in ("qr", "codigo", "documento", "diferido", "otros")},
        "anulados": int(data.get("anulados", 0)),
        "ultimo_canje": data.get("ultimo_canje"),
    }


def calcular_alertas(resumen, conflictos=0, en_linea=True, pendientes=0):
    """Lista de (tipo, texto) para la sección «Alertas»."""
    alertas = []
    if not en_linea:
        texto = "Sin conexión: modo diferido. Canjea con F2 y el documento."
        if pendientes:
            texto += f" {pendientes} {'canje pendiente' if pendientes == 1 else 'canjes pendientes'} de enviar."
        alertas.append(("advertencia", texto))
    if resumen:
        previstas = raciones_previstas()
        umbral = porcentaje_alerta()
        for s in SERVICIOS:
            hechas = resumen["por_servicio"].get(s, 0)
            meta = max(previstas[s.lower()], 1)
            porcentaje = hechas * 100 / meta
            if porcentaje >= 100:
                alertas.append(("atencion", f"{s}: se superaron las raciones previstas ({hechas} de {meta}). Los canjes siguen normalmente."))
            elif porcentaje >= umbral:
                alertas.append(("advertencia", f"{s} llegó al {int(porcentaje)} % de lo previsto ({hechas} de {meta}). No bloquea la entrega."))
    if conflictos:
        alertas.append(("error", f"Hay {conflictos} {'canje' if conflictos == 1 else 'canjes'} en conflicto del modo diferido. Revísalos con el coordinador."))
    return alertas
