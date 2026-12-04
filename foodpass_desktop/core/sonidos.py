"""Sonido por resultado (UX-06 · contrato v3.0, sección 5).

- corto: validado (verde)
- largo: rechazado (rojo)
- doble: revisar (ámbar)

Los WAV están en resources/sonidos (ok.wav, rechazo.wav, aviso.wav). En Windows
se reproducen con winsound (biblioteca estándar: PySide6-Essentials no trae
QtMultimedia) sin bloquear la ventana. En otros sistemas se usa el pitido del
sistema. Si falta un WAV, se genera en la carpeta de datos del usuario.
Se apagan con SONIDOS=no en el .env.
"""

import math
import os
import struct
import sys
import wave

from pathlib import Path

from foodpass_desktop.storage.local_json import carpeta_datos

CARPETA_SONIDOS = Path(__file__).resolve().parents[1] / "resources" / "sonidos"
ARCHIVOS = {"corto": "ok.wav", "largo": "rechazo.wav", "doble": "aviso.wav"}

FRECUENCIA_MUESTREO = 22050
TONOS = {
    "corto": [(880, 0.14)],
    "largo": [(330, 0.65)],
    "doble": [(660, 0.12), (0, 0.08), (660, 0.12)],
}
SONIDO_POR_TONO = {"verde": "corto", "rojo": "largo", "ambar": "doble"}


def activados():
    return os.getenv("SONIDOS", "si").strip().lower() not in ("no", "0", "false")


def _escribir_wav(ruta, partes):
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FRECUENCIA_MUESTREO)
        datos = bytearray()
        for frecuencia, segundos in partes:
            n = int(FRECUENCIA_MUESTREO * segundos)
            for i in range(n):
                if frecuencia:
                    # Entrada y salida suaves para que no "chasquee"
                    envolvente = min(1.0, i / 300, (n - i) / 300)
                    valor = 0.45 * envolvente * math.sin(2 * math.pi * frecuencia * i / FRECUENCIA_MUESTREO)
                else:
                    valor = 0.0
                datos += struct.pack("<h", int(valor * 32767))
        w.writeframes(bytes(datos))


def ruta_tono(nombre):
    empaquetado = CARPETA_SONIDOS / ARCHIVOS[nombre]
    if empaquetado.exists():
        return empaquetado
    ruta = carpeta_datos() / ARCHIVOS[nombre]
    if not ruta.exists():
        _escribir_wav(ruta, TONOS[nombre])
    return ruta


def reproducir(nombre):
    """Reproduce «corto», «largo» o «doble». Nunca lanza excepciones."""
    if not activados() or nombre not in TONOS:
        return
    try:
        if sys.platform == "win32":
            import winsound

            winsound.PlaySound(str(ruta_tono(nombre)), winsound.SND_FILENAME | winsound.SND_ASYNC)
        else:
            from PySide6.QtWidgets import QApplication

            QApplication.beep()
    except Exception:  # noqa: BLE001 — un sonido nunca debe detener el canje
        pass


def reproducir_tono(tono):
    """tono de la tarjeta (verde, rojo, ambar) -> sonido."""
    reproducir(SONIDO_POR_TONO.get(tono, ""))
