from datetime import date, datetime
from io import BytesIO

from flask import Blueprint, abort, make_response, render_template, request
from flask_login import current_user, login_required
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

from ..models import Asignacion, EtapaExpediente, Expediente, Revision, TEACHER_ROLES, User

bp = Blueprint("reportes", __name__)
ALLOWED = {"admin", "coordinador", "investigacion"}


def _query_cases():
    q = Expediente.query.filter_by(activo=True)
    start = request.args.get("desde")
    end = request.args.get("hasta")
    status = request.args.get("estado")
    term = request.args.get("q", "").strip()
    if start:
        try:
            q = q.filter(Expediente.fecha_inicio >= date.fromisoformat(start))
        except ValueError:
            abort(400, description="El filtro de fecha inicial no tiene un formato válido.")
    if end:
        try:
            q = q.filter(Expediente.fecha_inicio <= date.fromisoformat(end))
        except ValueError:
            abort(400, description="El filtro de fecha final no tiene un formato válido.")
    if status:
        q = q.filter(Expediente.estado == status)
    if term:
        q = q.filter(Expediente.codigo.ilike(f"%{term}%") | Expediente.titulo.ilike(f"%{term}%"))
    stage = request.args.get("etapa", type=int)
    if stage:
        q = q.join(Expediente.etapas).filter(EtapaExpediente.orden == stage)
    bachiller = request.args.get("bachiller", type=int)
    if bachiller:
        q = q.filter(Expediente.bachiller_id == bachiller)
    adviser = request.args.get("asesor", type=int)
    if adviser:
        q = q.join(Expediente.asignaciones).filter(Asignacion.docente_id == adviser, Asignacion.tipo == "asesor", Asignacion.vigente.is_(True))
    return q.distinct()


def _rows(report):
    cases = _query_cases().all()
    if report == "estado":
        data = {}
        for c in cases:
            data[c.estado] = data.get(c.estado, 0) + 1
        return [("Estado", "Cantidad")] + [(k, v) for k, v in sorted(data.items())]
    if report == "tiempos":
        data = {}
        for c in cases:
            for s in c.etapas:
                if s.fecha_inicio and s.fecha_cierre:
                    days = (s.fecha_cierre.date() - s.fecha_inicio).days
                    data.setdefault(s.nombre, []).append(days)
        return [("Etapa", "Expedientes cerrados", "Promedio de días")] + [(k, len(v), round(sum(v) / len(v), 1)) for k, v in sorted(data.items())]
    if report == "asesoria":
        result = []
        for teacher in User.query.filter(User.role.in_(TEACHER_ROLES), User.is_active.is_(True)).order_by(User.full_name):
            assignments = [a for c in cases for a in c.asignaciones if a.docente_id == teacher.id and a.tipo == "asesor" and a.vigente]
            result.append((teacher.full_name, len(assignments), sum(1 for a in assignments if a.expediente.estado == "En trámite")))
        return [("Docente", "Expedientes asignados", "En trámite")] + result
    if report == "observados":
        result = []
        for c in cases:
            obs = sorted((r for r in c.revisiones if r.estado in {"Observado", "Rechazado", "Subsanado"}),
                         key=lambda row: row.created_at)
            if obs:
                result.append((c.codigo, c.bachiller.user.full_name, c.titulo[:75], len(obs), obs[-1].estado))
        return [("Código", "Bachiller", "Proyecto", "Observaciones", "Estado reciente")] + result
    return [("Error", "Reporte no reconocido")]


@bp.get("/")
@login_required
def index():
    if current_user.role not in ALLOWED:
        abort(403)
    report = request.args.get("tipo", "estado")
    labels = {"estado": "Expedientes por estado", "tiempos": "Tiempo promedio por etapa", "asesoria": "Carga de asesoría", "observados": "Expedientes observados"}
    if report not in labels:
        report = "estado"
    rows = _rows(report)
    return render_template("reportes/index.html", report=report, report_name=labels[report], rows=rows,
                           stages=EtapaExpediente.query.with_entities(EtapaExpediente.orden, EtapaExpediente.nombre).distinct().all(),
                           students=User.query.filter_by(role="bachiller").all(), teachers=User.query.filter(User.role.in_(TEACHER_ROLES)).all())


@bp.get("/exportar/<formato>")
@login_required
def export(formato):
    if current_user.role not in ALLOWED:
        abort(403)
    if formato not in {"xlsx", "pdf"}:
        abort(404)
    report = request.args.get("tipo", "estado")
    rows = _rows(report)
    label = {"estado": "Expedientes por estado", "tiempos": "Tiempo promedio por etapa", "asesoria": "Carga de asesoría", "observados": "Expedientes observados"}.get(report, "Reporte SIGPTT")
    if formato == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Reporte"
        ws.append([label, f"Generado: {datetime.now():%d/%m/%Y %H:%M}"])
        for row in rows:
            ws.append([_excel_safe(value) for value in row])
        ws.freeze_panes = "A3"
        for cell in ws[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17365D")
        for col in ws.columns:
            letter = col[0].column_letter
            ws.column_dimensions[letter].width = min(max(max(len(str(c.value or "")) for c in col) + 2, 14), 45)
        output = BytesIO()
        wb.save(output)
        return _attachment(output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"reporte-{report}.xlsx")
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=28, leftMargin=28, topMargin=30, bottomMargin=28)
    styles = getSampleStyleSheet()
    data = [[str(c) for c in row] for row in rows]
    table = Table(data, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#C9D2DF")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    doc.build([Paragraph(label, styles["Title"]), Paragraph(f"Generado: {datetime.now():%d/%m/%Y %H:%M}", styles["Normal"]), Spacer(1, 12), table])
    return _attachment(output.getvalue(), "application/pdf", f"reporte-{report}.pdf")


def _attachment(data, mimetype, filename):
    response = make_response(data)
    response.headers["Content-Type"] = mimetype
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _excel_safe(value):
    """Keep untrusted text from being interpreted as a spreadsheet formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
