"""Beneficiarios (RF-ES36 · CU-14 · UX-12): solo consulta.

La lista la gestiona Bienestar al Aprendiz; desde el escritorio no se agrega
ni se modifica nada (separación de funciones, D-36).
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from foodpass_desktop.api.errores import SinConexionError
from foodpass_desktop.api.trabajador import ejecutar_en_segundo_plano
from foodpass_desktop.services import beneficiarios_service
from foodpass_desktop.ui.widgets import Aviso, BotonNeutro, TarjetaMetrica, etiqueta

POR_PAGINA = beneficiarios_service.POR_PAGINA
COLUMNAS = ("Documento", "Nombre", "Ficha", "Cuenta", "Estado")


def _tabla(columnas):
    tabla = QTableWidget(0, len(columnas))
    tabla.setHorizontalHeaderLabels(columnas)
    tabla.verticalHeader().setVisible(False)
    tabla.setAlternatingRowColors(True)
    tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    tabla.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    tabla.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    tabla.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return tabla


class BeneficiariosView(QWidget):
    def __init__(self, parent=None, listar=beneficiarios_service.listar):
        super().__init__(parent)
        self.setObjectName("paginaContenido")
        self._listar = listar
        self._todos = []
        self._filtrados = []
        self._pagina = 0
        self._cargando = False
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(36, 30, 36, 24)
        raiz.setSpacing(14)
        raiz.addWidget(etiqueta("Beneficiarios", "tituloPantalla", False))
        raiz.addWidget(
            etiqueta(
                "Consulta quién tiene el apoyo de alimentación. La lista la gestiona Bienestar al Aprendiz.",
                "descripcionPantalla",
            )
        )

        metricas = QHBoxLayout()
        self.m_activos = TarjetaMetrica("Activos")
        self.m_inactivos = TarjetaMetrica("Inactivos")
        self.m_sin_cuenta = TarjetaMetrica("Sin cuenta en FoodPass")
        for m in (self.m_activos, self.m_inactivos, self.m_sin_cuenta):
            metricas.addWidget(m)
        raiz.addLayout(metricas)

        self.aviso = Aviso("", "info")
        raiz.addWidget(self.aviso)

        filtros = QHBoxLayout()
        self.buscar = QLineEdit()
        self.buscar.setObjectName("buscadorBeneficiarios")
        self.buscar.setPlaceholderText("Busca por nombre o documento")
        self.buscar.setMinimumHeight(46)
        self.buscar.textChanged.connect(self._filtrar)
        self.estado = QComboBox()
        self.estado.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.estado.setMinimumWidth(170)
        self.estado.addItems(["Activos", "Inactivos", "Todos"])
        self.estado.currentIndexChanged.connect(self._filtrar)
        filtros.addWidget(self.buscar, 1)
        filtros.addWidget(self.estado)
        raiz.addLayout(filtros)

        self.tabla = _tabla(COLUMNAS)
        cabecera = self.tabla.horizontalHeader()
        cabecera.setStretchLastSection(False)
        for i, modo in enumerate(
            (
                QHeaderView.ResizeMode.ResizeToContents,
                QHeaderView.ResizeMode.Stretch,
                QHeaderView.ResizeMode.ResizeToContents,
                QHeaderView.ResizeMode.ResizeToContents,
                QHeaderView.ResizeMode.ResizeToContents,
            )
        ):
            cabecera.setSectionResizeMode(i, modo)
        raiz.addWidget(self.tabla, 1)
        self.lbl_vacio = etiqueta("", "textoSecundario", True)
        self.lbl_vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_vacio.hide()
        raiz.addWidget(self.lbl_vacio)

        pie = QHBoxLayout()
        self.lbl_pagina = etiqueta("", "textoSecundario", False)
        self.btn_anterior = BotonNeutro("Anterior")
        self.btn_siguiente = BotonNeutro("Siguiente")
        self.btn_anterior.clicked.connect(lambda: self._cambiar_pagina(-1))
        self.btn_siguiente.clicked.connect(lambda: self._cambiar_pagina(1))
        pie.addWidget(self.lbl_pagina, 1)
        pie.addWidget(self.btn_anterior)
        pie.addWidget(self.btn_siguiente)
        raiz.addLayout(pie)

        # Al volver a la pantalla se recarga, sin consultar más de una vez por minuto
        self._vigencia = QTimer(self)
        self._vigencia.setSingleShot(True)
        self._vigencia.setInterval(60_000)

    # --- datos -------------------------------------------------------------------------
    def cargar(self, forzar=False):
        if self._cargando or (self._vigencia.isActive() and not forzar):
            return
        self._cargando = True
        ejecutar_en_segundo_plano(self._listar, al_exito=self._cargado, al_error=self._error)

    def _cargado(self, datos):
        self._cargando = False
        self._vigencia.start()
        self._todos = datos["items"]
        self.m_activos.fijar(datos["activos"])
        self.m_inactivos.fijar(datos["inactivos"])
        self.m_sin_cuenta.fijar(datos["sin_cuenta"], "no pueden canjear hasta registrarse")
        self.aviso.fijar("", "info")
        self._filtrar()

    def _error(self, error):
        self._cargando = False
        if isinstance(error, SinConexionError):
            texto = "Sin conexión con el servidor de FoodPass. La lista se mostrará cuando vuelva la red."
        else:
            texto = "No se pudo leer la lista de beneficiarios. Avisa a soporte técnico."
        self.aviso.fijar(texto, "advertencia")

    def _filtrar(self):
        estado = {"Activos": "activo", "Inactivos": "inactivo"}.get(self.estado.currentText(), "todos")
        self._filtrados = beneficiarios_service.filtrar(self._todos, self.buscar.text(), estado)
        self._pagina = 0
        self._pintar()

    def _cambiar_pagina(self, paso):
        self._pagina += paso
        self._pintar()

    def _pintar(self):
        paginas = max(1, -(-len(self._filtrados) // POR_PAGINA))
        self._pagina = max(0, min(self._pagina, paginas - 1))
        inicio = self._pagina * POR_PAGINA
        filas = self._filtrados[inicio : inicio + POR_PAGINA]
        self.tabla.setRowCount(len(filas))
        for i, b in enumerate(filas):
            valores = (
                b["documento"],
                b["nombre"],
                b.get("ficha") or "—",
                "Sí" if b["tiene_cuenta"] else "No",
                "Activo" if b["activo"] else "Inactivo",
            )
            for j, valor in enumerate(valores):
                self.tabla.setItem(i, j, QTableWidgetItem(str(valor)))
        total = len(self._filtrados)
        self.lbl_pagina.setText(
            f"{total} {'resultado' if total == 1 else 'resultados'} · página {self._pagina + 1} de {paginas}"
        )
        if total == 0 and self._todos:
            self.lbl_vacio.setText("No hay beneficiarios que coincidan con la búsqueda y el filtro.")
        elif total == 0:
            self.lbl_vacio.setText("Aún no hay beneficiarios cargados. La lista la carga Bienestar al Aprendiz.")
        self.lbl_vacio.setVisible(total == 0)
        self.btn_anterior.setEnabled(self._pagina > 0)
        self.btn_siguiente.setEnabled(self._pagina < paginas - 1)
