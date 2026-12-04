"""Archivos locales del modo diferido (contrato v3.0, sección 6).

Se guardan en la carpeta de datos del usuario de Windows
(%LOCALAPPDATA%\\FoodPass), no junto al ejecutable. Cada escritura es atómica:
se escribe un archivo temporal y se reemplaza, para que un corte de luz no
deje la cola a medias.
"""

import json
import os
import sys
from pathlib import Path


def carpeta_datos() -> Path:
    propia = os.getenv("FOODPASS_DATOS")
    if propia:
        ruta = Path(propia)
    elif sys.platform == "win32" and os.getenv("LOCALAPPDATA"):
        ruta = Path(os.environ["LOCALAPPDATA"]) / "FoodPass"
    else:
        ruta = Path.home() / ".foodpass"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


class AlmacenJson:
    """Lee y escribe archivos JSON pequeños en una carpeta."""

    def __init__(self, carpeta: Path | None = None):
        self._carpeta = Path(carpeta) if carpeta else carpeta_datos()
        self._carpeta.mkdir(parents=True, exist_ok=True)

    @property
    def carpeta(self):
        return self._carpeta

    def ruta(self, nombre):
        return self._carpeta / f"{nombre}.json"

    def leer(self, nombre, por_defecto=None):
        try:
            return json.loads(self.ruta(nombre).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError, OSError):
            return por_defecto

    def guardar(self, nombre, datos):
        destino = self.ruta(nombre)
        temporal = destino.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporal, destino)

    def borrar(self, nombre):
        try:
            self.ruta(nombre).unlink()
        except FileNotFoundError:
            pass
