#!/usr/bin/env bash
# =============================================================================
# Elimina TODOS los recursos p3-* del laboratorio (tras la evaluación).
#
#   ./scripts/limpieza.sh --dry-run   # solo muestra lo que haría
#   ./scripts/limpieza.sh             # pide escribir BORRAR y elimina
#
# Ejecútalo desde tu equipo (con las credenciales del Learner Lab), NO desde la
# EC2: el script termina la propia instancia. Si se detecta que corre en ella,
# se detiene.
#
# Orden (por dependencias):
#   1. URLs de función y funciones Lambda p3-*
#   2. Versiones de las capas p3-*
#   3. Grupos de logs /aws/lambda/p3-*
#   4. Bucket S3 (se vacía y se borra)
#   5. Gateway Endpoint de S3
#   6. RDS (sin snapshot final; espera a que desaparezca)
#   7. EC2 (terminar) y Elastic IP (liberar)
#   8. Security groups: primero se revocan sus reglas (se referencian entre sí)
#      y luego se borran. El de Lambda se reintenta hasta que AWS libera las ENIs.
#   9. Key pair
#  10. Inventario final como evidencia de que no queda nada
#
# Idempotente: lo que ya no existe se salta.
# =============================================================================
set -euo pipefail

# shellcheck source=scripts/_comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comun.sh"

DRY_RUN=false
case "${1:-}" in
    "") ;;
    --dry-run) DRY_RUN=true ;;
    *) echo "Uso: $0 [--dry-run]" >&2; exit 2 ;;
esac

cargar_infra_env
requerir_vars AWS_REGION
export AWS_DEFAULT_REGION="$AWS_REGION"
LAYER_NAME="${LAYER_NAME:-p3-layer}"
DB_INSTANCE_ID="${DB_INSTANCE_ID:-p3-rds}"

# Valor de infra.env o vacío si no está definido o es un placeholder.
valor() {
    local v="${!1:-}"
    [[ "$v" == *"<"* ]] && v=""
    printf '%s' "$v"
}

# Ejecuta un comando de AWS, o solo lo muestra con --dry-run.
ejecutar() {
    if [[ "$DRY_RUN" == true ]]; then
        info "[dry-run] aws $*"
    else
        info "aws $*"
        aws "$@" >/dev/null
    fi
}

# Igual que ejecutar, pero un fallo no detiene la limpieza.
intentar() {
    ejecutar "$@" || aviso "falló: aws $*"
}

consulta() { aws_txt "$@" 2>/dev/null || true; }

# --- 0. Comprobaciones previas -------------------------------------------------------

EC2_ID="$(valor EC2_INSTANCE_ID)"
TOKEN="$(curl -s -m 1 -X PUT http://169.254.169.254/latest/api/token \
    -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null || true)"
if [[ -n "$TOKEN" && -n "$EC2_ID" ]]; then
    AQUI="$(curl -s -m 1 -H "X-aws-ec2-metadata-token: $TOKEN" \
        http://169.254.169.254/latest/meta-data/instance-id 2>/dev/null || true)"
    [[ "$AQUI" == "$EC2_ID" ]] && error "estás en la EC2 que se va a terminar. Ejecuta la limpieza desde tu equipo."
fi

aws sts get-caller-identity >/dev/null 2>&1 ||
    error "no hay credenciales de AWS válidas (¿ha caducado la sesión del lab?)."

FUNCIONES="$(consulta lambda list-functions --query \
    'Functions[?starts_with(FunctionName, `p3-`)].FunctionName' | tr '\t' '\n' | sort)"
CAPAS="$(consulta lambda list-layers --query \
    'Layers[?starts_with(LayerName, `p3-`)].LayerName' | tr '\t' '\n' | sort)"
LOGS="$(consulta logs describe-log-groups --log-group-name-prefix /aws/lambda/p3- \
    --query 'logGroups[].logGroupName' | tr '\t' '\n')"
BUCKET="$(valor BUCKET_NAME)"
ENDPOINT="$(valor S3_ENDPOINT_ID)"
KEY_PAIR="$(valor KEY_PAIR_NAME)"
SGS="$(valor SG_RDS_ID) $(valor SG_LAMBDA_ID) $(valor SG_EC2_ID)"

