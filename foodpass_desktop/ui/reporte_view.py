"""Resumen del día (RF-ES01, RF-ES11 · CU-02 · UX-13) y diálogo del reporte de
canjes con exportación a Excel (RF-ES24 · CU-06). Datos: EP-12 y EP-13.
"""

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from foodpass_desktop.api.errores import ApiError, SinConexionError, mensaje_de
from foodpass_desktop.api.trabajador import ejecutar_en_segundo_plano
from foodpass_desktop.core.config import porcentaje_alerta, raciones_previstas
from foodpass_desktop.services import reportes_service
from foodpass_desktop.services.resumen_service import SERVICIOS, calcular_alertas
from foodpass_desktop.ui.widgets import (
    Aviso,
    BotonNeutro,
    BotonPrincipal,
    TarjetaMetrica,
    etiqueta,
)

MENSAJE_ARCHIVO_OCUPADO = (
    "No se pudo guardar: cierra el archivo en Excel o elige otra ubicación."
)
MENSAJE_NO_SE_GUARDO = "No se pudo guardar el reporte. Elige otra ubicación."

DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def fecha_legible(fecha):
    """«2026-11-28» -> «Sábado 28 de noviembre de 2026» (sin depender del idioma de Windows)."""
    try:
        d = date.fromisoformat(str(fecha)[:10])
    except ValueError:
        return f"Día {fecha}"
    return (
        f"{DIAS[d.weekday()].capitalize()} {d.day} de {MESES[d.month - 1]} de {d.year}"
    )


