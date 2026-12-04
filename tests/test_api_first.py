"""Arquitectura API-first (contrato de integración v3.0): servicios sin Qt.

Usa una API falsa en memoria: no necesita la API Node ni MySQL.
"""

from datetime import datetime

import pytest

from foodpass_desktop.api.cliente import ClienteApi
from foodpass_desktop.api.errores import ApiError, SinConexionError, tipo_resultado
from foodpass_desktop.services import beneficiarios_service, reportes_service, resumen_service
from foodpass_desktop.services.auth_service import rol_permitido
from foodpass_desktop.services.canje_service import CanjeService, interpretar_codigo
from foodpass_desktop.services.diferido_service import DiferidoService
from foodpass_desktop.services.lector_filter import DetectorRafaga
from foodpass_desktop.storage.local_json import AlmacenJson
from foodpass_desktop.services.servicio_por_hora import BOGOTA, franja_activa, servicio_por_hora

TOKEN = "a" * 64
BENEFICIARIOS = [
    {"documento": "1040000029", "nombre": "Felipe Rios Garcia", "activo": True, "tiene_cuenta": True, "ficha": "2871401"},
    {"documento": "1040000058", "nombre": "Isabella Silva Amaya", "activo": True, "tiene_cuenta": True, "ficha": "2871401"},
    {"documento": "1040009999", "nombre": "Aprendiz Sin Cuenta", "activo": True, "tiene_cuenta": False, "ficha": None},
    {"documento": "1040002900", "nombre": "Laura Morales", "activo": False, "tiene_cuenta": True, "ficha": "2871402"},
    {"documento": "1040000087", "nombre": "Nicolas Ramirez Mendoza", "activo": True, "tiene_cuenta": True, "ficha": "2871401"},
]


class ApiFalsa:
    """Imita /api/escritorio. `caida=True` simula que la red no responde."""

    def __init__(self):
        self.caida = False
        self.llamadas = []
        self.canjes = {}  # documento -> tipo
        self.siguiente_id = 100
        self.sincronizados = {}

    def _red(self):
        if self.caida:
            raise SinConexionError("timeout")

    def registrar_canje(self, tipo_canje, token=None, code=None, documento=None, motivo=None):
        self.llamadas.append(("canje", tipo_canje, token, code, documento, motivo))
        self._red()
        if code == "FP-000000":
            raise ApiError("CODIGO_USADO", status=409)
        doc = documento or "1040000029"
        b = next((x for x in BENEFICIARIOS if x["documento"] == doc), None)
        if b is None:
            raise ApiError("NO_BENEFICIARIO", status=404)
        if not b["activo"]:
            raise ApiError("BENEFICIARIO_INACTIVO", datos={"nombre": b["nombre"], "documento": doc}, status=403)
        if not b["tiene_cuenta"]:
            raise ApiError("SIN_CUENTA", datos={"nombre": b["nombre"], "documento": doc}, status=409)
        if doc in self.canjes:
            raise ApiError(
                "YA_RECIBIO_HOY",
                datos={"tipo_canje": self.canjes[doc], "hora": "09:12", "nombre": b["nombre"], "documento": doc},
                status=409,
            )
        self.canjes[doc] = tipo_canje
        self.siguiente_id += 1
        return {
            "canje_id": self.siguiente_id,
            "tipo_canje": tipo_canje,
            "fecha_canje": "2026-12-09 12:04:31",
            "origen": "qr" if token else ("codigo" if code else "documento"),
            "aprendiz": {"id": 2, "nombre": b["nombre"], "documento": doc, "ficha": b["ficha"]},
        }

    def anular_canje(self, canje_id, motivo):
        self.llamadas.append(("anular", canje_id, motivo))
        self._red()
        return {"canje_id": canje_id, "estado": "rechazado"}

    def beneficiarios(self, q=None, estado="activo", limite=20):
        self._red()
        items = [b for b in BENEFICIARIOS if not q or b["documento"].startswith(q)]
        return {
            "total": len(BENEFICIARIOS),
            "activos": 3,
            "inactivos": 1,
            "sin_cuenta": 1,
            "items": items[:limite],
        }

    def reporte(self, desde, hasta, tipo=None, estado="entregado"):
        self._red()
        return {
            "desde": desde,
            "hasta": hasta,
            "filas": [
                {"canje_id": 1, "fecha_canje": f"{desde} 09:12:00", "documento": "1040000087", "nombre": "Nicolas Ramirez Mendoza",
                 "ficha": "2871401", "tipo_canje": "Desayuno", "origen": "qr", "estado": "entregado"},
            ],
            "totales": {"total": 1, "Desayuno": 1, "Almuerzo": 0, "Refrigerio": 0, "anulados": 2},
        }

    def resumen(self, fecha=None):
        self._red()
        return {
            "fecha": "2026-12-09",
            "total": 104,
            "por_servicio": {"Desayuno": 0, "Almuerzo": 104, "Refrigerio": 0},
            "por_origen": {"qr": 100, "codigo": 2, "documento": 2, "diferido": 0, "otros": 0},
            "anulados": 1,
        }

    def sincronizar(self, canjes):
        self._red()
        resultados = []
        for c in canjes:
            if c["id_local"] in self.sincronizados:
                resultados.append({"id_local": c["id_local"], "resultado": "ya_sincronizado", "canje_id": 7})
            elif c["documento"] in self.canjes:
                resultados.append({"id_local": c["id_local"], "resultado": "conflicto", "code": "YA_RECIBIO_HOY",
                                   "data": {"tipo_canje": self.canjes[c["documento"]], "hora": "09:12"}})
            else:
                self.sincronizados[c["id_local"]] = True
                self.canjes[c["documento"]] = c["tipo_canje"]
                resultados.append({"id_local": c["id_local"], "resultado": "registrado", "canje_id": 8})
        return {"resultados": resultados}


