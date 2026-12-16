#!/usr/bin/env bash
# =============================================================================
# Despliega el frontend de Y en el Apache de la EC2.
#
# El build se hace en tu equipo (la EC2 tiene poca RAM y no lleva Node):
#   1. En tu equipo:  cd frontend && npm run build
#   2. Copia el contenido de frontend/dist/ a la EC2 (scp / WinSCP), por
#      defecto a ~/y-dist (con index.html directamente dentro).
#   3. En la EC2:     ./scripts/deploy_frontend.sh [ruta-del-dist]
#
# Pasos del script:
#   1. Comprueba que el dist está completo y que su config.js es el del repo
#      (detecta un build antiguo) con URLs reales de las funciones.
#   2. Copia el dist a /var/www/html con rsync --delete.
#   3. Genera apache/y-security.conf (CSP con las URLs de config.js y el bucket),
#      la instala, activa mod_headers, valida con configtest y recarga Apache.
#   4. Muestra las cabeceras de la respuesta (evidencia de la prueba 1 y del CSP).
#
# Se ejecuta en la EC2 (usa sudo para /var/www/html y /etc/apache2).
# Necesita AWS_REGION y BUCKET_NAME en infra.env; no necesita credenciales de AWS.
# =============================================================================
set -euo pipefail

# shellcheck source=scripts/_comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comun.sh"

case "${1:-}" in
    -h | --help) sed -n '3,9p' "$0"; exit 0 ;;
    -*) echo "Uso: $0 [ruta-del-dist]   (por defecto ~/y-dist)" >&2; exit 2 ;;
esac

cargar_infra_env
requerir_vars AWS_REGION BUCKET_NAME

DIST="${1:-$HOME/y-dist}"
DIST="${DIST%/}"
WEB_ROOT="${WEB_ROOT:-/var/www/html}"
CONF_DESTINO="/etc/apache2/conf-available/y-security.conf"

command -v apache2ctl >/dev/null || error "no se encuentra Apache (apache2ctl). ¿Estás en la EC2?"
command -v rsync >/dev/null || error "falta rsync (sudo apt install rsync)."

# --- 1. Dist ----------------------------------------------------------------------------

log "Comprobando $DIST"
if [[ ! -f "$DIST/index.html" ]]; then
    [[ -f "$DIST/dist/index.html" ]] && error "index.html está en $DIST/dist/: copia el CONTENIDO de dist/, o pasa $DIST/dist como ruta."
    error "no existe $DIST/index.html. Haz npm run build en tu equipo y copia frontend/dist/ a la EC2."
fi
for ruta in login registro buscar _astro config.js; do
    [[ -e "$DIST/$ruta" ]] || error "al dist le falta $ruta: ¿se copió entero?"
done

# --- 2. config.js -------------------------------------------------------------------------

log "Comprobando config.js"
CONFIG="$DIST/config.js"
[[ -f "$CONFIG" ]] || error "falta $CONFIG."
# El config.js del dist debe ser el del repo (ignorando CRLF de Windows): si no,
# el build es anterior al último git pull.
if ! diff -q <(tr -d '\r' <"$CONFIG") <(tr -d '\r' <"$ROOT/frontend/public/config.js") >/dev/null; then
    error "el config.js del dist no coincide con frontend/public/config.js del repo. Vuelve a hacer npm run build en tu equipo (tras git pull) y copia el dist de nuevo."
fi
# Cada línea "xxxUrl: ..." debe ser una URL de función real.
MALAS="$(grep -E '^[[:space:]]*[A-Za-z]+Url:' "$CONFIG" |
    grep -vE '"https://[a-z0-9]+\.lambda-url\.[a-z0-9-]+\.on\.aws/"' || true)"
[[ -z "$MALAS" ]] || error "config.js tiene URLs que no son de función:"$'\n'"$MALAS"
LAMBDA_ORIGINS="$(grep -oE 'https://[a-z0-9]+\.lambda-url\.[a-z0-9-]+\.on\.aws' "$CONFIG" | sort -u | tr '\n' ' ')"
LAMBDA_ORIGINS="${LAMBDA_ORIGINS% }"
info "$(wc -w <<<"$LAMBDA_ORIGINS" | tr -d ' ') URLs de función"

# --- 3. Copia a Apache ---------------------------------------------------------------------

log "Copiando $DIST a $WEB_ROOT"
sudo rsync -a --delete --chmod=D755,F644 --chown=root:root "$DIST/" "$WEB_ROOT/"
info "$(find "$WEB_ROOT" -type f | wc -l) ficheros"

# --- 4. Cabeceras de seguridad --------------------------------------------------------------

log "Instalando cabeceras de seguridad (CSP)"
# Las URLs prefirmadas de boto3 usan el estilo virtual: global o regional según la operación.
S3_ORIGINS="https://$BUCKET_NAME.s3.amazonaws.com https://$BUCKET_NAME.s3.$AWS_REGION.amazonaws.com"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
sed -e "s#__LAMBDA_ORIGINS__#$LAMBDA_ORIGINS#g" -e "s#__S3_ORIGINS__#$S3_ORIGINS#g" \
    "$ROOT/apache/y-security.conf" >"$TMP"
grep -q '__[A-Z_]*__' "$TMP" && error "quedan placeholders sin sustituir en y-security.conf."

sudo install -m 644 "$TMP" "$CONF_DESTINO"
sudo a2enmod -q headers >/dev/null
sudo a2enconf -q y-security >/dev/null
if ! sudo apache2ctl configtest 2>&1 | grep -q 'Syntax OK'; then
    sudo apache2ctl configtest || true
    sudo a2disconf -q y-security >/dev/null
    error "la configuración de Apache no es válida; se ha desactivado y-security y Apache no se ha recargado."
fi
sudo systemctl reload apache2

# --- 5. Evidencia -------------------------------------------------------------------------------

log "Cabeceras de http://localhost/"
curl -sI http://localhost/ |
    grep -iE '^(HTTP|server|content-security-policy|x-content-type-options|referrer-policy|x-frame-options|permissions-policy)' |
    sed 's/^/    /'
log "Frontend desplegado (commit $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo '?'))."
