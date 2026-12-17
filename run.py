"""Local development entry point for SIGPTT."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

from app import create_app
from app.extensions import db

app = create_app()


def prepare_database(application):
    """Create missing tables, then verify connectivity and the complete table set."""
    with application.app_context():
        try:
            # create_all is additive: it creates absent tables and leaves existing rows intact.
            db.create_all()
            db.session.execute(text("SELECT 1"))
            expected = set(db.metadata.tables)
            available = set(inspect(db.engine).get_table_names())
            missing = sorted(expected - available)
            if missing:
                raise RuntimeError("Faltan tablas de la aplicación: " + ", ".join(missing))
            backend = db.engine.dialect.name
        except SQLAlchemyError as exc:
            db.session.rollback()
            raise RuntimeError(
                "No se pudo comprobar la base de datos. Revisa DATABASE_URL en .env y los permisos de escritura."
            ) from exc
        finally:
            db.session.remove()
    return backend


def _local_port():
    raw_port = os.environ.get("PORT", "5001")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError("PORT debe ser un número entre 1 y 65535.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("PORT debe estar entre 1 y 65535.")
    return port


if __name__ == "__main__":
    try:
        port = _local_port()
        backend = prepare_database(app)
    except (RuntimeError, SQLAlchemyError) as exc:
        print(f"No se pudo iniciar SIGPTT: {exc}")
        raise SystemExit(1) from exc

    print(f"Base de datos lista ({backend}).")
    print(f"Abre http://127.0.0.1:{port} en este equipo.")
    print("Presiona Ctrl+C en esta ventana para detener el servidor.")
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