class Reloj:
    def __init__(self, momento):
        self.momento = momento

    def __call__(self):
        return self.momento


@pytest.fixture
def api():
    return ApiFalsa()


@pytest.fixture
def reloj():
    return Reloj(datetime(2026, 12, 9, 12, 5, tzinfo=BOGOTA))


@pytest.fixture
def diferido(api, tmp_path, reloj):
    servicio = DiferidoService(api=api, almacen=AlmacenJson(tmp_path), reloj=reloj)
    servicio.actualizar_lista()
    return servicio


@pytest.fixture
def canjes(api, diferido):
    return CanjeService(api=api, diferido=diferido)


# --- lectura del código -------------------------------------------------------------
@pytest.mark.parametrize(
    "texto, esperado",
    [
        (TOKEN, ("token", TOKEN)),
        ("A" * 64, ("token", TOKEN)),
        ("fp-1a2b3c", ("code", "FP-1A2B3C")),
        ("FP-QR-ABCD1234", None),  # QR propio de la web: va por F2
        ("1040000029", None),
        ("", None),
    ],
)
def test_interpretar_codigo(texto, esperado):
    assert interpretar_codigo(texto) == esperado


def test_texto_no_reconocido_no_llama_a_la_api(canjes, api):
    assert canjes.registrar_codigo("Almuerzo", "hola").tipo == "no_reconocido"
    assert api.llamadas == []


def test_canje_con_token_y_codigo(canjes, api):
    r = canjes.registrar_codigo("Almuerzo", TOKEN)
    assert r.tipo == "entregado" and r.datos["servicio"] == "Almuerzo" and r.datos["hora"] == "12:04"
    assert api.llamadas[0][2] == TOKEN
    r = canjes.registrar_codigo("Desayuno", "fp-1a2b3c")
    assert r.tipo == "ya_recibio" and r.datos["servicio"] == "Almuerzo"


@pytest.mark.parametrize(
    "documento, tipo",
    [("1040009999", "sin_cuenta"), ("1040002900", "inactivo"), ("99999999", "no_beneficiario")],
)
def test_errores_por_documento(canjes, documento, tipo):
    r = canjes.registrar_documento("Almuerzo", documento)
    assert r.tipo == tipo


def test_motivo_por_defecto_sin_celular(canjes, api):
    canjes.registrar_documento("Refrigerio", "1040000058")
    assert api.llamadas[-1][5] == "Sin celular"


def test_documento_invalido_no_llama(canjes, api):
    assert canjes.registrar_documento("Almuerzo", "12ab").tipo == "no_reconocido"
    assert api.llamadas == []


def test_codigo_usado(canjes):
    assert canjes.registrar_codigo("Almuerzo", "FP-000000").tipo == "codigo_usado"


def test_catalogo_de_codigos():
    assert tipo_resultado("CODIGO_VENCIDO") == "codigo_vencido"
    assert tipo_resultado("CODIGO_NO_ENCONTRADO") == "no_reconocido"
    assert tipo_resultado("ALGO_NUEVO") == "error"


def test_servicio_obligatorio(canjes):
    with pytest.raises(ValueError):
        canjes.registrar_codigo("", TOKEN)


