"""Canje del apoyo de alimentación (RF-ES17, RF-ES21, RF-ES34 · CU-03, CU-04, CU-05).

API-first (contrato v3.0): el canje se registra con EP-10, se anula con EP-11 y
la búsqueda de F2 usa EP-20. Sin conexión, el canje por documento pasa al modo
diferido (services/diferido_service.py). Esta capa no conoce Qt.

El lector entrega el texto seguido de Enter. Se decide qué enviar sin consultar:
64 caracteres hexadecimales -> token; FP- más 6 caracteres -> code. Cualquier
otro texto es CÓDIGO NO RECONOCIDO (los FP-QR- de la web van por F2).
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from foodpass_desktop.api.errores import ApiError, SinConexionError, mensaje_de, tipo_resultado
from foodpass_desktop.api.escritorio import api_escritorio
from foodpass_desktop.services.servicio_por_hora import BOGOTA

PATRON_CODIGO = re.compile(r"^FP-[0-9A-F]{6}$", re.IGNORECASE)  # qr_tokens.code
PATRON_TOKEN = re.compile(r"^[0-9A-Fa-f]{64}$")  # qr_tokens.token
PATRON_DOCUMENTO = re.compile(r"^\d{5,15}$")

SERVICIOS_VALIDOS = ("Desayuno", "Almuerzo", "Refrigerio")
MOTIVO_POR_DEFECTO = "Sin celular"
MOTIVOS_CANJE_MANUAL = (
    MOTIVO_POR_DEFECTO,
    "Sin batería",
    "QR ilegible o pantalla dañada",
    "Falla del lector",
    "Aprendiz nuevo sin acceso a la app",
)
MOTIVOS_ANULACION = (
    "La persona no corresponde",
    "Suplantación (código de otra persona)",
    "Servicio equivocado",
)
MAX_SUGERENCIAS = 8


def interpretar_codigo(texto: str):
    """Devuelve ("token" | "code", valor) o None si no es un código de la API."""
    limpio = (texto or "").strip()
    if PATRON_TOKEN.match(limpio):
        return "token", limpio.lower()
    if PATRON_CODIGO.match(limpio):
        return "code", limpio.upper()
    return None


def documento_valido(texto: str) -> bool:
    return bool(PATRON_DOCUMENTO.match((texto or "").strip()))


@dataclass
class ResultadoCanje:
    """Lo que consume la tarjeta de resultado.

    tipo: entregado | entregado_diferido | ya_recibio | no_beneficiario |
    inactivo | sin_cuenta | codigo_usado | codigo_vencido | no_reconocido |
    sin_conexion | sin_permiso | error
    """

    tipo: str
    datos: dict[str, Any] = field(default_factory=dict)
    conexion_perdida: bool = False


class CanjeService:
    def __init__(self, api=None, diferido=None):
        self._api = api or api_escritorio
        if diferido is None:
            from foodpass_desktop.services.diferido_service import DiferidoService

            diferido = DiferidoService(api=self._api)
        self.diferido = diferido
        self.en_linea = True  # lo cambia la ventana principal (indicador de conexión)

    # --- canje con código (lector o digitado) -------------------------------------
    def registrar_codigo(self, servicio: str, texto: str) -> ResultadoCanje:
        self._validar_servicio(servicio)
        codigo = interpretar_codigo(texto)
        if codigo is None:
            return ResultadoCanje("no_reconocido", {"mensaje": "No es un código de FoodPass. Si es de la web, usa F2 con el documento."})
        if not self.en_linea:
            return ResultadoCanje("sin_conexion", {"mensaje": "Sin conexión: usa F2 con el documento."})
        clave, valor = codigo
        try:
            data = self._api.registrar_canje(servicio, **{clave: valor})
        except ApiError as e:
            return self._desde_error(e, servicio)
        except SinConexionError:
            return ResultadoCanje(
                "sin_conexion", {"mensaje": "Sin conexión: usa F2 con el documento."}, conexion_perdida=True
            )
        return self._exito(data, servicio)

    # --- canje por documento (F2) ----------------------------------------------------
    def registrar_documento(self, servicio: str, documento: str, motivo: str = MOTIVO_POR_DEFECTO) -> ResultadoCanje:
        self._validar_servicio(servicio)
        documento = (documento or "").strip()
        if not documento_valido(documento):
            return ResultadoCanje("no_reconocido", {"mensaje": "Escribe un documento válido (5 a 15 dígitos)."})
        motivo = (motivo or "").strip() or MOTIVO_POR_DEFECTO
        if not self.en_linea:
            return self._diferido(servicio, documento, motivo)
        try:
            data = self._api.registrar_canje(servicio, documento=documento, motivo=motivo)
        except ApiError as e:
            return self._desde_error(e, servicio)
        except SinConexionError:
            resultado = self._diferido(servicio, documento, motivo)
            resultado.conexion_perdida = True
            return resultado
        return self._exito(data, servicio)

    def _diferido(self, servicio, documento, motivo):
        tipo, datos = self.diferido.registrar(servicio, documento, f"Sin conexión · {motivo}")
        return ResultadoCanje(tipo, datos)

    # --- búsqueda de F2 (EP-20 o lista local) -----------------------------------------
    def buscar_documento(self, prefijo: str):
        """Hasta 8 coincidencias: [{documento, nombre, activo, tiene_cuenta, ficha}].

        Devuelve (items, conexion_perdida).
        """
        prefijo = (prefijo or "").strip()
        if len(prefijo) < 4 or not prefijo.isdigit():
            return [], False
        if self.en_linea:
            try:
                data = self._api.beneficiarios(q=prefijo, estado="todos", limite=MAX_SUGERENCIAS)
                return data.get("items", [])[:MAX_SUGERENCIAS], False
            except SinConexionError:
                return self.diferido.buscar(prefijo, MAX_SUGERENCIAS), True
            except ApiError:
                return self.diferido.buscar(prefijo, MAX_SUGERENCIAS), False
        return self.diferido.buscar(prefijo, MAX_SUGERENCIAS), False

    # --- anulación (EP-11 o cola local) ----------------------------------------------
    def anular(self, canje: dict, motivo: str):
        """canje: el último canje de la tarjeta. Devuelve (ok, mensaje)."""
        motivo = (motivo or "").strip() or MOTIVOS_ANULACION[0]
        if canje.get("id_local"):
            if self.diferido.anular(canje["id_local"]):
                return True, "Canje diferido anulado. El aprendiz puede reclamar de nuevo hoy."
            return False, "Ya no se puede anular: pasaron 2 minutos."
        try:
            self._api.anular_canje(canje["canje_id"], motivo)
        except ApiError as e:
            return False, mensaje_de(e)
        except SinConexionError:
            return False, "Sin conexión: no se pudo anular. Informa el caso al coordinador."
        self.diferido.quitar_canje_en_linea(canje.get("documento"))
        return True, "El aprendiz puede reclamar de nuevo hoy."

    # --- interno ------------------------------------------------------------------------
    @staticmethod
    def _validar_servicio(servicio):
        if servicio not in SERVICIOS_VALIDOS:
            raise ValueError("Elige el servicio con F5, F6 o F7.")

    def _exito(self, data, servicio):
        aprendiz = data.get("aprendiz") or {}
        hora = str(data.get("fecha_canje") or "")[11:16]
        tipo_canje = data.get("tipo_canje") or servicio
        datos = {
            "canje_id": data.get("canje_id"),
            "nombre": aprendiz.get("nombre") or "Aprendiz",
            "documento": aprendiz.get("documento") or "",
            "ficha": aprendiz.get("ficha"),
            "servicio": tipo_canje,
            "hora": hora,
            "origen": data.get("origen"),
            "registrado_en": datetime.now(BOGOTA),
        }
        self.diferido.anotar_canje_en_linea(datos["documento"], tipo_canje, hora)
        return ResultadoCanje("entregado", datos)

    @staticmethod
    def _desde_error(error: ApiError, servicio):
        info = error.datos or {}
        datos = {
            "nombre": info.get("nombre") or "",
            "documento": info.get("documento") or "",
            "servicio": info.get("tipo_canje"),
            "hora": info.get("hora"),
            "codigo": error.codigo,
        }
        tipo = tipo_resultado(error.codigo)
        if tipo == "error":
            datos["mensaje"] = mensaje_de(error, "No se registró. Inténtalo de nuevo o avisa a soporte técnico.")
        return ResultadoCanje(tipo, datos)
