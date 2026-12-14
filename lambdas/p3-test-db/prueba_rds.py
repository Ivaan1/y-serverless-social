"""p3-test-db · Diagnóstico Lambda → RDS (no forma parte del backend entregado).

Conecta con TLS verificando certificado y nombre del host, muestra el cifrado
(Ssl_cipher) y hace INSERT, SELECT y DELETE de un usuario de prueba.

Handler en la consola: ``prueba_rds.lambda_handler``
Variables de entorno: DB_HOST, DB_USER (p3_app), DB_PASSWORD, DB_NAME (p3social)
Capa: p3-layer (PyMySQL + global-bundle.pem)
Red: VPC, sg-p3-lambda (salida 3306 → sg-p3-rds) · Rol: LabRole
"""

import json
import os
import secrets

import pymysql

CA_PATH = "/opt/python/global-bundle.pem"
_conn = None


def get_connection():
    global _conn
    if _conn is None or not _conn.open:
        _conn = pymysql.connect(
            host=os.environ["DB_HOST"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            database=os.environ["DB_NAME"],
            ssl_ca=CA_PATH,
            ssl_verify_cert=True,
            ssl_verify_identity=True,
            connect_timeout=5,
        )
    else:
        _conn.ping(reconnect=True)
    return _conn


def lambda_handler(event, context):
    conn = get_connection()
    username = f"test_{secrets.token_hex(4)}"

    try:
        with conn.cursor() as cur:
            cur.execute("SHOW STATUS LIKE 'Ssl_cipher'")
            cipher = cur.fetchone()[1]

            # INSERT (hash y sal de relleno: este usuario no puede iniciar sesión)
            cur.execute(
                "INSERT INTO usuarios (username, password_hash, salt, iteraciones) "
                "VALUES (%s, %s, %s, %s)",
                (username, secrets.token_bytes(32), secrets.token_bytes(16), 1),
            )
            nuevo_id = cur.lastrowid

            # SELECT
            cur.execute("SELECT id, username, creado_en FROM usuarios WHERE id = %s", (nuevo_id,))
            fila = cur.fetchone()

            # DELETE (deja la base de datos limpia)
            cur.execute("DELETE FROM usuarios WHERE id = %s", (nuevo_id,))

        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "statusCode": 200,
        "body": json.dumps(
            {
                "ssl_cipher": cipher,
                "insertado": {"id": fila[0], "username": fila[1], "creado_en": str(fila[2])},
                "borrado": True,
            }
        ),
    }
