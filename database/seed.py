"""Carga idempotente de datos ficticios para la demostración local."""
from datetime import date, timedelta
from pathlib import Path
import sys

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

PROJECT_ROOT = Path(__file__).resolve().parents[1]
from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT / ".env")
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app
from app.extensions import db
from app.models import (Asignacion, Auditoria, Bachiller, Configuracion, Docente,
                        Documento, EtapaExpediente, Expediente, Notificacion,
                        Revision, Similitud, User, utcnow)
from app.services import init_stages

DEMO_PASSWORD = "DemoSIGPTT26!"


def _user(name, email, role):
    user = User(full_name=name, email=email, role=role)
    user.set_password(DEMO_PASSWORD)
    db.session.add(user)
    db.session.flush()
    return user


def _sample_pdf(folder, code, kind):
    name = f"muestra-{code}-{kind.lower().replace(' ', '-')}.pdf"
    path = folder / name
    if not path.exists():
        pdf = canvas.Canvas(str(path), pagesize=letter)
        pdf.setFont("Helvetica-Bold", 18)
        pdf.drawString(60, 730, "MUESTRA FICTICIA SIGPTT")
        pdf.setFont("Helvetica", 11)
        pdf.drawString(60, 690, f"Expediente: {code}")
        pdf.drawString(60, 670, f"Tipo: {kind}")
        pdf.drawString(60, 635, "Documento simulado, sin validez institucional.")
        pdf.drawString(60, 615, "No contiene datos personales reales.")
        pdf.save()
    return path, name


