-- =============================================================================
-- Y · Esquema de la base de datos (MySQL 8 en RDS)
--
-- Uso (desde la EC2, con TLS):
--   mysql --host="$DB_HOST" --user="$DB_USER" -p \
--         --ssl-mode=VERIFY_IDENTITY --ssl-ca=global-bundle.pem \
--         "$DB_NAME" < sql/schema.sql
--
-- Convenciones:
--   * Todas las fechas se guardan en UTC (las Lambdas fijan time_zone = '+00:00').
--   * utf8mb4 para admitir cualquier carácter Unicode (emojis incluidos).
--   * Es idempotente: se puede volver a ejecutar sin perder datos.
--   * Ampliaciones: después de este fichero, aplica en orden sql/migrations/*.sql.
-- =============================================================================

SET NAMES utf8mb4;

-- -----------------------------------------------------------------------------
-- usuarios: credenciales (PBKDF2-HMAC-SHA256) y control de intentos fallidos.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuarios (
    id                 INT UNSIGNED     NOT NULL AUTO_INCREMENT,
    username           VARCHAR(30)      NOT NULL,
    password_hash      VARBINARY(32)    NOT NULL COMMENT 'PBKDF2-HMAC-SHA256 (32 bytes)',
    salt               VARBINARY(16)    NOT NULL COMMENT 'Sal aleatoria de 16 bytes',
    iteraciones        INT UNSIGNED     NOT NULL COMMENT 'Iteraciones de PBKDF2 de este usuario',
    intentos_fallidos  TINYINT UNSIGNED NOT NULL DEFAULT 0,
    bloqueado_hasta    DATETIME         NULL     DEFAULT NULL,
    creado_en          DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_usuarios_username (username),
    CONSTRAINT ck_usuarios_iteraciones CHECK (iteraciones > 0)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- sesiones: solo se guarda el SHA-256 del token; el token nunca toca la BD.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sesiones (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    usuario_id   INT UNSIGNED    NOT NULL,
    token_hash   CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT 'SHA-256 hex',
    creado_en    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expira_en    DATETIME        NOT NULL,
    revocado_en  DATETIME        NULL     DEFAULT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_sesiones_token_hash (token_hash),
    KEY ix_sesiones_usuario (usuario_id),
    KEY ix_sesiones_expira_en (expira_en),
    CONSTRAINT fk_sesiones_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE
    -- Sin CHECK (expira_en > creado_en): la prueba 10 fuerza la caducidad editando expira_en.
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- publicaciones: texto obligatorio (1-1000 caracteres) y adjunto opcional en S3.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS publicaciones (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    usuario_id  INT UNSIGNED    NOT NULL,
    texto       VARCHAR(1000)   NOT NULL,
    media_key   VARCHAR(255)    NULL DEFAULT NULL COMMENT 'users/<usuario_id>/<uuid>.<ext>',
    media_tipo  VARCHAR(32)     NULL DEFAULT NULL,
    creado_en   DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    -- Listado del usuario de la más reciente a la más antigua (paginación por cursor).
    KEY ix_publicaciones_usuario_fecha (usuario_id, creado_en DESC, id DESC),
    CONSTRAINT fk_publicaciones_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE,
    CONSTRAINT ck_publicaciones_texto CHECK (CHAR_LENGTH(TRIM(texto)) > 0),
    CONSTRAINT ck_publicaciones_media
        CHECK ((media_key IS NULL) = (media_tipo IS NULL)),
    CONSTRAINT ck_publicaciones_media_tipo
        CHECK (media_tipo IS NULL
               OR media_tipo IN ('image/jpeg', 'image/png', 'image/webp', 'video/mp4'))
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;
