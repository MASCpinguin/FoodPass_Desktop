"""Ventana principal (UX-01): barra lateral con tres pantallas (Ventanilla,
Beneficiarios y Resumen del día), indicador de conexión y tarjeta del operador.

API-first (contrato v3.0):
- Cada 30 s pide el resumen del día (EP-12) y lo reparte a la Ventanilla y al
  Resumen. Si la API no responde en 3 s, pasa a modo diferido.
- En modo diferido reintenta cada 30 s; al volver la red envía la cola (EP-14).
- Al abrir y cada 15 min descarga la lista para el modo diferido (EP-20 + EP-13).
- Si el lector escanea en otra pantalla, vuelve a la Ventanilla con el código
  en el campo, sin canjearlo (UX-09).
"""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from foodpass_desktop.api.errores import ApiError, SinConexionError
from foodpass_desktop.api.escritorio import ApiEscritorio, api_escritorio
from foodpass_desktop.api.trabajador import ejecutar_en_segundo_plano
from foodpass_desktop.services import beneficiarios_service, resumen_service
from foodpass_desktop.services.canje_service import CanjeService
from foodpass_desktop.services.diferido_service import DiferidoService
from foodpass_desktop.services.lector_filter import FiltroLector
from foodpass_desktop.ui.beneficiarios_view import BeneficiariosView
from foodpass_desktop.ui.reporte_view import DialogoReporteEntregas, ResumenView
from foodpass_desktop.ui.ventanilla_view import VentanillaView
from foodpass_desktop.ui.widgets import LogoFoodPass, refrescar_estilo

PANTALLAS = (
    ("ventanilla", "Ventanilla"),
    ("beneficiarios", "Beneficiarios"),
    ("resumen", "Resumen del día"),
)
REFRESCO_MS = 30_000
RECONEXION_MS = 30_000
LISTA_MS = 15 * 60_000