log "Se eliminará:"
info "Lambdas:        $(echo $FUNCIONES)"
info "Capas:          $(echo $CAPAS)"
info "Grupos de logs: $(wc -w <<<"$LOGS" | tr -d ' ')"
info "Bucket:         ${BUCKET:--}"
info "Endpoint S3:    ${ENDPOINT:--}"
info "RDS:            $DB_INSTANCE_ID"
info "EC2:            ${EC2_ID:--} (y su Elastic IP)"
info "Security groups: $(echo $SGS)"
info "Key pair:       ${KEY_PAIR:--}"

if [[ "$DRY_RUN" == false ]]; then
    printf '\nEsta acción NO se puede deshacer. Escribe BORRAR para continuar: '
    read -r CONFIRMACION </dev/tty
    [[ "$CONFIRMACION" == "BORRAR" ]] || error "cancelado."
fi

# --- 1. Lambdas ------------------------------------------------------------------------

log "1/9 Funciones Lambda"
for fn in $FUNCIONES; do
    if consulta lambda get-function-url-config --function-name "$fn" --query FunctionUrl | grep -q .; then
        intentar lambda delete-function-url-config --function-name "$fn"
    fi
    intentar lambda delete-function --function-name "$fn"
done
[[ -z "$FUNCIONES" ]] && info "(ninguna)"

# --- 2. Capas ----------------------------------------------------------------------------

log "2/9 Capas"
for capa in $CAPAS; do
    for v in $(consulta lambda list-layer-versions --layer-name "$capa" --query 'LayerVersions[].Version'); do
        intentar lambda delete-layer-version --layer-name "$capa" --version-number "$v"
    done
done
[[ -z "$CAPAS" ]] && info "(ninguna)"

# --- 3. Logs ------------------------------------------------------------------------------

log "3/9 Grupos de logs"
for grupo in $LOGS; do
    intentar logs delete-log-group --log-group-name "$grupo"
done
[[ -z "$LOGS" ]] && info "(ninguno)"

# --- 4. S3 ---------------------------------------------------------------------------------

log "4/9 Bucket S3"
if [[ -n "$BUCKET" ]] && aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
    # rb --force vacía el bucket (objetos actuales) y después lo borra.
    if [[ "$DRY_RUN" == true ]]; then
        info "[dry-run] aws s3 rb s3://$BUCKET --force"
    else
        aws s3 rb "s3://$BUCKET" --force >/dev/null || aviso "no se pudo borrar el bucket $BUCKET"
    fi
else
    info "(no existe)"
fi

# --- 5. Gateway Endpoint ----------------------------------------------------------------------

log "5/9 Gateway Endpoint"
if [[ -n "$ENDPOINT" ]] && consulta ec2 describe-vpc-endpoints --vpc-endpoint-ids "$ENDPOINT" \
    --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' | grep -q .; then
    intentar ec2 delete-vpc-endpoints --vpc-endpoint-ids "$ENDPOINT"
else
    info "(no existe)"
fi

# --- 6. RDS -------------------------------------------------------------------------------------

log "6/9 RDS"
PROTECCION="$(consulta rds describe-db-instances --db-instance-identifier "$DB_INSTANCE_ID" \
    --query 'DBInstances[0].DeletionProtection')"
if [[ -n "$PROTECCION" ]]; then
    if [[ "$PROTECCION" == "True" ]]; then
        intentar rds modify-db-instance --db-instance-identifier "$DB_INSTANCE_ID" \
            --no-deletion-protection --apply-immediately
    fi
    intentar rds delete-db-instance --db-instance-identifier "$DB_INSTANCE_ID" \
        --skip-final-snapshot --delete-automated-backups
    if [[ "$DRY_RUN" == false ]]; then
        info "Esperando a que RDS se elimine (puede tardar 5-10 min)…"
        aws rds wait db-instance-deleted --db-instance-identifier "$DB_INSTANCE_ID" ||
            aviso "la espera de RDS ha terminado sin confirmar el borrado"
    fi
else
    info "(no existe)"
fi

# --- 7. EC2 y Elastic IP -----------------------------------------------------------------------

