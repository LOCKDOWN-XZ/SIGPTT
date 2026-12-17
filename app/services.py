import json
from datetime import date, timedelta

from flask import request, has_request_context
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import (
    Asignacion, Auditoria, Configuracion, Documento, EtapaExpediente,
    Expediente, Notificacion, ParametroJurado, Revision, Similitud, STAGE_NAMES, TEACHER_ROLES, utcnow,
)


def audit(accion, entidad, entidad_id=None, descripcion="", anterior=None, nuevo=None):
    if has_request_context():
        from flask_login import current_user
        user_id = current_user.id if getattr(current_user, "is_authenticated", False) else None
        # Do not trust X-Forwarded-For unless a trusted proxy is configured.
        ip = request.remote_addr
    else:
        user_id, ip = None, None
    entry = Auditoria(
        usuario_id=user_id, accion=accion, entidad=entidad,
        entidad_id=str(entidad_id) if entidad_id is not None else None,
        descripcion=descripcion or accion,
        anterior_json=json.dumps(anterior, ensure_ascii=False, default=str) if anterior is not None else None,
        nuevo_json=json.dumps(nuevo, ensure_ascii=False, default=str) if nuevo is not None else None,
        ip=ip,
    )
    db.session.add(entry)
    return entry


def notify(user_id, title, message, tipo="info", expediente_id=None, dedupe_key=None):
    if dedupe_key and Notificacion.query.filter_by(dedupe_key=dedupe_key).first():
        return None
    row = Notificacion(
        usuario_id=user_id, titulo=title, mensaje=message, tipo=tipo,
        expediente_id=expediente_id, dedupe_key=dedupe_key,
    )
    db.session.add(row)
    return row


def get_setting(key, default=None):
    item = Configuracion.query.filter_by(clave=key).first()
    return item.valor if item else default


def get_int_setting(key):
    value = get_setting(key)
    try:
        return int(value) if value not in (None, "") else None
    except (ValueError, TypeError):
        return None


def can_view_case(user, case):
    if not user or not user.is_authenticated or not case or not case.activo:
        return False
    if user.role in {"admin", "coordinador", "investigacion"}:
        return True
    if user.role == "bachiller":
        return case.bachiller.user_id == user.id
    if user.role in TEACHER_ROLES:
        return any(a.docente_id == user.id and a.vigente for a in case.asignaciones)
    return False


def can_review_case(user, case):
    if not can_view_case(user, case):
        return False
    if user.role in {"admin", "coordinador", "investigacion"}:
        return True
    if user.role not in TEACHER_ROLES:
        return False
    return any(
        a.docente_id == user.id and a.vigente and a.tipo in {"asesor", "jurado"}
        and (user.role == "docente" or
             (user.role == "docente_asesor" and a.tipo == "asesor") or
             (user.role == "docente_jurado" and a.tipo == "jurado"))
        for a in case.asignaciones
    )


def init_stages(case):
    if case.etapas:
        return
    today = date.today()
    for order, name in enumerate(STAGE_NAMES, start=1):
        db.session.add(EtapaExpediente(
            expediente=case, orden=order, nombre=name,
            estado="Pendiente" if order > 1 else "En revisión",
            fecha_inicio=today if order == 1 else None,
        ))


def required_types(order):
    return {
        1: {"Título e instrumentos"},
        2: {"Plan de tesis"},
        4: {"Borrador de tesis"},
        5: {"Informe de similitud"},
        6: {"Versión final"},
    }.get(order, set())