# --- sin conexión ---------------------------------------------------------------------
def test_codigo_sin_conexion_pide_f2(canjes, api):
    api.caida = True
    r = canjes.registrar_codigo("Almuerzo", TOKEN)
    assert r.tipo == "sin_conexion" and r.conexion_perdida


def test_documento_sin_conexion_queda_en_la_cola(canjes, api, diferido):
    api.caida = True
    r = canjes.registrar_documento("Almuerzo", "1040000058")
    assert r.tipo == "entregado_diferido" and r.conexion_perdida
    assert diferido.pendientes() == 1
    canjes.en_linea = False
    assert canjes.registrar_documento("Almuerzo", "1040000058").tipo == "ya_recibio"
    assert canjes.registrar_documento("Almuerzo", "1040009999").tipo == "sin_cuenta"
    assert canjes.registrar_documento("Almuerzo", "1040002900").tipo == "inactivo"


def test_canje_en_linea_cuenta_para_el_diferido(canjes, api):
    assert canjes.registrar_documento("Almuerzo", "1040000029").tipo == "entregado"
    canjes.en_linea = False
    assert canjes.registrar_documento("Desayuno", "1040000029").tipo == "ya_recibio"


def test_canje_de_hoy_descargado_bloquea_en_diferido(api, tmp_path, reloj):
    api.canjes = {}
    diferido = DiferidoService(api=api, almacen=AlmacenJson(tmp_path), reloj=reloj)
    diferido.actualizar_lista()  # el reporte trae a 1040000058 con desayuno
    tipo, datos = diferido.registrar("Almuerzo", "1040000087")
    assert tipo == "ya_recibio" and datos["servicio"] == "Desayuno"


def test_anular_diferido_en_2_minutos(canjes, api, diferido, reloj):
    canjes.en_linea = False
    r = canjes.registrar_documento("Almuerzo", "1040000058")
    ok, _ = canjes.anular({"id_local": r.datos["id_local"]}, "Servicio equivocado")
    assert ok and diferido.pendientes() == 0
    r = canjes.registrar_documento("Almuerzo", "1040000058")
    reloj.momento = reloj.momento.replace(minute=8)
    ok, mensaje = canjes.anular({"id_local": r.datos["id_local"]}, "x")
    assert not ok and "2 minutos" in mensaje


def test_sincronizar_registra_y_reporta_conflictos(api, diferido):
    diferido.registrar("Almuerzo", "1040000058")
    diferido.registrar("Almuerzo", "1040000029")
    api.canjes["1040000029"] = "Desayuno"  # canjeó con QR en otra parte
    resumen = diferido.sincronizar()
    assert resumen["registrados"] == 1 and resumen["conflictos"] == 1
    assert diferido.pendientes() == 0
    conflictos = diferido.conflictos("2026-12-09")
    assert len(conflictos) == 1 and "desayuno" in conflictos[0]["motivo_conflicto"]


def test_sincronizar_sin_red_conserva_la_cola(api, diferido):
    diferido.registrar("Almuerzo", "1040000058")
    api.caida = True
    with pytest.raises(SinConexionError):
        diferido.sincronizar()
    assert diferido.pendientes() == 1


def test_lista_vieja_avisa(diferido, reloj):
    assert not diferido.lista_desactualizada()
    reloj.momento = reloj.momento.replace(day=11)
    assert diferido.lista_desactualizada()


def test_buscar_local(diferido):
    assert [b["documento"] for b in diferido.buscar("104000")] == [
        "1040000029", "1040000058", "1040000087", "1040009999", "1040002900"
    ]
    assert len(diferido.buscar("10400000")) == 3


def test_borrar_al_cerrar_sin_pendientes(diferido):
    diferido.borrar_al_cerrar()
    assert not diferido.tiene_lista()


def test_buscar_documento_usa_api_y_cae_a_local(canjes, api):
    items, perdida = canjes.buscar_documento("1040000")
    assert len(items) == 3 and not perdida
    api.caida = True
    items, perdida = canjes.buscar_documento("1040000")
    assert len(items) == 3 and perdida
    assert canjes.buscar_documento("104") == ([], False)


def test_anular_en_linea(canjes, api):
    r = canjes.registrar_documento("Almuerzo", "1040000058")
    ok, _ = canjes.anular({"canje_id": r.datos["canje_id"], "documento": "1040000058"}, "La persona no corresponde")
    assert ok and api.llamadas[-1][0] == "anular"


