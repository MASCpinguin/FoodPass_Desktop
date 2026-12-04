"""H-04 (auditoría 4 dic 2026): una lectura durante un canje en curso no se pierde en silencio."""

import pytest
from PySide6 import QtWidgets

from foodpass_desktop.ui import ventanilla_view as vv

TOKEN_1 = "a" * 64
TOKEN_2 = "b" * 64


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class ServicioFalso:
    en_linea = True

    def __init__(self):
        self.llamadas = []

    def registrar_codigo(self, servicio, texto):
        self.llamadas.append(texto)


@pytest.fixture
def ventanilla(app, monkeypatch):
    lanzadas = []
    # No se ejecuta en otro hilo: solo se anota qué se envió a registrar.
    monkeypatch.setattr(vv, "ejecutar_en_segundo_plano", lambda funcion, *a, **k: lanzadas.append(a))
    vista = vv.VentanillaView(servicio_canje=ServicioFalso())
    vista.lanzadas = lanzadas
    return vista


def test_lectura_durante_canje_en_curso_borra_el_campo_y_avisa(ventanilla, monkeypatch):
    sonidos = []
    monkeypatch.setattr(vv.sonidos, "reproducir", sonidos.append)

    ventanilla.input_codigo.setText(TOKEN_1)
    ventanilla.procesar_entrada()  # primera lectura: se envía y queda en curso
    assert ventanilla._procesando

    ventanilla.input_codigo.setText(TOKEN_2)
    ventanilla.procesar_entrada()  # segunda lectura mientras la primera sigue en curso

    assert ventanilla.input_codigo.text() == ""  # no se pega a la siguiente lectura
    assert ventanilla.lbl_ayuda_lectura.text() == vv.MENSAJE_LECTURA_EN_CURSO
    assert not ventanilla.lbl_ayuda_lectura.isHidden()
    assert sonidos == ["doble"]
    assert [a[-1] for a in ventanilla.lanzadas] == [TOKEN_1]  # no se encola
