"""H-01 (auditoría 4 dic 2026): un error de la API al sincronizar no vacía la cola."""

import pytest

from foodpass_desktop.api.errores import ApiError
from foodpass_desktop.services.diferido_service import DiferidoService
from foodpass_desktop.storage.local_json import AlmacenJson

DOCUMENTO = "1040000029"


class ApiQueFalla:
    def __init__(self, error):
        self.error = error

    def beneficiarios(self, **_):
        return {"items": [{"documento": DOCUMENTO, "nombre": "Felipe", "activo": True, "tiene_cuenta": True}]}

    def reporte(self, *_, **__):
        return {"filas": []}

    def sincronizar(self, _canjes):
        raise self.error


def servicio_con_un_pendiente(tmp_path, error):
    servicio = DiferidoService(api=ApiQueFalla(error), almacen=AlmacenJson(tmp_path))
    servicio.actualizar_lista()
    assert servicio.registrar("Almuerzo", DOCUMENTO)[0] == "entregado_diferido"
    return servicio


@pytest.mark.parametrize(
    "error",
    [
        ApiError("NO_AUTORIZADO", status=401),
        ApiError("SIN_PERMISO", status=403),
        ApiError("HTTP_500", status=500),
    ],
    ids=["401", "403", "500"],
)
def test_error_que_no_es_de_datos_conserva_la_cola(tmp_path, error):
    servicio = servicio_con_un_pendiente(tmp_path, error)

    with pytest.raises(ApiError):
        servicio.sincronizar()

    assert servicio.pendientes() == 1
    assert servicio.conflictos() == []


def test_error_de_datos_pasa_a_conflictos(tmp_path):
    servicio = servicio_con_un_pendiente(tmp_path, ApiError("DATOS_INVALIDOS", status=400))

    resumen = servicio.sincronizar()

    assert resumen["errores"] == 1
    assert servicio.pendientes() == 0
    assert [c["code"] for c in servicio.conflictos()] == ["DATOS_INVALIDOS"]