class VentanaPrincipal(QMainWindow):
    cerrar_sesion_solicitado = Signal()

    def __init__(self, parent=None, operador=None, api=None, canje_service=None, conectar=True):
        super().__init__(parent)
        self.operador = operador or {}
        if api is None:
            self._api = api_escritorio
        elif isinstance(api, ApiEscritorio) or hasattr(api, "registrar_canje"):
            self._api = api  # ApiEscritorio o un doble de pruebas con la misma forma
        else:
            self._api = ApiEscritorio(api)
        self.canje_service = canje_service or CanjeService(api=self._api, diferido=DiferidoService(api=self._api))
        self.diferido = self.canje_service.diferido
        self._conectar = conectar
        self.en_linea = True
        self._consultando = False
        self._reconectando = False
        self._descargando = False
        self.setWindowTitle("FoodPass · Escritorio")
        self.resize(1366, 768)
        self.setMinimumSize(1200, 700)
        self.paginas = {}
        self.botones = {}

        central = QWidget()
        central.setObjectName("contenedorPrincipal")
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        barra = QFrame()
        barra.setObjectName("barraLateral")
        barra.setFixedWidth(248)
        menu = QVBoxLayout(barra)
        menu.setContentsMargins(20, 28, 20, 20)
        menu.setSpacing(6)
        menu.addWidget(LogoFoodPass(ancho_logo=208))
        menu.addSpacing(22)

        self.contenido = QStackedWidget()
        self.contenido.setObjectName("areaContenido")
        self.ventanilla = VentanillaView(servicio_canje=self.canje_service)
        self.beneficiarios = BeneficiariosView(listar=self._listar_beneficiarios)
        self.resumen = ResumenView()
        vistas = {"ventanilla": self.ventanilla, "beneficiarios": self.beneficiarios, "resumen": self.resumen}
        self.grupo_navegacion = QButtonGroup(self)
        self.grupo_navegacion.setExclusive(True)
        for clave, titulo in PANTALLAS:
            boton = QPushButton(titulo)
            boton.setObjectName("botonNavegacion")
            boton.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            boton.setCheckable(True)
            boton.setCursor(Qt.CursorShape.PointingHandCursor)
            boton.clicked.connect(lambda _c=False, c=clave: self.mostrar_pantalla(c))
            self.grupo_navegacion.addButton(boton)
            self.botones[clave] = boton
            menu.addWidget(boton)
            self.paginas[clave] = vistas[clave]
            self.contenido.addWidget(vistas[clave])
        menu.addStretch()
        menu.addWidget(self._crear_indicador())
        menu.addSpacing(10)
        menu.addWidget(self._crear_tarjeta_operador())
        menu.addSpacing(10)
        pie = QLabel("SENA · CEAI · ADSO 31")
        pie.setObjectName("pieBarra")
        menu.addWidget(pie)
        layout.addWidget(barra)
        layout.addWidget(self.contenido, 1)

        self.ventanilla.canje_registrado.connect(self._despues_de_canje)
        self.ventanilla.conexion_perdida.connect(self.pasar_a_diferido)
        self.resumen.abrir_reporte.connect(self.abrir_reporte)

        self.filtro_lector = FiltroLector(self._vigilar_lector, self)
        self.filtro_lector.codigo_leido.connect(self._codigo_en_otra_pantalla)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self.filtro_lector)

        self._timer_refresco = QTimer(self)
        self._timer_refresco.setInterval(REFRESCO_MS)
        self._timer_refresco.timeout.connect(self.refrescar)
        self._timer_reconexion = QTimer(self)
        self._timer_reconexion.setInterval(RECONEXION_MS)
        self._timer_reconexion.timeout.connect(self.intentar_reconectar)
        self._timer_lista = QTimer(self)
        self._timer_lista.setInterval(LISTA_MS)
        self._timer_lista.timeout.connect(self.descargar_lista)
        self._pintar_conexion()
        if conectar:
            self._timer_refresco.start()
            self._timer_lista.start()
            self.refrescar()
            self.descargar_lista()
            if self.diferido.pendientes():
                self.intentar_reconectar()  # quedó cola de una sesión anterior
        self.mostrar_pantalla("ventanilla")

    # --- barra lateral ------------------------------------------------------------------
    def _crear_indicador(self):
        marco = QFrame()
        marco.setObjectName("indicadorConexion")
        self.marco_conexion = marco
        fila = QHBoxLayout(marco)
        fila.setContentsMargins(14, 10, 14, 10)
        self.punto_conexion = QLabel("●")
        self.punto_conexion.setObjectName("puntoConexion")
        textos = QVBoxLayout()
        textos.setSpacing(0)
        self.texto_conexion = QLabel("Conectado")
        self.texto_conexion.setObjectName("textoConexion")
        self.texto_conexion.setWordWrap(True)
        self.detalle_conexion = QLabel("")
        self.detalle_conexion.setObjectName("detalleConexion")
        self.detalle_conexion.setWordWrap(True)
        self.detalle_conexion.hide()
        textos.addWidget(self.texto_conexion)
        textos.addWidget(self.detalle_conexion)
        fila.addWidget(self.punto_conexion, 0, Qt.AlignmentFlag.AlignTop)
        fila.addLayout(textos, 1)
        return marco

    def _pintar_conexion(self):
        pendientes = self.diferido.pendientes()
        if self.en_linea:
            estado, texto = "conectado", "Conectado"
            detalle = f"Enviando {pendientes} pendientes…" if pendientes else ""
            if not detalle and self.diferido.lista_desactualizada() and self._conectar:
                detalle = "Lista sin conexión desactualizada"
            ayuda = "API de FoodPass en línea."
        else:
            estado, texto = "parcial", "Sin conexión · modo diferido"
            detalle = f"{pendientes} {'pendiente' if pendientes == 1 else 'pendientes'} · canjea con F2"
            if self.diferido.lista_desactualizada():
                detalle += " · lista desactualizada"
            ayuda = (
                "La API no responde. Puedes seguir canjeando por documento (F2); "
                "los canjes se envían solos cuando vuelva la conexión."
            )
        for widget in (self.punto_conexion, self.marco_conexion):
            widget.setProperty("estado", estado)
            refrescar_estilo(widget)
        self.texto_conexion.setText(texto)
        self.detalle_conexion.setText(detalle)
        self.detalle_conexion.setVisible(bool(detalle))
        self.marco_conexion.setToolTip(ayuda)

    def _crear_tarjeta_operador(self):
        tarjeta = QFrame()
        tarjeta.setObjectName("tarjetaOperador")
        caja = QVBoxLayout(tarjeta)
        caja.setContentsMargins(14, 12, 14, 12)
        caja.setSpacing(6)
        etiqueta = QLabel("OPERADOR")
        etiqueta.setObjectName("etiquetaOperador")
        caja.addWidget(etiqueta)
        self.nombre_operador = QLabel(self.operador.get("nombre") or "Sin sesión")
        self.nombre_operador.setObjectName("nombreOperador")
        self.nombre_operador.setWordWrap(True)
        caja.addWidget(self.nombre_operador)
        self.boton_cerrar_sesion = QPushButton("Cerrar sesión")
        self.boton_cerrar_sesion.setObjectName("botonCerrarSesion")
        self.boton_cerrar_sesion.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.boton_cerrar_sesion.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_cerrar_sesion.clicked.connect(self.solicitar_cierre_sesion)
        caja.addWidget(self.boton_cerrar_sesion)
        return tarjeta

    # --- navegación -----------------------------------------------------------------------
    def mostrar_pantalla(self, clave):
        self.contenido.setCurrentWidget(self.paginas[clave])
        self.botones[clave].setChecked(True)
        if clave == "beneficiarios" and self._conectar:
            self.beneficiarios.cargar()
        if clave == "resumen" and self._conectar:
            self.refrescar()
        if clave == "ventanilla":
            self.ventanilla.input_codigo.setFocus()

    def pantalla_actual(self):
        actual = self.contenido.currentWidget()
        return next((c for c, w in self.paginas.items() if w is actual), None)

    def abrir_reporte(self):
        DialogoReporteEntregas(self).exec()

    def _vigilar_lector(self):
        return self.isVisible() and self.isActiveWindow() and self.pantalla_actual() != "ventanilla"

    def _codigo_en_otra_pantalla(self, codigo):
        self.mostrar_pantalla("ventanilla")
        self.ventanilla.recibir_codigo_externo(codigo)

    def _listar_beneficiarios(self):
        return beneficiarios_service.listar(self._api)

    # --- cierre de sesión con canjes pendientes --------------------------------------------
    def solicitar_cierre_sesion(self):
        pendientes = self.diferido.pendientes()
        if pendientes:
            respuesta = QMessageBox.warning(
                self,
                "Canjes pendientes",
                f"Hay {pendientes} {'canje diferido' if pendientes == 1 else 'canjes diferidos'} sin enviar.\n\n"
                "Espera a que vuelva la conexión para que se envíen. Si cierras sesión, "
                "quedan guardados en este equipo y se envían en el próximo inicio de sesión.\n\n"
                "¿Cerrar sesión de todos modos?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if respuesta != QMessageBox.StandardButton.Yes:
                return
        else:
            self.diferido.borrar_al_cerrar()
        self.cerrar_sesion_solicitado.emit()

    # --- datos del día (EP-12) --------------------------------------------------------------
    def _despues_de_canje(self):
        self._pintar_conexion()
        if self.en_linea:
            self.refrescar()

    def refrescar(self):
        if not self._conectar or self._consultando or not self.en_linea:
            self._pintar_resumen(None)
            return
        self._consultando = True
        ejecutar_en_segundo_plano(
            resumen_service.obtener_resumen, self._api, al_exito=self._resumen_listo, al_error=self._resumen_fallo
        )

    def _resumen_listo(self, resumen):
        self._consultando = False
        self.ventanilla.fijar_conteo_del_dia(resumen["por_servicio"])
        self._pintar_resumen(resumen)

    def _resumen_fallo(self, error):
        self._consultando = False
        if isinstance(error, SinConexionError):
            self.pasar_a_diferido()
        else:
            self._pintar_resumen(None)

    def _pintar_resumen(self, resumen):
        self.resumen.actualizar(
            resumen, self.en_linea, conflictos=self.diferido.conflictos(), pendientes=self.diferido.pendientes()
        )

    # --- modo diferido ---------------------------------------------------------------------
    def pasar_a_diferido(self):
        if not self.en_linea:
            self._pintar_conexion()
            return
        self.en_linea = False
        self.ventanilla.fijar_conexion(False)
        self._pintar_conexion()
        self._pintar_resumen(None)
        if self._conectar:
            self._timer_reconexion.start()

    def intentar_reconectar(self):
        if self._reconectando or not self._conectar:
            return
        self._reconectando = True
        ejecutar_en_segundo_plano(self._reconectar_en_hilo, al_exito=self._reconectado, al_error=self._sigue_sin_red)

    def _reconectar_en_hilo(self):
        if not self._api.cliente.alcanzable(timeout=3):
            raise SinConexionError("sin respuesta")
        return self.diferido.sincronizar()

    def _reconectado(self, resultado):
        self._reconectando = False
        self._timer_reconexion.stop()
        estaba = self.en_linea
        self.en_linea = True
        self.ventanilla.fijar_conexion(True)
        self._pintar_conexion()
        enviados = resultado.get("registrados", 0) + resultado.get("ya_sincronizados", 0)
        problemas = resultado.get("conflictos", 0) + resultado.get("errores", 0)
        if not estaba or enviados or problemas:
            texto = "Conexión recuperada."
            if enviados:
                texto += f" Se enviaron {enviados} canjes diferidos."
            if problemas:
                texto += f" {problemas} quedaron en «Canjes en conflicto» del Resumen del día."
            self.ventanilla.lbl_ayuda_lectura.setText(texto)
            self.ventanilla.lbl_ayuda_lectura.show()
        self.refrescar()
        if self.diferido.lista_desactualizada():
            self.descargar_lista()

    def _sigue_sin_red(self, error):
        self._reconectando = False
        if isinstance(error, ApiError):
            # H-01: la API respondió pero no aceptó el envío (401, 403, 5xx). Hay
            # conexión; la cola sigue intacta y se reintenta en 30 s.
            if self._conectar:
                self._timer_reconexion.start()
            self._pintar_conexion()
            return
        if self.en_linea:
            self.pasar_a_diferido()
        else:
            self._pintar_conexion()

    def descargar_lista(self):
        if self._descargando or not self.en_linea or not self._conectar:
            return
        self._descargando = True
        ejecutar_en_segundo_plano(self.diferido.actualizar_lista, al_exito=self._lista_lista, al_error=self._lista_fallo)

    def _lista_lista(self, _n):
        self._descargando = False
        self._pintar_conexion()

    def _lista_fallo(self, error):
        self._descargando = False
        if isinstance(error, SinConexionError):
            self.pasar_a_diferido()
        else:
            self._pintar_conexion()
