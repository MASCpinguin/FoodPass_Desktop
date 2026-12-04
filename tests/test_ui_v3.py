"""Interfaz v3.0 (UX-01 a UX-13) sin monitor ni servidor: API falsa en memoria."""

import os
import time
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6 import QtWidgets
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
except ImportError as e:
    pytest.skip(f"Qt no disponible en este equipo: {e}", allow_module_level=True)

from test_api_first import TOKEN, ApiFalsa, Reloj  # noqa: E402

from foodpass_desktop.services import beneficiarios_service  # noqa: E402
from foodpass_desktop.services.canje_service import CanjeService  # noqa: E402
from foodpass_desktop.services.diferido_service import DiferidoService  # noqa: E402
from foodpass_desktop.storage.local_json import AlmacenJson  # noqa: E402
from foodpass_desktop.ui.beneficiarios_view import COLUMNAS, BeneficiariosView  # noqa: E402
from foodpass_desktop.ui.reporte_view import ResumenView, fecha_legible  # noqa: E402
from foodpass_desktop.ui.ventana_principal import VentanaPrincipal  # noqa: E402
from foodpass_desktop.ui.ventanilla_view import VentanillaView  # noqa: E402
from foodpass_desktop.ui.widgets.tarjeta_resultado import TarjetaResultado  # noqa: E402
from foodpass_desktop.services.servicio_por_hora import BOGOTA  # noqa: E402


class _ClienteVivo:
    def __init__(self, api):
        self._api = api

    def alcanzable(self, timeout=2):
        return not self._api.caida


@pytest.fixture(scope="module")
def app():
    try:
        return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    except Exception as e:  # pragma: no cover - depende del equipo
        pytest.skip(f"Qt no disponible: {e}")


@pytest.fixture
def api():
    falsa = ApiFalsa()
    falsa.cliente = _ClienteVivo(falsa)
    return falsa


@pytest.fixture
def mediodia():
    return Reloj(datetime(2026, 12, 9, 12, 0, tzinfo=BOGOTA))


@pytest.fixture
def servicio(api, tmp_path, mediodia):
    diferido = DiferidoService(api=api, almacen=AlmacenJson(tmp_path), reloj=mediodia)
    diferido.actualizar_lista()
    return CanjeService(api=api, diferido=diferido)


@pytest.fixture
def ventanilla(app, servicio, mediodia):
    vista = VentanillaView(servicio_canje=servicio, reloj=mediodia)
    vista.resize(1100, 700)
    vista.show()
    return vista


def esperar(app, condicion, segundos=3):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        app.processEvents()
        if condicion():
            return True
        time.sleep(0.01)
    return condicion()


def leer(app, vista, texto):
    vista.input_codigo.setText(texto)
    vista.procesar_entrada()
    assert esperar(app, lambda: not vista._procesando)


# --- navegación (UX-01) -------------------------------------------------------------
def test_abre_en_ventanilla_con_tres_pantallas(app, api):
    ventana = VentanaPrincipal(operador={"nombre": "Op"}, api=api, conectar=False)
    assert list(ventana.botones) == ["ventanilla", "beneficiarios", "resumen"]
    assert ventana.pantalla_actual() == "ventanilla"
    assert not hasattr(ventana.ventanilla, "btn_reporte")  # UX-11: el reporte vive en el Resumen


# --- servicio por la hora (UX-02 · UX-03) -------------------------------------------
def test_servicio_preseleccionado_y_aviso_de_franja(ventanilla):
    assert ventanilla.servicio_actual == "Almuerzo"
    assert ventanilla.lbl_origen_servicio.text() == "Preseleccionado por la hora"
    ventanilla.seleccionar_servicio("Desayuno")
    assert ventanilla.lbl_origen_servicio.text() == "Elegido por el operador"
    assert ventanilla.lbl_aviso_franja.isVisible()
    assert "Almuerzo" in ventanilla.lbl_aviso_franja.text() and "F6" in ventanilla.lbl_aviso_franja.text()
    assert ventanilla.servicio_actual == "Desayuno"  # no cambia solo


