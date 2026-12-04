"""H-09 (auditoría 4 dic 2026): sin rol admin explícito no se entra al escritorio."""

import pytest

from foodpass_desktop.services.auth_service import (
    AuthService,
    ErrorInicioSesion,
    rol_permitido,
)
from foodpass_desktop.storage.credenciales import AlmacenMemoria


@pytest.mark.parametrize("usuario", [{}, {"role": None}, {"role": ""}, None])
def test_sin_rol_no_se_permite(usuario):
    assert not rol_permitido(usuario)


def test_rol_admin_se_permite_sin_importar_mayusculas():
    assert rol_permitido({"role": " Admin "})


class ClienteSinRol:
    def post(self, ruta, json=None):
        return {"success": True, "data": {"token": "T", "user": {"id": 1, "name": "X"}}}

    def establecer_token(self, token):
        raise AssertionError("no debe guardar el token sin rol")


def test_login_sin_rol_lanza_sin_rol_cafeteria():
    servicio = AuthService(ClienteSinRol(), AlmacenMemoria(), dispositivo="PC")

    with pytest.raises(ErrorInicioSesion) as error:
        servicio.iniciar_sesion("operador@foodpass.com", "clave")

    assert error.value.codigo == "SIN_ROL_CAFETERIA"
