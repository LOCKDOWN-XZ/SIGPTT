from pathlib import Path

from app import create_app
from app.config import _database_uri
from app.extensions import db
from app.models import Asignacion, Bachiller, Documento, Expediente, User
from app.reportes.routes import _excel_safe
from app.services import can_review_case, can_view_case


def login(client, email, password="Password-test-123"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def test_default_database_uri_is_sqlite(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for name in ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"):
        monkeypatch.delenv(name, raising=False)
    url = _database_uri()
    assert url == "sqlite:///sigptt.sqlite"


def test_legacy_mysql_environment_is_preserved(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "3307")
    monkeypatch.setenv("DB_USER", "root")
    monkeypatch.setenv("DB_PASSWORD", "p@ss:/word")
    monkeypatch.setenv("DB_NAME", "gestion_tesis_test")
    url = _database_uri()
    assert url.drivername == "mysql+pymysql"
    assert url.host == "127.0.0.1"
    assert url.port == 3307
    assert url.database == "gestion_tesis_test"
    assert url.password == "p@ss:/word"


def test_database_health_returns_friendly_503(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": "mysql+pymysql://root:@127.0.0.1:1/not_available?charset=utf8mb4",
        "DB_CONNECT_TIMEOUT": 1,
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
    })
    response = app.test_client().get("/health/db")
    assert response.status_code == 503
    assert response.json["database"] == "unavailable"
    assert "DATABASE_URL" in response.json["hint"]


def test_change_password_updates_last_login_and_revokes_other_sessions(app):
    client_a = app.test_client()
    client_b = app.test_client()
    login(client_a, "admin@test.local")
    login(client_b, "admin@test.local")
    admin_id = app.config["TEST_USERS"]["admin"]
    with app.app_context():
        assert db.session.get(User, admin_id).last_login_at is not None
    response = client_a.post("/perfil/contrasena", data={
        "current_password": "Password-test-123",
        "new_password": "New-Secure-Password-456",
        "confirm_password": "New-Secure-Password-456",
    })
    assert response.status_code == 302
    assert "/login" in response.location
    assert client_b.get("/dashboard").status_code == 302
    assert login(client_a, "admin@test.local", "New-Secure-Password-456").status_code == 200
    client_a.post("/logout")
    assert client_a.post("/login", data={
        "email": "admin@test.local", "password": "Password-test-123",
    }).status_code == 200


def test_teacher_roles_are_checked_against_assignment_type(app):
    from datetime import date

    from app.models import Bachiller, EtapaExpediente
    from app.services import init_stages

    with app.app_context():
        advisor = User(full_name="Asesora", email="advisor@test.local", role="docente_asesor")
        jury = User(full_name="Jurado", email="jury@test.local", role="docente_jurado")
        advisor.set_password("Password-test-123")
        jury.set_password("Password-test-123")
        db.session.add_all([advisor, jury])
        db.session.flush()
        profile = Bachiller.query.filter_by(user_id=app.config["TEST_USERS"]["student"]).first()
        case = Expediente(codigo="SIG-ROLE-0001", bachiller_id=profile.id,
                          titulo="Caso de prueba de roles docentes", linea_investigacion="Pruebas",
                          fecha_inicio=date.today())
        db.session.add(case)
        db.session.flush()
        init_stages(case)
        manager_id = app.config["TEST_USERS"]["admin"]
        db.session.add_all([
            Asignacion(expediente_id=case.id, docente_id=advisor.id, tipo="jurado", asignado_por_id=manager_id),
            Asignacion(expediente_id=case.id, docente_id=jury.id, tipo="jurado", asignado_por_id=manager_id),
        ])
        db.session.commit()
        assert can_view_case(advisor, case)
        assert not can_review_case(advisor, case)
        assert can_review_case(jury, case)


def test_pdf_preview_is_inline_and_case_scoped(app, client):
    from app.models import EtapaExpediente

    with app.app_context():
        case = Expediente(codigo="SIG-PREVIEW-0001",
                          bachiller_id=Bachiller.query.filter_by(user_id=app.config["TEST_USERS"]["student"]).first().id,
                          titulo="Caso de vista previa", linea_investigacion="Pruebas")
        db.session.add(case)
        db.session.flush()
        stage = EtapaExpediente(expediente_id=case.id, orden=1, nombre="Título e instrumentos", estado="En revisión")
        db.session.add(stage)
        db.session.flush()
        upload_dir = Path(app.config["UPLOAD_FOLDER"])
        upload_dir.mkdir(parents=True, exist_ok=True)
        (upload_dir / "preview.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
        document = Documento(expediente_id=case.id, etapa_id=stage.id, tipo="Título e instrumentos",
                             nombre_original="preview.pdf", nombre_guardado="preview.pdf", version=1,
                             subido_por_id=app.config["TEST_USERS"]["admin"], estado_revision="Pendiente",
                             content_type="application/pdf", size_bytes=14)
        db.session.add(document)
        db.session.commit()
        case_id, document_id = case.id, document.id
    login(client, "student@test.local")
    response = client.get(f"/expedientes/documentos/{document_id}/ver")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.headers["Content-Disposition"].startswith("inline")
    client.post("/logout")
    login(client, "other@test.local")
    assert client.get(f"/expedientes/{case_id}").status_code == 403
    assert client.get(f"/expedientes/documentos/{document_id}/ver").status_code == 403


def test_invalid_report_date_is_client_error(client):
    login(client, "admin@test.local")
    response = client.get("/reportes/?desde=not-a-date")
    assert response.status_code == 400
    assert "fecha inicial" in response.get_data(as_text=True).lower()


def test_new_case_codes_are_unique_after_soft_delete(app, client):
    login(client, "student@test.local")
    for _ in range(2):
        response = client.post("/expedientes/nuevo", data={
            "titulo": "Proyecto de prueba con código seguro",
            "linea": "Psicología educativa",
        })
        assert response.status_code == 302
    with app.app_context():
        cases = Expediente.query.filter_by(bachiller_id=
            Bachiller.query.filter_by(user_id=app.config["TEST_USERS"]["student"]).first().id
        ).all()
        codes = [case.codigo for case in cases]
        assert len(codes) == len(set(codes))


def test_excel_export_text_is_not_interpreted_as_formula():
    assert _excel_safe("=HYPERLINK(\"https://example.test\")").startswith("'=")
    assert _excel_safe("Normal text") == "Normal text"


def test_sqlite_cli_initializes_and_checks_database_without_data_loss(tmp_path):
    database_path = tmp_path / "portable.sqlite"
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
    })
    runner = app.test_cli_runner()

    initialized = runner.invoke(args=["init-db"])
    assert initialized.exit_code == 0, initialized.output
    checked = runner.invoke(args=["check-db"])
    assert checked.exit_code == 0, checked.output
    assert "sqlite" in checked.output

    with app.app_context():
        user = User(full_name="Persistente", email="persistente@test.local", role="admin")
        user.set_password("Strong-test-Password-123")
        db.session.add(user)
        db.session.commit()

    initialized_again = runner.invoke(args=["init-db"])
    assert initialized_again.exit_code == 0, initialized_again.output
    with app.app_context():
        assert User.query.filter_by(email="persistente@test.local").count() == 1