# --- canje con código, tarjeta persistente y anulación (UX-06 · UX-07) ---------------
def test_canje_con_codigo_queda_en_la_tarjeta(app, ventanilla, api):
    leer(app, ventanilla, TOKEN)
    tarjeta = ventanilla.tarjeta
    assert tarjeta.estado == "entregado" and tarjeta.tono == "verde"
    assert tarjeta.lbl_servicio.text() == "ALMUERZO"
    assert ventanilla.btn_anular.isVisible() and "2:00" in ventanilla.btn_anular.text()
    app.processEvents()
    assert tarjeta.estado == "entregado"  # no se borra sola


def test_doble_lectura_no_llega_a_la_api(app, ventanilla, api):
    leer(app, ventanilla, TOKEN)
    leer(app, ventanilla, TOKEN)
    assert ventanilla.tarjeta.estado == "repetido"
    assert len([c for c in api.llamadas if c[0] == "canje"]) == 1


def test_texto_raro_no_reconocido(app, ventanilla, api):
    leer(app, ventanilla, "FP-QR-WEB12345")
    assert ventanilla.tarjeta.estado == "no_reconocido" and api.llamadas == []


# --- F2 en línea con sugerencias (UX-05) ------------------------------------------------
def test_f2_con_varias_coincidencias_pide_elegir(app, ventanilla, api):
    ventanilla.entrar_modo_documento()
    assert ventanilla.lbl_modo.text() == "Documento"
    QTest.keyClicks(ventanilla.input_codigo, "1040000")
    assert esperar(app, lambda: len(ventanilla._sugerencias) == 3)
    ventanilla.procesar_entrada()
    assert not ventanilla._procesando and api.llamadas == []  # varias: Enter no registra
    QTest.keyClick(ventanilla.input_codigo, Qt.Key.Key_Down)
    ventanilla.procesar_entrada()
    assert esperar(app, lambda: not ventanilla._procesando)
    assert api.llamadas[-1][4] == "1040000058" and api.llamadas[-1][5] == "Sin celular"
    assert ventanilla.modo == "codigo"
    assert ventanilla.tarjeta.estado == "entregado"


def test_f2_una_coincidencia_y_enter_registra(app, ventanilla, api):
    ventanilla.entrar_modo_documento()
    QTest.keyClicks(ventanilla.input_codigo, "1040009999")
    ventanilla.procesar_entrada()  # llega antes de las sugerencias: espera y registra
    assert esperar(app, lambda: ventanilla.tarjeta.estado == "sin_cuenta")
    assert ventanilla.tarjeta.tono == "ambar"


def test_esc_cancela_el_documento(app, ventanilla):
    ventanilla.entrar_modo_documento()
    QTest.keyClicks(ventanilla.input_codigo, "1040")
    QTest.keyClick(ventanilla.input_codigo, Qt.Key.Key_Escape)
    assert ventanilla.modo == "codigo" and ventanilla.input_codigo.text() == ""


# --- lector en otra pantalla (UX-09) ------------------------------------------------------
def test_codigo_leido_en_otra_pantalla_no_se_canjea(app, api):
    ventana = VentanaPrincipal(operador={"nombre": "Op"}, api=api, conectar=False)
    ventana.mostrar_pantalla("beneficiarios")
    ventana._codigo_en_otra_pantalla(TOKEN)
    assert ventana.pantalla_actual() == "ventanilla"
    assert ventana.ventanilla.input_codigo.text() == TOKEN
    assert api.llamadas == []


