import os
import secrets
from pathlib import Path

from sqlalchemy.engine import URL


def _secret_key():
    configured = os.environ.get("SECRET_KEY")
    if configured and configured != "replace-with-a-random-secret-before-use":
        return configured
    if os.environ.get("APP_ENV", "development").strip().lower() in {"prod", "production"}:
        raise RuntimeError("Configura SECRET_KEY en .env antes de iniciar en producción.")
    return secrets.token_hex(32)


def _database_port():
    raw_port = os.environ.get("DB_PORT", "3306")
    try:
        port = int(raw_port)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("DB_PORT debe ser un número de puerto válido.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("DB_PORT debe estar entre 1 y 65535.")
    return port


def _database_uri():
    explicit = os.environ.get("DATABASE_URL", "").strip()
    if explicit:
        return explicit

    # Keep installations made with the earlier DB_* variables working.
    legacy_mysql_configured = any(
        os.environ.get(name, "").strip()
        for name in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PORT")
    )
    if legacy_mysql_configured:
        return URL.create(
            "mysql+pymysql",
            username=os.environ.get("DB_USER", "root"),
            password=os.environ.get("DB_PASSWORD", ""),
            host=os.environ.get("DB_HOST", "127.0.0.1"),
            port=_database_port(),
            database=os.environ.get("DB_NAME", "gestion_tesis_db"),
            query={"charset": "utf8mb4"},
        )

    # Flask-SQLAlchemy resolves this relative SQLite URI beneath instance/.
    return "sqlite:///sigptt.sqlite"

class Config:
    APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {}
    try:
        DB_CONNECT_TIMEOUT = int(os.environ.get("DB_CONNECT_TIMEOUT", "5"))
    except ValueError as exc:
        raise RuntimeError("DB_CONNECT_TIMEOUT debe ser un número entero.") from exc
    DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
    DB_PORT = _database_port()
    DB_USER = os.environ.get("DB_USER", "root")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_NAME = os.environ.get("DB_NAME", "gestion_tesis_db")
    MYSQLDUMP_PATH = os.environ.get("MYSQLDUMP_PATH", "mysqldump")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    UPLOAD_FOLDER = os.environ.get(
        "UPLOAD_FOLDER", str(Path(__file__).resolve().parents[1] / "instance" / "private_uploads")
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
    REMEMBER_COOKIE_HTTPONLY = True
    WTF_CSRF_TIME_LIMIT = 3600
    APP_NAME_DEFAULT = "SIGPTT"