class ResumenView(QWidget):
    """Resumen del día (UX-13): avance por servicio, total, modalidad, anulados,
    alertas y canjes en conflicto del modo diferido. Se actualiza solo cada 30 s."""

    abrir_reporte = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("paginaContenido")
        self._ultimo = None
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(36, 30, 36, 28)
        raiz.setSpacing(16)
        encabezado = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(etiqueta("Resumen del día", "tituloPantalla", False))
        self.lbl_fecha = etiqueta("Se actualiza solo cada 30 s · no se guarda", "descripcionPantalla")
        col.addWidget(self.lbl_fecha)
        encabezado.addLayout(col, 1)
        self.btn_reporte = BotonPrincipal("Reporte de canjes")
        self.btn_reporte.clicked.connect(self.abrir_reporte.emit)
        encabezado.addWidget(self.btn_reporte, 0, Qt.AlignmentFlag.AlignTop)
        raiz.addLayout(encabezado)

        self.aviso = Aviso("", "advertencia")
        raiz.addWidget(self.aviso)

        rejilla = QGridLayout()
        rejilla.setSpacing(16)
        self.servicios = {}
        for i, s in enumerate(SERVICIOS):
            t = TarjetaMetrica(s, con_barra=True)
            self.servicios[s] = t
            rejilla.addWidget(t, 0, i)
        self.total = TarjetaMetrica("Total de canjes hoy", destacada=True)
        self.modalidad = TarjetaMetrica("Modalidad")
        self.modalidad.lbl_cifra.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.modalidad.lbl_cifra.setWordWrap(True)
        self.anulados = TarjetaMetrica("Canjes anulados")
        rejilla.addWidget(self.total, 1, 0)
        rejilla.addWidget(self.modalidad, 1, 1)
        rejilla.addWidget(self.anulados, 1, 2)
        raiz.addLayout(rejilla)

        raiz.addWidget(etiqueta("Alertas", "tituloSeccion", False))
        self.caja_alertas = QVBoxLayout()
        self.caja_alertas.setSpacing(8)
        raiz.addLayout(self.caja_alertas)
        self.sin_alertas = Aviso("Sin alertas por ahora.", "info")
        raiz.addWidget(self.sin_alertas)

        self.titulo_conflictos = etiqueta("Canjes en conflicto (modo diferido)", "tituloSeccion", False)
        raiz.addWidget(self.titulo_conflictos)
        self.tabla_conflictos = QTableWidget(0, 5)
        self.tabla_conflictos.setHorizontalHeaderLabels(["Hora", "Documento", "Nombre", "Servicio", "Motivo"])
        self.tabla_conflictos.verticalHeader().setVisible(False)
        self.tabla_conflictos.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabla_conflictos.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabla_conflictos.horizontalHeader().setStretchLastSection(True)
        self.tabla_conflictos.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.tabla_conflictos.setMaximumHeight(180)
        raiz.addWidget(self.tabla_conflictos)
        self.fijar_conflictos([])
        raiz.addStretch()
        self.actualizar(None, True)

    def actualizar(self, resumen, conectado=True, conflictos=None, pendientes=0):
        if resumen is None:
            resumen = self._ultimo  # sin conexión: conserva las cifras
        else:
            self._ultimo = resumen
        if conflictos is not None:
            self.fijar_conflictos(conflictos)
        if not conectado:
            self.aviso.fijar(
                "Sin conexión: las cifras son las de la última consulta. "
                "Los canjes diferidos se suman cuando vuelva la red.",
                "advertencia",
            )
        else:
            self.aviso.fijar("", "advertencia")
        previstas = raciones_previstas()
        if resumen:
            self.lbl_fecha.setText(f"{fecha_legible(resumen['fecha'])} · se actualiza solo cada 30 s · no se guarda")
        por_servicio = (resumen or {}).get("por_servicio", {})
        for s, t in self.servicios.items():
            hechas = por_servicio.get(s, 0)
            meta = previstas[s.lower()]
            porcentaje = hechas * 100 / max(meta, 1)
            detalle = f"de {meta} previstas"
            if porcentaje >= porcentaje_alerta():
                detalle += f" · {int(porcentaje)} %"
            t.fijar(hechas, detalle, porcentaje)
        if resumen:
            o = resumen["por_origen"]
            self.total.fijar(resumen["total"], "Aún no hay canjes hoy." if resumen["total"] == 0 else "")
            self.modalidad.fijar(
                f"Código {o['qr'] + o['codigo']} · Documento F2 {o['documento']} · Diferido {o['diferido']}",
                f"Otras vías: {o['otros']}" if o.get("otros") else "",
            )
            self.anulados.fijar(resumen["anulados"], "no suman en el total")
        while self.caja_alertas.count():
            w = self.caja_alertas.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        alertas = calcular_alertas(resumen, len(self._conflictos), conectado, pendientes)
        for tipo, texto in alertas:
            self.caja_alertas.addWidget(Aviso(texto, tipo))
        self.sin_alertas.setVisible(not alertas)

    def fijar_conflictos(self, conflictos):
        self._conflictos = list(conflictos)
        self.tabla_conflictos.setRowCount(len(self._conflictos))
        for i, c in enumerate(self._conflictos):
            valores = (
                c.get("fecha_canje", "")[11:16],
                c.get("documento", ""),
                c.get("nombre", ""),
                c.get("tipo_canje", ""),
                c.get("motivo_conflicto", ""),
            )
            for j, v in enumerate(valores):
                self.tabla_conflictos.setItem(i, j, QTableWidgetItem(str(v)))
        cabecera = self.tabla_conflictos.horizontalHeader()
        for col in range(4):
            cabecera.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hay = bool(self._conflictos)
        self.titulo_conflictos.setVisible(hay)
        self.tabla_conflictos.setVisible(hay)


