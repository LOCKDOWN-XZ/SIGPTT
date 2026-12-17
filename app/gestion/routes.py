from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Asignacion, Configuracion, Docente, Documento, Expediente, ParametroJurado, Similitud, TEACHER_ROLES, User
from ..services import audit, get_int_setting, notify

bp = Blueprint("gestion", __name__)
MANAGERS = {"admin", "coordinador", "investigacion"}


@bp.get("/asignaciones")
@login_required
def assignments():
    if current_user.role not in MANAGERS:
        abort(403)
    teachers = User.query.filter(User.role.in_(TEACHER_ROLES), User.is_active.is_(True)).order_by(User.full_name).all()
    cases = Expediente.query.filter_by(activo=True).order_by(Expediente.codigo).all()
    rows = Asignacion.query.filter_by(vigente=True).order_by(Asignacion.fecha_asignacion.desc()).all()
    return render_template("gestion/assignments.html", teachers=teachers, cases=cases, rows=rows)


@bp.post("/asignaciones")
@login_required
def create_assignment():
    if current_user.role not in MANAGERS:
        abort(403)
    case = db.get_or_404(Expediente, request.form.get("expediente_id", type=int))
    teacher = User.query.filter(User.id == request.form.get("docente_id", type=int),
                                User.role.in_(TEACHER_ROLES), User.is_active.is_(True)).first_or_404()
    kind = request.form.get("tipo")
    if kind not in {"asesor", "jurado"}:
        abort(400)
    if ((kind == "asesor" and teacher.role == "docente_jurado") or
            (kind == "jurado" and teacher.role == "docente_asesor")):
        flash("La asignación debe corresponder al rol docente configurado.", "danger")
        return redirect(url_for("gestion.assignments"))
    if any(a.docente_id == teacher.id and a.tipo == kind and a.vigente for a in case.asignaciones):
        flash("La asignación activa ya existe.", "warning")
        return redirect(url_for("gestion.assignments"))
    if kind == "asesor":
        for old in case.asignaciones:
            if old.tipo == "asesor" and old.vigente:
                old.vigente = False
                old.justificacion = request.form.get("justificacion", "Cambio de asesor").strip()
    item = Asignacion(expediente_id=case.id, docente_id=teacher.id, tipo=kind,
                      cargo=request.form.get("cargo", "").strip(),
                      justificacion=request.form.get("justificacion", "").strip(),
                      asignado_por_id=current_user.id)
    db.session.add(item)
    if kind == "asesor":
        previous = next((s for s in case.etapas if s.orden == 2), None)
        stage = next((s for s in case.etapas if s.orden == 3), None)
        if stage and previous and previous.estado == "Aprobado":
            stage.estado = "Aprobado"
            stage.fecha_aprobacion = db.func.now()
            if len(case.etapas) >= 4 and case.etapas[3].estado == "Pendiente":
                case.etapas[3].estado = "En revisión"
    notify(teacher.id, "Nueva asignación", f"Fuiste asignado como {kind} al expediente {case.codigo}.", "info", case.id)
    audit("asignacion_docente", "Asignacion", None, f"{teacher.full_name} asignado como {kind} en {case.codigo}.",
          nuevo={"docente_id": teacher.id, "tipo": kind, "cargo": item.cargo, "justificacion": item.justificacion})
    db.session.commit()
    flash("Asignación registrada con historial.", "success")
    return redirect(url_for("gestion.assignments"))


@bp.get("/similitud")
@login_required
def similarity_list():
    if current_user.role not in MANAGERS and current_user.role not in TEACHER_ROLES:
        abort(403)
    rows_query = Similitud.query
    cases_query = Expediente.query.filter_by(activo=True)
    if current_user.role in TEACHER_ROLES:
        case_ids = db.session.query(Asignacion.expediente_id).filter_by(
            docente_id=current_user.id, vigente=True
        )
        rows_query = rows_query.filter(Similitud.expediente_id.in_(case_ids))
        cases_query = cases_query.filter(Expediente.id.in_(case_ids))
    rows = rows_query.order_by(Similitud.fecha_evaluacion.desc()).all()
    threshold = get_int_setting("turnitin_umbral")
    case_list = cases_query.all()
    case_ids = [case.id for case in case_list]
    document_options = (Documento.query.filter(Documento.expediente_id.in_(case_ids),
                                                Documento.content_type == "application/pdf")
                        .order_by(Documento.expediente_id, Documento.created_at.desc()).all()) if case_ids else []
    return render_template("gestion/similarity.html", rows=rows, cases=case_list,
                           threshold=threshold, document_options=document_options,
                           today=date.today().isoformat())