def stage_blockers(case, stage):
    blockers = []
    present = {
        d.tipo for d in case.documentos
        if d.etapa_id == stage.id and d.estado_revision == "Aprobado"
    }
    missing = required_types(stage.orden) - present
    if missing:
        blockers.append("Falta aprobación documental: " + ", ".join(sorted(missing)))
    if stage.orden == 3 and not any(a.tipo == "asesor" and a.vigente for a in case.asignaciones):
        blockers.append("Debe designarse un asesor.")
    if stage.orden == 5:
        threshold = get_int_setting("turnitin_umbral")
        if threshold is None:
            blockers.append("El umbral institucional de similitud no está configurado.")
        elif not any(0 <= s.porcentaje <= threshold for s in case.similitudes):
            blockers.append(f"No existe una evaluación de similitud aprobable (umbral configurado: {threshold} %).")
    if stage.orden == 7:
        config = ParametroJurado.query.filter_by(clave="jurado_minimo").first()
        if not config or not config.minimo_integrantes:
            blockers.append("La composición mínima del jurado está pendiente de confirmación y configuración.")
        else:
            active_count = len({a.docente_id for a in case.asignaciones if a.tipo == "jurado" and a.vigente})
            if active_count < config.minimo_integrantes:
                blockers.append(f"El jurado requiere {config.minimo_integrantes} integrantes según la configuración vigente.")
    if Revision.query.filter(Revision.etapa_id == stage.id,
                             Revision.estado.in_(["Observado", "Rechazado"])).first():
        latest = Revision.query.filter_by(etapa_id=stage.id).order_by(Revision.created_at.desc()).first()
        if latest and latest.estado in {"Observado", "Rechazado"}:
            blockers.append("Hay una observación pendiente de subsanación.")
    return blockers


def approve_stage(case, stage, actor):
    if stage.estado == "Aprobado":
        return False, "La etapa ya está aprobada."
    previous = case.etapas[stage.orden - 2] if stage.orden > 1 else None
    if previous and previous.estado != "Aprobado":
        return False, "No se puede avanzar mientras la etapa anterior no esté aprobada."
    blockers = stage_blockers(case, stage)
    if blockers:
        return False, " ".join(blockers)
    old = stage.estado
    stage.estado = "Aprobado"
    stage.fecha_aprobacion = utcnow()
    stage.fecha_cierre = utcnow()
    case.estado = "Aprobado" if stage.orden == 7 else "En trámite"
    if stage.orden < 7:
        next_stage = case.etapas[stage.orden]
        next_stage.estado = "En revisión"
        next_stage.fecha_inicio = date.today()
    audit("aprobacion_etapa", "EtapaExpediente", stage.id,
          f"Etapa {stage.nombre} aprobada en {case.codigo}.",
          anterior={"estado": old}, nuevo={"estado": "Aprobado"})
    notify(case.bachiller.user_id, "Etapa aprobada", f"La etapa {stage.nombre} fue aprobada.", "success", case.id)
    return True, "Etapa aprobada."


def check_deadlines(today=None):
    today = today or date.today()
    upcoming = 0
    overdue = 0
    stages = EtapaExpediente.query.filter(
        EtapaExpediente.estado != "Aprobado",
        EtapaExpediente.fecha_vencimiento.isnot(None),
        EtapaExpediente.fecha_vencimiento <= today + timedelta(days=3),
    ).all()
    for stage in stages:
        case = stage.expediente
        if not case or not case.activo:
            continue
        is_overdue = stage.fecha_vencimiento < today
        key = f"deadline:{stage.id}:{'late' if is_overdue else 'soon'}"
        if is_overdue:
            overdue += 1
            title, kind = "Plazo vencido", "danger"
            message = f"La etapa {stage.nombre} del expediente {case.codigo} venció el {stage.fecha_vencimiento:%d/%m/%Y}."
        else:
            upcoming += 1
            title, kind = "Próximo vencimiento", "warning"
            message = f"La etapa {stage.nombre} del expediente {case.codigo} vence el {stage.fecha_vencimiento:%d/%m/%Y}."
        notify(case.bachiller.user_id, title, message, kind, case.id, key)
        if case.responsable_id:
            notify(case.responsable_id, title, message, kind, case.id, key + f":responsable:{case.responsable_id}")
    db.session.commit()
    return {"próximos": upcoming, "vencidos": overdue}


def safe_commit():
    try:
        db.session.commit()
        return True
    except IntegrityError:
        db.session.rollback()
        raise
