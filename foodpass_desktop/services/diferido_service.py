"""Modo diferido mínimo viable (D-35 · RF-ES32 · CU-18 · contrato v3.0, sección 6).

- Con conexión: al iniciar sesión y cada 15 min se descarga la lista de
  beneficiarios (EP-20, límite 2000) y los canjes de hoy (EP-13).
- Sin conexión: solo F2 por documento contra esa lista. El canje queda en una
  cola local con id_local (UUID) y la hora de Bogotá del equipo.
- Al volver la red, la cola se envía con EP-14. Los registrados y los ya
  sincronizados salen de la cola; los conflictos y errores pasan a
  «Canjes en conflicto» del Resumen del día.

El archivo local guarda solo documento, nombre, ficha, estado y si tiene cuenta
(Ley 1581 de 2012, principio de finalidad).
"""

import threading
import uuid
from datetime import datetime, timedelta

from foodpass_desktop.api.errores import ApiError
from foodpass_desktop.api.escritorio import api_escritorio
from foodpass_desktop.storage.local_json import AlmacenJson
from foodpass_desktop.services.servicio_por_hora import BOGOTA, ahora_bogota

LIMITE_LISTA = 2000
LOTE_MAXIMO = 200
HORAS_LISTA_VIGENTE = 24
SEGUNDOS_ANULACION = 120

ARCHIVO_LISTA = "lista_diferido"
ARCHIVO_COLA = "cola_diferido"
ARCHIVO_CONFLICTOS = "conflictos_diferido"

MOTIVOS_CONFLICTO = {
    "YA_RECIBIO_HOY": "Ya había recibido ese día",
    "NO_BENEFICIARIO": "No está en la lista de beneficiarios",
    "BENEFICIARIO_INACTIVO": "Beneficiario inactivo",
    "SIN_CUENTA": "No tiene cuenta en FoodPass",
    "FECHA_INVALIDA": "Fecha del canje no válida (más de 72 h)",
}


def _fecha_hora(momento):
    return momento.strftime("%Y-%m-%d %H:%M:%S")


