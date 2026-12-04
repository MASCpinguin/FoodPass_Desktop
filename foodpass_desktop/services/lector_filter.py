"""Lector de códigos fuera de la Ventanilla (UX-09).

El lector USB se comporta como un teclado muy rápido: escribe el código en
pocos milisegundos y termina con Enter. Si esa ráfaga llega mientras el
operador está en Beneficiarios o en el Resumen del día, la app vuelve a la
Ventanilla y deja el código en el campo **sin canjearlo**: el operador revisa y
confirma con Enter (nunca se registra un canje sin cotejo).
"""

import time

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QLineEdit

MAX_INTERVALO_MS = 40  # entre teclas del lector
MAX_ESPERA_ENTER_MS = 120
MIN_CARACTERES = 6


class DetectorRafaga:
    """Lógica sin Qt: decide si lo tecleado fue una ráfaga del lector."""

    def __init__(self, max_intervalo_ms=MAX_INTERVALO_MS, minimo=MIN_CARACTERES):
        self._max = max_intervalo_ms
        self._minimo = minimo
        self.reiniciar()

    def reiniciar(self):
        self._texto = ""
        self._ultimo = None

    def tecla(self, caracter, ms):
        if self._ultimo is not None and ms - self._ultimo > self._max:
            self._texto = ""  # pausa humana: empieza de nuevo
        self._texto += caracter
        self._ultimo = ms

    def enter(self, ms):
        """Devuelve el código si fue una ráfaga; si no, None. Siempre reinicia."""
        texto, ultimo = self._texto, self._ultimo
        self.reiniciar()
        if len(texto) >= self._minimo and ultimo is not None and ms - ultimo <= MAX_ESPERA_ENTER_MS:
            return texto
        return None


class FiltroLector(QObject):
    """Filtro de eventos de la aplicación. `activo()` dice si debe vigilar."""

    codigo_leido = Signal(str)

    def __init__(self, activo, parent=None):
        super().__init__(parent)
        self._activo = activo
        self._detector = DetectorRafaga()

    def eventFilter(self, objeto, evento):
        if evento.type() != QEvent.Type.KeyPress or not self._activo():
            return False
        # El mismo evento puede pasar por el widget y por sus padres: se cuenta
        # solo en quien lo recibe primero (el widget con el foco o la ventana).
        destino = QApplication.focusWidget() or QApplication.activeWindow()
        if objeto is not destino:
            return False
        ms = time.monotonic() * 1000
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            codigo = self._detector.enter(ms)
            if codigo:
                self._limpiar_campo(codigo)
                self.codigo_leido.emit(codigo)
                return True  # el Enter no llega al campo donde estaba el foco
            return False
        texto = evento.text()
        if texto and texto.isprintable():
            self._detector.tecla(texto, ms)
        return False

    @staticmethod
    def _limpiar_campo(codigo):
        """Quita el código del campo donde se escribió por error (p. ej. el buscador)."""
        campo = QApplication.focusWidget()
        if isinstance(campo, QLineEdit) and campo.text().endswith(codigo):
            campo.setText(campo.text()[: -len(codigo)])
