import os
import subprocess
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, session, url_for
from flask_login import current_user
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from .config import Config
from .extensions import csrf, db, login_manager, migrate
from .models import User


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True,
                template_folder="../templates", static_folder="../static")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    database_url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    engine_options = dict(app.config.get("SQLALCHEMY_ENGINE_OPTIONS", {}))
    if database_url.get_backend_name() in {"mysql", "mariadb"}:
        connect_args = dict(engine_options.get("connect_args", {}))
        connect_args.setdefault("connect_timeout", app.config.get("DB_CONNECT_TIMEOUT", 5))
        engine_options["connect_args"] = connect_args
        engine_options.setdefault("pool_pre_ping", True)
        engine_options.setdefault("pool_recycle", 1800)
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    upload_folder = Path(app.config["UPLOAD_FOLDER"]).expanduser()
    if not upload_folder.is_absolute():
        upload_folder = Path(app.root_path).parent / upload_folder
    upload_folder = upload_folder.resolve()
    upload_folder.mkdir(parents=True, exist_ok=True)
    app.config["UPLOAD_FOLDER"] = str(upload_folder)

    if database_url.get_backend_name() == "sqlite" and database_url.database not in (None, "", ":memory:"):
        database_file = Path(database_url.database).expanduser()
        if not database_file.is_absolute():
            database_file = Path(app.instance_path) / database_file
        database_file.parent.mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Inicia sesión para continuar."
    login_manager.login_message_category = "warning"

    from .auth.routes import bp as auth_bp
    from .main.routes import bp as main_bp
    from .expedientes.routes import bp as expedientes_bp
    from .gestion.routes import bp as gestion_bp
    from .reportes.routes import bp as reportes_bp
    from .admin.routes import bp as admin_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(expedientes_bp, url_prefix="/expedientes")
    app.register_blueprint(gestion_bp, url_prefix="/gestion")
    app.register_blueprint(reportes_bp, url_prefix="/reportes")
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.context_processor
    def inject_common():
        from .models import Notificacion
        unread = 0
        if current_user.is_authenticated:
            unread = Notificacion.query.filter_by(usuario_id=current_user.id, leida=False).count()
        from .services import get_setting
        return {"app_name": get_setting("nombre_sistema", Config.APP_NAME_DEFAULT), "unread_count": unread}

    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; script-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'")
        return response

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("error.html", code=403, message="No tienes permiso para acceder a este recurso."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="No encontramos el recurso solicitado."), 404

    @app.errorhandler(400)
    def bad_request(error):
        message = getattr(error, "description", None) or "Revisa los datos enviados e inténtalo de nuevo."
        return render_template("error.html", code=400, message=message), 400

    @app.errorhandler(415)
    def unsupported_media(error):
        message = getattr(error, "description", None) or "El formato solicitado no está disponible."
        return render_template("error.html", code=415, message=message), 415

    @app.errorhandler(413)
    def too_large(_error):
        return render_template("error.html", code=413, message="El archivo supera el límite de 16 MB."), 413

    @app.errorhandler(OperationalError)
    def database_unavailable(error):
        db.session.rollback()
        app.logger.error("La base de datos no está disponible.", exc_info=error)
        backend = database_url.get_backend_name()
        if backend == "sqlite":
            guidance = "Verifica DATABASE_URL, la carpeta instance y los permisos de escritura."
        else:
            guidance = "Verifica DATABASE_URL y que el servidor de base de datos esté iniciado."
        body = ("<!doctype html><html lang='es'><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>Base de datos no disponible</title><main style='font:16px system-ui;max-width:42rem;margin:10vh auto;padding:2rem'>"
                "<h1>La base de datos no está disponible</h1>"
                f"<p>{guidance}</p><p>Después, vuelve a cargar esta página.</p></main></html>")
        return body, 503, {"Content-Type": "text/html; charset=utf-8", "Retry-After": "5"}

    @app.get("/health/db")
    def database_health():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="ok", database="reachable"), 200
        except OperationalError:
            db.session.rollback()
            return jsonify(status="error", database="unavailable",
                           hint="Verifica DATABASE_URL y que la base de datos esté disponible."), 503

    @app.cli.command("init-db")
    def init_db_command():
        """Create missing tables without dropping or replacing existing data."""
        try:
            db.create_all()
        except SQLAlchemyError as exc:
            import click
            raise click.ClickException(
                "No se pudo inicializar el esquema. Revisa DATABASE_URL, la disponibilidad de la base "
                "y los permisos de escritura."
            ) from exc
        expected = set(db.metadata.tables)
        existing = set(inspect(db.engine).get_table_names())
        missing = sorted(expected - existing)
        if missing:
            import click
            raise click.ClickException("Faltan tablas después de inicializar: " + ", ".join(missing))
        print(f"Base lista ({db.engine.dialect.name}); tablas verificadas: {len(expected)}.")

    @app.cli.command("check-db")
    def check_db_command():
        """Check the configured database and report its server version."""
        version_queries = {
            "sqlite": "SELECT sqlite_version()",
            "mysql": "SELECT VERSION()",
            "mariadb": "SELECT VERSION()",
            "postgresql": "SELECT version()",
        }
        try:
            query = version_queries.get(db.engine.dialect.name, "SELECT 1")
            version = db.session.execute(text(query)).scalar_one()
        except OperationalError as exc:
            db.session.rollback()
            import click
            raise click.ClickException(
                "No se pudo conectar a la base. Revisa DATABASE_URL, la disponibilidad del motor "
                "y los permisos de escritura."
            ) from exc
        print(f"Conexión correcta: {db.engine.dialect.name} · {version}")

    @app.cli.command("check-deadlines")
    def check_deadlines_command():
        from .services import check_deadlines
        print(check_deadlines())

    @app.cli.command("backup-db")
    def backup_db_command():
        import shutil
        from datetime import datetime
        target_dir = Path(app.instance_path) / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)
        uri = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
        stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
        if uri.get_backend_name() in {"mysql", "mariadb"}:
            target = target_dir / f"sigptt-{stamp}.sql"
            command = [
                app.config["MYSQLDUMP_PATH"],
                f"--host={uri.host or app.config['DB_HOST']}",
                f"--port={uri.port or app.config['DB_PORT']}",
                f"--user={uri.username or app.config['DB_USER']}",
                "--single-transaction", "--skip-lock-tables", "--databases",
                uri.database or app.config["DB_NAME"], f"--result-file={target}",
            ]
            environment = os.environ.copy()
            password = uri.password or app.config.get("DB_PASSWORD", "")
            if password:
                environment["MYSQL_PWD"] = password
            try:
                subprocess.run(command, env=environment, check=True, capture_output=True, text=True)
            except FileNotFoundError as exc:
                raise SystemExit("No se encontró mysqldump. Configura MYSQLDUMP_PATH en .env.") from exc
            except subprocess.CalledProcessError as exc:
                target.unlink(missing_ok=True)
                detail = (exc.stderr or "").strip().splitlines()
                raise SystemExit("mysqldump falló: " + (detail[-1] if detail else "revisa la conexión.")) from exc
        elif uri.get_backend_name() == "sqlite":
            source = Path(uri.database or "")
            if not source.is_absolute():
                source = Path(app.instance_path) / source
            if not source.exists():
                raise SystemExit(f"No existe la base de datos SQLite: {source}")
            target = target_dir / f"sigptt-{stamp}.sqlite"
            shutil.copy2(source, target)
        else:
            raise SystemExit("backup-db soporta MySQL/MariaDB y SQLite para pruebas.")
        print(f"Respaldo guardado en {target}")

    return app


@login_manager.user_loader
def load_user(user_id):
    try:
        user = db.session.get(User, int(user_id))
        if user and user.is_active and session.get("auth_version") == user.session_token:
            return user
        return None
    except (TypeError, ValueError):
        return None