class DiferidoService:
    def __init__(self, api=None, almacen=None, reloj=ahora_bogota):
        self._api = api or api_escritorio
        self._almacen = almacen or AlmacenJson()
        self._reloj = reloj
        self._candado = threading.Lock()

    # --- lista local ------------------------------------------------------------
    def actualizar_lista(self):
        """Descarga beneficiarios y canjes de hoy. Lanza SinConexionError/ApiError."""
        datos = self._api.beneficiarios(estado="todos", limite=LIMITE_LISTA)
        hoy = self._reloj().strftime("%Y-%m-%d")
        reporte = self._api.reporte(hoy, hoy, estado="entregado")
        canjes = {}
        for fila in reporte.get("filas", []):
            doc = str(fila.get("documento") or "")
            if doc and doc not in canjes:
                canjes[doc] = {
                    "tipo_canje": fila.get("tipo_canje"),
                    "hora": str(fila.get("fecha_canje", ""))[11:16],
                }
        lista = {
            "descargado_en": self._reloj().isoformat(),
            "fecha": hoy,
            "beneficiarios": [
                {
                    "documento": str(b.get("documento") or ""),
                    "nombre": b.get("nombre") or "",
                    "ficha": b.get("ficha"),
                    "activo": bool(b.get("activo")),
                    "tiene_cuenta": bool(b.get("tiene_cuenta")),
                }
                for b in datos.get("items", [])
                if b.get("documento")
            ],
            "canjes_hoy": canjes,
        }
        with self._candado:
            self._almacen.guardar(ARCHIVO_LISTA, lista)
        return len(lista["beneficiarios"])

    def _lista(self):
        return self._almacen.leer(ARCHIVO_LISTA, None)

    def tiene_lista(self):
        return bool(self._lista())

    def lista_desactualizada(self):
        lista = self._lista()
        if not lista:
            return True
        try:
            descargada = datetime.fromisoformat(lista["descargado_en"])
        except (KeyError, ValueError):
            return True
        if descargada.tzinfo is None:
            descargada = descargada.replace(tzinfo=BOGOTA)
        return self._reloj() - descargada > timedelta(hours=HORAS_LISTA_VIGENTE)

    def anotar_canje_en_linea(self, documento, tipo_canje, hora):
        """Un canje hecho con conexión cuenta para la validación sin conexión."""
        if not documento:
            return
        with self._candado:
            lista = self._lista()
            if not lista or lista.get("fecha") != self._reloj().strftime("%Y-%m-%d"):
                return
            lista.setdefault("canjes_hoy", {})[str(documento)] = {"tipo_canje": tipo_canje, "hora": hora}
            self._almacen.guardar(ARCHIVO_LISTA, lista)

    def quitar_canje_en_linea(self, documento):
        with self._candado:
            lista = self._lista()
            if lista and str(documento) in lista.get("canjes_hoy", {}):
                del lista["canjes_hoy"][str(documento)]
                self._almacen.guardar(ARCHIVO_LISTA, lista)

    def buscar(self, prefijo, limite=8):
        """Autocompletado de F2 sin conexión: documentos que empiezan por el prefijo."""
        prefijo = (prefijo or "").strip()
        lista = self._lista() or {}
        items = [b for b in lista.get("beneficiarios", []) if b["documento"].startswith(prefijo)]
        items.sort(key=lambda b: (not b["activo"], b["documento"]))
        return items[:limite]

    # --- canje sin conexión -------------------------------------------------------
    def registrar(self, servicio, documento, motivo="Sin conexión"):
        """Valida contra la lista local y deja el canje en la cola.

        Devuelve (tipo, datos) con los mismos tipos que la tarjeta de resultado.
        """
        documento = (documento or "").strip()
        ahora = self._reloj()
        hoy = ahora.strftime("%Y-%m-%d")
        with self._candado:
            lista = self._lista() or {}
            benef = next((b for b in lista.get("beneficiarios", []) if b["documento"] == documento), None)
            if benef is None:
                return "no_beneficiario", {"documento": documento}
            datos = {"nombre": benef["nombre"], "documento": documento, "ficha": benef.get("ficha")}
            if not benef["activo"]:
                return "inactivo", datos
            if not benef["tiene_cuenta"]:
                return "sin_cuenta", datos

            previo = lista.get("canjes_hoy", {}).get(documento) if lista.get("fecha") == hoy else None
            cola = self._almacen.leer(ARCHIVO_COLA, [])
            if previo is None:
                en_cola = next(
                    (c for c in cola if c["documento"] == documento and c["fecha_canje"][:10] == hoy),
                    None,
                )
                if en_cola:
                    previo = {"tipo_canje": en_cola["tipo_canje"], "hora": en_cola["fecha_canje"][11:16]}
            if previo:
                return "ya_recibio", {**datos, "servicio": previo.get("tipo_canje"), "hora": previo.get("hora")}

            canje = {
                "id_local": str(uuid.uuid4()),
                "documento": documento,
                "nombre": benef["nombre"],
                "tipo_canje": servicio,
                "fecha_canje": _fecha_hora(ahora),
                "motivo": (motivo or "Sin conexión")[:60],
            }
            cola.append(canje)
            self._almacen.guardar(ARCHIVO_COLA, cola)
        return "entregado_diferido", {
            **datos,
            "servicio": servicio,
            "hora": ahora.strftime("%H:%M"),
            "id_local": canje["id_local"],
            "registrado_en": ahora,
        }

    def anular(self, id_local):
        """Quita de la cola un canje diferido de los últimos 2 minutos."""
        with self._candado:
            cola = self._almacen.leer(ARCHIVO_COLA, [])
            for i, c in enumerate(cola):
                if c["id_local"] == id_local:
                    hecho = datetime.strptime(c["fecha_canje"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BOGOTA)
                    if (self._reloj() - hecho).total_seconds() > SEGUNDOS_ANULACION:
                        return False
                    del cola[i]
                    self._almacen.guardar(ARCHIVO_COLA, cola)
                    return True
        return False

    def pendientes(self):
        return len(self._almacen.leer(ARCHIVO_COLA, []))

    # --- sincronización (EP-14) ---------------------------------------------------
    def sincronizar(self):
        """Envía la cola en lotes de 200. Lanza SinConexionError si se cae la red
        y ApiError si la API rechaza el envío por algo distinto a los datos; en
        ambos casos la cola queda intacta."""
        resumen = {"registrados": 0, "ya_sincronizados": 0, "conflictos": 0, "errores": 0}
        while True:
            with self._candado:
                cola = sorted(self._almacen.leer(ARCHIVO_COLA, []), key=lambda c: c["fecha_canje"])
            if not cola:
                return resumen
            lote = cola[:LOTE_MAXIMO]
            envio = [{k: c[k] for k in ("id_local", "documento", "tipo_canje", "fecha_canje", "motivo")} for c in lote]
            try:
                respuesta = self._api.sincronizar(envio)
            except ApiError as e:
                # H-01: solo un error de datos (400) se reporta por canje. Sesión
                # vencida (401), sin permiso (403) o falla del servidor (5xx) no
                # dicen nada de los canjes: la cola se conserva para reintentar.
                if e.codigo != "DATOS_INVALIDOS":
                    raise
                respuesta = {"resultados": [{"id_local": c["id_local"], "resultado": "error", "code": e.codigo} for c in lote]}
            por_id = {c["id_local"]: c for c in lote}
            conflictos = []
            procesados = set()
            for r in respuesta.get("resultados", []):
                original = por_id.get(r.get("id_local"))
                if original is None:
                    continue
                procesados.add(original["id_local"])
                resultado = r.get("resultado")
                if resultado == "registrado":
                    resumen["registrados"] += 1
                elif resultado == "ya_sincronizado":
                    resumen["ya_sincronizados"] += 1
                else:
                    resumen["conflictos" if resultado == "conflicto" else "errores"] += 1
                    code = r.get("code") or "ERROR"
                    datos = r.get("data") or {}
                    motivo = MOTIVOS_CONFLICTO.get(code, code)
                    if code == "YA_RECIBIO_HOY" and datos.get("tipo_canje"):
                        motivo += f" ({datos['tipo_canje'].lower()} a las {datos.get('hora') or '—'})"
                    conflictos.append({**original, "code": code, "motivo_conflicto": motivo})
            with self._candado:
                restante = [c for c in self._almacen.leer(ARCHIVO_COLA, []) if c["id_local"] not in procesados]
                self._almacen.guardar(ARCHIVO_COLA, restante)
                if conflictos:
                    previos = self._almacen.leer(ARCHIVO_CONFLICTOS, [])
                    self._almacen.guardar(ARCHIVO_CONFLICTOS, previos + conflictos)
            if not procesados:
                return resumen  # la API no devolvió resultados: se reintenta después

    def conflictos(self, fecha=None):
        """Conflictos del día (por defecto, hoy en Bogotá)."""
        fecha = fecha or self._reloj().strftime("%Y-%m-%d")
        return [c for c in self._almacen.leer(ARCHIVO_CONFLICTOS, []) if c["fecha_canje"][:10] == fecha]

    def borrar_al_cerrar(self):
        """Al cerrar sesión sin pendientes se borra la lista local."""
        with self._candado:
            if not self._almacen.leer(ARCHIVO_COLA, []):
                self._almacen.borrar(ARCHIVO_LISTA)
                self._almacen.borrar(ARCHIVO_COLA)
