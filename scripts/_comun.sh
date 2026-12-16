# shellcheck shell=bash
# =============================================================================
# Utilidades compartidas por los scripts de scripts/. Se carga con:
#   source "$(dirname "${BASH_SOURCE[0]}")/_comun.sh"
# No se ejecuta por sí solo.
# =============================================================================

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

log() { printf '\n==> %s\n' "$*"; }
info() { printf '    %s\n' "$*"; }
aviso() { printf '    AVISO: %s\n' "$*" >&2; }
error() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

# Carga infra.env (obligatorio salvo que se pase "opcional").
cargar_infra_env() {
    if [[ -f "$ROOT/infra.env" ]]; then
        # shellcheck source=/dev/null
        source "$ROOT/infra.env"
    elif [[ "${1:-}" != "opcional" ]]; then
        error "falta infra.env. Cópialo de infra.env.example y rellena los valores reales."
    fi
}

# Comprueba que las variables indicadas existen y no son placeholders (<...>).
requerir_vars() {
    local var valor
    for var in "$@"; do
        valor="${!var:-}"
        if [[ -z "$valor" || "$valor" == *"<"* ]]; then
            error "la variable $var no está definida en infra.env."
        fi
    done
}

# AWS CLI en modo texto, sin los \r que añade en Windows.
aws_txt() {
    aws "$@" --output text | tr -d '\r'
}

# Oculta el ID de cuenta (12 dígitos) y la IP del alumno en las reglas SSH (/32).
enmascarar() {
    sed -E \
        -e 's/(^|[^0-9])[0-9]{12}([^0-9]|$)/\1<cuenta>\2/g' \
        -e 's#([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+/32#\1.x.x/32#g'
}

# Python 3 disponible (python3 en Ubuntu, python en Windows).
detectar_python() {
    local candidato
    for candidato in python3 python; do
        if "$candidato" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
            echo "$candidato"
            return
        fi
    done
    error "no se encuentra Python 3."
}
