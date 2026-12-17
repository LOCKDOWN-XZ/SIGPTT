import mimetypes
import re
import secrets
from datetime import date
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename
from sqlalchemy import or_

from ..extensions import db
from ..models import Bachiller, Documento, EtapaExpediente, Expediente, Notificacion, Revision, TEACHER_ROLES, User, utcnow
from ..services import audit, can_review_case, can_view_case, init_stages, notify

bp = Blueprint("expedientes", __name__)
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "odt", "png", "jpg", "jpeg"}
DOC_TYPES = ["DNI", "Récord de notas", "Comprobante de pago", "Formato 001T", "Formato 002T",
             "Título e instrumentos", "Plan de tesis", "Borrador de tesis", "Informe de similitud",
             "Versión final", "Complementario"]


def _safe_case(case_id):
    case = Expediente.query.filter_by(id=case_id, activo=True).first_or_404()
    if not can_view_case(current_user, case):
        abort(403)
    return case


def _magic_matches(ext, content):
    if ext == "pdf":
        return content.startswith(b"%PDF-")
    if ext in {"png"}:
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {"jpg", "jpeg"}:
        return content.startswith(b"\xff\xd8\xff")
    if ext in {"docx", "odt"}:
        return content.startswith(b"PK\x03\x04")
    if ext == "doc":
        return content.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
    return False


def _save_upload(case, stage, file_storage, doc_type):
    original = secure_filename(file_storage.filename or "")
    if not original or "." not in original:
        raise ValueError("Selecciona un archivo con extensión permitida.")
    ext = original.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Formato no permitido. Usa PDF, DOC, DOCX, ODT, PNG o JPG.")
    content = file_storage.stream.read()
    if not content:
        raise ValueError("El archivo está vacío.")
    if len(content) > 16 * 1024 * 1024:
        raise ValueError("El archivo supera el límite de 16 MB.")
    if not _magic_matches(ext, content):
        raise ValueError("El contenido del archivo no coincide con su extensión.")
    stored_name = f"{secrets.token_hex(20)}.{ext}"
    folder = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    target = (folder / stored_name).resolve()
    if folder not in target.parents:
        raise ValueError("Ruta de archivo no válida.")
    target.write_bytes(content)
    previous = Documento.query.filter_by(expediente_id=case.id, etapa_id=stage.id, tipo=doc_type).order_by(Documento.version.desc()).first()
    version = previous.version + 1 if previous else 1
    mime = mimetypes.guess_type(original)[0] or "application/octet-stream"
    item = Documento(expediente_id=case.id, etapa_id=stage.id, tipo=doc_type,
                     nombre_original=original[:255], nombre_guardado=stored_name,
                     version=version, subido_por_id=current_user.id,
                     estado_revision="Pendiente", content_type=mime, size_bytes=len(content))
    db.session.add(item)
    stage.estado = "En revisión"
    case.updated_at = utcnow()
    audit("carga_documento", "Documento", None,
          f"Versión {version} de {doc_type} cargada en {case.codigo}.",
          nuevo={"tipo": doc_type, "nombre": original, "version": version})
    notify(case.bachiller.user_id if current_user.role != "bachiller" else (case.responsable_id or current_user.id),
           "Documento cargado", f"Se cargó {doc_type} para el expediente {case.codigo}.", "info", case.id)
    return item


@bp.get("/")
@login_required
def index():
    query = Expediente.query.filter_by(activo=True)
    if current_user.role == "bachiller":
        query = query.join(Expediente.bachiller).filter_by(user_id=current_user.id)
    elif current_user.role in TEACHER_ROLES:
        from ..models import Asignacion
        ids = [a.expediente_id for a in Asignacion.query.filter_by(docente_id=current_user.id, vigente=True)]
        query = query.filter(Expediente.id.in_(ids))
    term = request.args.get("q", "").strip()
    status = request.args.get("estado", "")
    if term:
        query = query.join(Expediente.bachiller).join(Bachiller.user).filter(
            or_(Expediente.codigo.ilike(f"%{term}%"), Expediente.titulo.ilike(f"%{term}%"), User.full_name.ilike(f"%{term}%")))
    if status:
        query = query.filter(Expediente.estado == status)
    cases = query.order_by(Expediente.updated_at.desc()).all()
    return render_template("expedientes/index.html", cases=cases, q=term, estado=status)


