#!/usr/bin/env python3
"""Genera el SQL para crear (o actualizar) usuarios de prueba con su hash PBKDF2.

Las contraseñas se piden por teclado sin mostrarse y nunca se escriben en disco:
solo se guarda su hash, su sal y el número de iteraciones.

Uso:
    python scripts/crear_usuario.py alice bob --salida sql/seed.sql

``sql/seed.sql`` está en .gitignore: el repositorio es público y no debe contener
hashes de cuentas reales.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lambdas" / "layers" / "common" / "python"))

from common.security import (  # noqa: E402
    DEFAULT_ITERATIONS,
    MAX_PASSWORD_LENGTH,
    USERNAME_RE,
    PasswordHash,
    hash_password,
)

MIN_PASSWORD_LENGTH = 12

HEADER = """\
-- =============================================================================
-- Y · Seed generado por scripts/crear_usuario.py. NO VERSIONAR (.gitignore).
-- Re-ejecutarlo actualiza la contraseña y desbloquea la cuenta.
-- =============================================================================
"""


def build_user_sql(username: str, password_hash: PasswordHash) -> str:
    """Sentencia idempotente INSERT ... ON DUPLICATE KEY UPDATE para un usuario."""
    if not USERNAME_RE.match(username):
        raise ValueError(f"Nombre de usuario no válido: {username!r}")
    # El username ya está validado (solo [A-Za-z0-9_]), así que es seguro en el literal.
    return (
        "INSERT INTO usuarios (username, password_hash, salt, iteraciones)\n"
        f"VALUES ('{username}', UNHEX('{password_hash.hash.hex()}'), "
        f"UNHEX('{password_hash.salt.hex()}'), {password_hash.iterations}) AS nuevo\n"
        "ON DUPLICATE KEY UPDATE\n"
        "    password_hash     = nuevo.password_hash,\n"
        "    salt              = nuevo.salt,\n"
        "    iteraciones       = nuevo.iteraciones,\n"
        "    intentos_fallidos = 0,\n"
        "    bloqueado_hasta   = NULL;\n"
    )


def check_password(password: str) -> str | None:
    """Devuelve el motivo por el que la contraseña no vale, o ``None``."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"debe tener al menos {MIN_PASSWORD_LENGTH} caracteres"
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"no puede superar los {MAX_PASSWORD_LENGTH} caracteres"
    return None


def ask_password(username: str) -> str:
    """Pide la contraseña dos veces hasta que sea válida y coincida."""
    while True:
        password = getpass.getpass(f"Contraseña para {username}: ")
        problem = check_password(password)
        if problem:
            print(f"  La contraseña {problem}.", file=sys.stderr)
            continue
        if getpass.getpass("  Repítela: ") != password:
            print("  No coinciden.", file=sys.stderr)
            continue
        return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("usuarios", nargs="+", help="nombres de usuario (3-30, [A-Za-z0-9_])")
    parser.add_argument("--iteraciones", type=int, default=DEFAULT_ITERATIONS)
    parser.add_argument("--salida", type=Path, help="fichero de salida (por defecto, stdout)")
    args = parser.parse_args(argv)

    invalid = [u for u in args.usuarios if not USERNAME_RE.match(u)]
    if invalid:
        parser.error(f"nombres de usuario no válidos: {', '.join(invalid)}")
    if args.iteraciones < 1:
        parser.error("--iteraciones debe ser positivo")

    statements = [HEADER]
    for username in args.usuarios:
        password = ask_password(username)
        statements.append(
            build_user_sql(username, hash_password(password, iterations=args.iteraciones))
        )
    sql = "\n".join(statements)

    if args.salida:
        args.salida.write_text(sql, encoding="utf-8", newline="\n")
        print(f"SQL de {len(args.usuarios)} usuario(s) escrito en {args.salida}", file=sys.stderr)
    else:
        sys.stdout.write(sql)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
