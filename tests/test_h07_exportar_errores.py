"""H-07 (auditoría 4 dic 2026): un error al guardar el Excel se muestra al operador."""

import pytest
from PySide6 import QtWidgets

from foodpass_desktop.ui import reporte_view as rv

REPORTE = {"desde": "2026-12-04", "hasta": "2026-12-04", "servicio": None, "detalle": [],
           "totales": {"desayuno": 0, "almuerzo": 0, "refrigerio": 0}, "total": 0, "anulados": 0}


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.mark.parametrize(
    "error, mensaje",
    [(PermissionError, rv.MENSAJE_ARCHIVO_OCUPADO), (OSError, rv.MENSAJE_NO_SE_GUARDO)],
    ids=["archivo_abierto", "otro_error_de_disco"],
)
def test_error_al_guardar_muestra_mensaje(app, monkeypatch, tmp_path, error, mensaje):
    avisos = []
    dialogo = rv.DialogoReporteEntregas()
    dialogo._reporte = REPORTE
    monkeypatch.setattr(dialogo.aviso, "fijar", lambda texto, tipo: avisos.append((texto, tipo)))
    monkeypatch.setattr(
        rv.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(tmp_path / "r.xlsx"), ""))
    )

    def falla(*_a, **_k):
        raise error("ocupado")

    monkeypatch.setattr(rv.reportes_service, "exportar_entregas", falla)

    dialogo.exportar()  # antes la excepción se perdía sin mensaje

    assert avisos == [(mensaje, "error")]
