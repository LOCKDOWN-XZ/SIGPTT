from urllib.parse import urlparse
import os
import secrets
import smtplib
from email.message import EmailMessage
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User, utcnow
from ..services import audit

bp = Blueprint("auth", __name__)


def _serializer():
    from flask import current_app
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="sigptt-password-reset-v1")


def _send_reset(email, token):
    from flask import current_app
    host, sender = os.environ.get("SMTP_HOST"), os.environ.get("SMTP_FROM")
    if not host or not sender:
        current_app.logger.info("Recuperación solicitada sin SMTP configurado.")
        return False
    message = EmailMessage()
    message["Subject"] = "Restablece tu contraseña SIGPTT"
    message["From"], message["To"] = sender, email
    base = os.environ.get("PUBLIC_BASE_URL") or f"http://127.0.0.1:{os.environ.get('PORT', '5001')}"
    message.set_content(f"Abre este enlace antes de 30 minutos: {base}/restablecer/{token}\nSi no solicitaste el cambio, ignora este correo.")
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=10) as smtp:
        smtp.starttls()
        if os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD"):
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)
    return True


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and user.is_active and user.check_password(password):
            session.clear()
            login_user(user, remember=False, fresh=True)
            session["auth_version"] = user.session_token
            user.last_login_at = utcnow()
            audit("inicio_sesion", "Usuario", user.id, "Inicio de sesión correcto.")
            db.session.commit()
            next_url = request.args.get("next", "")
            parsed_next = urlparse(next_url)
            if (next_url.startswith("/") and not next_url.startswith("//") and "\\" not in next_url
                    and not parsed_next.scheme and not parsed_next.netloc):
                return redirect(next_url)
            return redirect(url_for("main.dashboard"))
        flash("Correo o contraseña incorrectos, o cuenta desactivada.", "danger")
    return render_template("auth/login.html")


@bp.post("/logout")
@login_required
def logout():
    audit("cierre_sesion", "Usuario", current_user.id, "Cierre de sesión.")
    db.session.commit()
    logout_user()
    flash("Sesión cerrada.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/recuperar", methods=["GET", "POST"])
def reset_request():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email, is_active=True).first()
        if user:
            try:
                token = _serializer().dumps({"email": user.email, "session_token": user.session_token})
                _send_reset(user.email, token)
            except (OSError, smtplib.SMTPException):
                from flask import current_app
                current_app.logger.exception("No se pudo enviar el correo de recuperación.")
        flash("Si la cuenta está activa y el correo está configurado, recibirás instrucciones para restablecer la contraseña.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_request.html")


@bp.route("/restablecer/<token>", methods=["GET", "POST"])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    try:
        payload = _serializer().loads(token, max_age=1800)
    except (BadSignature, SignatureExpired):
        flash("El enlace no es válido o expiró. Solicita uno nuevo.", "danger")
        return redirect(url_for("auth.reset_request"))
    user = None
    if isinstance(payload, dict) and payload.get("email") and payload.get("session_token"):
        user = User.query.filter_by(email=payload["email"], is_active=True).first()
        if user and not secrets.compare_digest(user.session_token, payload["session_token"]):
            user = None
    if not user:
        flash("El enlace no es válido o expiró.", "danger")
        return redirect(url_for("auth.reset_request"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 12:
            flash("La contraseña debe tener al menos 12 caracteres.", "danger")
        else:
            user.set_password(password)
            user.session_token = secrets.token_urlsafe(32)
            audit("restablecer_contrasena", "Usuario", user.id, "Contraseña restablecida mediante enlace firmado.")
            db.session.commit()
            flash("Contraseña actualizada. Ya puedes iniciar sesión.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html")


@bp.route("/perfil/contrasena", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirmation = request.form.get("confirm_password", "")
        if not current_user.check_password(current_password):
            flash("La contraseña actual no es correcta.", "danger")
        elif len(new_password) < 12:
            flash("La nueva contraseña debe tener al menos 12 caracteres.", "danger")
        elif new_password != confirmation:
            flash("La confirmación no coincide con la nueva contraseña.", "danger")
        else:
            user = db.get_or_404(User, current_user.id)
            user.set_password(new_password)
            user.session_token = secrets.token_urlsafe(32)
            audit("cambio_contrasena", "Usuario", user.id, "Contraseña cambiada desde la sesión.")
            db.session.commit()
            session.clear()
            logout_user()
            flash("Contraseña actualizada. Inicia sesión de nuevo.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/change_password.html")
