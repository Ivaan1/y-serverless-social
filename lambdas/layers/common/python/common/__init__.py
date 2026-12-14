"""Código compartido por varias Lambdas de Y (va dentro de la capa p3-layer).

Aquí solo va lo que usan al menos dos funciones. La lógica propia de cada una
está en su ``lambdas/<función>/lambda_function.py``.

Módulos:
    config      Variables de entorno y cliente de S3.
    db          Conexión a RDS (PyMySQL + TLS) reutilizada, transacciones y hora UTC.
    errors      Excepciones de la API con su código HTTP.
    events      Parsing del evento de URL de función (payload 2.0).
    responses   Respuestas JSON y decorador ``endpoint`` de los handlers.
    security    PBKDF2 y tokens de sesión.
    auth        ``validate_session``: identidad del usuario a partir del token.
    validation  Tipos de adjunto permitidos y claves de S3 por usuario.
"""
