-- =============================================================================
-- Y · Migración 001: seguidores (ampliación: seguir usuarios y timeline)
--
-- Se aplica después de schema.sql, con el usuario administrador (p3_app solo
-- tiene DML). Desde la EC2, con TLS:
--   mysql --host="$DB_HOST" --user="$DB_ADMIN" -p \
--         --ssl-mode=VERIFY_IDENTITY --ssl-ca=global-bundle.pem \
--         "$DB_NAME" < sql/migrations/001_seguidores.sql
--
-- Es idempotente: se puede volver a ejecutar sin perder datos.
-- =============================================================================

SET NAMES utf8mb4;

-- -----------------------------------------------------------------------------
-- seguidores: relación N:M "seguidor_id sigue a seguido_id".
--
-- La PK (seguidor_id, seguido_id) impide duplicados y sirve para "a quién sigo"
-- (timeline). El índice por seguido_id sirve para "quién me sigue".
--
-- Sin CHECK (seguidor_id <> seguido_id): MySQL no admite CHECK sobre columnas
-- que usan una acción referencial (ON DELETE CASCADE), error 3823. La regla de
-- no seguirse a uno mismo la aplica p3-social-follow.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS seguidores (
    seguidor_id  INT UNSIGNED NOT NULL,
    seguido_id   INT UNSIGNED NOT NULL,
    creado_en    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (seguidor_id, seguido_id),
    KEY ix_seguidores_seguido (seguido_id),
    CONSTRAINT fk_seguidores_seguidor
        FOREIGN KEY (seguidor_id) REFERENCES usuarios (id) ON DELETE CASCADE,
    CONSTRAINT fk_seguidores_seguido
        FOREIGN KEY (seguido_id) REFERENCES usuarios (id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;
