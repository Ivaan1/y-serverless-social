#!/usr/bin/env bash
# =============================================================================
# Actualiza el código de las funciones Lambda p3-social-* ya creadas.
#
#   ./scripts/deploy_lambdas.sh                          # todas
#   ./scripts/deploy_lambdas.sh p3-social-login          # una (o varias)
#   ./scripts/deploy_lambdas.sh --capa 3                 # todas + capa p3-layer:3
#   ./scripts/deploy_lambdas.sh --capa 3 p3-social-login
#
# Por cada función empaqueta lambdas/<nombre>/lambda_function.py en
# build/<nombre>.zip, ejecuta update-function-code y espera a que termine.
# Con --capa N, además apunta la función a la versión N de p3-layer (el paso
# que sigue a ./scripts/build_layers.sh --publicar).
#
# Solo ACTUALIZA: no crea funciones ni toca su VPC, rol, variables de entorno
# (contienen la contraseña de la BD) ni la URL y su CORS. Se ejecuta desde la
# EC2 o desde tu equipo con las credenciales del lab.
# =============================================================================
set -euo pipefail

# shellcheck source=scripts/_comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comun.sh"

CAPA_VERSION=""
FUNCIONES=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --capa)
            [[ "${2:-}" =~ ^[0-9]+$ ]] || error "--capa necesita un número de versión."
            CAPA_VERSION="$2"
            shift 2
            ;;
        -h | --help)
            sed -n '3,9p' "$0"
            exit 0
            ;;
        -*) error "opción desconocida: $1" ;;
        *)
            FUNCIONES+=("$1")
            shift
            ;;
    esac
done

cargar_infra_env
requerir_vars AWS_REGION
export AWS_DEFAULT_REGION="$AWS_REGION"
LAYER_NAME="${LAYER_NAME:-p3-layer}"
PYTHON="$(detectar_python)"
# Rutas relativas a la raíz: fileb:// no admite las rutas /c/... de Git Bash.
cd "$ROOT"

# Sin argumentos: todas las carpetas lambdas/p3-social-*.
if [[ ${#FUNCIONES[@]} -eq 0 ]]; then
    for dir in "$ROOT"/lambdas/p3-social-*/; do
        FUNCIONES+=("$(basename "$dir")")
    done
fi

for fn in "${FUNCIONES[@]}"; do
    [[ -f "$ROOT/lambdas/$fn/lambda_function.py" ]] ||
        error "no existe lambdas/$fn/lambda_function.py"
done

aws sts get-caller-identity >/dev/null 2>&1 ||
    error "no hay credenciales de AWS válidas (¿ha caducado la sesión del lab?)."

CAPA_ARN=""
if [[ -n "$CAPA_VERSION" ]]; then
    CAPA_ARN="$(aws_txt lambda get-layer-version --layer-name "$LAYER_NAME" \
        --version-number "$CAPA_VERSION" --query LayerVersionArn 2>/dev/null)" ||
        error "no existe la versión $CAPA_VERSION de $LAYER_NAME."
fi

mkdir -p "$ROOT/build"
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo 'sin-git')"
if [[ -n "$(git -C "$ROOT" status --porcelain -- lambdas 2>/dev/null)" ]]; then
    aviso "hay cambios sin commit en lambdas/: lo desplegado no coincidirá con $COMMIT."
fi

RESUMEN=()
for fn in "${FUNCIONES[@]}"; do
    log "$fn"

    if ! aws lambda get-function --function-name "$fn" >/dev/null 2>&1; then
        aviso "la función no existe en AWS (créala primero en la consola). Se omite."
        RESUMEN+=("$fn"$'\t'"omitida (no existe)")
        continue
    fi

    # El zip solo lleva lambda_function.py en la raíz; common/ y PyMySQL van en la capa.
    ZIP="$ROOT/build/$fn.zip"
    rm -f "$ZIP"
    (cd "$ROOT/lambdas/$fn" && "$PYTHON" -m zipfile -c "../../build/$fn.zip" lambda_function.py)

    aws lambda update-function-code --function-name "$fn" \
        --zip-file "fileb://build/$fn.zip" >/dev/null
    aws lambda wait function-updated --function-name "$fn"
    info "código actualizado ($COMMIT)"

    if [[ -n "$CAPA_ARN" ]]; then
        # --layers sustituye la lista completa: las funciones solo usan p3-layer.
        aws lambda update-function-configuration --function-name "$fn" \
            --layers "$CAPA_ARN" >/dev/null
        aws lambda wait function-updated --function-name "$fn"
        info "capa $LAYER_NAME:$CAPA_VERSION"
    fi

    ESTADO="$(aws_txt lambda get-function-configuration --function-name "$fn" \
        --query '[LastUpdateStatus, join(`,`, Layers[].Arn)]' |
        sed -E 's#arn:aws:lambda:[^:]+:[^:]+:layer:##g')"
    RESUMEN+=("$fn"$'\t'"$ESTADO")
done

log "Resumen (función · estado · capas)"
printf '    %s\n' "${RESUMEN[@]}"