class DialogoReporteEntregas(QDialog):
    """RF-ES24: periodo (máx. 93 días), servicio, detalle, totales y Excel.

    Los filtros se aplican solos (sin botón «Consultar») y el Excel sale con lo
    que está en pantalla. Una sola acción principal: «Exportar a Excel».
    """

    def __init__(self, parent=None, consultar=reportes_service.consultar_reporte):
        super().__init__(parent)
        self._consultar = consultar
        self._reporte = None
        self.setWindowTitle("Reporte de canjes")
        self.resize(980, 660)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(14)
        raiz.addWidget(etiqueta("Reporte de canjes", "tituloDialogo", False))
        raiz.addWidget(
            etiqueta(
                "Elige el periodo y el servicio: la tabla se actualiza sola y el "
                "Excel sale con lo que ves aquí.",
                "descripcionPantalla",
            )
        )

        # --- tarjeta de filtros ----------------------------------------------
        tarjeta = QFrame()
        tarjeta.setObjectName("tarjetaFiltros")
        filtros = QHBoxLayout(tarjeta)
        filtros.setContentsMargins(18, 14, 18, 14)
        filtros.setSpacing(14)
        hoy = QDate.currentDate()
        self.desde = QDateEdit(hoy)
        self.hasta = QDateEdit(hoy)
        for campo in (self.desde, self.hasta):
            campo.setCalendarPopup(True)
            campo.setDisplayFormat("yyyy-MM-dd")
            campo.setMinimumWidth(150)
        self.servicio = QComboBox()
        self.servicio.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.servicio.setMinimumWidth(200)
        self.servicio.addItems(
            ["Todos los servicios", "Desayuno", "Almuerzo", "Refrigerio"]
        )
        for texto, w in (
            ("Desde", self.desde),
            ("Hasta", self.hasta),
            ("Servicio", self.servicio),
        ):
            caja = QVBoxLayout()
            caja.setSpacing(6)
            caja.addWidget(etiqueta(texto, "etiquetaCampo", False))
            caja.addWidget(w)
            filtros.addLayout(caja)
        filtros.addStretch()
        rapidos = QVBoxLayout()
        rapidos.setSpacing(6)
        rapidos.addWidget(etiqueta("Rápido", "etiquetaCampo", False))
        fila_rapida = QHBoxLayout()
        fila_rapida.setSpacing(6)
        for texto, dias in (("Hoy", 0), ("7 días", 6), ("Este mes", None)):
            boton = QPushButton(texto)
            boton.setObjectName("chipFiltro")
            boton.setCursor(Qt.CursorShape.PointingHandCursor)
            boton.clicked.connect(lambda _c=False, d=dias: self._rango_rapido(d))
            fila_rapida.addWidget(boton)
        rapidos.addLayout(fila_rapida)
        filtros.addLayout(rapidos)
        raiz.addWidget(tarjeta)

        # Consulta automática al cambiar un filtro (con una pausa corta para no
        # consultar en cada clic de la fecha).
        self._espera = QTimer(self)
        self._espera.setSingleShot(True)
        self._espera.setInterval(300)
        self._espera.timeout.connect(self.consultar)
        self.desde.dateChanged.connect(self._programar)
        self.hasta.dateChanged.connect(self._programar)
        self.servicio.currentIndexChanged.connect(self._programar)

        self.aviso = Aviso("", "info")
        raiz.addWidget(self.aviso)
        self.tabla = QTableWidget(0, 5)
        self.tabla.setHorizontalHeaderLabels(
            ["Fecha y hora", "Documento", "Nombre", "Servicio", "Modalidad"]
        )
        self.tabla.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.tabla.setAlternatingRowColors(True)
        self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        raiz.addWidget(self.tabla, 1)

        # --- pie: totales como badges + acciones -------------------------------
        pie = QHBoxLayout()
        pie.setSpacing(8)
        self.badges_totales = {}
        for clave, texto in (
            ("total", "Total"),
            ("desayuno", "Desayuno"),
            ("almuerzo", "Almuerzo"),
            ("refrigerio", "Refrigerio"),
        ):
            badge = QLabel(f"{texto}  0")
            badge.setObjectName("chipTotal")
            badge.setProperty("principal", "true" if clave == "total" else "false")
            badge.setFixedHeight(34)
            self.badges_totales[clave] = (badge, texto)
            pie.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.lbl_totales = etiqueta("", "textoSecundario")  # texto para lectores
        self.lbl_totales.hide()
        pie.addStretch()
        cerrar = BotonNeutro("Cerrar")
        cerrar.clicked.connect(self.accept)
        self.btn_exportar = BotonPrincipal("Exportar a Excel")
        self.btn_exportar.setEnabled(False)
        self.btn_exportar.clicked.connect(self.exportar)
        pie.addWidget(cerrar)
        pie.addWidget(self.btn_exportar)
        raiz.addLayout(pie)
        self.tabla.setFocus()  # que no abra con la fecha seleccionada
        self.consultar()

    def _programar(self, *_):
        self._espera.start()

    def _rango_rapido(self, dias):
        hoy = QDate.currentDate()
        inicio = (
            QDate(hoy.year(), hoy.month(), 1) if dias is None else hoy.addDays(-dias)
        )
        for campo in (self.desde, self.hasta):
            campo.blockSignals(True)
        self.desde.setDate(inicio)
        self.hasta.setDate(hoy)
        for campo in (self.desde, self.hasta):
            campo.blockSignals(False)
        self.consultar()

    def consultar(self):
        servicio = self.servicio.currentText()
        servicio = None if servicio.startswith("Todos") else servicio
        self.btn_exportar.setEnabled(False)
        ejecutar_en_segundo_plano(
            self._consultar,
            self.desde.date().toString("yyyy-MM-dd"),
            self.hasta.date().toString("yyyy-MM-dd"),
            servicio,
            al_exito=self._mostrar,
            al_error=self._error,
        )

    def _mostrar(self, reporte):
        self._reporte = reporte
        filas = reporte["detalle"]
        self.tabla.setRowCount(len(filas))
        for i, r in enumerate(filas):
            for j, clave in enumerate(
                ("fecha_hora", "documento", "nombre", "servicio", "modalidad")
            ):
                self.tabla.setItem(i, j, QTableWidgetItem(str(r[clave])))
        self.tabla.resizeColumnsToContents()
        self.tabla.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        t = reporte["totales"]
        valores = {"total": reporte["total"], **t}
        for clave, (badge, texto) in self.badges_totales.items():
            badge.setText(f"{texto}  {valores.get(clave, 0)}")
        self.lbl_totales.setText(
            f"Total: {reporte['total']}  ·  Desayuno {t['desayuno']}  ·  Almuerzo {t['almuerzo']}  ·  Refrigerio {t['refrigerio']}"
        )
        self.aviso.fijar("" if filas else "No hay canjes en el periodo.", "info")
        self.btn_exportar.setEnabled(bool(filas))

    def _error(self, error):
        if isinstance(error, ValueError):
            texto = str(error)
        elif isinstance(error, SinConexionError):
            texto = "Sin conexión con el servidor de FoodPass. El reporte necesita conexión."
        elif isinstance(error, ApiError):
            texto = mensaje_de(error)
        else:
            texto = "No se pudo consultar. Avisa a soporte técnico."
        self.aviso.fijar(texto, "error")
        self.btn_exportar.setEnabled(False)

    def exportar(self):
        if not self._reporte:
            return
        carpeta = Path.home() / "Documents"
        sugerido = str(
            (carpeta if carpeta.exists() else Path.home())
            / reportes_service.nombre_archivo("Canjes")
        )
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar reporte", sugerido, "Excel (*.xlsx)"
        )
        if not ruta:
            return
        try:
            reportes_service.exportar_entregas(self._reporte, ruta)
        except PermissionError:  # H-07: archivo abierto en Excel o sin permiso
            self.aviso.fijar(MENSAJE_ARCHIVO_OCUPADO, "error")
            return
        except OSError:
            self.aviso.fijar(MENSAJE_NO_SE_GUARDO, "error")
            return
        self.aviso.fijar(f"Reporte guardado en {ruta}", "info")
