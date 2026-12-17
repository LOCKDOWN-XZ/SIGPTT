-- SIGPTT schema for MySQL/MariaDB (XAMPP). Generated from SQLAlchemy models.
SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS gestion_tesis_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE gestion_tesis_db;
SET FOREIGN_KEY_CHECKS=0;
CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS usuarios (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	full_name VARCHAR(160) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	`role` VARCHAR(24) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_login_at DATETIME, 
	session_token VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_usuarios_email ON usuarios (email);
CREATE INDEX ix_usuarios_role ON usuarios (`role`);

CREATE TABLE IF NOT EXISTS auditoria (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	usuario_id INTEGER, 
	accion VARCHAR(80) NOT NULL, 
	entidad VARCHAR(80) NOT NULL, 
	entidad_id VARCHAR(80), 
	descripcion TEXT NOT NULL, 
	anterior_json TEXT, 
	nuevo_json TEXT, 
	ip VARCHAR(64), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_auditoria_accion ON auditoria (accion);
CREATE INDEX ix_auditoria_created_at ON auditoria (created_at);

CREATE TABLE IF NOT EXISTS bachilleres (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	codigo VARCHAR(32) NOT NULL, 
	dni VARCHAR(16) NOT NULL, 
	telefono VARCHAR(32), 
	escuela VARCHAR(120) NOT NULL, 
	estado VARCHAR(24) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES usuarios (id), 
	UNIQUE (codigo), 
	UNIQUE (dni)
);

CREATE TABLE IF NOT EXISTS configuracion_sistema (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	clave VARCHAR(80) NOT NULL, 
	valor VARCHAR(300), 
	descripcion VARCHAR(300), 
	updated_by_id INTEGER, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (clave), 
	FOREIGN KEY(updated_by_id) REFERENCES usuarios (id)
);

CREATE TABLE IF NOT EXISTS docentes (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	especialidad VARCHAR(120) NOT NULL, 
	linea_investigacion VARCHAR(160) NOT NULL, 
	activo BOOL NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES usuarios (id)
);

CREATE TABLE IF NOT EXISTS parametros_jurado (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	clave VARCHAR(80) NOT NULL, 
	minimo_integrantes INTEGER, 
	descripcion VARCHAR(300), 
	updated_by_id INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (clave), 
	FOREIGN KEY(updated_by_id) REFERENCES usuarios (id)
);

CREATE TABLE IF NOT EXISTS expedientes (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	codigo VARCHAR(32) NOT NULL, 
	bachiller_id INTEGER NOT NULL, 
	titulo VARCHAR(300) NOT NULL, 
	linea_investigacion VARCHAR(180) NOT NULL, 
	estado VARCHAR(32) NOT NULL, 
	responsable_id INTEGER, 
	fecha_inicio DATE NOT NULL, 
	fecha_limite DATE, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	activo BOOL NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(bachiller_id) REFERENCES bachilleres (id), 
	FOREIGN KEY(responsable_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_expedientes_bachiller_id ON expedientes (bachiller_id);
CREATE UNIQUE INDEX ix_expedientes_codigo ON expedientes (codigo);
CREATE INDEX ix_expedientes_estado ON expedientes (estado);

CREATE TABLE IF NOT EXISTS asignaciones_docentes (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	expediente_id INTEGER NOT NULL, 
	docente_id INTEGER NOT NULL, 
	tipo VARCHAR(24) NOT NULL, 
	cargo VARCHAR(80), 
	justificacion TEXT, 
	asignado_por_id INTEGER NOT NULL, 
	fecha_asignacion DATETIME NOT NULL, 
	vigente BOOL NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(expediente_id) REFERENCES expedientes (id), 
	FOREIGN KEY(docente_id) REFERENCES usuarios (id), 
	FOREIGN KEY(asignado_por_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_asignaciones_docentes_docente_id ON asignaciones_docentes (docente_id);
CREATE INDEX ix_asignaciones_docentes_expediente_id ON asignaciones_docentes (expediente_id);

CREATE TABLE IF NOT EXISTS etapas_expediente (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	expediente_id INTEGER NOT NULL, 
	orden INTEGER NOT NULL, 
	nombre VARCHAR(100) NOT NULL, 
	estado VARCHAR(32) NOT NULL, 
	responsable_id INTEGER, 
	fecha_inicio DATE, 
	fecha_vencimiento DATE, 
	fecha_aprobacion DATETIME, 
	fecha_cierre DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_etapa_expediente_orden UNIQUE (expediente_id, orden), 
	FOREIGN KEY(expediente_id) REFERENCES expedientes (id), 
	FOREIGN KEY(responsable_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_etapas_expediente_estado ON etapas_expediente (estado);
CREATE INDEX ix_etapas_expediente_expediente_id ON etapas_expediente (expediente_id);

CREATE TABLE IF NOT EXISTS notificaciones (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	usuario_id INTEGER NOT NULL, 
	expediente_id INTEGER, 
	titulo VARCHAR(140) NOT NULL, 
	mensaje VARCHAR(500) NOT NULL, 
	tipo VARCHAR(32) NOT NULL, 
	dedupe_key VARCHAR(180), 
	leida BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	FOREIGN KEY(expediente_id) REFERENCES expedientes (id), 
	UNIQUE (dedupe_key)
);

CREATE INDEX ix_notificaciones_tipo ON notificaciones (tipo);
CREATE INDEX ix_notificaciones_usuario_id ON notificaciones (usuario_id);

CREATE TABLE IF NOT EXISTS documentos (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	expediente_id INTEGER NOT NULL, 
	etapa_id INTEGER, 
	tipo VARCHAR(80) NOT NULL, 
	nombre_original VARCHAR(255) NOT NULL, 
	nombre_guardado VARCHAR(100) NOT NULL, 
	version INTEGER NOT NULL, 
	subido_por_id INTEGER NOT NULL, 
	estado_revision VARCHAR(32) NOT NULL, 
	comentario TEXT, 
	content_type VARCHAR(100) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(expediente_id) REFERENCES expedientes (id), 
	FOREIGN KEY(etapa_id) REFERENCES etapas_expediente (id), 
	UNIQUE (nombre_guardado), 
	FOREIGN KEY(subido_por_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_documentos_expediente_id ON documentos (expediente_id);

CREATE TABLE IF NOT EXISTS registros_similitud (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	expediente_id INTEGER NOT NULL, 
	documento_id INTEGER, 
	porcentaje FLOAT NOT NULL, 
	evaluado_por_id INTEGER NOT NULL, 
	fecha_evaluacion DATE NOT NULL, 
	observaciones TEXT, 
	evidencia_documento_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(expediente_id) REFERENCES expedientes (id), 
	FOREIGN KEY(documento_id) REFERENCES documentos (id), 
	FOREIGN KEY(evaluado_por_id) REFERENCES usuarios (id), 
	FOREIGN KEY(evidencia_documento_id) REFERENCES documentos (id)
);

CREATE INDEX ix_registros_similitud_expediente_id ON registros_similitud (expediente_id);

CREATE TABLE IF NOT EXISTS revisiones (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	expediente_id INTEGER NOT NULL, 
	etapa_id INTEGER NOT NULL, 
	documento_id INTEGER, 
	revisor_id INTEGER NOT NULL, 
	estado VARCHAR(32) NOT NULL, 
	observacion TEXT, 
	correccion_solicitada TEXT, 
	fecha_limite DATE, 
	respuesta_bachiller TEXT, 
	fecha_respuesta DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(expediente_id) REFERENCES expedientes (id), 
	FOREIGN KEY(etapa_id) REFERENCES etapas_expediente (id), 
	FOREIGN KEY(documento_id) REFERENCES documentos (id), 
	FOREIGN KEY(revisor_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_revisiones_expediente_id ON revisiones (expediente_id);

SET FOREIGN_KEY_CHECKS=1;
