"""p3-social-validate-session · GET + Bearer → 200 {usuario}.

Errores: 401 token ausente, inválido, caducado o revocado.
"""

from __future__ import annotations

import logging
from typing import Any

from common.auth import validate_session
from common.db import get_connection
from common.responses import endpoint, ok

logger = logging.getLogger()
logger.setLevel(logging.INFO)


@endpoint("GET")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    user = validate_session(get_connection(), event)
    return ok({"usuario": user.to_dict()})