@bp.route("/nuevo", methods=["GET", "POST"])
@login_required
def create():
    if current_user.role not in {"admin", "coordinador", "bachiller"}:
        abort(403)
    bachilleres = Bachiller.query.join(Bachiller.user).order_by(User.full_name).all()
    if request.method == "POST":
        if current_user.role == "bachiller":
            profile = Bachiller.query.filter_by(user_id=current_user.id).first()
            if not profile:
                abort(403)
        else:
            profile = db.get_or_404(Bachiller, request.form.get("bachiller_id", type=int))
        title = request.form.get("titulo", "").strip()
        line = request.form.get("linea", "").strip()
        if len(title) < 8 or len(line) < 2:
            flash("Completa el título (mínimo 8 caracteres) y la línea de investigación.", "danger")
        else:
            year = date.today().year
            code = f"PEND-{secrets.token_hex(8)}"
            case = Expediente(codigo=code, bachiller_id=profile.id, titulo=title,
                              linea_investigacion=line,
                              responsable_id=None if current_user.role == "bachiller" else current_user.id)
            db.session.add(case)
            db.session.flush()
            code = f"SIG-{year}-{case.id:04d}"
            case.codigo = code
            init_stages(case)
            audit("crear_expediente", "Expediente", case.id, f"Expediente {code} creado.",
                  nuevo={"codigo": code, "titulo": title, "bachiller_id": profile.id})
            notify(profile.user_id, "Expediente creado", f"Tu expediente {code} fue registrado.", "success", case.id)
            db.session.commit()
            flash(f"Expediente {code} creado.", "success")
            return redirect(url_for("expedientes.detail", case_id=case.id))
    return render_template("expedientes/form.html", bachilleres=bachilleres)


@bp.get("/<int:case_id>")
@login_required
def detail(case_id):
    case = _safe_case(case_id)
    return render_template("expedientes/detail.html", case=case, doc_types=DOC_TYPES,
                           can_review=can_review_case(current_user, case))


@bp.route("/<int:case_id>/editar", methods=["GET", "POST"])
@login_required
def edit(case_id):
    case = _safe_case(case_id)
    allowed = current_user.role in {"admin", "coordinador"} or (current_user.role == "bachiller" and case.bachiller.user_id == current_user.id)
    if not allowed:
        abort(403)
    if request.method == "POST":
        old = {"titulo": case.titulo, "linea": case.linea_investigacion}
        case.titulo = request.form.get("titulo", "").strip()
        case.linea_investigacion = request.form.get("linea", "").strip()
        audit("editar_expediente", "Expediente", case.id, f"Expediente {case.codigo} actualizado.", old,
              {"titulo": case.titulo, "linea": case.linea_investigacion})
        db.session.commit()
        flash("Expediente actualizado.", "success")
        return redirect(url_for("expedientes.detail", case_id=case.id))
    return render_template("expedientes/form.html", case=case, bachilleres=[])


@bp.post("/<int:case_id>/baja")
@login_required
def soft_delete(case_id):
    if current_user.role != "admin":
        abort(403)
    case = db.get_or_404(Expediente, case_id)
    case.activo = False
    audit("baja_logica", "Expediente", case.id, f"Baja lógica de {case.codigo}.")
    db.session.commit()
    flash("Expediente archivado mediante baja lógica.", "success")
    return redirect(url_for("expedientes.index"))