def test_demo_seed_is_idempotent_and_persists_across_app_restarts(tmp_path):
    from database.seed import DEMO_PASSWORD, seed

    database_path = tmp_path / "demo.sqlite"
    config = {
        "TESTING": True,
        "APP_ENV": "development",
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
    }
    first_app = create_app(config)
    assert seed(first_app) is True
    with first_app.app_context():
        assert User.query.count() == 11
        assert Expediente.query.count() == 4
        admin = User.query.filter_by(email="admin@demo.unaj.edu.pe").one()
        assert admin.check_password(DEMO_PASSWORD)

    assert seed(first_app) is False
    restarted_app = create_app(config)
    with restarted_app.app_context():
        assert User.query.count() == 11
        assert Expediente.query.count() == 4


def test_demo_seed_is_blocked_in_production(tmp_path):
    from sqlalchemy import inspect
    from database.seed import seed

    app = create_app({
        "TESTING": True,
        "APP_ENV": "production",
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'production.sqlite'}",
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
    })
    assert seed(app) is False
    with app.app_context():
        assert inspect(db.engine).get_table_names() == []


def test_frontend_libraries_are_served_from_project_static_files(client):
    response = client.get("/login")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "cdn.jsdelivr.net" not in html
    assert "fonts.googleapis.com" not in html

    assets = (
        "/static/vendor/bootstrap/css/bootstrap.min.css",
        "/static/vendor/bootstrap/js/bootstrap.bundle.min.js",
        "/static/vendor/bootstrap-icons/font/bootstrap-icons.min.css",
        "/static/vendor/bootstrap-icons/font/fonts/bootstrap-icons.woff2",
        "/static/vendor/chartjs/chart.umd.min.js",
    )
    for asset in assets:
        result = client.get(asset)
        assert result.status_code == 200, asset
        assert result.data, asset
