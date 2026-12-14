-- =============================================================================
-- Y · Ejemplo de seed (versionado). El seed real es sql/seed.sql y NO se versiona.
--
-- Genera el seed real con las contraseñas que elijas (se piden por teclado):
--   python scripts/crear_usuario.py alice bob --salida sql/seed.sql
--
-- Y cárgalo desde la EC2 después de schema.sql:
--   mysql ... "$DB_NAME" < sql/seed.sql
--
-- Formato de cada usuario (los valores de abajo son de relleno y no sirven
-- para iniciar sesión). Re-ejecutarlo actualiza la contraseña y desbloquea.
-- No se versiona el seed real: el repo es público y no debe contener hashes reales.
-- =============================================================================

INSERT INTO usuarios (username, password_hash, salt, iteraciones)
VALUES ('alice',
        UNHEX('0000000000000000000000000000000000000000000000000000000000000000'),
        UNHEX('00000000000000000000000000000000'),
        600000) AS nuevo
ON DUPLICATE KEY UPDATE
    password_hash     = nuevo.password_hash,
    salt              = nuevo.salt,
    iteraciones       = nuevo.iteraciones,
    intentos_fallidos = 0,
    bloqueado_hasta   = NULL;