@bp.post("/<int:case_id>/documentos")
@login_required
def upload_document(case_id):
    case = _safe_case(case_id)
    if current_user.role not in {"admin", "coordinador", "investigacion", *TEACHER_ROLES, "bachiller"}:
        abort(403)
    if current_user.role in TEACHER_ROLES and not can_review_case(current_user, case):
        abort(403)
    try:
        stage = EtapaExpediente.query.filter_by(id=request.form.get("etapa_id", type=int), expediente_id=case.id).first_or_404()
        doc_type = request.form.get("tipo", "").strip()
        file_storage = request.files.get("archivo")
        if doc_type not in DOC_TYPES or not file_storage:
            raise ValueError("Selecciona el tipo y archivo del documento.")
        _save_upload(case, stage, file_storage, doc_type)
        db.session.commit()
        flash("Archivo cargado. Se conservó como una nueva versión.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("expedientes.detail", case_id=case.id))


@bp.get("/documentos/<int:document_id>/descargar")
@login_required
def download_document(document_id):
    item = db.get_or_404(Documento, document_id)
    if not can_view_case(current_user, item.expediente):
        abort(403)
    folder = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    stored = Path(item.nombre_guardado).name
    if stored != item.nombre_guardado:
        abort(404)
    audit("descarga_documento", "Documento", item.id, f"Descarga de documento privado {item.id}.")
    db.session.commit()
    return send_from_directory(folder, stored, as_attachment=True, download_name=item.nombre_original,
                               mimetype="application/octet-stream")


@bp.get("/documentos/<int:document_id>/ver")
@login_required
def view_document(document_id):
    item = db.get_or_404(Documento, document_id)
    if not can_view_case(current_user, item.expediente):
        abort(403)
    if item.content_type != "application/pdf" or not item.nombre_original.lower().endswith(".pdf"):
        abort(415, description="La vista previa solo está disponible para documentos PDF.")
    folder = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    stored = Path(item.nombre_guardado).name
    if stored != item.nombre_guardado:
        abort(404)
    audit("visualizacion_documento", "Documento", item.id, f"Vista previa del documento privado {item.id}.")
    db.session.commit()
    response = send_from_directory(folder, stored, as_attachment=False,
                                   download_name=item.nombre_original, mimetype="application/pdf")
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.post("/<int:case_id>/revisar")
@login_required
def review(case_id):
    case = _safe_case(case_id)
    if not can_review_case(current_user, case):
        abort(403)
    stage = EtapaExpediente.query.filter_by(id=request.form.get("etapa_id", type=int), expediente_id=case.id).first_or_404()
    document = Documento.query.filter_by(id=request.form.get("documento_id", type=int), expediente_id=case.id).first() if request.form.get("documento_id") else None
    action = request.form.get("accion")
    note = request.form.get("observacion", "").strip()
    if action in {"observar", "rechazar"} and len(note) < 8:
        flash("Escribe una observación detallada (mínimo 8 caracteres).", "danger")
    elif action not in {"observar", "aprobar_documento", "rechazar"}:
        abort(400)
    else:
        if document and action == "aprobar_documento":
            document.estado_revision = "Aprobado"
            document.comentario = note or "Documento revisado y aprobado."
        elif document and action == "observar":
            document.estado_revision = "Observado"
            document.comentario = note
        elif document and action == "rechazar":
            document.estado_revision = "Rechazado"
            document.comentario = note
        if action in {"observar", "rechazar"}:
            due = request.form.get("fecha_limite")
            try:
                due_date = date.fromisoformat(due) if due else None
            except ValueError:
                db.session.rollback()
                flash("La fecha límite de subsanación no es válida.", "danger")
                return redirect(url_for("expedientes.detail", case_id=case.id))
            revision = Revision(expediente_id=case.id, etapa_id=stage.id,
                                documento_id=document.id if document else None,
                                revisor_id=current_user.id,
                                estado="Observado" if action == "observar" else "Rechazado",
                                observacion=note, correccion_solicitada=request.form.get("correccion", "").strip(),
                                fecha_limite=due_date)
            db.session.add(revision)
            stage.estado = "Observado"
            notify(case.bachiller.user_id, "Documento observado",
                   f"{stage.nombre}: {note[:300]}", "warning", case.id)
        audit("revision", "EtapaExpediente", stage.id, f"Revisión {action} en {case.codigo}.",
              nuevo={"accion": action, "documento_id": document.id if document else None, "observacion": note})
        db.session.commit()
        flash("Revisión registrada.", "success")
    return redirect(url_for("expedientes.detail", case_id=case.id))


@bp.post("/<int:case_id>/subsanar/<int:revision_id>")
@login_required
def remediate(case_id, revision_id):
    case = _safe_case(case_id)
    if current_user.role != "bachiller" or case.bachiller.user_id != current_user.id:
        abort(403)
    revision = Revision.query.filter_by(id=revision_id, expediente_id=case.id).first_or_404()
    if revision.estado not in {"Observado", "Rechazado"}:
        abort(400, description="Esta revisión no está pendiente de subsanación.")
    response = request.form.get("respuesta", "").strip()
    if len(response) < 5:
        flash("Escribe una respuesta breve antes de enviar la subsanación.", "danger")
        return redirect(url_for("expedientes.detail", case_id=case.id))
    file_storage = request.files.get("archivo")
    if file_storage and file_storage.filename:
        doc_type = revision.documento.tipo if revision.documento else request.form.get("tipo", "Complementario")
        _save_upload(case, revision.etapa, file_storage, doc_type)
    revision.respuesta_bachiller = response
    revision.fecha_respuesta = utcnow()
    revision.estado = "Subsanado"
    revision.etapa.estado = "Subsanado"
    notify(revision.revisor_id, "Subsanación recibida", f"{case.codigo}: {response[:300]}", "info", case.id)
    audit("subsanacion", "Revision", revision.id, f"Subsanación enviada en {case.codigo}.",
          nuevo={"respuesta": response, "archivo": bool(file_storage and file_storage.filename)})
    db.session.commit()
    flash("Subsanación enviada para revisión.", "success")
    return redirect(url_for("expedientes.detail", case_id=case.id))


@bp.post("/<int:case_id>/aprobar-etapa/<int:stage_id>")
@login_required
def approve(case_id, stage_id):
    case = _safe_case(case_id)
    if not can_review_case(current_user, case):
        abort(403)
    stage = EtapaExpediente.query.filter_by(id=stage_id, expediente_id=case.id).first_or_404()
    from ..services import approve_stage
    ok, message = approve_stage(case, stage, current_user)
    if ok:
        db.session.commit()
        flash(message, "success")
    else:
        db.session.rollback()
        flash(message, "warning")
    return redirect(url_for("expedientes.detail", case_id=case.id))