log "7/9 EC2 y Elastic IP"
if [[ -n "$EC2_ID" ]]; then
    ASIGNACION="$(consulta ec2 describe-addresses --filters "Name=instance-id,Values=$EC2_ID" \
        --query 'Addresses[0].AllocationId')"
    [[ "$ASIGNACION" == "None" ]] && ASIGNACION=""
    ESTADO="$(consulta ec2 describe-instances --instance-ids "$EC2_ID" \
        --query 'Reservations[0].Instances[0].State.Name')"
    if [[ -n "$ESTADO" && "$ESTADO" != "terminated" ]]; then
        intentar ec2 terminate-instances --instance-ids "$EC2_ID"
        if [[ "$DRY_RUN" == false ]]; then
            info "Esperando a que la EC2 termine…"
            aws ec2 wait instance-terminated --instance-ids "$EC2_ID" || aviso "la EC2 no ha terminado aún"
        fi
    else
        info "(la instancia ya no existe)"
    fi
    # La asociación se pierde al terminar la instancia; la IP sigue reservada (y cobrando).
    if [[ -n "$ASIGNACION" ]]; then
        intentar ec2 release-address --allocation-id "$ASIGNACION"
    fi
else
    info "(EC2_INSTANCE_ID no definido)"
fi

# --- 8. Security groups ----------------------------------------------------------------------

log "8/9 Security groups"
# Los SG se referencian entre sí (RDS ← EC2/Lambda, Lambda → RDS): sin revocar las
# reglas antes, ninguno se puede borrar.
for sg in $SGS; do
    consulta ec2 describe-security-groups --group-ids "$sg" --query 'SecurityGroups[0].GroupId' |
        grep -q . || continue
    ENTRADA="$(consulta ec2 describe-security-group-rules --filters "Name=group-id,Values=$sg" \
        --query 'SecurityGroupRules[?!IsEgress].SecurityGroupRuleId')"
    SALIDA="$(consulta ec2 describe-security-group-rules --filters "Name=group-id,Values=$sg" \
        --query 'SecurityGroupRules[?IsEgress].SecurityGroupRuleId')"
    # shellcheck disable=SC2086
    [[ -n "$ENTRADA" ]] && intentar ec2 revoke-security-group-ingress --group-id "$sg" --security-group-rule-ids $ENTRADA
    # shellcheck disable=SC2086
    [[ -n "$SALIDA" ]] && intentar ec2 revoke-security-group-egress --group-id "$sg" --security-group-rule-ids $SALIDA
done

for sg in $SGS; do
    consulta ec2 describe-security-groups --group-ids "$sg" --query 'SecurityGroups[0].GroupId' |
        grep -q . || { info "$sg (no existe)"; continue; }
    if [[ "$DRY_RUN" == true ]]; then
        info "[dry-run] aws ec2 delete-security-group --group-id $sg"
        continue
    fi
    # Las ENIs de las Lambdas en la VPC tardan hasta ~20 min en liberarse.
    for intento in $(seq 1 40); do
        if aws ec2 delete-security-group --group-id "$sg" >/dev/null 2>&1; then
            info "aws ec2 delete-security-group --group-id $sg"
            break
        fi
        if [[ "$intento" -eq 40 ]]; then
            aviso "$sg sigue en uso (ENIs de Lambda). Vuelve a ejecutar el script más tarde."
            break
        fi
        info "$sg todavía en uso; reintento en 30 s ($intento/40)…"
        sleep 30
    done
done

# --- 9. Key pair -------------------------------------------------------------------------------

log "9/9 Key pair"
if [[ -n "$KEY_PAIR" ]] && consulta ec2 describe-key-pairs --key-names "$KEY_PAIR" --query 'KeyPairs[0].KeyName' | grep -q .; then
    intentar ec2 delete-key-pair --key-name "$KEY_PAIR"
    info "Borra también tu copia local de la clave .pem."
else
    info "(no existe o KEY_PAIR_NAME no definido)"
fi

# --- 10. Evidencia -------------------------------------------------------------------------------

if [[ "$DRY_RUN" == false ]]; then
    log "Inventario final (debería aparecer todo como no encontrado)"
    "$ROOT/scripts/inventario.sh"
fi
