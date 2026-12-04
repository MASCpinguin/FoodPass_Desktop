"""Beneficiarios de solo consulta (RF-ES36 · D-36 · UX-12 · CU-14).

La lista la gestiona Bienestar al Aprendiz en beneficiarios_sena; la cafetería
solo la consulta con EP-20. No hay alta, edición ni importación (separación de
funciones). La API no envía el correo: no se necesita en la ventanilla.
"""

import unicodedata

from foodpass_desktop.api.escritorio import api_escritorio

POR_PAGINA = 50
LIMITE_LISTA = 2000


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples."""
    texto = unicodedata.normalize("NFD", (texto or "").lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return " ".join(texto.split())


def listar(api=None):
    """Lista completa (activos e inactivos) con sus contadores."""
    data = (api or api_escritorio).beneficiarios(estado="todos", limite=LIMITE_LISTA)
    items = [
        {
            "documento": str(b.get("documento") or ""),
            "nombre": b.get("nombre") or "",
            "ficha": b.get("ficha") or "",
            "activo": bool(b.get("activo")),
            "tiene_cuenta": bool(b.get("tiene_cuenta")),
        }
        for b in data.get("items", [])
    ]
    return {
        "items": items,
        "activos": data.get("activos", sum(1 for b in items if b["activo"])),
        "inactivos": data.get("inactivos", sum(1 for b in items if not b["activo"])),
        "sin_cuenta": data.get("sin_cuenta", sum(1 for b in items if not b["tiene_cuenta"])),
        "total": data.get("total", len(items)),
    }


def filtrar(beneficiarios, texto="", estado="activo"):
    """Nombre parcial sin tildes ni mayúsculas, o documento por prefijo."""
    buscado = normalizar(texto)
    resultado = []
    for b in beneficiarios:
        if estado == "activo" and not b["activo"]:
            continue
        if estado == "inactivo" and b["activo"]:
            continue
        if buscado and not (buscado in normalizar(b["nombre"]) or b["documento"].startswith(buscado)):
            continue
        resultado.append(b)
    return resultado
