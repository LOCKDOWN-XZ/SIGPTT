from datetime import datetime, timezone
import secrets

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

ROLES = {
    "admin": "Administrador",
    "coordinador": "Coordinador de escuela",
    "investigacion": "Responsable de investigación",
    "docente_asesor": "Docente asesor",
    "docente_jurado": "Docente jurado",
    "bachiller": "Bachiller",
}
LEGACY_TEACHER_ROLE = "docente"
TEACHER_ROLES = (LEGACY_TEACHER_ROLE, "docente_asesor", "docente_jurado")


def utcnow():
    """UTC timestamp stored as naive DATETIME for MySQL/MariaDB portability."""
    return datetime.now(timezone.utc).replace(tzinfo=None)

STAGE_NAMES = [
    "Título e instrumentos",
    "Plan de tesis",
    "Asesor designado",
    "Borrador",
    "Similitud Turnitin",
    "Versión final",
    "Jurado conformado",
]


class User(UserMixin, db.Model):
    __tablename__ = "usuarios"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(160), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    role = db.Column(db.String(24), nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    last_login_at = db.Column(db.DateTime)
    session_token = db.Column(db.String(64), default=lambda: secrets.token_urlsafe(32), nullable=False)
    bachiller = db.relationship("Bachiller", back_populates="user", uselist=False)
    docente = db.relationship("Docente", back_populates="user", uselist=False)

    @property
    def role_label(self):
        return ROLES.get(self.role, "Docente (rol heredado)" if self.role == LEGACY_TEACHER_ROLE else self.role)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Bachiller(db.Model):
    __tablename__ = "bachilleres"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), unique=True, nullable=False)
    codigo = db.Column(db.String(32), unique=True, nullable=False)
    dni = db.Column(db.String(16), unique=True, nullable=False)
    telefono = db.Column(db.String(32))
    escuela = db.Column(db.String(120), default="Psicología", nullable=False)
    estado = db.Column(db.String(24), default="Activo", nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    user = db.relationship("User", back_populates="bachiller")


class Docente(db.Model):
    __tablename__ = "docentes"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), unique=True, nullable=False)
    especialidad = db.Column(db.String(120), default="Por confirmar", nullable=False)
    linea_investigacion = db.Column(db.String(160), default="Por confirmar", nullable=False)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    user = db.relationship("User", back_populates="docente")


class Expediente(db.Model):
    __tablename__ = "expedientes"
    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(32), unique=True, nullable=False, index=True)
    bachiller_id = db.Column(db.Integer, db.ForeignKey("bachilleres.id"), nullable=False, index=True)
    titulo = db.Column(db.String(300), nullable=False)
    linea_investigacion = db.Column(db.String(180), nullable=False)
    estado = db.Column(db.String(32), default="En trámite", nullable=False, index=True)
    responsable_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    fecha_inicio = db.Column(db.Date, default=lambda: utcnow().date(), nullable=False)
    fecha_limite = db.Column(db.Date)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    bachiller = db.relationship("Bachiller", backref=db.backref("expedientes", lazy=True))
    responsable = db.relationship("User", foreign_keys=[responsable_id])
    etapas = db.relationship("EtapaExpediente", back_populates="expediente", cascade="all, delete-orphan", order_by="EtapaExpediente.orden")
    documentos = db.relationship("Documento", back_populates="expediente", cascade="all, delete-orphan")
    asignaciones = db.relationship("Asignacion", back_populates="expediente", cascade="all, delete-orphan")

    @property
    def etapa_actual(self):
        return next((e for e in self.etapas if e.estado != "Aprobado"), self.etapas[-1] if self.etapas else None)

    @property
    def avance(self):
        return round(100 * sum(e.estado == "Aprobado" for e in self.etapas) / max(len(self.etapas), 1))


