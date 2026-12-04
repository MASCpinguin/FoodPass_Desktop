# FoodPass Desktop

Aplicación de escritorio de **FoodPass** para la ventanilla de la cafetería. Permite al operador canjear el apoyo de alimentación de los aprendices beneficiarios con el código FoodPass (QR o código corto) o por número de documento, y consultar la lista de beneficiarios, el resumen del día y el reporte de canjes.

Forma parte del ecosistema FoodPass junto con la app web, la app móvil y la API central.

## Funcionalidades

- **Canje por código:** lectura del QR con lector USB 2D o digitación del código corto.
- **Canje por documento (F2):** búsqueda mientras se digita, con sugerencias.
- **Un servicio al día por aprendiz:** desayuno, almuerzo o refrigerio, preseleccionado según la hora.
- **Respuesta visual y sonora:** tarjeta de color con el resultado de cada canje.
- **Anulación** de un canje dentro de los 2 minutos siguientes.
- **Modo diferido:** si la API no responde, se sigue canjeando por documento contra una lista local y los canjes se envían solos al volver la conexión.
- **Beneficiarios:** consulta de la lista con filtros.
- **Resumen del día y reporte de canjes** exportable a Excel.

## Arquitectura

El escritorio sigue una arquitectura **API-first**: no se conecta a la base de datos. Todas las operaciones pasan por la [API FoodPass](https://github.com/valencia4414/FoodPass_API) (Node.js), módulo `/api/escritorio`.

```text
FoodPass Desktop (PySide6) ──HTTP/JSON──► API FoodPass (Node.js) ──► MySQL
```

## Tecnologías

- Python 3.14 (compatible desde 3.12)
- PySide6 (Qt for Python)
- requests, python-dotenv, openpyxl y keyring
- pytest y ruff
- PyInstaller para el ejecutable

## Requisitos

- Windows 10 u 11
- Python 3.14 y Git
- La API FoodPass en ejecución, con su base de datos configurada (ver el README de la API)

## Instalación

Clona el repositorio fuera de OneDrive, por ejemplo en `C:\dev`:

```bat
git clone https://github.com/MASCpinguin/FoodPass_Desktop.git
cd FoodPass_Desktop
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
python -m foodpass_desktop
```

**Sin terminal:** doble clic en `CREAR_EXE.bat` para instalar todo y generar el ejecutable, y luego en `ABRIR_SIN_EXE.bat` para abrir la app.

## Configuración

El archivo `.env` no se sube al repositorio. Se crea a partir de `.env.example`:

| Variable | Descripción | Valor por defecto |
|---|---|---|
| `API_URL` | Dirección de la API FoodPass | `http://localhost:3000/api` |
| `BLOQUEO_MINUTOS` | Minutos de inactividad antes de pedir el PIN | `5` |
| `RACIONES_DESAYUNO`, `RACIONES_ALMUERZO`, `RACIONES_REFRIGERIO` | Raciones previstas por servicio (solo generan avisos, nunca limitan el canje) | `100`, `125`, `100` |
| `ALERTA_PORCENTAJE` | Porcentaje de raciones a partir del cual se avisa | `80` |
| `SONIDOS` | Sonido según el resultado del canje (`si` / `no`) | `si` |

El escritorio no guarda datos de conexión a la base de datos.

## Uso

Inicia sesión con una cuenta de operador de la cafetería. En la Ventanilla:

| Tecla | Acción |
|---|---|
| Lector / Enter | Canjear el código leído o digitado |
| F2 | Canje por número de documento |
| F5 / F6 / F7 | Cambiar el servicio: desayuno, almuerzo o refrigerio |

Las cuentas de prueba del entorno simulado se entregan al equipo por un canal interno; no se publican en el repositorio.

## Ejecutable (.exe)

```bat
pip install pyinstaller
pyinstaller FoodPass.spec --noconfirm
```

El ejecutable queda en `dist\FoodPass\FoodPass.exe`. Para distribuirlo se copia la carpeta `dist\FoodPass` completa con su `.env` al lado; el `.env` nunca va dentro del ejecutable.

## Pruebas

```bat
ruff check .
pytest
```

Las pruebas usan una API falsa en memoria, así que no necesitan la API ni la base de datos. El CI de GitHub las corre en cada pull request hacia `develop`.

## Estructura

```text
foodpass_desktop/
├── api/          Cliente HTTP y endpoints de /api/escritorio
├── core/         Configuración, sesión, inactividad y sonidos
├── services/     Canje, modo diferido, beneficiarios, resumen, reporte, lector y servicio por hora
├── storage/      Token (keyring) y archivos locales del modo diferido
├── ui/           Ventanas, pantallas y componentes (PySide6)
├── utils/        Seguridad de Excel y control del reloj
└── resources/    Tema, fuentes, logos, iconos y sonidos
postman/          Colección para probar el módulo /api/escritorio
sql/              Datos iniciales del entorno simulado
tests/            Pruebas con pytest
tools/mock_api/   Servidor simulado de la API para desarrollo
```

## Cómo contribuir

1. Actualiza `develop`: `git switch develop` y `git pull`.
2. Crea una rama con el ID de la tarea: `git switch -c feature/T09-ventanilla`.
3. Escribe los commits en español con el ID: `T09: selector de servicio con F5, F6 y F7`.
4. Sube la rama y abre un pull request hacia `develop`.
5. No hagas push directo a `main` ni a `develop`.

## Equipo

Miguel Ángel Sevillano (Product Owner) · Edwin David Estupiñán (líder técnico) · Marco Antonio Angulo (Scrum Master) · Juan Manuel · Sebastián Reyes Gómez · Juan José Martínez

Proyecto formativo · SENA · Centro de Electricidad y Automatización Industrial (CEAI) · ADSO · Ficha 3173467
