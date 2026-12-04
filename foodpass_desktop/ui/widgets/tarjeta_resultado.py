"""Tarjeta de resultado de la Ventanilla (UX-06 · Manual de diseño v3.0).

Color completo por resultado (verde, rojo, ámbar, gris), icono, título en
mayúsculas, el servicio en letra grande cuando el canje se registra, nombre y
documento para el cotejo. El resultado queda hasta la siguiente lectura: no
hay que cerrar nada. El botón «Anular» vive dentro de la tarjeta (UX-07).
"""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from foodpass_desktop.ui.widgets.componentes import BotonDestructivo


def _refrescar_estilo(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


# estado -> (tono, icono, título)
ESTADOS = {
    "reposo": ("reposo", "◎", "LISTO PARA ESCANEAR"),
    "entregado": ("verde", "✓", "VALIDADO"),
    "entregado_diferido": ("verde", "✓", "VALIDADO · DIFERIDO"),
    "ya_recibio": ("rojo", "✕", "YA RECIBIÓ HOY"),
    "no_beneficiario": ("rojo", "✕", "NO ESTÁ EN LA BASE"),
    "inactivo": ("rojo", "✕", "BENEFICIARIO INACTIVO"),
    "sin_permiso": ("rojo", "✕", "SIN PERMISO"),
    "sin_cuenta": ("ambar", "!", "ES BENEFICIARIO PERO NO TIENE CUENTA"),
    "codigo_usado": ("ambar", "!", "CÓDIGO NO RECONOCIDO"),
    "codigo_vencido": ("ambar", "!", "CÓDIGO NO RECONOCIDO"),
    "no_reconocido": ("ambar", "!", "CÓDIGO NO RECONOCIDO"),
    "repetido": ("ambar", "!", "ESTE CÓDIGO SE ACABA DE LEER"),
    "sin_conexion": ("ambar", "!", "SIN CONEXIÓN"),
    "error": ("ambar", "!", "NO SE REGISTRÓ"),
    "anulado": ("gris", "↺", "CANJE ANULADO"),
}

DETALLES = {
    "reposo": "El campo siempre tiene el foco: solo escanea. Sin código, F2 y el documento.",
    "entregado": "Compara nombre y documento con la persona.",
    "entregado_diferido": "Sin conexión: se enviará solo cuando vuelva la red. Compara nombre y documento.",
    "no_beneficiario": "No está en la lista de beneficiarios. Si cree que es un error, remítalo a Bienestar al Aprendiz.",
    "inactivo": "Está en la lista, pero inactivo. No entregue; remítalo a Bienestar al Aprendiz.",
    "sin_permiso": "Esta cuenta no tiene acceso al escritorio.",
    "sin_cuenta": "Tiene derecho, pero no se ha registrado en FoodPass. Pídale que cree su cuenta.",
    "codigo_usado": "Ya fue usado o reemplazado. Pida el último código o use F2 con el documento.",
    "codigo_vencido": "Venció (es de otro día). Pida el código de hoy o use F2 con el documento.",
    "no_reconocido": "No es un código de FoodPass. Pida el código correcto o use F2 con el documento.",
    "repetido": "Es la misma lectura de hace unos segundos. Siga con el siguiente aprendiz.",
    "sin_conexion": "Los códigos no se pueden validar sin conexión. Usa F2 con el documento.",
    "error": "No se registró. Inténtalo de nuevo o avisa a soporte técnico.",
    "anulado": "El aprendiz verdadero puede reclamar hoy.",
}

CON_PERSONA = ("entregado", "entregado_diferido", "ya_recibio", "inactivo", "sin_cuenta", "anulado")
MODALIDAD = {"qr": "QR", "codigo": "Código", "documento": "Documento"}


def tono_de(estado):
    return ESTADOS.get(estado, ESTADOS["error"])[0]


class TarjetaResultado(QFrame):
    TAMANOS_NOMBRE = (32, 28, 24, 20)  # px, del más grande al más pequeño
    ANCHO_COMPACTO = 580  # por debajo (ventana de 1200 px) se usa el modo compacto

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tarjetaResultado")
        self.setMinimumHeight(300)
        self._estado = "reposo"
        self.setup_ui()
        self.limpiar()

    @property
    def estado(self):
        return self._estado

    @property
    def tono(self):
        return tono_de(self._estado)

    def setup_ui(self):
        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(32, 28, 32, 28)
        raiz.setSpacing(32)

        self.recuadro_foto = QFrame()
        self.recuadro_foto.setObjectName("recuadroFoto")
        self.recuadro_foto.setFixedSize(200, 200)
        caja_foto = QVBoxLayout(self.recuadro_foto)
        caja_foto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        silueta = QLabel("👤")
        silueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        silueta.setStyleSheet("font-size: 64px; background: transparent;")
        self.lbl_foto = QLabel("Sin foto")
        self.lbl_foto.setObjectName("lblSinFoto")
        self.lbl_foto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        caja_foto.addWidget(silueta)
        caja_foto.addWidget(self.lbl_foto)
        raiz.addWidget(self.recuadro_foto, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(8)
        col.addStretch()
        fila = QHBoxLayout()
        fila.setSpacing(10)
        self.lbl_estado_icono = QLabel("◎")
        self.lbl_estado_icono.setObjectName("lblEstadoIcono")
        self.lbl_estado_titulo = QLabel("")
        self.lbl_estado_titulo.setObjectName("lblEstadoTitulo")
        self.lbl_estado_titulo.setWordWrap(True)
        fila.addWidget(self.lbl_estado_icono, 0, Qt.AlignmentFlag.AlignTop)
        fila.addWidget(self.lbl_estado_titulo, 1)
        col.addLayout(fila)

        self.lbl_servicio = QLabel("")
        self.lbl_servicio.setObjectName("lblServicioGrande")
        col.addWidget(self.lbl_servicio)

        self.lbl_nombre = QLabel("")
        self.lbl_nombre.setObjectName("lblNombreAprendiz")
        self.lbl_nombre.setWordWrap(True)
        self._tamano_nombre = self.TAMANOS_NOMBRE[0]
        col.addWidget(self.lbl_nombre)

        self.lbl_documento = QLabel("")
        self.lbl_documento.setObjectName("lblDocumentoAprendiz")
        col.addWidget(self.lbl_documento)

        fila_chip = QHBoxLayout()
        self.lbl_chip = QLabel("")
        self.lbl_chip.setObjectName("lblChipServicioHora")
        fila_chip.addWidget(self.lbl_chip)
        fila_chip.addStretch()
        col.addLayout(fila_chip)
        self.lbl_detalles = QLabel("")
        self.lbl_detalles.setObjectName("lblDetallesAprendiz")
        self.lbl_detalles.setWordWrap(True)
        col.addWidget(self.lbl_detalles)

        fila_anular = QHBoxLayout()
        self.btn_anular = BotonDestructivo("Anular (no corresponde)")
        self.btn_anular.setObjectName("btnAnularCanje")
        self.btn_anular.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_anular.setVisible(False)
        fila_anular.addWidget(self.btn_anular)
        fila_anular.addStretch()
        col.addLayout(fila_anular)
        col.addStretch()
        raiz.addLayout(col, 1)

    # --- tamaño del nombre ----------------------------------------------------------
    def _medir(self, texto, ancho, px):
        fuente = QFont(self.lbl_nombre.font())
        fuente.setPixelSize(px)
        medidas = QFontMetrics(fuente)
        alto = medidas.boundingRect(QRect(0, 0, ancho, 10_000), Qt.TextFlag.TextWordWrap, texto).height()
        return alto, round(alto / medidas.lineSpacing())

    def _ajustar_nombre(self):
        """32 px; si no cabe en una línea baja hasta 24 px; si aun así no cabe,
        dos líneas desde 28 px hasta 20 px."""
        self.lbl_nombre.ensurePolished()
        texto = self.lbl_nombre.text()
        ancho = self.lbl_nombre.width() if self.lbl_nombre.width() > 120 else 300
        elegido = None
        for px in self.TAMANOS_NOMBRE[:3]:
            alto, lineas = self._medir(texto, ancho, px)
            if lineas <= 1:
                elegido = (px, alto)
                break
        if elegido is None:
            for px in self.TAMANOS_NOMBRE[1:]:
                alto, lineas = self._medir(texto, ancho, px)
                elegido = (px, alto)
                if lineas <= 2:
                    break
        px, alto = elegido
        self._tamano_nombre = px
        self.lbl_nombre.setStyleSheet(f"font-size: {px}px;")
        self.lbl_nombre.setMinimumHeight(alto + 4)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._fijar_modo_compacto(self.width() < self.ANCHO_COMPACTO)
        self._ajustar_nombre()

    def _fijar_modo_compacto(self, compacto):
        if getattr(self, "_compacto", None) == compacto:
            return
        self._compacto = compacto
        lado = 150 if compacto else 200
        self.recuadro_foto.setFixedSize(lado, lado)
        self.recuadro_foto.setStyleSheet(f"border-radius: {lado // 2}px;")
        if compacto:
            self.layout().setContentsMargins(24, 16, 24, 16)
            self.layout().setSpacing(20)
            self.lbl_estado_titulo.setStyleSheet("font-size: 20px;")
        else:
            self.layout().setContentsMargins(32, 28, 32, 28)
            self.layout().setSpacing(32)
            self.lbl_estado_titulo.setStyleSheet("")

    # --- estados --------------------------------------------------------------------
    def _aplicar_estado(self, estado):
        estado = estado if estado in ESTADOS else "error"
        self._estado = estado
        tono, icono, titulo = ESTADOS[estado]
        for w in (self, self.lbl_estado_icono, self.lbl_estado_titulo, self.lbl_nombre, self.lbl_servicio):
            w.setProperty("estado", estado)
            w.setProperty("tono", tono)
            _refrescar_estilo(w)
        self.lbl_estado_icono.setText(icono)
        self.lbl_estado_titulo.setText(titulo)

    def mostrar_resultado(self, tipo: str, datos: dict | None = None):
        datos = datos or {}
        self._aplicar_estado(tipo)
        estado = self._estado
        nombre = datos.get("nombre") or ""
        documento = datos.get("documento") or ""
        servicio = datos.get("servicio") or ""

        self.recuadro_foto.setVisible(estado in CON_PERSONA)
        self.lbl_servicio.setVisible(estado in ("entregado", "entregado_diferido") and bool(servicio))
        self.lbl_servicio.setText(servicio.upper())
        self.lbl_nombre.setVisible(estado in CON_PERSONA and bool(nombre))
        self.lbl_nombre.setText(nombre)
        self.lbl_documento.setVisible(bool(documento))
        self.lbl_documento.setText(f"Documento {documento}" if documento else "")
        self.lbl_chip.setVisible(False)

        detalle = datos.get("mensaje") or DETALLES.get(estado, "")
        if estado in ("entregado", "entregado_diferido"):
            partes = []
            if datos.get("ficha"):
                partes.append(f"Ficha {datos['ficha']}")
            if datos.get("hora"):
                partes.append(datos["hora"])
            partes.append("Diferido" if estado == "entregado_diferido" else MODALIDAD.get(datos.get("origen"), ""))
            self.lbl_chip.setText(" · ".join(p for p in partes if p))
            self.lbl_chip.setVisible(bool(self.lbl_chip.text()))
            detalle = DETALLES[estado]
        elif estado == "ya_recibio":
            recibido = (datos.get("servicio") or "un servicio").lower()
            hora = datos.get("hora")
            detalle = f"Recibió {recibido}" + (f" a las {hora}" if hora else "") + ". Solo un servicio al día: no entregue."
        self.lbl_detalles.setText(detalle)
        self._ajustar_nombre()

    def limpiar(self):
        self._aplicar_estado("reposo")
        self.recuadro_foto.setVisible(True)
        self.lbl_servicio.setVisible(False)
        self.lbl_nombre.setVisible(True)
        self.lbl_nombre.setText("Esperando código")
        self.lbl_documento.setVisible(False)
        self.lbl_chip.setVisible(False)
        self.btn_anular.setVisible(False)
        self.lbl_detalles.setText(DETALLES["reposo"])
        self._ajustar_nombre()
