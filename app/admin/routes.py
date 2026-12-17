import secrets

from email_validator import EmailNotValidError, validate_email
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Bachiller, Docente, User, ROLES, TEACHER_ROLES, LEGACY_TEACHER_ROLE
from ..services import audit

bp = Blueprint("admin", __name__)


def _admin_only():
    if current_user.role != "admin":
        abort(403)


def _normalized_email(value):
    try:
        return validate_email(value, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return ""


@bp.get("/usuarios")
@login_required
def users():
    _admin_only()
    rows = User.query.order_by(User.role, User.full_name).all()
    return render_template("admin/users.html", rows=rows, roles=ROLES)


@bp.route("/usuarios/nuevo", methods=["GET", "POST"])
@login_required
def create_user():
    _admin_only()
    if request.method == "POST":
        name = request.form.get("nombre", "").strip()
        email = _normalized_email(request.form.get("email", "").strip())
        role = request.form.get("rol", "")
        password = request.form.get("password", "")
        if not name or len(name) > 160 or not email or role not in ROLES or len(password) < 12:
            flash("Completa los datos y usa un correo válido y una contraseña de al menos 12 caracteres.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("Ese correo ya está registrado.", "danger")
        else:
            user = User(full_name=name, email=email, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            if role == "bachiller":
                code = request.form.get("codigo", "").strip()
                dni = request.form.get("dni", "").strip()
                if not code or not re_digits(dni):
                    db.session.rollback()
                    flash("Para bachiller, ingresa un código y un DNI de 8 dígitos (pueden ser de prueba).", "danger")
                    return render_template("admin/user_form.html", roles=ROLES)
                db.session.add(Bachiller(user_id=user.id, codigo=code, dni=dni,
                                         telefono=request.form.get("telefono", "").strip()))
            if role in TEACHER_ROLES:
                db.session.add(Docente(user_id=user.id,
                                       especialidad=request.form.get("especialidad", "Por confirmar").strip(),
                                       linea_investigacion=request.form.get("linea", "Por confirmar").strip()))
            audit("crear_usuario", "Usuario", user.id, f"Usuario {email} creado con rol {role}.")
            db.session.commit()
            flash("Usuario creado.", "success")
            return redirect(url_for("admin.users"))
    return render_template("admin/user_form.html", roles=ROLES)


@bp.route("/usuarios/<int:user_id>/editar", methods=["GET", "POST"])
@login_required
def edit_user(user_id):
    _admin_only()
    user = db.get_or_404(User, user_id)
    roles = ROLES.copy()
    if user.role == LEGACY_TEACHER_ROLE:
        roles[LEGACY_TEACHER_ROLE] = "Docente genérico (cuenta heredada)"
    if request.method == "POST":
        name = request.form.get("nombre", "").strip()
        email = _normalized_email(request.form.get("email", "").strip())
        role = request.form.get("rol", "")
        duplicate = User.query.filter(User.email == email, User.id != user.id).first()
        if not name or len(name) > 160 or not email or role not in roles or duplicate:
            flash("Revisa nombre, correo y rol; el correo debe ser único.", "danger")
            return render_template("admin/user_edit.html", user=user, roles=roles)
        old = {"nombre": user.full_name, "email": user.email, "rol": user.role}
        user.full_name, user.email, user.role = name, email, role
        if role == "bachiller" and not user.bachiller:
            code, dni = request.form.get("codigo", "").strip(), request.form.get("dni", "").strip()
            if not code or not re_digits(dni):
                db.session.rollback()
                flash("Ingresa código y DNI ficticio de ocho dígitos para el perfil de bachiller.", "danger")
                return render_template("admin/user_edit.html", user=user, roles=roles)
            db.session.add(Bachiller(user_id=user.id, codigo=code, dni=dni))
        if role in TEACHER_ROLES and not user.docente:
            db.session.add(Docente(user_id=user.id,
                                   especialidad=request.form.get("especialidad", "Por confirmar").strip() or "Por confirmar",
                                   linea_investigacion=request.form.get("linea", "Por confirmar").strip() or "Por confirmar"))
        password = request.form.get("password", "")
        if password:
            if len(password) < 12:
                db.session.rollback()
                flash("La nueva contraseña debe tener al menos 12 caracteres.", "danger")
                return render_template("admin/user_edit.html", user=user, roles=ROLES)
            user.set_password(password)
            user.session_token = secrets.token_urlsafe(32)
        elif old["email"] != user.email or old["rol"] != user.role:
            user.session_token = secrets.token_urlsafe(32)
        audit("editar_usuario", "Usuario", user.id, f"Datos de {user.email} actualizados.", old,
              {"nombre": user.full_name, "email": user.email, "rol": user.role})
        db.session.commit()
        flash("Usuario actualizado.", "success")
        return redirect(url_for("admin.users"))
    return render_template("admin/user_edit.html", user=user, roles=roles)


@bp.post("/usuarios/<int:user_id>/estado")
@login_required
def toggle_user(user_id):
    _admin_only()
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("No puedes desactivar tu propia cuenta.", "warning")
    else:
        old = user.is_active
        user.is_active = not user.is_active
        user.session_token = secrets.token_urlsafe(32)
        audit("estado_usuario", "Usuario", user.id, f"Estado de {user.email} cambiado.", {"activo": old}, {"activo": user.is_active})
        db.session.commit()
        flash("Estado de cuenta actualizado.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/auditoria")
@login_required
def audit_log():
    _admin_only()
    from ..models import Auditoria
    rows = Auditoria.query.order_by(Auditoria.created_at.desc()).limit(500).all()
    return render_template("admin/audit.html", rows=rows)


def re_digits(value):
    return value.isdigit() and len(value) == 8
