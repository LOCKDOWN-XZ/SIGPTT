# Base de datos MySQL/MariaDB

## Con XAMPP y phpMyAdmin

1. Inicia **MySQL** en XAMPP.
2. Importa `schema.sql` desde phpMyAdmin. El script crea y selecciona `gestion_tesis_db`, define las tablas InnoDB con `utf8mb4` e incluye claves foráneas e índices.
3. Importa `seed.sql` para insertar únicamente registros ficticios. Incluye las seis categorías de roles, cuatro expedientes, asignaciones, etapas, documentos asociados, avisos, auditoría y la versión inicial de Alembic. Los archivos PDF de muestra se incluyen en `instance/private_uploads/` dentro del paquete del proyecto.
4. Configura `.env` con los datos de acceso de tu XAMPP.
5. Ejecuta `flask --app app:create_app check-db` y después `python run.py`.

`seed.sql` usa `INSERT IGNORE`; puede reimportarse sin duplicar filas que ya tengan la misma clave primaria o una clave única. No uses datos reales con esta semilla.

## Con Flask-Migrate

Como alternativa a importar el esquema SQL, crea la base vacía `gestion_tesis_db`, configura `.env` y ejecuta:

```powershell
flask --app app:create_app check-db
flask --app app:create_app db upgrade
python database/seed.py
```

Usa un solo método para la instalación inicial. La carpeta `migrations/` mantiene la versión inicial y las revisiones de cambios posteriores. Antes de aplicar una migración generada, revisa su contenido y conserva un respaldo.

## Esquema

El modelo relacional contiene 13 tablas de negocio: `usuarios`, `bachilleres`, `docentes`, `expedientes`, `etapas_expediente`, `documentos`, `revisiones`, `asignaciones_docentes`, `registros_similitud`, `notificaciones`, `auditoria`, `configuracion_sistema` y `parametros_jurado`. Alembic mantiene además `alembic_version`.

La aplicación arma su conexión desde `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` y `DB_NAME`. `DATABASE_URL` puede sobrescribir esos valores. PyMySQL se conecta con `utf8mb4`, un tiempo de conexión limitado y `pool_pre_ping`.

## Comprobación y respaldo

- `flask --app app:create_app check-db` consulta la versión del servidor.
- `/health/db` devuelve disponibilidad sin mostrar la URI ni datos de acceso.
- `flask --app app:create_app backup-db` genera un volcado SQL mediante `mysqldump` en `instance/backups/`.
- Configura `MYSQLDUMP_PATH` con la ubicación del ejecutable incluido en XAMPP.

Para restaurar, detén Flask, conserva una copia del estado actual e importa el volcado en phpMyAdmin. Los respaldos contienen datos sensibles si posteriormente se incorporan expedientes reales; protégelos y aplica la retención institucional.
