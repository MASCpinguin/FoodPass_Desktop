# FoodPass Desktop

Aplicación de escritorio de FoodPass para la ventanilla de la cafetería del SENA (CEAI): canje del apoyo de alimentación con el código FoodPass (QR o código corto), canje por documento con F2, anulación en 2 minutos, consulta de beneficiarios, resumen del día y reporte de canjes en Excel.

**Arquitectura API-first (v3.0):** el escritorio no se conecta a la base de datos. Todo pasa por la API FoodPass (Node.js), módulo `/api/escritorio` (contrato de integración v3.0). Si la API no responde, la app sigue en **modo diferido**: canje por documento contra una lista local y envío automático al volver la conexión.

## Requisitos
- Windows 10/11
- Python 3.14 (sirve desde 3.12)
- Git
- XAMPP (MySQL y phpMyAdmin) para la base del proyecto
- Node.js LTS para la API FoodPass ([valencia4414/FoodPass_API](https://github.com/valencia4414/FoodPass_API)), con el módulo `/api/escritorio`

## Puesta en marcha (unos 10 minutos)

### 1. Base de datos
1. En XAMPP, enciende **MySQL** y abre `http://localhost/phpmyadmin`.
2. Importa la base del proyecto (**foodpass_db2.3**) si aún no existe.
3. Con la base seleccionada, pestaña **SQL** → pega y ejecuta `sql/datos_iniciales_escritorio.sql`.
   > Solo inserta datos (no cambia el esquema): la cuenta del operador con rol admin y la lista de beneficiarios del entorno simulado.

### 2. API FoodPass
En la carpeta de la API crea un `.env`:
```
PORT=3000
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=
DB_NAME=foodpass_db2.0
JWT_SECRET=una-frase-larga
JWT_EXPIRES_IN=7d
```
`DB_NAME` es el nombre con que quedó la base en phpMyAdmin. Enciéndela (deja la terminal abierta):
```bat
npm install
npm start
```

### 3. Escritorio
Clona fuera de OneDrive, por ejemplo en `C:\dev`:
```bat
git clone https://github.com/MASCpinguin/FoodPass_Desktop.git
cd FoodPass_Desktop
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
python -m foodpass_desktop
```
El `.env` del escritorio solo lleva `API_URL` y parámetros (raciones previstas, bloqueo, sonidos). **No lleva datos de la base.** Si la API está en otro equipo: `API_URL=http://192.168.1.10:3000/api`.

**Sin usar la terminal:** doble clic en `CREAR_EXE.bat` (instala todo y genera el ejecutable) y luego `ABRIR_SIN_EXE.bat` para abrir la app.

### Cuentas y datos de prueba
| Para qué | Dato | Contraseña |
|---|---|---|
| Entrar al escritorio | operador.cafeteria@foodpass.com | La entrega el soporte técnico por un medio privado |
| Generar códigos en la app móvil | beneficiario.felipe.rios1@sena.edu.co y los demás de la base | La del seeder de prueba de la API (pídela al equipo) |
| «Es beneficiario pero no tiene cuenta» | F2 + documento `1040009999` | — |
| «Beneficiario inactivo» | F2 + documento `1040002900` | — |

Las contraseñas no se publican en este repositorio (contrato v3.0, sección 9). Después de cargar `sql/datos_iniciales_escritorio.sql`, cambia la contraseña de la cuenta del operador como indica el propio script.

En la Ventanilla el servicio viene elegido por la hora; F5 / F6 / F7 lo cambian. Se escanea el QR (o se digita el código `FP-XXXXXX`) y Enter. Sin código: F2, documento y Enter.

## Ejecutable (.exe)
```bat
pip install pyinstaller
pyinstaller FoodPass.spec --noconfirm
```
Queda en `dist\FoodPass\FoodPass.exe`. Copia tu `.env` junto al `.exe`; nunca va dentro del ejecutable. Para repartirlo se copia la carpeta `dist\FoodPass` completa.

## Pruebas
```bat
ruff check .
pytest
```
El CI de GitHub corre ambos en cada Pull Request hacia `develop`.

## Flujo de trabajo
1. Actualiza develop: `git switch develop` y `git pull`
2. Crea tu rama con el ID de la tarea: `git switch -c feature/T09-ventanilla`
3. Commits en español con el ID: `T09: selector de servicio con F5, F6 y F7`
4. Sube tu rama: `git push -u origin feature/T09-ventanilla`
5. Abre un Pull Request hacia `develop` y pide revisión
6. Nunca hagas push directo a `main` ni a `develop`

## Estructura
```text
foodpass_desktop/
├── api/          Cliente HTTP (cliente.py), endpoints de /api/escritorio (escritorio.py),
│                 catálogo de códigos (errores.py) y tareas en segundo plano
├── core/         Configuración (.env), sesión, inactividad y sonidos
├── services/     Canje, modo diferido, beneficiarios, resumen, reporte y lector
├── storage/      Token (keyring) y archivos locales del modo diferido (local_json.py)
├── ui/           Ventanas, pantallas y componentes (PySide6)
├── utils/        Servicio por hora, seguridad de Excel y control del reloj
└── resources/    Tema (tema.qss), fuentes Poppins, logos e iconos
sql/              datos_iniciales_escritorio.sql (solo datos, para la base del proyecto)
tests/            Pruebas pytest (sin API ni base: usan una API falsa en memoria)
tools/mock_api/   Servidor simulado de la API (primeras versiones)
```
Más detalle en el **Manual técnico** (documento 09).

## Equipo
Miguel Ángel Sevillano (Product Owner) · Edwin David Estupiñán (líder técnico) · Marco Antonio Angulo (Scrum Master) · Juan Manuel · Sebastián Reyes Gómez · Juan José Martínez

SENA · CEAI · ADSO 31 · Ficha 3173467
