from __future__ import annotations

from datetime import datetime, timedelta

from foodpass_desktop.utils.control_reloj import (
    evaluar_diferencia_reloj,
    obtener_ultimo_estado_reloj,
)
from foodpass_desktop.utils.seguridad_excel import (
    sanitizar_valor_exportacion,
    tiene_prefijo_peligroso,
)


def test_exportar_agrega_apostrofo_a_caracteres_peligrosos():
    assert sanitizar_valor_exportacion("=1+1") == "'=1+1"
    assert sanitizar_valor_exportacion("+valor") == "'+valor"
    assert sanitizar_valor_exportacion("-valor") == "'-valor"
    assert sanitizar_valor_exportacion("@valor") == "'@valor"
    assert sanitizar_valor_exportacion("Carlos Perez") == "Carlos Perez"
    assert tiene_prefijo_peligroso("=A1") is True
    assert tiene_prefijo_peligroso("Carlos") is False


def test_control_reloj_alerta_si_supera_5_minutos():
    base = datetime(2026, 11, 20, 9, 0, 0)

    estado_ok = evaluar_diferencia_reloj(base, base + timedelta(minutes=4, seconds=59))
    assert estado_ok.alerta is False

    estado_alerta = evaluar_diferencia_reloj(
        base, base + timedelta(minutes=5, seconds=1)
    )
    assert estado_alerta.alerta is True
    assert "Alerta de reloj" in estado_alerta.mensaje
    assert obtener_ultimo_estado_reloj() == estado_alerta
