#!/usr/bin/env bash
# =============================================================================
# Inventario de los recursos p3-* del laboratorio (SOLO LECTURA).
#
#   ./scripts/inventario.sh          # tablas alineadas en la terminal
#   ./scripts/inventario.sh --md     # tablas Markdown, listas para la memoria
#
# Muestra EC2, Elastic IP, security groups y sus reglas, RDS, S3 (bloqueo
# público, cifrado y CORS), Gateway Endpoint, capa, Lambdas (configuración y
# CORS de su URL) y grupos de logs. Avisa si algún CORS no está limitado al
# origen del frontend (FRONTEND_ORIGIN).
#
# No muestra variables de entorno de las Lambdas (contienen la contraseña de la
# BD) y enmascara el ID de la cuenta y la IP del alumno en las reglas SSH.
# Un recurso que no existe aparece como "(no encontrado)": así el mismo script
# sirve como evidencia tras la limpieza.
# =============================================================================
set -euo pipefail

# shellcheck source=scripts/_comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comun.sh"

MD=false
case "${1:-}" in
    "") ;;
    --md) MD=true ;;
    *) echo "Uso: $0 [--md]" >&2; exit 2 ;;
esac

cargar_infra_env
requerir_vars AWS_REGION
export AWS_DEFAULT_REGION="$AWS_REGION"
LAYER_NAME="${LAYER_NAME:-p3-layer}"
AVISOS=()

# --- Salida -------------------------------------------------------------------

seccion() {
    if [[ "$MD" == true ]]; then printf '\n### %s\n\n' "$1"; else printf '\n== %s ==\n' "$1"; fi
}

# Lee filas separadas por tabuladores de stdin y las pinta como tabla.
# $1: cabeceras separadas por "|".
tabla() {
    local cabeceras="$1" filas
    # "None" de AWS CLI → "-" (en bucle, porque puede haber varios seguidos).
    filas="$(enmascarar | sed -E -e ':a' -e 's/(^|\t)None(\t|$)/\1-\2/' -e 'ta')"
    if [[ -z "$filas" ]]; then
        info "(no encontrado)"
        return
    fi
    if [[ "$MD" == true ]]; then
        awk -F'\t' -v cab="$cabeceras" '
            BEGIN { n = split(cab, c, "|"); linea = "|"; sep = "|"
                    for (i = 1; i <= n; i++) { linea = linea " " c[i] " |"; sep = sep " --- |" }
                    print linea; print sep }
            { linea = "|"; for (i = 1; i <= NF; i++) linea = linea " " $i " |"; print linea }' <<<"$filas"
    else
        { tr '|' '\t' <<<"$cabeceras"; printf '%s\n' "$filas"; } | awk -F'\t' '
            { filas[NR] = $0; for (i = 1; i <= NF; i++) if (length($i) > ancho[i]) ancho[i] = length($i) }
            END { for (r = 1; r <= NR; r++) { n = split(filas[r], f, "\t"); linea = "  "
                    for (i = 1; i <= n; i++) linea = linea sprintf("%-" ancho[i] + 2 "s", f[i])
                    print linea } }'
    fi
}

# Ejecuta una consulta de AWS; si el recurso no existe, no devuelve filas.
consulta() {
    aws_txt "$@" 2>/dev/null || true
}

