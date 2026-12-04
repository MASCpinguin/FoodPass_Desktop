"""Ventanilla (RF-ES33, RF-ES17, RF-ES20, RF-ES21, RF-ES34, RF-ES40 · UX-02 a UX-10).

- El servicio viene preseleccionado por la hora; F5 / F6 / F7 lo cambian.
- El campo de lectura siempre tiene el foco. Enter registra; no hay que confirmar.
- F2 cambia el mismo campo a «Documento» con sugerencias desde 4 dígitos.
  Enter registra solo si hay una coincidencia; con varias, flechas y Enter.
  Esc cancela y vuelve a «Código».
- La tarjeta queda hasta la siguiente lectura. «Anular» vive en la tarjeta del
  último canje durante 2 minutos.
- Una misma lectura repetida en menos de 1,5 s no se envía a la API.
"""

import time
from datetime import datetime

from PySide6.QtCore import QEvent, QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QRegularExpressionValidator, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from foodpass_desktop.api.trabajador import ejecutar_en_segundo_plano
from foodpass_desktop.core import sonidos
from foodpass_desktop.core.config import raciones_previstas
from foodpass_desktop.services.canje_service import (
    MOTIVO_POR_DEFECTO,
    MOTIVOS_ANULACION,
    MOTIVOS_CANJE_MANUAL,
    CanjeService,
    ResultadoCanje,
    documento_valido,
)
from foodpass_desktop.ui.widgets import (
    Badge,
    BotonDestructivo,
    BotonNeutro,
    TarjetaMetrica,
    etiqueta,
    refrescar_estilo,
)
from foodpass_desktop.ui.widgets.tarjeta_resultado import TarjetaResultado, tono_de
from foodpass_desktop.services.servicio_por_hora import (
    ahora_bogota,
    franja_activa,
    servicio_por_hora,
    tecla_de,
)

SEGUNDOS_ANULACION = 120
SEGUNDOS_DOBLE_LECTURA = 1.5
MAX_LECTURAS = 100
MIN_DIGITOS_BUSQUEDA = 4
ESPERA_BUSQUEDA_MS = 150
_ESCALA_HORA = "%I:%M %p"
MENSAJE_LECTURA_EN_CURSO = "Espera: se está registrando la lectura anterior. Vuelve a escanear."

BADGE_POR_TONO = {
    "verde": ("canjeado", "Canjeado"),
    "rojo": ("error", "Rechazado"),
    "ambar": ("ya_recibio", "Revisar"),
    "gris": ("neutro", "Anulado"),
}
MOTIVO_CORTO = {
    "no_beneficiario": "No está en la base",
    "inactivo": "Beneficiario inactivo",
    "sin_cuenta": "Sin cuenta en FoodPass",
    "codigo_usado": "Código ya usado",
    "codigo_vencido": "Código vencido",
    "no_reconocido": "Código no reconocido",
    "repetido": "Lectura repetida",
    "sin_conexion": "Sin conexión",
    "error": "No se registró",
    "sin_permiso": "Sin permiso",
}


