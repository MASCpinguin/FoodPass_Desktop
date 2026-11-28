"""Prueba de humo del ejecutable (CP-38 · RNF-ES23).

`FoodPass.exe --prueba-humo` abre la aplicación como siempre, revisa que todo
lo empaquetado funcione (fuentes, tema, imágenes, iconos SVG, almacén de
credenciales y las ventanas) y escribe el resultado en `prueba_humo.txt`
junto al ejecutable. Termina con código 0 si todo lo obligatorio está bien.

Sirve para comprobar el .exe en un equipo sin Python y en el CI de Windows.
La conexión a la base y a la API se informa, pero no hace fallar la prueba
(depende de la red del equipo, no del ejecutable).
"""

import json
import platform
import sys
import traceback
from pathlib import Path

from foodpass_desktop.core.config import carpeta_aplicacion


def ejecutar(app, recursos):
    from PySide6.QtGui import QFontDatabase, QIcon, QPixmap

    resultado = {
        "sistema": f"{platform.system()} {platform.release()}",
        "congelado": bool(getattr(sys, "frozen", False)),
    }
    obligatorias = {}

    def revisar(nombre, funcion):
        try:
            valor = funcion()
            obligatorias[nombre] = bool(valor)
            resultado[nombre] = valor
        except Exception as e:  # noqa: BLE001
            obligatorias[nombre] = False
            resultado[nombre] = f"ERROR: {e!r}"

    revisar("fuente_poppins", lambda: "Poppins" in QFontDatabase.families())
    revisar(
        "tema_qss",
        lambda: len((recursos / "tema.qss").read_text(encoding="utf-8")) > 1000,
    )
    revisar(
        "logo_png",
        lambda: not QPixmap(str(recursos / "img" / "logo_foodpass.png")).isNull(),
    )
    revisar(
        "icono_ico",
        lambda: not QIcon(str(recursos / "icons" / "foodpass.ico")).isNull(),
    )
    # El ojo de la contraseña es SVG: necesita el plugin de imágenes SVG de Qt.
    revisar(
        "icono_svg",
        lambda: not QIcon(str(recursos / "icons" / "ojo.svg")).pixmap(20, 20).isNull(),
    )

    def ventanas():
        from foodpass_desktop.services.auth_service import AuthService
        from foodpass_desktop.storage.credenciales import AlmacenMemoria
        from foodpass_desktop.ui.login_window import LoginWindow
        from foodpass_desktop.ui.ventana_principal import VentanaPrincipal

        class _SinRed:
            def post(self, *a, **k):
                raise RuntimeError("sin red en la prueba de humo")

            def alcanzable(self, timeout=2):
                return False

        login = LoginWindow(
            AuthService(_SinRed(), AlmacenMemoria(), dispositivo="humo")
        )
        login.show()
        principal = VentanaPrincipal(
            operador={"nombre": "Prueba"}, usar_bd=False, api=_SinRed()
        )
        principal.show()
        app.processEvents()
        ok = login.isVisible() and principal.isVisible()
        login.close()
        principal.close()
        return ok

    revisar("ventanas", ventanas)

    def almacen():
        import keyring

        nombre = type(keyring.get_keyring()).__name__
        # En Windows debe ser el Administrador de credenciales (WinVaultKeyring).
        if platform.system() == "Windows":
            return nombre if "Win" in nombre else False
        return nombre

    revisar("almacen_credenciales", almacen)

    # Informativas: dependen de la red y del .env del equipo.
    try:
        from foodpass_desktop.storage import bd

        resultado["env"] = (carpeta_aplicacion() / ".env").exists()
        resultado["base_datos"] = bd.probar() if bd.configurada() else "sin DB_HOST"
    except Exception as e:  # noqa: BLE001
        resultado["base_datos"] = f"ERROR: {e!r}"
    try:
        from foodpass_desktop.api.cliente import cliente

        resultado["api"] = cliente.alcanzable()
    except Exception as e:  # noqa: BLE001
        resultado["api"] = f"ERROR: {e!r}"

    resultado["aprobada"] = all(obligatorias.values())
    resultado["fallas"] = [k for k, v in obligatorias.items() if not v]
    return resultado


def correr(app, recursos):
    salida = carpeta_aplicacion() / "prueba_humo.txt"
    try:
        resultado = ejecutar(app, recursos)
    except Exception:  # noqa: BLE001
        resultado = {"aprobada": False, "error": traceback.format_exc()}
    texto = json.dumps(resultado, ensure_ascii=False, indent=2)
    try:
        salida.write_text(texto, encoding="utf-8")
    except OSError:
        pass
    if sys.stdout:
        print(texto)
    return 0 if resultado.get("aprobada") else 1


def solicitada(argumentos=None):
    return "--prueba-humo" in (argumentos if argumentos is not None else sys.argv)


__all__ = ["correr", "solicitada", "Path"]
