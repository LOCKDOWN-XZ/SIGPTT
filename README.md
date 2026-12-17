# SIGPTT — Sistema Digital Integrado de Gestión de Proyectos de Tesis y Titulación

Aplicación web local para registrar y seguir expedientes de tesis, documentos versionados, revisiones, responsables y reportes. La instalación nueva usa SQLite y datos ficticios; no requiere XAMPP ni un servidor de base de datos.

## Tecnologías y requisitos

Python 3.10 o posterior, Flask, SQLAlchemy/Flask-Migrate, SQLite, Jinja, HTML, CSS y JavaScript. Los recursos de Bootstrap, Bootstrap Icons y Chart.js se sirven desde la carpeta static, por lo que la interfaz no depende de una conexión a Internet después de instalar los paquetes. SQLAlchemy permite elegir MySQL con el controlador incluido; PostgreSQL requiere instalar psycopg y cambiar DATABASE_URL.

## Instalar en Windows

1. Instala Python 3.10 o posterior y marca **Add Python to PATH**.
2. Extrae el ZIP en una carpeta normal con permisos de escritura; no ejecutes el proyecto dentro del ZIP.
3. Haz doble clic en `setup.bat`. El script crea `.venv`, copia `.env.example` a `.env` solo si hace falta, instala dependencias, prepara las tablas y carga la demostración solo en una base vacía de desarrollo.

La instalación de paquetes requiere Internet. Después, la aplicación usa SQLite local y recursos web incluidos en el proyecto.

## Iniciar y detener

Haz doble clic en `iniciar.bat`. La ventana comprueba conexión y tablas, luego inicia el servidor. Abre **http://127.0.0.1:5001**. Presiona **Ctrl+C** en la ventana para detenerlo; confirma con **S** si Windows pregunta si deseas terminar el lote. También puedes iniciar con `.venv\Scripts\python.exe run.py`.

La base local queda en `instance/sigptt.sqlite`; las cargas privadas quedan en `instance/private_uploads/`. No se reemplaza la base al volver a ejecutar setup o inicio. `DATABASE_URL` en `.env` permite elegir otro archivo SQLite o un motor SQLAlchemy compatible.

En una carpeta actualizada que ya tenga `.env` con las antiguas variables `DB_*`, se conserva esa conexión MySQL por compatibilidad. Las copias nuevas extraídas del ZIP usan SQLite. Antes de cambiar manualmente un motor, respalda la base que ya utilizas y actualiza `DATABASE_URL`.

## Cuentas ficticias

Todas las cuentas de demostración usan la contraseña **DemoSIGPTT26!**:

- Administrador: `admin@demo.unaj.edu.pe`
- Coordinación: `coordinacion@demo.unaj.edu.pe`
- Investigación: `investigacion@demo.unaj.edu.pe`
- Docentes asesores: `docente1@demo.unaj.edu.pe` a `docente3@demo.unaj.edu.pe`
- Docente jurado: `docente4@demo.unaj.edu.pe`
- Bachilleres: `bachiller1@demo.unaj.edu.pe` a `bachiller4@demo.unaj.edu.pe`

Son credenciales de prueba. La carga demo se bloquea cuando `APP_ENV=production`; no uses estas cuentas con información real.

## Cargar datos de prueba

`setup.bat` ejecuta `database/seed.py` en instalaciones nuevas. Para ejecutarlo manualmente, activa `.venv` y corre `python database/seed.py`. La carga es idempotente: se detiene si ya encuentra la demo o datos existentes, y no mezcla cuentas ficticias con registros previos.

## Linux (opcional)

Desde la carpeta extraída:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m flask --app app:create_app init-db
python database/seed.py
python run.py
```

Abre **http://127.0.0.1:5001** y detén el servidor con **Ctrl+C**.

## Estructura básica

```text
app/                    fábrica Flask, modelos, servicios y rutas por módulo
static/                 estilos, scripts y bibliotecas locales
templates/              vistas Jinja
database/               carga de datos ficticios y utilidades
 migrations/             versiones de esquema Flask-Migrate
 instance/               base SQLite y archivos privados locales
 tests/                  pruebas automatizadas
setup.bat                instalación Windows
iniciar.bat              comprobación e inicio Windows
```

## Problemas frecuentes

- **Python no encontrado:** instala Python 3.10+ y habilita **Add Python to PATH**, luego abre una ventana nueva.
- **No se pudo instalar una dependencia:** conecta Internet durante setup y vuelve a ejecutar `setup.bat`.
- **Puerto ocupado:** cambia `PORT` en `.env` a otro puerto libre, por ejemplo `5002`; vuelve a ejecutar `iniciar.bat`.
- **Base no disponible:** revisa `DATABASE_URL` en `.env` y que la carpeta `instance/` permita escritura. La configuración nueva usa `sqlite:///sigptt.sqlite`.
- **Restablecer la base demo:** conserva primero una copia de `instance/sigptt.sqlite`. Solo borra ese archivo si confirmas que no contiene información que quieras mantener; luego ejecuta `setup.bat`.

## Pruebas para desarrollo

Instala `requirements-dev.txt` y ejecuta `python -m pytest -q`.
