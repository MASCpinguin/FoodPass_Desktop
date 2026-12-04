"""Endpoints del módulo /api/escritorio (contrato de integración v3.0).

Funciones delgadas: arman la petición, devuelven el `data` de la respuesta y
dejan pasar ApiError / SinConexionError para que decida el servicio.
"""

from foodpass_desktop.api.cliente import cliente as cliente_por_defecto


def _data(respuesta):
    if isinstance(respuesta, dict) and isinstance(respuesta.get("data"), dict):
        return respuesta["data"]
    return respuesta if isinstance(respuesta, dict) else {}


class ApiEscritorio:
    def __init__(self, cliente=None):
        self._c = cliente or cliente_por_defecto

    @property
    def cliente(self):
        return self._c

    # EP-10
    def registrar_canje(self, tipo_canje, token=None, code=None, documento=None, motivo=None):
        cuerpo = {"tipo_canje": tipo_canje}
        if token:
            cuerpo["token"] = token
        elif code:
            cuerpo["code"] = code
        else:
            cuerpo["documento"] = documento
            if motivo:
                cuerpo["motivo"] = motivo
        return _data(self._c.post("/escritorio/canjes", json=cuerpo))

    # EP-11
    def anular_canje(self, canje_id, motivo):
        return _data(self._c.patch(f"/escritorio/canjes/{int(canje_id)}/anular", json={"motivo": motivo}))

    # EP-12
    def resumen(self, fecha=None):
        return _data(self._c.get("/escritorio/resumen", params={"fecha": fecha} if fecha else None))

    # EP-13
    def reporte(self, desde, hasta, tipo=None, estado="entregado"):
        params = {"desde": desde, "hasta": hasta, "estado": estado}
        if tipo:
            params["tipo"] = tipo
        return _data(self._c.get("/escritorio/reportes/canjes", params=params))

    # EP-14
    def sincronizar(self, canjes):
        return _data(self._c.post("/escritorio/canjes/sincronizar", json={"canjes": canjes}))

    # EP-20
    def beneficiarios(self, q=None, estado="activo", limite=20):
        params = {"estado": estado, "limite": limite}
        if q:
            params["q"] = q
        return _data(self._c.get("/escritorio/beneficiarios", params=params))


api_escritorio = ApiEscritorio()