# --- modo diferido en la ventana (UX-10) ---------------------------------------------------
def test_sin_red_pasa_a_diferido_y_al_volver_sincroniza(app, api, tmp_path, monkeypatch):
    monkeypatch.setenv("FOODPASS_DATOS", str(tmp_path))
    ventana = VentanaPrincipal(operador={"nombre": "Op"}, api=api, conectar=True)
    assert esperar(app, lambda: ventana.diferido.tiene_lista() and not ventana._consultando and not ventana._descargando)
    api.caida = True
    ventana.refrescar()
    assert esperar(app, lambda: not ventana.en_linea)
    assert "modo diferido" in ventana.texto_conexion.text()
    v = ventana.ventanilla
    v.entrar_modo_documento()
    QTest.keyClicks(v.input_codigo, "1040000058")
    v.procesar_entrada()
    assert esperar(app, lambda: v.tarjeta.estado == "entregado_diferido")
    assert ventana.diferido.pendientes() == 1
    api.caida = False
    ventana.intentar_reconectar()
    assert esperar(app, lambda: ventana.en_linea and ventana.diferido.pendientes() == 0)
    assert "1040000058" in api.canjes


# --- Beneficiarios de solo consulta (UX-12) ---------------------------------------------------
def test_beneficiarios_solo_consulta(app, api):
    vista = BeneficiariosView(listar=lambda: beneficiarios_service.listar(api))
    for boton in ("btn_importar", "btn_plantilla", "btn_nuevo"):
        assert not hasattr(vista, boton)
    vista.cargar()
    assert esperar(app, lambda: vista.tabla.rowCount() == 4)
    cabeceras = [vista.tabla.horizontalHeaderItem(i).text() for i in range(vista.tabla.columnCount())]
    assert cabeceras == list(COLUMNAS)
    assert vista.m_sin_cuenta.lbl_cifra.text() == "1"
    vista.buscar.setText("morales")
    assert vista.tabla.rowCount() == 0  # inactiva: no sale con el filtro «Activos»
    vista.estado.setCurrentText("Todos")
    assert vista.tabla.rowCount() == 1


# --- Resumen del día (UX-13) ------------------------------------------------------------------
def test_resumen_con_alertas_y_conflictos(app, api):
    from foodpass_desktop.services.resumen_service import obtener_resumen

    vista = ResumenView()
    conflicto = {"fecha_canje": "2026-12-09 12:10:05", "documento": "1040000029", "nombre": "Felipe",
                 "tipo_canje": "Almuerzo", "motivo_conflicto": "Ya había recibido ese día"}
    vista.actualizar(obtener_resumen(api), True, conflictos=[conflicto])
    vista.show()
    assert vista.tabla_conflictos.rowCount() == 1 and vista.tabla_conflictos.isVisible()
    textos = [vista.caja_alertas.itemAt(i).widget().text() for i in range(vista.caja_alertas.count())]
    assert any("83 %" in t for t in textos) and any("conflicto" in t for t in textos)
    assert vista.total.lbl_cifra.text() == "104"


def test_fecha_legible_en_espanol():
    assert fecha_legible("2026-12-09") == "Miércoles 9 de diciembre de 2026"


def test_nombre_largo_baja_de_tamano(app):
    tarjeta = TarjetaResultado()
    tarjeta.resize(560, 320)
    tarjeta.show()
    tarjeta.mostrar_resultado("entregado", {"nombre": "María Fernanda de los Ángeles Restrepo Valderrama", "documento": "1", "servicio": "Almuerzo"})
    assert tarjeta._tamano_nombre < 32


def test_prueba_humo_del_ejecutable(app, tmp_path, monkeypatch):
    from foodpass_desktop import main as principal
    from foodpass_desktop import prueba_humo

    monkeypatch.setattr(prueba_humo, "carpeta_aplicacion", lambda: tmp_path)
    assert prueba_humo.solicitada(["FoodPass.exe", "--prueba-humo"])
    resultado = prueba_humo.ejecutar(app, principal.RECURSOS)
    assert resultado["icono_svg"] and resultado["tema_qss"] and resultado["ventanas"]
