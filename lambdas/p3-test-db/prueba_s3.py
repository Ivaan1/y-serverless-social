"""p3-test-db · Diagnóstico Lambda → S3 (no forma parte del backend entregado).

Sube un objeto de prueba por el Gateway Endpoint, lee sus metadatos (cifrado
SSE-S3) y genera una URL prefirmada de lectura de 2 minutos.

Handler en la consola: ``prueba_s3.lambda_handler``
Variables de entorno: BUCKET_NAME
Red: VPC, sg-p3-lambda (salida 443 → prefix list de S3) · Rol: LabRole
"""

import json
import os

import boto3
from botocore.config import Config

s3 = boto3.client(
    "s3",
    config=Config(signature_version="s3v4", connect_timeout=5, retries={"max_attempts": 2}),
)
BUCKET = os.environ["BUCKET_NAME"]


def lambda_handler(event, context):
    key = "tests/prueba-lambda.txt"

    # 1. Subir un archivo desde la Lambda (pasa por el Gateway Endpoint)
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"Hola desde p3-test-db", ContentType="text/plain")

    # 2. Leer sus metadatos (lo mismo que hara create-post con los adjuntos)
    head = s3.head_object(Bucket=BUCKET, Key=key)

    # 3. Generar una URL prefirmada de lectura, valida 2 minutos
    url = s3.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=120
    )

    return {
        "statusCode": 200,
        "body": json.dumps(
            {
                "key": key,
                "tamano": head["ContentLength"],
                "tipo": head["ContentType"],
                "cifrado": head.get("ServerSideEncryption"),  # "AES256" = SSE-S3
                "url_prefirmada": url,
            }
        ),
    }
