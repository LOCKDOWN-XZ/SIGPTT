from datetime import date, datetime

from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import extract, func

from ..extensions import db
from ..models import Asignacion, Documento, EtapaExpediente, Expediente, Notificacion, Revision, TEACHER_ROLES, User

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    return render_template("main/landing.html")


@bp.get("/dashboard")
@login_required
def dashboard():
    cases_q = Expediente.query.filter_by(activo=True)
    if current_user.role == "bachiller":
        cases_q = cases_q.join(Expediente.bachiller).filter_by(user_id=current_user.id)
    elif current_user.role in TEACHER_ROLES:
        ids = [a.expediente_id for a in Asignacion.query.filter_by(docente_id=current_user.id, vigente=True)]
        cases_q = cases_q.filter(Expediente.id.in_(ids))
    cases = cases_q.order_by(Expediente.updated_at.desc()).limit(10).all()
    counts = {
        "total": cases_q.count(),
        "tramite": cases_q.filter(Expediente.estado == "En trámite").count(),
        "aprobado": cases_q.filter(Expediente.estado == "Aprobado").count(),
        "observado": cases_q.join(EtapaExpediente).filter(EtapaExpediente.estado == "Observado").distinct().count(),
        "bachilleres": User.query.filter_by(role="bachiller", is_active=True).count() if current_user.role in {"admin", "coordinador", "investigacion"} else None,
        "docentes": User.query.filter(User.role.in_(TEACHER_ROLES), User.is_active.is_(True)).count() if current_user.role in {"admin", "coordinador", "investigacion"} else None,
        "revisiones": Revision.query.filter_by(revisor_id=current_user.id, estado="En revisión").count() if current_user.role in TEACHER_ROLES else Revision.query.filter_by(estado="En revisión").count(),
        "documentos": Documento.query.join(Expediente).filter(Expediente.id.in_([c.id for c in cases])).count(),
    }
    chart_data = dashboard_analytics(cases_q) if current_user.role in {"admin", "coordinador", "investigacion"} else None
    notifications = Notificacion.query.filter_by(usuario_id=current_user.id).order_by(Notificacion.created_at.desc()).limit(5).all()
    return render_template("main/dashboard.html", cases=cases, counts=counts, chart_data=chart_data, notifications=notifications)


def dashboard_analytics(query):
    case_ids = [row[0] for row in query.with_entities(Expediente.id).order_by(None).distinct().all()]
    month_keys = []
    current = date.today()
    for offset in range(11, -1, -1):
        month_index = current.year * 12 + current.month - 1 - offset
        year, month = divmod(month_index, 12)
        month_keys.append(f"{year:04d}-{month + 1:02d}")
    if not case_ids:
        return {key: {"labels": [], "values": []} for key in ("states", "stages", "monthly", "duration", "advisers", "evolution")} | {
            "monthly": {"labels": month_keys, "values": [0] * 12},
            "evolution": {"labels": month_keys, "approved": [0] * 12, "observed": [0] * 12},
        }

    status_rows = (Expediente.query.with_entities(Expediente.estado, func.count(Expediente.id))
                   .filter(Expediente.id.in_(case_ids)).group_by(Expediente.estado).all())
    stage_rows = (EtapaExpediente.query.with_entities(EtapaExpediente.nombre, func.count(EtapaExpediente.id))
                  .filter(EtapaExpediente.expediente_id.in_(case_ids),
                          EtapaExpediente.estado.in_(["En revisión", "Observado", "En subsanación"]))
                  .group_by(EtapaExpediente.nombre).all())

    def monthly_counts(column, conditions=()):
        year_expr, month_expr = extract("year", column), extract("month", column)
        rows = (db.session.query(year_expr, month_expr, func.count())
                .filter(*conditions, column.isnot(None))
                .group_by(year_expr, month_expr).all())
        return {f"{int(year):04d}-{int(month):02d}": int(count) for year, month, count in rows}

    registered = monthly_counts(Expediente.fecha_inicio,
                                (Expediente.id.in_(case_ids),
                                 Expediente.fecha_inicio >= date.fromisoformat(month_keys[0] + "-01")))
    durations = {}
    for stage in EtapaExpediente.query.filter(
            EtapaExpediente.expediente_id.in_(case_ids),
            EtapaExpediente.fecha_inicio.isnot(None),
            EtapaExpediente.fecha_cierre.isnot(None)).all():
        end_date = stage.fecha_cierre.date() if isinstance(stage.fecha_cierre, datetime) else stage.fecha_cierre
        days = max((end_date - stage.fecha_inicio).days, 0)
        durations.setdefault(stage.nombre, []).append(days)

    adviser_rows = (db.session.query(User.full_name, func.count(Asignacion.id))
                    .join(Asignacion, Asignacion.docente_id == User.id)
                    .filter(User.role.in_(TEACHER_ROLES), User.is_active.is_(True),
                            Asignacion.tipo == "asesor", Asignacion.vigente.is_(True),
                            Asignacion.expediente_id.in_(case_ids))
                    .group_by(User.id, User.full_name).order_by(User.full_name).all())

    cutoff = datetime.combine(date.fromisoformat(month_keys[0] + "-01"), datetime.min.time())
    approved = monthly_counts(EtapaExpediente.fecha_aprobacion,
                              (EtapaExpediente.expediente_id.in_(case_ids),
                               EtapaExpediente.orden == 7,
                               EtapaExpediente.fecha_aprobacion >= cutoff))
    observed = monthly_counts(Revision.created_at,
                              (Revision.expediente_id.in_(case_ids),
                               Revision.estado == "Observado",
                               Revision.created_at >= cutoff))
    return {
        "states": {"labels": [r[0] for r in status_rows], "values": [int(r[1]) for r in status_rows]},
        "stages": {"labels": [r[0] for r in stage_rows], "values": [int(r[1]) for r in stage_rows]},
        "monthly": {"labels": month_keys, "values": [registered.get(k, 0) for k in month_keys]},
        "duration": {"labels": list(durations), "values": [round(sum(v) / len(v), 1) for v in durations.values()]},
        "advisers": {"labels": [r[0] for r in adviser_rows], "values": [int(r[1]) for r in adviser_rows]},
        "evolution": {"labels": month_keys,
                      "approved": [approved.get(k, 0) for k in month_keys],
                      "observed": [observed.get(k, 0) for k in month_keys]},
    }


@bp.get("/notificaciones")
@login_required
def notifications():
    items = Notificacion.query.filter_by(usuario_id=current_user.id).order_by(Notificacion.created_at.desc()).all()
    return render_template("main/notifications.html", items=items)


@bp.post("/notificaciones/<int:notification_id>/leida")
@login_required
def mark_notification(notification_id):
    item = Notificacion.query.filter_by(id=notification_id, usuario_id=current_user.id).first_or_404()
    item.leida = True
    from ..extensions import db
    db.session.commit()
    return "", 204