@bp.post("/similitud")
@login_required
def add_similarity():
    if current_user.role not in MANAGERS:
        abort(403)
    case = db.get_or_404(Expediente, request.form.get("expediente_id", type=int))
    try:
        pct = float(request.form.get("porcentaje", ""))
    except ValueError:
        pct = -1
    if pct < 0 or pct > 100:
        flash("El porcentaje debe estar entre 0 y 100.", "danger")
        return redirect(url_for("gestion.similarity_list"))
    evidence_id = request.form.get("evidencia_documento_id", type=int)
    evidence = Documento.query.filter_by(id=evidence_id, expediente_id=case.id,
                                         tipo="Informe de similitud", content_type="application/pdf").first()
    if not evidence:
        flash("Carga primero el informe PDF de similitud en el expediente y selecciónalo como evidencia.", "danger")
        return redirect(url_for("gestion.similarity_list"))
    source_id = request.form.get("documento_id", type=int)
    source = Documento.query.filter_by(id=source_id, expediente_id=case.id).first() if source_id else None
    if source_id and not source:
        abort(400, description="El documento revisado no pertenece al expediente seleccionado.")
    try:
        evaluated_on = date.fromisoformat(request.form.get("fecha") or date.today().isoformat())
    except ValueError:
        flash("La fecha de evaluación no es válida.", "danger")
        return redirect(url_for("gestion.similarity_list"))
    row = Similitud(expediente_id=case.id, porcentaje=pct, documento_id=source.id if source else None,
                    evidencia_documento_id=evidence.id,
                    evaluado_por_id=current_user.id,
                    fecha_evaluacion=evaluated_on,
                    observaciones=request.form.get("observaciones", "").strip())
    db.session.add(row)
    threshold = get_int_setting("turnitin_umbral")
    notify(case.bachiller.user_id, "Resultado de similitud registrado",
           "El umbral aún no está configurado." if threshold is None else f"Resultado: {pct:.1f} %, umbral configurado: {threshold} %.",
           "warning" if threshold is None or pct > threshold else "info", case.id)
    audit("registro_similitud", "Similitud", None, f"Registro de similitud en {case.codigo}.",
          nuevo={"porcentaje": pct, "fecha": row.fecha_evaluacion, "umbral": threshold})
    db.session.commit()
    flash("Resultado externo de similitud registrado.", "success")
    return redirect(url_for("gestion.similarity_list"))


@bp.get("/configuracion")
@login_required
def configuration():
    if current_user.role != "admin":
        abort(403)
    settings = {x.clave: x for x in Configuracion.query.all()}
    jury = ParametroJurado.query.filter_by(clave="jurado_minimo").first()
    return render_template("admin/configuration.html", settings=settings, jury=jury)


@bp.post("/configuracion")
@login_required
def save_configuration():
    if current_user.role != "admin":
        abort(403)
    name = request.form.get("nombre_sistema", "").strip()
    threshold_text = request.form.get("turnitin_umbral", "").strip()
    jury_text = request.form.get("jurado_minimo", "").strip()
    if threshold_text and (not threshold_text.isdigit() or not 0 <= int(threshold_text) <= 100):
        flash("El umbral debe ser un entero entre 0 y 100, o quedar vacío.", "danger")
        return redirect(url_for("gestion.configuration"))
    if jury_text and (not jury_text.isdigit() or int(jury_text) < 1):
        flash("El mínimo de integrantes debe ser un entero positivo o quedar vacío.", "danger")
        return redirect(url_for("gestion.configuration"))
    for key, value, description in [
        ("nombre_sistema", name, "Nombre visible configurable."),
        ("turnitin_umbral", threshold_text, "Porcentaje máximo por confirmar con la Escuela."),
    ]:
        item = Configuracion.query.filter_by(clave=key).first()
        old = item.valor if item else None
        if not item:
            item = Configuracion(clave=key, descripcion=description)
            db.session.add(item)
        item.valor = value or None
        item.updated_by_id = current_user.id
        audit("cambio_configuracion", "Configuracion", key, f"Configuración {key} actualizada.", {"valor": old}, {"valor": value or None})
    jury = ParametroJurado.query.filter_by(clave="jurado_minimo").first()
    if not jury:
        jury = ParametroJurado(clave="jurado_minimo", descripcion="Parámetro configurable; confirmar composición con la Escuela.")
        db.session.add(jury)
    jury.minimo_integrantes = int(jury_text) if jury_text else None
    jury.updated_by_id = current_user.id
    db.session.commit()
    flash("Configuración guardada. Confirma los parámetros con la Escuela antes de tratarlos como oficiales.", "success")
    return redirect(url_for("gestion.configuration"))