def seed(app=None):
    app = app or create_app()
    with app.app_context():
        if str(app.config.get("APP_ENV", "development")).strip().lower() in {"prod", "production"}:
            print("Carga demo omitida: está deshabilitada en APP_ENV=production.")
            return False
        db.create_all()
        if User.query.filter_by(email="admin@demo.unaj.edu.pe").first():
            print("La base demo ya tiene usuarios; no se duplicaron datos.")
            return False
        if User.query.count() or Expediente.query.count():
            print("Carga demo omitida: la base contiene datos existentes y no se mezclaron cuentas ficticias.")
            return False
        admin = _user("Administración Demo", "admin@demo.unaj.edu.pe", "admin")
        coordinator = _user("Coordinación Demo", "coordinacion@demo.unaj.edu.pe", "coordinador")
        research = _user("Investigación Demo", "investigacion@demo.unaj.edu.pe", "investigacion")
        teachers = []
        for idx, specialty in enumerate(["Metodología", "Psicología educativa", "Estadística aplicada"], 1):
            teacher = _user(f"Docente Asesor Demo {idx}", f"docente{idx}@demo.unaj.edu.pe", "docente_asesor")
            db.session.add(Docente(user_id=teacher.id, especialidad=specialty,
                                   linea_investigacion=f"Línea de demostración {idx}"))
            teachers.append(teacher)
        jury_teacher = _user("Docente Jurado Demo", "docente4@demo.unaj.edu.pe", "docente_jurado")
        db.session.add(Docente(user_id=jury_teacher.id, especialidad="Evaluación de tesis",
                               linea_investigacion="Línea de demostración 4"))
        graduates = []
        for idx in range(1, 5):
            user = _user(f"Bachiller Demo {idx}", f"bachiller{idx}@demo.unaj.edu.pe", "bachiller")
            profile = Bachiller(user_id=user.id, codigo=f"DEMO2026{idx:03d}", dni=f"1000000{idx}",
                                telefono=f"90000000{idx}", escuela="Psicología")
            db.session.add(profile)
            db.session.flush()
            graduates.append(profile)
        db.session.add(Configuracion(clave="nombre_sistema", valor="SIGPTT", descripcion="Nombre visible editable."))
        db.session.add(Configuracion(clave="turnitin_umbral", valor=None,
                                     descripcion="Pendiente de confirmación institucional."))
        db.session.flush()

        cases = []
        titles = [
            "Asociación entre hábitos de estudio y bienestar académico en estudiantes",
            "Estrategias de afrontamiento y adaptación universitaria: estudio de demostración",
            "Uso de recursos digitales y autorregulación del aprendizaje",
            "Factores asociados a la participación en actividades de tutoría académica",
        ]
        for idx, profile in enumerate(graduates, 1):
            code = f"SIG-2026-{idx:04d}"
            case = Expediente(codigo=code, bachiller_id=profile.id, titulo=titles[idx-1],
                              linea_investigacion="Psicología educativa · dato demostrativo",
                              estado="En trámite", responsable_id=research.id,
                              fecha_inicio=date.today() - timedelta(days=idx * 6),
                              fecha_limite=date.today() + timedelta(days=30))
            db.session.add(case)
            db.session.flush()
            init_stages(case)
            cases.append(case)

        # Expediente 1: etapa inicial con documento pendiente de revisión.
        c = cases[0]
        _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[0], "Título e instrumentos", admin.id)
        c.etapas[0].fecha_vencimiento = date.today() + timedelta(days=3)
        # Expediente 2: plan aprobado y asesor designado, ahora en borrador.
        c = cases[1]
        _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[0], "Título e instrumentos", graduates[1].user_id, "Aprobado")
        _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[1], "Plan de tesis", graduates[1].user_id, "Aprobado")
        c.etapas[0].estado = c.etapas[1].estado = "Aprobado"
        c.etapas[0].fecha_inicio = date.today() - timedelta(days=22)
        c.etapas[0].fecha_cierre = utcnow() - timedelta(days=16)
        c.etapas[0].fecha_aprobacion = c.etapas[0].fecha_cierre
        c.etapas[1].fecha_inicio = date.today() - timedelta(days=15)
        c.etapas[1].fecha_cierre = utcnow() - timedelta(days=8)
        c.etapas[1].fecha_aprobacion = c.etapas[1].fecha_cierre
        c.etapas[2].estado = "Aprobado"
        c.etapas[2].fecha_aprobacion = utcnow() - timedelta(days=7)
        c.etapas[3].estado = "En revisión"
        c.etapas[3].fecha_inicio = date.today() - timedelta(days=7)
        db.session.add(Asignacion(expediente_id=c.id, docente_id=teachers[0].id, tipo="asesor",
                                  asignado_por_id=coordinator.id, justificacion="Asignación ficticia para demostración."))
        _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[3], "Borrador de tesis", graduates[1].user_id)
        # Expediente 3: observado, con instrucciones de corrección y plazo.
        c = cases[2]
        _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[0], "Título e instrumentos", graduates[2].user_id, "Aprobado")
        c.etapas[0].estado = "Aprobado"
        c.etapas[1].estado = "En revisión"
        c.etapas[1].fecha_inicio = date.today() - timedelta(days=4)
        doc = _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[1], "Plan de tesis", graduates[2].user_id)
        c.etapas[1].estado = "Observado"
        db.session.add(Revision(expediente_id=c.id, etapa_id=c.etapas[1].id, documento_id=doc.id,
                                revisor_id=research.id, estado="Observado",
                                observacion="Aclarar la relación entre el objetivo específico y la variable medida.",
                                correccion_solicitada="Precisar la operacionalización y el instrumento.",
                                fecha_limite=date.today() + timedelta(days=5)))
        db.session.add(Asignacion(expediente_id=c.id, docente_id=teachers[1].id, tipo="asesor",
                                  asignado_por_id=coordinator.id, justificacion="Asignación ficticia."))
        # Expediente 4: similitud registrada pero no aprobable hasta configurar umbral.
        c = cases[3]
        for stage in c.etapas[:4]:
            stage.estado = "Aprobado"
            stage.fecha_aprobacion = utcnow() - timedelta(days=7-stage.orden)
        c.etapas[4].estado = "En revisión"
        c.etapas[4].fecha_inicio = date.today() - timedelta(days=2)
        sim_doc = _doc(app.config["UPLOAD_FOLDER"], c, c.etapas[4], "Informe de similitud", graduates[3].user_id)
        db.session.add(Similitud(expediente_id=c.id, porcentaje=18.4, evaluado_por_id=research.id,
                                 fecha_evaluacion=date.today(), evidencia_documento_id=sim_doc.id,
                                 observaciones="Resultado ficticio; umbral institucional sin configurar."))
        # Jurado ficticio para consulta, sin afirmar que constituye composición oficial.
        db.session.add(Asignacion(expediente_id=c.id, docente_id=jury_teacher.id, tipo="jurado", cargo="Presidencia (demo)",
                                  asignado_por_id=coordinator.id, justificacion="Composición ficticia para demostración."))
        db.session.add(Asignacion(expediente_id=c.id, docente_id=teachers[2].id, tipo="asesor",
                                  asignado_por_id=coordinator.id, justificacion="Asignación ficticia."))

        # Auditoría y avisos de muestra, explícitamente ficticios.
        for idx, case in enumerate(cases, 1):
            db.session.add(Auditoria(usuario_id=admin.id, accion="carga_demo", entidad="Expediente",
                                     entidad_id=str(case.id), descripcion=f"Registro ficticio cargado para demo {idx}."))
        db.session.add(Notificacion(usuario_id=graduates[2].user_id, expediente_id=cases[2].id,
                                    titulo="Documento observado", mensaje="Revisa la observación y envía una subsanación. Mensaje ficticio.", tipo="warning"))
        db.session.add(Notificacion(usuario_id=teachers[0].id, expediente_id=cases[1].id,
                                    titulo="Nueva asignación", mensaje="Tienes un expediente de demostración asignado.", tipo="info"))
        db.session.add(Notificacion(usuario_id=admin.id, expediente_id=cases[0].id,
                                    titulo="Próximo vencimiento", mensaje="La etapa inicial del expediente demo está próxima a vencer.", tipo="warning"))
        db.session.commit()
        print(f"Se crearon {User.query.count()} usuarios, {Expediente.query.count()} expedientes y documentos ficticios.")
        print("Credenciales de demostración: misma contraseña indicada en README.md")
        return True


def _doc(folder, case, stage, kind, uploader_id, status="Pendiente"):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path, name = _sample_pdf(folder, case.codigo, kind)
    row = Documento(expediente_id=case.id, etapa_id=stage.id, tipo=kind,
                    nombre_original=name, nombre_guardado=path.name, version=1,
                    subido_por_id=uploader_id, estado_revision=status,
                    comentario="Archivo ficticio de demostración.", content_type="application/pdf",
                    size_bytes=path.stat().st_size)
    db.session.add(row)
    db.session.flush()
    return row


if __name__ == "__main__":
    seed()