# Avisa si una lista de orígenes CORS no es exactamente FRONTEND_ORIGIN.
revisar_cors() {
    local recurso="$1" origenes="$2" origen
    [[ -z "$origenes" || "$origenes" == "None" ]] && return
    for origen in ${origenes//,/ }; do
        if [[ "$origen" == "*" || "$origen" == *localhost* || "$origen" == *127.0.0.1* ]]; then
            AVISOS+=("$recurso: CORS permite $origen")
        elif [[ -n "${FRONTEND_ORIGIN:-}" && "$origen" != "${FRONTEND_ORIGIN%/}" ]]; then
            AVISOS+=("$recurso: CORS permite $origen (distinto de FRONTEND_ORIGIN)")
        fi
    done
}

# --- EC2 ------------------------------------------------------------------------

seccion "EC2"
if [[ -n "${EC2_INSTANCE_ID:-}" && "$EC2_INSTANCE_ID" != *"<"* ]]; then
    consulta ec2 describe-instances --instance-ids "$EC2_INSTANCE_ID" --query \
        'Reservations[].Instances[].[InstanceId, Tags[?Key==`Name`]|[0].Value, InstanceType, State.Name, PublicIpAddress, join(`,`, SecurityGroups[].GroupName), IamInstanceProfile.Arn]' |
        sed -E 's#arn:aws:iam::[^:]+:instance-profile/##' |
        tabla "Instancia|Nombre|Tipo|Estado|IP pública|Security groups|Perfil IAM"

    seccion "Elastic IP"
    consulta ec2 describe-addresses --filters "Name=instance-id,Values=$EC2_INSTANCE_ID" \
        --query 'Addresses[].[PublicIp, AllocationId, InstanceId]' |
        tabla "IP|Asignación|Instancia"
else
    info "(EC2_INSTANCE_ID no definido en infra.env)"
fi

# --- Security groups -------------------------------------------------------------

for var in SG_EC2_ID SG_LAMBDA_ID SG_RDS_ID; do
    sg="${!var:-}"
    [[ -z "$sg" || "$sg" == *"<"* ]] && continue
    nombre="$(consulta ec2 describe-security-groups --group-ids "$sg" --query 'SecurityGroups[0].GroupName')"
    seccion "Security group ${nombre:-$sg} ($sg)"
    consulta ec2 describe-security-group-rules --filters "Name=group-id,Values=$sg" --query \
        'SecurityGroupRules[].[IsEgress, IpProtocol, FromPort, ToPort, CidrIpv4 || ReferencedGroupInfo.GroupId || PrefixListId || CidrIpv6, Description]' |
        sed -e 's/^False\t/Entrada\t/' -e 's/^True\t/Salida\t/' -e 's/\t-1\t-1\t/\ttodos\ttodos\t/' |
        tabla "Sentido|Protocolo|Desde|Hasta|Origen / destino|Descripción"
done

# --- RDS --------------------------------------------------------------------------

seccion "RDS"
consulta rds describe-db-instances --db-instance-identifier "${DB_INSTANCE_ID:-p3-rds}" --query \
    'DBInstances[].[DBInstanceIdentifier, Engine, EngineVersion, DBInstanceClass, MultiAZ, PubliclyAccessible, StorageEncrypted, AllocatedStorage, DBInstanceStatus, join(`,`, VpcSecurityGroups[].VpcSecurityGroupId)]' |
    tabla "Instancia|Motor|Versión|Clase|Multi-AZ|Acceso público|Cifrado|GiB|Estado|Security groups"

# --- S3 ---------------------------------------------------------------------------

seccion "S3"
if [[ -n "${BUCKET_NAME:-}" && "$BUCKET_NAME" != *"<"* ]]; then
    bloqueo="$(consulta s3api get-public-access-block --bucket "$BUCKET_NAME" --query \
        'PublicAccessBlockConfiguration.[BlockPublicAcls, IgnorePublicAcls, BlockPublicPolicy, RestrictPublicBuckets]')"
    cifrado="$(consulta s3api get-bucket-encryption --bucket "$BUCKET_NAME" --query \
        'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm')"
    if [[ -n "$bloqueo" ]]; then
        printf '%s\t%s\t%s\n' "$BUCKET_NAME" "${bloqueo//$'\t'/ · }" "${cifrado:--}" |
            tabla "Bucket|Bloqueo público (ACLs · ignorar ACLs · política · restringir)|Cifrado"
    else
        printf '' | tabla "Bucket"
    fi

    seccion "S3 · CORS"
    cors="$(consulta s3api get-bucket-cors --bucket "$BUCKET_NAME" --query \
        'CORSRules[].[join(`,`, AllowedOrigins), join(`,`, AllowedMethods), join(`,`, AllowedHeaders || `[]`), MaxAgeSeconds]')"
    printf '%s' "$cors" | tabla "Orígenes|Métodos|Cabeceras|Max-Age"
    while IFS=$'\t' read -r origenes _; do
        revisar_cors "S3 $BUCKET_NAME" "$origenes"
    done <<<"$cors"
else
    info "(BUCKET_NAME no definido en infra.env)"
fi

# --- Gateway Endpoint ---------------------------------------------------------------

seccion "Gateway Endpoint de S3"
if [[ -n "${S3_ENDPOINT_ID:-}" && "$S3_ENDPOINT_ID" != *"<"* ]]; then
    consulta ec2 describe-vpc-endpoints --vpc-endpoint-ids "$S3_ENDPOINT_ID" --query \
        'VpcEndpoints[].[VpcEndpointId, Tags[?Key==`Name`]|[0].Value, ServiceName, VpcEndpointType, State, join(`,`, RouteTableIds)]' |
        tabla "Endpoint|Nombre|Servicio|Tipo|Estado|Tablas de rutas"
else
    info "(S3_ENDPOINT_ID no definido en infra.env)"
fi

# --- Capa ------------------------------------------------------------------------

seccion "Capa $LAYER_NAME"
consulta lambda list-layer-versions --layer-name "$LAYER_NAME" --query \
    'LayerVersions[].[Version, CreatedDate, join(`,`, CompatibleRuntimes), Description]' |
    tabla "Versión|Creada|Runtime|Descripción"

# --- Lambdas -------------------------------------------------------------------------

FUNCIONES="$(consulta lambda list-functions --query \
    'Functions[?starts_with(FunctionName, `p3-`)].FunctionName' | tr '\t' '\n' | sort)"

seccion "Funciones Lambda"
for fn in $FUNCIONES; do
    consulta lambda get-function-configuration --function-name "$fn" --query \
        '[FunctionName, Runtime, MemorySize, Timeout, Role, length(VpcConfig.SubnetIds || `[]`), join(`,`, VpcConfig.SecurityGroupIds || `[]`), join(`,`, Layers[].Arn || `[]`)]'
    echo
done | sed -E -e '/^$/d' -e 's#arn:aws:iam::[^:]+:role/##' -e 's#arn:aws:lambda:[^:]+:[^:]+:layer:##g' |
    tabla "Función|Runtime|MB|Timeout (s)|Rol|Subredes|Security groups|Capas"

seccion "URLs de función · CORS"
URLS=""
for fn in $FUNCIONES; do
    fila="$(consulta lambda get-function-url-config --function-name "$fn" --query \
        '[AuthType, join(`,`, Cors.AllowOrigins || `[]`), join(`,`, Cors.AllowMethods || `[]`)]')"
    [[ -z "$fila" ]] && fila=$'sin URL\t-\t-'
    URLS+="$fn"$'\t'"$fila"$'\n'
    revisar_cors "$fn" "$(cut -f2 <<<"$fila")"
done
printf '%s' "$URLS" | tabla "Función|Autenticación|Orígenes|Métodos"

# --- CloudWatch Logs ---------------------------------------------------------------

seccion "CloudWatch Logs"
consulta logs describe-log-groups --log-group-name-prefix /aws/lambda/p3- --query \
    'logGroups[].[logGroupName, retentionInDays, storedBytes]' |
    tabla "Grupo|Retención (días)|Bytes"

# --- Revisión del CORS -------------------------------------------------------------------

seccion "Revisión del CORS"
if [[ -z "${FRONTEND_ORIGIN:-}" || "$FRONTEND_ORIGIN" == *"<"* ]]; then
    info "FRONTEND_ORIGIN no definido: solo se buscan '*' y localhost."
fi
if [[ ${#AVISOS[@]} -eq 0 ]]; then
    info "OK: todos los CORS están limitados al origen del frontend."
else
    for a in "${AVISOS[@]}"; do aviso "$a"; done
fi