class DialogoAnular(QDialog):
    """Confirmación de anulación con motivo (RF-ES34 · acción irreversible)."""

    def __init__(self, nombre, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Anular canje")
        self.setModal(True)
        self.setFixedWidth(460)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(28, 28, 28, 28)
        caja.setSpacing(12)
        caja.addWidget(etiqueta("Anular canje", "tituloDialogo"))
        caja.addWidget(
            etiqueta(
                f"Vas a anular el canje de {nombre}. El día queda libre para el aprendiz verdadero.",
                "textoSecundario",
            )
        )
        caja.addWidget(etiqueta("Motivo", "etiquetaCampo"))
        self.combo = QComboBox()
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo.setMinimumWidth(170)
        self.combo.addItems(MOTIVOS_ANULACION)
        caja.addWidget(self.combo)
        fila = QHBoxLayout()
        fila.addStretch()
        cancelar = BotonNeutro("Cancelar")
        cancelar.clicked.connect(self.reject)
        anular = BotonDestructivo("Anular canje")
        anular.clicked.connect(self.accept)
        fila.addWidget(cancelar)
        fila.addWidget(anular)
        caja.addLayout(fila)


class PanelSugerencias(QFrame):
    """Lista de coincidencias de F2, flotando bajo el campo de lectura."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panelSugerencias")
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(0)
        self.lista = QListWidget()
        self.lista.setObjectName("listaSugerencias")
        self.lista.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.lista.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        caja.addWidget(self.lista)
        self.ayuda = etiqueta("", "ayudaSugerencias")
        caja.addWidget(self.ayuda)
        self.hide()

    def mostrar(self, items, indice, ayuda):
        self.lista.clear()
        for b in items:
            if not b.get("activo", True):
                estado = "Inactivo"
            else:
                estado = "Con cuenta" if b.get("tiene_cuenta") else "Sin cuenta"
            item = QListWidgetItem(f"{b.get('nombre', '')}  ·  {b.get('documento', '')}      [{estado}]")
            self.lista.addItem(item)
        self.lista.setCurrentRow(indice)
        self.lista.setFixedHeight(max(0, len(items)) * 44 + (4 if items else 0))
        self.lista.setVisible(bool(items))
        self.ayuda.setText(ayuda)
        self.adjustSize()
        self.show()
        self.raise_()


class VentanillaView(QWidget):
    canje_registrado = Signal()
    conexion_perdida = Signal()

    def __init__(self, parent=None, servicio_canje: CanjeService | None = None, reloj=ahora_bogota):
        super().__init__(parent)
        self.setObjectName("vistaVentanilla")
        self.canje_service = servicio_canje or CanjeService()
        self._reloj = reloj
        self.servicio_actual = None
        self.servicio_manual = False
        self.modo = "codigo"
        self._procesando = False
        self._dialogo_abierto = False
        self._ultimo_canje = None
        self._ultima_lectura = ("", 0.0)
        self._lecturas = []
        self._entrada_actual = ""
        self._contador = {"Desayuno": 0, "Almuerzo": 0, "Refrigerio": 0}
        self._sugerencias = []
        self._indice = -1
        self._busqueda_n = 0
        self._busqueda_lista = True  # la última búsqueda ya respondió
        self._enter_pendiente = False
        self._navego = False
        self._en_linea = True

        self.timer_anular = QTimer(self)
        self.timer_anular.setSingleShot(True)
        self.timer_anular.timeout.connect(self._vencer_anulacion)
        self.timer_cuenta_anular = QTimer(self)
        self.timer_cuenta_anular.setInterval(1000)
        self.timer_cuenta_anular.timeout.connect(self._pintar_boton_anular)
        self.timer_busqueda = QTimer(self)
        self.timer_busqueda.setSingleShot(True)
        self.timer_busqueda.setInterval(ESPERA_BUSQUEDA_MS)
        self.timer_busqueda.timeout.connect(self._buscar)
        self.timer_franja = QTimer(self)
        self.timer_franja.setInterval(30_000)
        self.timer_franja.timeout.connect(self.revisar_franja)

        self.setup_ui()
        self.registrar_atajos()
        self.seleccionar_servicio(servicio_por_hora(self._reloj()), manual=False)
        self.timer_franja.start()

    # --- construcción ------------------------------------------------------------
    def setup_ui(self):
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(36, 26, 36, 16)
        raiz.setSpacing(12)

        encabezado = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(etiqueta("Ventanilla", "tituloVentanilla", False))
        col.addWidget(etiqueta("Escanea el código FoodPass. No hace falta confirmar.", "subtituloVentanilla"))
        encabezado.addLayout(col, 1)
        col_servicio = QVBoxLayout()
        col_servicio.setSpacing(4)
        pildoras = QFrame()
        pildoras.setObjectName("contenedorPildoraServicios")
        fila_p = QHBoxLayout(pildoras)
        fila_p.setContentsMargins(4, 4, 4, 4)
        fila_p.setSpacing(4)
        self.botones_servicio = {}
        for servicio in ("Desayuno", "Almuerzo", "Refrigerio"):
            btn = QPushButton(f"{servicio}  {tecla_de(servicio)}")
            btn.setObjectName("btnServicioPildora")
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, s=servicio: self.seleccionar_servicio(s))
            fila_p.addWidget(btn)
            self.botones_servicio[servicio] = btn
        self.btn_desayuno = self.botones_servicio["Desayuno"]
        self.btn_almuerzo = self.botones_servicio["Almuerzo"]
        self.btn_refrigerio = self.botones_servicio["Refrigerio"]
        col_servicio.addWidget(pildoras)
        self.lbl_origen_servicio = etiqueta("", "origenServicio", False)
        self.lbl_origen_servicio.setAlignment(Qt.AlignmentFlag.AlignRight)
        col_servicio.addWidget(self.lbl_origen_servicio)
        encabezado.addLayout(col_servicio)
        raiz.addLayout(encabezado)

        self.lbl_aviso_franja = etiqueta("", "avisoFranja")
        self.lbl_aviso_franja.hide()
        raiz.addWidget(self.lbl_aviso_franja)

        self.caja_lectura = QFrame()
        self.caja_lectura.setObjectName("cajaLecturaQR")
        self.caja_lectura.setProperty("modo", "codigo")
        fila_l = QHBoxLayout(self.caja_lectura)
        fila_l.setContentsMargins(16, 4, 8, 4)
        fila_l.setSpacing(12)
        self.lbl_icono_lectura = etiqueta("⛶", "iconoLectura", False)
        fila_l.addWidget(self.lbl_icono_lectura)
        self.lbl_modo = QLabel("Código")
        self.lbl_modo.setObjectName("chipModoLectura")
        self.lbl_modo.setProperty("modo", "codigo")
        fila_l.addWidget(self.lbl_modo)
        self.input_codigo = QLineEdit()
        self.input_codigo.setObjectName("inputLecturaQR")
        self.input_codigo.setMaxLength(200)
        self.input_codigo.returnPressed.connect(self.procesar_entrada)
        self.input_codigo.textEdited.connect(self._texto_editado)
        self.input_codigo.installEventFilter(self)
        self._validador_documento = QRegularExpressionValidator(QRegularExpression(r"\d{0,15}"), self)
        fila_l.addWidget(self.input_codigo, 1)
        self.combo_motivo = QComboBox()
        self.combo_motivo.setObjectName("comboMotivoManual")
        self.combo_motivo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.combo_motivo.addItems(MOTIVOS_CANJE_MANUAL)
        self.combo_motivo.setToolTip("Motivo del canje por documento")
        self.combo_motivo.hide()
        fila_l.addWidget(self.combo_motivo)
        self.btn_manual = QPushButton("Documento  F2")
        self.btn_manual.setObjectName("btnAtajoManual")
        self.btn_manual.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_manual.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manual.clicked.connect(self.alternar_modo_documento)
        fila_l.addWidget(self.btn_manual)
        raiz.addWidget(self.caja_lectura)

        self.lbl_ayuda_lectura = etiqueta("", "ayudaLectura")
        self.lbl_ayuda_lectura.hide()
        raiz.addWidget(self.lbl_ayuda_lectura)

        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(20)
        self.tarjeta = TarjetaResultado()
        self.tarjeta.btn_anular.clicked.connect(self.anular_ultimo)
        self.btn_anular = self.tarjeta.btn_anular
        cuerpo.addWidget(self.tarjeta, 3)

        derecha = QVBoxLayout()
        derecha.setSpacing(12)
        self.metrica = TarjetaMetrica("Canjes del servicio", con_barra=True)
        derecha.addWidget(self.metrica)
        panel = QFrame()
        panel.setObjectName("panelLecturas")
        caja_p = QVBoxLayout(panel)
        caja_p.setContentsMargins(18, 16, 18, 16)
        caja_p.setSpacing(8)
        caja_p.addWidget(etiqueta("Últimas lecturas", "tituloSeccion", False))
        self.scroll_lecturas = QScrollArea()
        self.scroll_lecturas.setObjectName("scrollLecturas")
        self.scroll_lecturas.setWidgetResizable(True)
        self.scroll_lecturas.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_lecturas.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_lecturas.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        contenedor = QWidget()
        contenedor.setObjectName("contenedorLecturas")
        envoltura = QVBoxLayout(contenedor)
        envoltura.setContentsMargins(0, 0, 14, 0)
        envoltura.setSpacing(0)
        self.caja_lecturas = QVBoxLayout()
        self.caja_lecturas.setSpacing(8)
        envoltura.addLayout(self.caja_lecturas)
        self.lbl_sin_lecturas = etiqueta("Aún no hay lecturas.", "textoSecundario")
        envoltura.addWidget(self.lbl_sin_lecturas)
        envoltura.addStretch()
        self.scroll_lecturas.setWidget(contenedor)
        caja_p.addWidget(self.scroll_lecturas, 1)
        derecha.addWidget(panel, 1)
        cuerpo.addLayout(derecha, 2)
        raiz.addLayout(cuerpo, 1)

        self.lbl_atajos = etiqueta(
            "F5 · F6 · F7  servicio      F2  documento      Enter  registrar      Esc  volver al escaneo",
            "franjaAtajos",
            False,
        )
        raiz.addWidget(self.lbl_atajos)

        self.sugerencias = PanelSugerencias(self)

        self.timer_foco = QTimer(self)
        self.timer_foco.setInterval(500)
        self.timer_foco.timeout.connect(self.verificar_foco)
        self.timer_foco.start()
        self._pintar_modo()

    def registrar_atajos(self):
        for tecla, accion in (
            (Qt.Key.Key_F5, lambda: self.seleccionar_servicio("Desayuno")),
            (Qt.Key.Key_F6, lambda: self.seleccionar_servicio("Almuerzo")),
            (Qt.Key.Key_F7, lambda: self.seleccionar_servicio("Refrigerio")),
            (Qt.Key.Key_F2, self.entrar_modo_documento),
        ):
            atajo = QShortcut(QKeySequence(tecla), self)
            atajo.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            atajo.activated.connect(accion)

    # --- teclas dentro del campo (flechas y Esc) -------------------------------------
    def eventFilter(self, objeto, evento):
        if objeto is self.input_codigo and evento.type() == QEvent.Type.KeyPress:
            tecla = evento.key()
            if tecla == Qt.Key.Key_Escape:
                self.cancelar()
                return True
            if self.modo == "documento" and self._sugerencias and tecla in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                paso = 1 if tecla == Qt.Key.Key_Down else -1
                self._indice = (self._indice + paso) % len(self._sugerencias)
                self._navego = True
                self._mostrar_sugerencias()
                return True
        return super().eventFilter(objeto, evento)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._ubicar_sugerencias()

    def _ubicar_sugerencias(self):
        geo = self.caja_lectura.geometry()
        self.sugerencias.setFixedWidth(geo.width())
        self.sugerencias.move(geo.left(), geo.bottom() + 4)

    # --- servicio (UX-02 · UX-03) -----------------------------------------------------
    def seleccionar_servicio(self, servicio: str, manual: bool = True):
        self.servicio_actual = servicio
        self.servicio_manual = manual
        for s, btn in self.botones_servicio.items():
            btn.setChecked(s == servicio)
        self.lbl_origen_servicio.setText("Elegido por el operador" if manual else "Preseleccionado por la hora")
        self.revisar_franja()
        self._pintar_modo()
        self._actualizar_metrica()
        self.input_codigo.setFocus()

    def revisar_franja(self):
        """Si el servicio fue elegido a mano y empieza otra franja, avisa; no cambia solo.
        Si viene de la hora, sigue a la hora."""
        ahora = self._reloj()
        if not self.servicio_manual:
            sugerido = servicio_por_hora(ahora)
            if sugerido != self.servicio_actual:
                self.seleccionar_servicio(sugerido, manual=False)
                return
            self.lbl_aviso_franja.hide()
            return
        franja = franja_activa(ahora)
        if franja and franja != self.servicio_actual:
            self.lbl_aviso_franja.setText(
                f"Son las {ahora:%H:%M}: ¿cambiar a {franja}? Oprime {tecla_de(franja)}."
            )
            self.lbl_aviso_franja.show()
        else:
            self.lbl_aviso_franja.hide()

    def fijar_conteo_del_dia(self, por_servicio: dict):
        for s in self._contador:
            valor = por_servicio.get(s, por_servicio.get(s.lower()))
            if valor is not None:
                self._contador[s] = int(valor)
        self._actualizar_metrica()

    def _actualizar_metrica(self):
        if not self.servicio_actual:
            return
        previstas = raciones_previstas()[self.servicio_actual.lower()]
        hechas = self._contador[self.servicio_actual]
        self.metrica.lbl_etiqueta.setText(f"Canjes del servicio · {self.servicio_actual}")
        self.metrica.fijar(hechas, f"de {previstas} previstas", hechas * 100 / max(previstas, 1))

    def fijar_conexion(self, en_linea: bool):
        self._en_linea = en_linea
        self.canje_service.en_linea = en_linea
        self._pintar_modo()

    # --- modo del campo (UX-05) ----------------------------------------------------------
    def entrar_modo_documento(self):
        if self.modo != "documento":
            self.modo = "documento"
            self.input_codigo.clear()
            self._limpiar_sugerencias()
            self._pintar_modo()
        self.input_codigo.setFocus()

    def alternar_modo_documento(self):
        if self.modo == "documento":
            self.salir_modo_documento()
        else:
            self.entrar_modo_documento()

    def salir_modo_documento(self):
        self.modo = "codigo"
        self.input_codigo.clear()
        self._limpiar_sugerencias()
        self.combo_motivo.setCurrentIndex(0)
        self._pintar_modo()
        self.input_codigo.setFocus()

    def cancelar(self):
        """Esc: cancela el documento o borra lo escrito."""
        if self.modo == "documento":
            self.salir_modo_documento()
        else:
            self.input_codigo.clear()
        self.lbl_ayuda_lectura.hide()

    def _pintar_modo(self):
        documento = self.modo == "documento"
        for w in (self.caja_lectura, self.lbl_modo):
            w.setProperty("modo", self.modo)
            refrescar_estilo(w)
        self.lbl_modo.setText("Documento" if documento else "Código")
        self.lbl_icono_lectura.setText("#" if documento else "⛶")
        self.combo_motivo.setVisible(documento)
        self.input_codigo.setValidator(self._validador_documento if documento else None)
        self.input_codigo.setMaxLength(15 if documento else 200)
        servicio = self.servicio_actual or ""
        if documento:
            texto = f"{servicio} · digita el documento (desde 4 números aparecen sugerencias)"
            if not self._en_linea:
                texto = f"{servicio} · sin conexión: digita el documento"
        elif not self._en_linea:
            texto = f"{servicio} · sin conexión: usa F2 con el documento"
        else:
            texto = f"{servicio} · escanea el código FoodPass"
        self.input_codigo.setPlaceholderText(texto)

    # --- sugerencias de F2 ---------------------------------------------------------------
    def _texto_editado(self, texto):
        self.lbl_ayuda_lectura.hide()
        if self.modo != "documento":
            return
        self._indice = -1
        self._navego = False
        if len(texto.strip()) >= MIN_DIGITOS_BUSQUEDA:
            self._busqueda_lista = False
            self.timer_busqueda.start()
        else:
            self._limpiar_sugerencias()

    def _buscar(self):
        self._busqueda_n += 1
        ejecutar_en_segundo_plano(
            self._buscar_en_hilo,
            self._busqueda_n,
            self.input_codigo.text().strip(),
            al_exito=self._sugerencias_listas,
        )

    def _buscar_en_hilo(self, numero, prefijo):
        items, perdida = self.canje_service.buscar_documento(prefijo)
        return numero, prefijo, items, perdida

    def _sugerencias_listas(self, resultado):
        numero, prefijo, items, perdida = resultado
        if perdida:
            self.conexion_perdida.emit()
        if numero != self._busqueda_n or self.modo != "documento" or prefijo != self.input_codigo.text().strip():
            return  # respuesta vieja
        self._busqueda_lista = True
        self._sugerencias = items
        self._indice = 0 if items else -1
        self._mostrar_sugerencias()
        if self._enter_pendiente:
            self._enter_pendiente = False
            self.procesar_entrada()

    def _mostrar_sugerencias(self):
        n = len(self._sugerencias)
        if n == 0:
            ayuda = "Sin coincidencias en la lista de beneficiarios. Revisa el número · Esc cancela"
        elif n == 1:
            ayuda = "Una coincidencia: oprime Enter para registrar · Esc cancela"
        else:
            ayuda = "Varias coincidencias: sigue digitando o elige con ↑ ↓ y Enter · Esc cancela"
        self._ubicar_sugerencias()
        self.sugerencias.mostrar(self._sugerencias, self._indice, ayuda)

    def _limpiar_sugerencias(self):
        self.timer_busqueda.stop()
        self._busqueda_n += 1
        self._busqueda_lista = True
        self._enter_pendiente = False
        self._sugerencias = []
        self._indice = -1
        self._navego = False
        self.sugerencias.hide()

    # --- canje -------------------------------------------------------------------------------
    def procesar_entrada(self):
        if self._procesando:
            self._rechazar_lectura_en_curso()
            return
        if not self.servicio_actual:
            return
        if self.modo == "documento":
            self._procesar_documento()
        else:
            self._procesar_codigo()

    def _rechazar_lectura_en_curso(self):
        """H-04: llegó otra lectura mientras se registra la anterior.

        No se encola a propósito: el operador debe ver en la tarjeta el nombre y
        el documento de cada aprendiz (control contra capturas del QR). Se borra
        el campo para que no se pegue a la siguiente lectura y se avisa.
        """
        self.input_codigo.clear()
        sonidos.reproducir("doble")
        self.lbl_ayuda_lectura.setText(MENSAJE_LECTURA_EN_CURSO)
        self.lbl_ayuda_lectura.show()

    def _procesar_codigo(self):
        texto = self.input_codigo.text().strip()
        self.input_codigo.clear()
        self.lbl_ayuda_lectura.hide()
        if not texto:
            return
        ahora = time.monotonic()
        anterior, cuando = self._ultima_lectura
        self._ultima_lectura = (texto, ahora)
        if texto == anterior and ahora - cuando < SEGUNDOS_DOBLE_LECTURA:
            self._mostrar(ResultadoCanje("repetido"), registrar_lectura=False)
            return
        self._entrada_actual = texto if len(texto) <= 24 else texto[:12] + "…" + texto[-6:]
        self._lanzar(self.canje_service.registrar_codigo, self.servicio_actual, texto)

    def _procesar_documento(self):
        texto = self.input_codigo.text().strip()
        if not texto:
            return
        if len(texto) >= MIN_DIGITOS_BUSQUEDA and not self._busqueda_lista:
            self._enter_pendiente = True  # se registra cuando lleguen las sugerencias
            if not self.timer_busqueda.isActive():
                self.timer_busqueda.start()
            return
        documento = None
        n = len(self._sugerencias)
        exacta = next((b for b in self._sugerencias if b.get("documento") == texto), None)
        if n == 1:
            documento = self._sugerencias[0]["documento"]
        elif n > 1 and self._navego and 0 <= self._indice < n:
            documento = self._sugerencias[self._indice]["documento"]
        elif n > 1 and exacta:
            documento = exacta["documento"]
        elif n == 0 and documento_valido(texto):
            documento = texto  # la API responde «no está en la base»
        if documento is None:
            QApplication.beep()
            if n > 1:
                self._mostrar_sugerencias()
            else:
                self.lbl_ayuda_lectura.setText("Escribe al menos 5 números del documento.")
                self.lbl_ayuda_lectura.show()
            return
        motivo = self.combo_motivo.currentText() or MOTIVO_POR_DEFECTO
        self._entrada_actual = f"Documento {documento} · F2"
        self.salir_modo_documento()
        self._lanzar(self.canje_service.registrar_documento, self.servicio_actual, documento, motivo)

    def _lanzar(self, funcion, *args):
        self._procesando = True
        ejecutar_en_segundo_plano(funcion, *args, al_exito=self._al_completar_canje, al_error=self._al_fallar_canje)

    def _al_completar_canje(self, resultado: ResultadoCanje):
        self._procesando = False
        if resultado.conexion_perdida:
            self.conexion_perdida.emit()
        self._mostrar(resultado)
        if resultado.tipo in ("entregado", "entregado_diferido"):
            servicio = resultado.datos.get("servicio") or self.servicio_actual
            if servicio in self._contador:
                self._contador[servicio] += 1
            self._actualizar_metrica()
            self._habilitar_anulacion(resultado.datos)
            self.canje_registrado.emit()

    def _al_fallar_canje(self, excepcion: Exception):
        self._procesando = False
        mensaje = str(excepcion) if isinstance(excepcion, ValueError) else None
        self._mostrar(ResultadoCanje("error", {"mensaje": mensaje} if mensaje else {}))

    def _mostrar(self, resultado: ResultadoCanje, registrar_lectura=True):
        datos = resultado.datos or {}
        self._vencer_anulacion()
        self.tarjeta.mostrar_resultado(resultado.tipo, datos)
        tono = tono_de(self.tarjeta.estado)
        sonidos.reproducir_tono(tono)
        if registrar_lectura or resultado.tipo == "repetido":
            tipo_badge, texto_badge = BADGE_POR_TONO.get(tono, ("error", "Revisar"))
            if resultado.tipo == "ya_recibio":
                texto_badge = "Ya recibió"
            elif resultado.tipo == "repetido":
                tipo_badge, texto_badge = "neutro", "Repetida"
            elif resultado.tipo == "entregado_diferido":
                texto_badge = "Diferido"
            nombre = datos.get("nombre") or MOTIVO_CORTO.get(resultado.tipo, "—")
            self._agregar_lectura(nombre, tipo_badge, texto_badge, self._entrada_actual if registrar_lectura else "")
        self.input_codigo.setFocus()

    # --- anulación (UX-07) ------------------------------------------------------------------
    def _habilitar_anulacion(self, datos):
        self._ultimo_canje = {
            "canje_id": datos.get("canje_id"),
            "id_local": datos.get("id_local"),
            "documento": datos.get("documento"),
            "nombre": datos.get("nombre") or "—",
            "servicio": datos.get("servicio") or self.servicio_actual,
        }
        self.timer_anular.start(SEGUNDOS_ANULACION * 1000)
        self.timer_cuenta_anular.start()
        self._pintar_boton_anular()
        self.btn_anular.setVisible(True)

    def anular_ultimo(self):
        canje = self._ultimo_canje
        if not canje:
            return
        self._dialogo_abierto = True
        dialogo = DialogoAnular(canje["nombre"], self)
        aceptado = dialogo.exec() == QDialog.DialogCode.Accepted
        self._dialogo_abierto = False
        self.input_codigo.setFocus()
        if not aceptado or self._ultimo_canje is not canje:
            return
        ejecutar_en_segundo_plano(
            self.canje_service.anular,
            canje,
            dialogo.combo.currentText(),
            al_exito=self._anulacion_terminada,
            al_error=self._anulacion_fallida,
        )

    def _anulacion_fallida(self, _excepcion):
        self.lbl_ayuda_lectura.setText("No se pudo anular. Inténtalo de nuevo o avisa a soporte técnico.")
        self.lbl_ayuda_lectura.show()

    def _anulacion_terminada(self, resultado):
        ok, mensaje = resultado
        canje = self._ultimo_canje or {}
        if ok:
            servicio = canje.get("servicio")
            if servicio in self._contador:
                self._contador[servicio] = max(0, self._contador[servicio] - 1)
                self._actualizar_metrica()
            self.tarjeta.mostrar_resultado("anulado", {"nombre": canje.get("nombre"), "documento": canje.get("documento"), "mensaje": mensaje})
            self._agregar_lectura(canje.get("nombre", "—"), "neutro", "Anulado")
            self._vencer_anulacion()
            self.canje_registrado.emit()
        else:
            self.lbl_ayuda_lectura.setText(mensaje)
            self.lbl_ayuda_lectura.show()
            if "2 minutos" in mensaje:
                self._vencer_anulacion()
        self.input_codigo.setFocus()

    def _pintar_boton_anular(self):
        canje = self._ultimo_canje
        if not canje:
            return
        restante = min(SEGUNDOS_ANULACION, max(0, (self.timer_anular.remainingTime() + 999) // 1000))
        self.btn_anular.setText(f"Anular (no corresponde)  {restante // 60}:{restante % 60:02d}")
        self.btn_anular.setToolTip(f"Anula el canje de {canje.get('nombre', '')}. Solo durante 2 minutos.")

    def _vencer_anulacion(self):
        self._ultimo_canje = None
        self.btn_anular.setVisible(False)
        self.timer_anular.stop()
        self.timer_cuenta_anular.stop()

    # --- lector desde otra pantalla (UX-09) -----------------------------------------------
    def recibir_codigo_externo(self, texto):
        """Deja el código en el campo sin canjearlo: el operador confirma con Enter."""
        if self.modo == "documento":
            self.salir_modo_documento()
        self.input_codigo.setText(texto.strip())
        self.input_codigo.setFocus()
        self.lbl_ayuda_lectura.setText("Código leído en otra pantalla: revisa y oprime Enter para registrarlo.")
        self.lbl_ayuda_lectura.show()

    # --- últimas lecturas ----------------------------------------------------------------
    def _agregar_lectura(self, nombre, tipo, texto_badge, detalle=""):
        hora = datetime.now().strftime(_ESCALA_HORA)
        self._lecturas.insert(0, (hora, nombre, tipo, texto_badge, detalle))
        del self._lecturas[MAX_LECTURAS:]
        while self.caja_lecturas.count():
            item = self.caja_lecturas.takeAt(0)
            viejo = item.widget()
            if viejo:
                viejo.hide()
                viejo.setParent(None)
                viejo.deleteLater()
        for hora, nombre, tipo, badge, detalle in self._lecturas:
            fila_w = QWidget()
            fila_w.setObjectName("filaLecturaCaja")
            fila = QHBoxLayout(fila_w)
            fila.setContentsMargins(0, 0, 0, 0)
            fila.setSpacing(8)
            textos = QVBoxLayout()
            textos.setSpacing(0)
            lbl = QLabel(f"{hora}  ·  {nombre}")
            lbl.setObjectName("filaLectura")
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl.setToolTip(nombre)
            textos.addWidget(lbl)
            if detalle:
                sub = QLabel(detalle)
                sub.setObjectName("detalleLectura")
                sub.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                textos.addWidget(sub)
            fila.addLayout(textos, 1)
            insignia = Badge(badge, tipo)
            insignia.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            fila.addWidget(insignia, 0, Qt.AlignmentFlag.AlignVCenter)
            self.caja_lecturas.addWidget(fila_w)
        self.lbl_sin_lecturas.setVisible(not self._lecturas)
        self.scroll_lecturas.verticalScrollBar().setValue(0)

    # --- foco ------------------------------------------------------------------------------------
    def verificar_foco(self):
        if (
            self.isVisible()
            and not self._dialogo_abierto
            and not self.input_codigo.hasFocus()
            and self.window().isActiveWindow()
        ):
            self.input_codigo.setFocus()
