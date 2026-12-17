import pytest

from app import create_app
from app.extensions import db
from app.models import Bachiller, Docente, User


@pytest.fixture()
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "test-secret-key",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite'}",
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
    })
    with app.app_context():
        db.create_all()
        admin = User(full_name="Admin Prueba", email="admin@test.local", role="admin")
        admin.set_password("Password-test-123")
        student_user = User(full_name="Bachiller Uno", email="student@test.local", role="bachiller")
        student_user.set_password("Password-test-123")
        other_user = User(full_name="Bachiller Dos", email="other@test.local", role="bachiller")
        other_user.set_password("Password-test-123")
        teacher_user = User(full_name="Docente Uno", email="teacher@test.local", role="docente")
        teacher_user.set_password("Password-test-123")
        db.session.add_all([admin, student_user, other_user, teacher_user])
        db.session.flush()
        db.session.add_all([
            Bachiller(user_id=student_user.id, codigo="TEST0001", dni="12345001"),
            Bachiller(user_id=other_user.id, codigo="TEST0002", dni="12345002"),
            Docente(user_id=teacher_user.id, especialidad="Pruebas"),
        ])
        db.session.commit()
        app.config["TEST_USERS"] = {"admin": admin.id, "student": student_user.id,
                                     "other": other_user.id, "teacher": teacher_user.id}
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()