# --- servicio por hora (D-40) ------------------------------------------------------------
@pytest.mark.parametrize(
    "hora, minuto, servicio, franja",
    [
        (7, 0, "Desayuno", None),
        (9, 30, "Desayuno", "Desayuno"),
        (10, 45, "Desayuno", None),
        (11, 0, "Almuerzo", None),
        (12, 0, "Almuerzo", "Almuerzo"),
        (13, 45, "Almuerzo", None),
        (14, 0, "Refrigerio", None),
        (15, 0, "Refrigerio", "Refrigerio"),
        (18, 0, "Refrigerio", None),
    ],
)
def test_servicio_por_hora(hora, minuto, servicio, franja):
    momento = datetime(2026, 12, 9, hora, minuto, tzinfo=BOGOTA)
    assert servicio_por_hora(momento) == servicio
    assert franja_activa(momento) == franja


# --- lector (UX-09) ------------------------------------------------------------------------
def test_rafaga_del_lector_vs_persona():
    d = DetectorRafaga()
    for i, c in enumerate("FP-1A2B3C"):
        d.tecla(c, 1000 + i * 8)
    assert d.enter(1000 + 9 * 8) == "FP-1A2B3C"
    for i, c in enumerate("felipe rios"):
        d.tecla(c, 1000 + i * 180)  # una persona escribe mucho más lento
    assert d.enter(3000) is None


# --- beneficiarios, reporte y resumen -------------------------------------------------------
def test_listar_y_filtrar_beneficiarios(api):
    datos = beneficiarios_service.listar(api)
    assert datos["sin_cuenta"] == 1 and datos["inactivos"] == 1
    items = datos["items"]
    assert [b["documento"] for b in beneficiarios_service.filtrar(items, "ISABÉLLA")] == ["1040000058"]
    assert len(beneficiarios_service.filtrar(items, "104000", "todos")) == 5
    assert len(beneficiarios_service.filtrar(items, "", "inactivo")) == 1


def test_reporte_y_excel(api, tmp_path):
    reporte = reportes_service.consultar_reporte("2026-12-01", "2026-12-09", None, api)
    assert reporte["total"] == 1 and reporte["anulados"] == 2
    assert reporte["detalle"][0]["modalidad"] == "QR"
    ruta = reportes_service.exportar_entregas(reporte, tmp_path / "r.xlsx")
    assert ruta.exists()
    with pytest.raises(ValueError):
        reportes_service.consultar_reporte("2026-01-01", "2026-12-31", None, api)
    with pytest.raises(ValueError):
        reportes_service.consultar_reporte("2026-12-09", "2026-12-01", None, api)


def test_nombre_del_archivo_del_reporte():
    assert reportes_service.nombre_archivo("Canjes", datetime(2026, 12, 9, 12, 4)) == "FoodPass_Canjes_2026-12-09_1204.xlsx"


def test_resumen_y_alertas(api):
    resumen = resumen_service.obtener_resumen(api)
    alertas = resumen_service.calcular_alertas(resumen, conflictos=2, en_linea=False, pendientes=3)
    textos = " ".join(t for _, t in alertas)
    assert "83 %" in textos and "2 canjes en conflicto" in textos and "3 canjes pendientes" in textos


# --- cliente y rol ----------------------------------------------------------------------------
class _Respuesta:
    def __init__(self, status, cuerpo):
        self.status_code = status
        self._cuerpo = cuerpo

    def json(self):
        return self._cuerpo


def test_cliente_lee_el_formato_de_error_v3(monkeypatch):
    cliente = ClienteApi("http://api")
    cuerpo = {"success": False, "code": "YA_RECIBIO_HOY", "message": "Ya", "data": {"hora": "09:12"}}
    monkeypatch.setattr(cliente._sesion, "request", lambda *a, **k: _Respuesta(409, cuerpo))
    with pytest.raises(ApiError) as e:
        cliente.post("/escritorio/canjes", json={})
    assert e.value.codigo == "YA_RECIBIO_HOY" and e.value.datos == {"hora": "09:12"}


def test_401_sin_codigo_es_no_autorizado(monkeypatch):
    cliente = ClienteApi("http://api")
    monkeypatch.setattr(cliente._sesion, "request", lambda *a, **k: _Respuesta(401, {"success": False, "message": "Token inválido"}))
    with pytest.raises(ApiError) as e:
        cliente.get("/escritorio/resumen")
    assert e.value.codigo == "NO_AUTORIZADO"


def test_solo_admin_entra_al_escritorio():
    assert rol_permitido({"role": "admin"})
    assert not rol_permitido({"role": "beneficiario"})