class EtapaExpediente(db.Model):
    __tablename__ = "etapas_expediente"
    __table_args__ = (db.UniqueConstraint("expediente_id", "orden", name="uq_etapa_expediente_orden"),)
    id = db.Column(db.Integer, primary_key=True)
    expediente_id = db.Column(db.Integer, db.ForeignKey("expedientes.id"), nullable=False, index=True)
    orden = db.Column(db.Integer, nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    estado = db.Column(db.String(32), default="Pendiente", nullable=False, index=True)
    responsable_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    fecha_inicio = db.Column(db.Date)
    fecha_vencimiento = db.Column(db.Date)
    fecha_aprobacion = db.Column(db.DateTime)
    fecha_cierre = db.Column(db.DateTime)
    expediente = db.relationship("Expediente", back_populates="etapas")
    responsable = db.relationship("User")


class Documento(db.Model):
    __tablename__ = "documentos"
    id = db.Column(db.Integer, primary_key=True)
    expediente_id = db.Column(db.Integer, db.ForeignKey("expedientes.id"), nullable=False, index=True)
    etapa_id = db.Column(db.Integer, db.ForeignKey("etapas_expediente.id"))
    tipo = db.Column(db.String(80), nullable=False)
    nombre_original = db.Column(db.String(255), nullable=False)
    nombre_guardado = db.Column(db.String(100), nullable=False, unique=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    subido_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    estado_revision = db.Column(db.String(32), default="Pendiente", nullable=False)
    comentario = db.Column(db.Text)
    content_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    expediente = db.relationship("Expediente", back_populates="documentos")
    etapa = db.relationship("EtapaExpediente")
    subido_por = db.relationship("User")


class Revision(db.Model):
    __tablename__ = "revisiones"
    id = db.Column(db.Integer, primary_key=True)
    expediente_id = db.Column(db.Integer, db.ForeignKey("expedientes.id"), nullable=False, index=True)
    etapa_id = db.Column(db.Integer, db.ForeignKey("etapas_expediente.id"), nullable=False)
    documento_id = db.Column(db.Integer, db.ForeignKey("documentos.id"))
    revisor_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    estado = db.Column(db.String(32), nullable=False)
    observacion = db.Column(db.Text)
    correccion_solicitada = db.Column(db.Text)
    fecha_limite = db.Column(db.Date)
    respuesta_bachiller = db.Column(db.Text)
    fecha_respuesta = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    expediente = db.relationship("Expediente", backref="revisiones")
    etapa = db.relationship("EtapaExpediente")
    documento = db.relationship("Documento")
    revisor = db.relationship("User")


class Asignacion(db.Model):
    __tablename__ = "asignaciones_docentes"
    id = db.Column(db.Integer, primary_key=True)
    expediente_id = db.Column(db.Integer, db.ForeignKey("expedientes.id"), nullable=False, index=True)
    docente_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, index=True)
    tipo = db.Column(db.String(24), nullable=False)  # asesor o jurado
    cargo = db.Column(db.String(80))
    justificacion = db.Column(db.Text)
    asignado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    fecha_asignacion = db.Column(db.DateTime, default=utcnow, nullable=False)
    vigente = db.Column(db.Boolean, default=True, nullable=False)
    expediente = db.relationship("Expediente", back_populates="asignaciones")
    docente = db.relationship("User", foreign_keys=[docente_id])
    asignado_por = db.relationship("User", foreign_keys=[asignado_por_id])


class Similitud(db.Model):
    __tablename__ = "registros_similitud"
    id = db.Column(db.Integer, primary_key=True)
    expediente_id = db.Column(db.Integer, db.ForeignKey("expedientes.id"), nullable=False, index=True)
    documento_id = db.Column(db.Integer, db.ForeignKey("documentos.id"))
    porcentaje = db.Column(db.Float, nullable=False)
    evaluado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    fecha_evaluacion = db.Column(db.Date, nullable=False)
    observaciones = db.Column(db.Text)
    evidencia_documento_id = db.Column(db.Integer, db.ForeignKey("documentos.id"))
    expediente = db.relationship("Expediente", backref="similitudes")
    documento = db.relationship("Documento", foreign_keys=[documento_id])
    evidencia_documento = db.relationship("Documento", foreign_keys=[evidencia_documento_id])
    evaluado_por = db.relationship("User")


class Notificacion(db.Model):
    __tablename__ = "notificaciones"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, index=True)
    expediente_id = db.Column(db.Integer, db.ForeignKey("expedientes.id"))
    titulo = db.Column(db.String(140), nullable=False)
    mensaje = db.Column(db.String(500), nullable=False)
    tipo = db.Column(db.String(32), nullable=False, index=True)
    dedupe_key = db.Column(db.String(180), unique=True)
    leida = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    usuario = db.relationship("User")
    expediente = db.relationship("Expediente")


class Auditoria(db.Model):
    __tablename__ = "auditoria"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    accion = db.Column(db.String(80), nullable=False, index=True)
    entidad = db.Column(db.String(80), nullable=False)
    entidad_id = db.Column(db.String(80))
    descripcion = db.Column(db.Text, nullable=False)
    anterior_json = db.Column(db.Text)
    nuevo_json = db.Column(db.Text)
    ip = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    usuario = db.relationship("User")


class Configuracion(db.Model):
    __tablename__ = "configuracion_sistema"
    id = db.Column(db.Integer, primary_key=True)
    clave = db.Column(db.String(80), unique=True, nullable=False)
    valor = db.Column(db.String(300))
    descripcion = db.Column(db.String(300))
    updated_by_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    updated_by = db.relationship("User")


class ParametroJurado(db.Model):
    __tablename__ = "parametros_jurado"
    id = db.Column(db.Integer, primary_key=True)
    clave = db.Column(db.String(80), unique=True, nullable=False)
    minimo_integrantes = db.Column(db.Integer)
    descripcion = db.Column(db.String(300))
    updated_by_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
