#!/usr/bin/env bash
# =============================================================================
# Construye la capa p3-layer: PyMySQL + global-bundle.pem + paquete common/.
#
# Se ejecuta en la EC2 (Ubuntu 24.04, python3.12 = runtime de las Lambdas):
#   ./scripts/build_layers.sh              # solo construye build/p3-layer.zip
#   ./scripts/build_layers.sh --publicar   # además publica una versión nueva
#
# Estructura del zip (Lambda lo monta en /opt):
#   python/pymysql/...           -> /opt/python/pymysql
#   python/global-bundle.pem     -> /opt/python/global-bundle.pem
#   python/common/...            -> /opt/python/common
#
# Requisitos en la EC2: python3.12, python3.12-venv, curl y, para --publicar,
# AWS CLI con LabInstanceProfile. Idempotente: siempre reconstruye desde cero.
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# infra.env es opcional para construir y obligatorio para publicar.
if [[ -f "$ROOT/infra.env" ]]; then
    # shellcheck source=/dev/null
    source "$ROOT/infra.env"
fi

PYTHON="${PYTHON:-python3.12}"
LAMBDA_RUNTIME="${LAMBDA_RUNTIME:-python3.12}"
LAYER_NAME="${LAYER_NAME:-p3-layer}"
CA_URL="https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem"

BUILD_DIR="$ROOT/build/layer"
VENV_DIR="$ROOT/build/.venv-layer"
ZIP_PATH="$ROOT/build/${LAYER_NAME}.zip"

PUBLISH=false
case "${1:-}" in
    "") ;;
    --publicar) PUBLISH=true ;;
    *) echo "Uso: $0 [--publicar]" >&2; exit 2 ;;
esac

log() { printf '\n==> %s\n' "$*"; }

# --- 1. Comprobar que el Python local coincide con el runtime de Lambda ----------
log "Comprobando $PYTHON"
LOCAL_VERSION="$("$PYTHON" -c 'import sys; print(f"python{sys.version_info[0]}.{sys.version_info[1]}")')"
if [[ "$LOCAL_VERSION" != "$LAMBDA_RUNTIME" ]]; then
    echo "ERROR: $PYTHON es $LOCAL_VERSION, pero el runtime de Lambda es $LAMBDA_RUNTIME." >&2
    exit 1
fi

# --- 2. Directorio limpio y venv de construcción ---------------------------------
log "Preparando build/ desde cero"
rm -rf "$BUILD_DIR" "$ZIP_PATH"
mkdir -p "$BUILD_DIR/python"
"$PYTHON" -m venv --clear "$VENV_DIR"
"$VENV_DIR/bin/pip" install --quiet --disable-pip-version-check --upgrade pip

# --- 3. Dependencias (PyMySQL) ---------------------------------------------------
log "Instalando dependencias de lambdas/layers/requirements.txt"
"$VENV_DIR/bin/pip" install --quiet --disable-pip-version-check --no-compile \
    --target "$BUILD_DIR/python" -r "$ROOT/lambdas/layers/requirements.txt"

# --- 4. Certificado CA de RDS ------------------------------------------------------
log "Descargando global-bundle.pem"
curl --fail --silent --show-error --location "$CA_URL" -o "$BUILD_DIR/python/global-bundle.pem"
CERTS="$(grep -c 'BEGIN CERTIFICATE' "$BUILD_DIR/python/global-bundle.pem" || true)"
if [[ "$CERTS" -eq 0 ]]; then
    echo "ERROR: global-bundle.pem no contiene certificados." >&2
    exit 1
fi
echo "    $CERTS certificados"

# --- 5. Código compartido -----------------------------------------------------------
log "Copiando common/"
cp -r "$ROOT/lambdas/layers/common/python/common" "$BUILD_DIR/python/common"
find "$BUILD_DIR/python" -type d -name '__pycache__' -prune -exec rm -rf {} +

# --- 6. Prueba de humo: los imports funcionan con lo que hay en la capa ------------
log "Prueba de importación"
PYTHONPATH="$BUILD_DIR/python" "$VENV_DIR/bin/python" -c '
import pymysql
import common.auth, common.config, common.db, common.errors
import common.events, common.responses, common.security, common.validation
print("    PyMySQL", pymysql.__version__, "· common OK")
'

# --- 7. Empaquetar ---------------------------------------------------------------
log "Creando $ZIP_PATH"
(cd "$BUILD_DIR" && "$VENV_DIR/bin/python" -m zipfile -c "$ZIP_PATH" python/)
echo "    $(du -h "$ZIP_PATH" | cut -f1)"

# --- 8. Publicar (opcional) -----------------------------------------------------------
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo 'sin-git')"
DESCRIPTION="PyMySQL + global-bundle.pem + common (commit $COMMIT)"

if [[ "$PUBLISH" == true ]]; then
    log "Publicando la capa $LAYER_NAME"
    VERSION_ARN="$(aws lambda publish-layer-version \
        --layer-name "$LAYER_NAME" \
        --description "$DESCRIPTION" \
        --zip-file "fileb://$ZIP_PATH" \
        --compatible-runtimes "$LAMBDA_RUNTIME" \
        --query 'LayerVersionArn' --output text)"
    echo "    Publicada: ${VERSION_ARN##*:} (versión)"
    echo "    Actualiza las funciones para usar la versión nueva de la capa."
else
    log "Capa construida. Para publicarla:"
    echo "    $0 --publicar"
fi
