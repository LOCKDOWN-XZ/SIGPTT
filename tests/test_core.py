from datetime import date

from app.extensions import db
from app.models import Asignacion, Bachiller, Documento, EtapaExpediente, Expediente, Revision, User
from app.services import approve_stage, init_stages


def login(client, email, password="Password-test-123"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def make_case(app, student_id, code="SIG-TEST-0001"):
    with app.app_context():
        profile = Bachiller.query.filter_by(user_id=student_id).first()
        case = Expediente(codigo=code, bachiller_id=profile.id, titulo="Proyecto demostrativo de prueba",
                          linea_investigacion="Validación funcional", fecha_inicio=date.today())
        db.session.add(case)
        db.session.flush()
        init_stages(case)
        db.session.commit()
        return case.id, [s.id for s in case.etapas]


def test_login_logout_and_authentication_required(client):
    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.location
    assert login(client, "admin@test.local").status_code == 200
    assert b"Hola" in client.get("/dashboard").data
    assert client.post("/logout").status_code == 302
    assert client.post("/login", data={"email": "admin@test.local", "password": "wrong"}).status_code == 200


def test_role_route_restriction(client):
    login(client, "student@test.local")
    assert client.get("/admin/usuarios").status_code == 403
    assert client.get("/reportes/").status_code == 403


def test_permissions_for_every_supported_role(app):
    from app.models import User

    role_users = [
        ("admin@test.local", "admin"),
        ("coordinator@test.local", "coordinador"),
        ("research@test.local", "investigacion"),
        ("advisor@test.local", "docente_asesor"),
        ("jury@test.local", "docente_jurado"),
        ("teacher@test.local", "docente"),
        ("student@test.local", "bachiller"),
    ]
    with app.app_context():
        for email, role in role_users:
            if User.query.filter_by(email=email).first() is None:
                user = User(full_name=role, email=email, role=role)
                user.set_password("Password-test-123")
                db.session.add(user)
        db.session.commit()

    client = app.test_client()
    managers = {"admin", "coordinador", "investigacion"}
    teachers = {"docente", "docente_asesor", "docente_jurado"}
    for email, role in role_users:
        login(client, email)
        assert client.get("/dashboard").status_code == 200, role
        assert client.get("/expedientes/").status_code == 200, role
        expected_manager_status = 200 if role in managers else 403
        assert client.get("/gestion/asignaciones").status_code == expected_manager_status, role
        assert client.get("/reportes/").status_code == expected_manager_status, role
        assert client.get("/gestion/configuracion").status_code == (200 if role == "admin" else 403), role
        assert client.get("/admin/usuarios").status_code == (200 if role == "admin" else 403), role
        expected_similarity_status = 200 if role in managers | teachers else 403
        assert client.get("/gestion/similitud").status_code == expected_similarity_status, role
        client.post("/logout")


def test_bachiller_cannot_open_another_case(app, client):
    first, _ = make_case(app, app.config["TEST_USERS"]["student"], "SIG-TEST-0001")
    second, _ = make_case(app, app.config["TEST_USERS"]["other"], "SIG-TEST-0002")
    login(client, "student@test.local")
    assert client.get(f"/expedientes/{first}").status_code == 200
    assert client.get(f"/expedientes/{second}").status_code == 403


def test_stage_transition_blocks_missing_document(app):
    case_id, stage_ids = make_case(app, app.config["TEST_USERS"]["student"])
    with app.app_context():
        case = db.session.get(Expediente, case_id)
        ok, message = approve_stage(case, case.etapas[0], None)
        assert not ok
        assert "documental" in message
        assert case.etapas[0].estado != "Aprobado"


def test_observation_and_subsanation_flow(app, client):
    case_id, stage_ids = make_case(app, app.config["TEST_USERS"]["student"])
    with app.app_context():
        reviewer = User(full_name="Investigación", email="research@test.local", role="investigacion")
        reviewer.set_password("Password-test-123")
        db.session.add(reviewer)
        db.session.commit()
        stage_id = stage_ids[0]
    login(client, "research@test.local")
    response = client.post(f"/expedientes/{case_id}/revisar", data={
        "etapa_id": stage_id, "accion": "observar", "observacion": "Falta precisar el instrumento.",
        "correccion": "Indicar versión y población.", "fecha_limite": "2026-12-25",
    })
    assert response.status_code == 302
    client.post("/logout")
    login(client, "student@test.local")
    with app.app_context():
        revision_id = Revision.query.filter_by(expediente_id=case_id).first().id
    response = client.post(f"/expedientes/{case_id}/subsanar/{revision_id}", data={
        "respuesta": "Se precisó el instrumento y la población.",
    })
    assert response.status_code == 302
    with app.app_context():
        revision = db.session.get(Revision, revision_id)
        assert revision.estado == "Subsanado"
        assert revision.fecha_respuesta is not None


def test_download_and_report_exports(app, client):
    case_id, stage_ids = make_case(app, app.config["TEST_USERS"]["student"])
    with app.app_context():
        user_id = app.config["TEST_USERS"]["admin"]
        doc = Documento(expediente_id=case_id, etapa_id=stage_ids[0], tipo="Título e instrumentos",
                        nombre_original="sample.pdf", nombre_guardado="sample.pdf", version=1,
                        subido_por_id=user_id, estado_revision="Pendiente", content_type="application/pdf", size_bytes=5)
        from pathlib import Path
        Path(app.config["UPLOAD_FOLDER"]).mkdir(exist_ok=True)
        (Path(app.config["UPLOAD_FOLDER"]) / "sample.pdf").write_bytes(b"%PDF-")
        db.session.add(doc)
        db.session.commit()
        doc_id = doc.id
    login(client, "admin@test.local")
    download = client.get(f"/expedientes/documentos/{doc_id}/descargar")
    assert download.status_code == 200
    assert download.headers["Content-Disposition"].startswith("attachment")
    pdf = client.get("/reportes/exportar/pdf?tipo=estado")
    xlsx = client.get("/reportes/exportar/xlsx?tipo=estado")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    assert xlsx.status_code == 200 and xlsx.data[:2] == b"PK"
