"""H-02 (auditoría 4 dic 2026): el reporte filtrado por servicio se muestra y se exporta."""

import pytest
from openpyxl import load_workbook
from PySide6 import QtWidgets

from foodpass_desktop.services import reportes_service
from foodpass_desktop.ui.reporte_view import DialogoReporteEntregas

SERVICIOS = ("Desayuno", "Almuerzo", "Refrigerio")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class ApiReporte:
    def reporte(self, desde, hasta, tipo=None, estado="entregado"):
        filas = [
            {"fecha_canje": "2026-12-04 12:00:00", "documento": "1040000029", "nombre": "Felipe",
             "tipo_canje": s, "origen": "qr"}
            for s in SERVICIOS if not tipo or s == tipo
        ]
        totales = {s: (1 if not tipo or s == tipo else 0) for s in SERVICIOS}
        return {"filas": filas, "totales": {**totales, "total": len(filas), "anulados": 0}}


@pytest.mark.parametrize("servicio", [None, *SERVICIOS])
def test_totales_siempre_con_las_tres_claves(servicio):
    reporte = reportes_service.consultar_reporte("2026-12-04", "2026-12-04", servicio, api=ApiReporte())

    assert set(reporte["totales"]) == {"desayuno", "almuerzo", "refrigerio"}
    assert reporte["total"] == (3 if servicio is None else 1)


@pytest.mark.parametrize("servicio", [None, *SERVICIOS])
def test_pantalla_y_excel_con_filtro(app, tmp_path, servicio):
    reporte = reportes_service.consultar_reporte("2026-12-04", "2026-12-04", servicio, api=ApiReporte())
    dialogo = DialogoReporteEntregas()

    dialogo._mostrar(reporte)  # antes lanzaba KeyError con filtro

    assert dialogo.btn_exportar.isEnabled()
    ruta = reportes_service.exportar_entregas(reporte, tmp_path / "reporte.xlsx")
    servicios_en_totales = [
        c.value for c in load_workbook(ruta).active["A"] if c.value in SERVICIOS
    ]
    assert servicios_en_totales == ([servicio] if servicio else list(SERVICIOS))
