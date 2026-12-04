"""Errores propios del cliente de la API y catálogo de códigos (contrato v3.0, sección 5)."""


class ApiError(Exception):
    """El servidor respondió con un error en el formato del contrato.

    Las pantallas deben decidir con `codigo`, no con el texto del mensaje.
    """

    def __init__(self, codigo, mensaje="", datos=None, status=None):
        super().__init__(mensaje or codigo)
        self.codigo = codigo
        self.mensaje = mensaje
        self.datos = datos or {}
        self.status = status


class SinConexionError(Exception):
    """No hubo respuesta a tiempo (timeout o sin red).

    Quien llame debe pasar a modo diferido.
    """


# code de la API -> tipo de resultado que pinta la tarjeta de la Ventanilla
CATALOGO = {
    "YA_RECIBIO_HOY": "ya_recibio",
    "NO_BENEFICIARIO": "no_beneficiario",
    "BENEFICIARIO_INACTIVO": "inactivo",
    "SIN_CUENTA": "sin_cuenta",
    "CODIGO_USADO": "codigo_usado",
    "CODIGO_VENCIDO": "codigo_vencido",
    "CODIGO_NO_ENCONTRADO": "no_reconocido",
    "SERVICIO_INVALIDO": "error",
    "SIN_IDENTIFICADOR": "error",
    "DATOS_INVALIDOS": "error",
    "SIN_PERMISO": "sin_permiso",
}

# Mensajes del escritorio para errores que no pintan la tarjeta
MENSAJES = {
    "PLAZO_ANULACION_VENCIDO": "Ya no se puede anular: pasaron 2 minutos.",
    "CANJE_NO_ANULABLE": "Ese canje ya estaba anulado.",
    "CANJE_NO_ENCONTRADO": "No se encontró el canje.",
    "SIN_PERMISO": "Esta cuenta no tiene acceso al escritorio.",
    "NO_AUTORIZADO": "La sesión venció. Vuelve a iniciar sesión.",
    "RANGO_INVALIDO": "Revisa las fechas: desde no puede ser mayor que hasta y el máximo es 93 días.",
    "FECHA_INVALIDA": "La fecha no es válida.",
}


def tipo_resultado(codigo):
    return CATALOGO.get(codigo, "error")


def mensaje_de(error, por_defecto="Ocurrió un error. Avisa a soporte técnico."):
    if isinstance(error, ApiError):
        return MENSAJES.get(error.codigo, error.mensaje or por_defecto)
    if isinstance(error, SinConexionError):
        return "Sin conexión con el servidor de FoodPass."
    return por_defecto
