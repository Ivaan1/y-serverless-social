# Y — Red social serverless en AWS

[English](README.md) · **Español**

> Una app de microblogging (al estilo de X/Twitter) construida en AWS con backend serverless en Python, almacenamiento privado de multimedia y sesiones con token.

## Descripción

Y permite registrarse, iniciar sesión, publicar texto con una imagen o un vídeo, buscar a otros usuarios, seguirlos y leer sus publicaciones en un timeline "Siguiendo". Es un proyecto universitario (Programación de Servicios Distribuidos) pensado para demostrar **integración de servicios de AWS, aislamiento de red y autenticación segura**.

- **Base**: login con sesiones por token, publicaciones con imagen (JPEG/PNG/WebP, ≤ 10 MiB) o vídeo (MP4, ≤ 50 MiB), listado privado "Mis publicaciones" y cierre de sesión con revocación en el servidor
- **Ampliaciones**: registro, búsqueda de usuarios, seguir / dejar de seguir y timeline "Siguiendo"

## Demo

<p align="center">
  <img src="demo.gif" alt="Demo: iniciar sesión, publicar una imagen, buscar y seguir a un usuario, leer el timeline Siguiendo y cerrar sesión" width="560">
</p>

*Iniciar sesión, publicar una imagen, buscar y seguir a un usuario, leer el timeline "Siguiendo" (imagen y vídeo) y cerrar sesión. Los recursos de AWS se eliminan tras la evaluación, así que la demo está disponible como grabación.*

## Arquitectura

```mermaid
flowchart LR
    U["Navegador"]

    subgraph VPC["AWS · VPC predeterminada (sin NAT Gateway)"]
        EC2["EC2 · Ubuntu + Apache<br/>frontend estático"]
        L["10 funciones Lambda<br/>Python 3.12"]
        RDS[("RDS MySQL<br/>privada · TLS")]
        GWE["Gateway Endpoint de S3"]
    end
    S3[("S3<br/>privado · SSE-S3")]

    U -- "HTML / JS" --> EC2
    U -- "HTTPS · URLs de función" --> L
    L -- "PyMySQL sobre TLS" --> RDS
    L -- "boto3" --> GWE --> S3
    U -- "POST / GET prefirmados" --> S3
```

| Servicio | Función |
|---|---|
| **EC2** (Ubuntu + Apache) | Sirve el frontend estático de Astro con cabeceras de seguridad; bastión para preparar RDS y desplegar |
| **Lambda** (Python 3.12) | 10 funciones de responsabilidad única expuestas con URLs de función HTTPS y conectadas a la VPC |
| **RDS** (MySQL) | Usuarios, publicaciones, sesiones y seguidores; sin acceso público y solo con conexiones TLS |
| **S3** | Bucket privado de multimedia; subidas y descargas solo con URLs prefirmadas |
| **VPC** | Security groups de mínimo privilegio, Gateway Endpoint de S3 y sin NAT Gateway |
| **CloudWatch** | Logs de las Lambdas |

**Funciones base**

| Función | Método | Propósito |
|---|---|---|
| `p3-social-login` | POST | Verifica las credenciales, aplica el bloqueo y emite el token de sesión |
| `p3-social-validate-session` | GET | Valida el token (existe, no ha caducado y no está revocado) |
| `p3-social-upload-url` | POST | Emite un POST prefirmado con límites de tamaño y tipo |
| `p3-social-create-post` | POST | Valida propietario, tipo, tamaño y contenido del adjunto y guarda la publicación |
| `p3-social-get-posts` | GET | Lista las publicaciones propias (paginación por cursor) con URLs prefirmadas de lectura |
| `p3-social-logout` | POST | Revoca la sesión en el servidor (`revocado_en`), así el token deja de servir antes de caducar |

**Ampliaciones**

| Función | Método | Propósito |
|---|---|---|
| `p3-social-register` | POST | Registro con comprobación de duplicados (409) y contraseña con hash PBKDF2 |
| `p3-social-search-users` | GET | Búsqueda por prefijo del nombre de usuario, sin distinguir mayúsculas; indica si ya sigues a cada resultado |
| `p3-social-follow` | POST / DELETE | Seguir / dejar de seguir (idempotente, sin seguirse a uno mismo) |
| `p3-social-get-feed` | GET | Timeline "Siguiendo": publicaciones de las cuentas seguidas, con su autor y URLs prefirmadas |

La multimedia nunca pasa por Lambda: el navegador sube directamente a S3 con un POST prefirmado y las funciones solo firman y verifican. El código compartido (conexión a la BD, validación de sesión, reglas de validación y respuestas) va en una única capa Lambda junto con PyMySQL y el certificado CA de RDS.

## Seguridad

**Autenticación y sesiones**
- Contraseñas con **PBKDF2-HMAC-SHA256** (600.000 iteraciones y sal de 16 bytes por usuario); comparación en tiempo constante
- Mismo error y tiempo similar para usuario inexistente y contraseña incorrecta (no se pueden enumerar usuarios)
- Tokens de sesión aleatorios de 256 bits; **en la BD solo se guarda su hash SHA-256**; caducan en 1 hora
- **Revocación en el servidor al cerrar sesión**; el navegador borra el token aunque la llamada falle
- **Bloqueo de la cuenta** durante 5 minutos tras 3 intentos fallidos
- La identidad del usuario sale siempre del token validado, nunca de datos enviados por el cliente

**Red y datos**
- **RDS sin acceso público**, accesible solo desde los security groups de la EC2 y de las Lambdas, con **TLS** y verificación del certificado y del nombre del host
- Usuario de BD propio para el backend: TLS obligatorio y solo permisos sobre datos (sin DDL); los cambios de esquema se aplican como migraciones con un usuario administrador
- Salida de las Lambdas limitada a MySQL (security group de RDS) y a HTTPS hacia la prefix list de S3
- Todo el SQL parametrizado (incluidos los patrones `LIKE` escapados de la búsqueda)

**Multimedia**
- **Bucket de S3 privado y cifrado** con Block Public Access; acceso solo con URLs prefirmadas de corta duración
- Las políticas del POST prefirmado imponen tamaño y tipo de archivo en el propio S3
- Adjuntos verificados en el servidor: prefijo del propietario, existencia, metadatos (`head_object`) y firma del archivo (magic bytes)

**Frontend y repositorio**
- CORS de cada URL de función y del bucket limitado al origen del frontend
- Renderizado a prueba de XSS (`textContent`, nunca `innerHTML`) y una **Content-Security-Policy** estricta (sin scripts ni estilos inline; `connect-src` limitado a las URLs de función de la app y al bucket), además de las cabeceras `nosniff`, `no-referrer` y anti-iframe
- Token de sesión en `sessionStorage`, nunca en URLs ni en logs
- Detección de secretos (gitleaks), lint (ruff) y tests (pytest) en el CI

## Estructura del repositorio

```
frontend/         web estática de Astro (la sirve Apache)
lambdas/          una carpeta por función + la capa compartida (layers/common)
sql/              esquema, seed de ejemplo y migraciones
apache/           plantilla de cabeceras de seguridad (CSP) para Apache
scripts/          build, despliegue, inventario y limpieza (bash + AWS CLI)
tests/            tests con pytest (boto3 y la base de datos simulados)
```

## Despliegue

Los recursos se crean una sola vez (AWS Academy Learner Lab: solo se puede usar el `LabRole` del laboratorio, así que no hay infraestructura como código). Los IDs reales están en un `infra.env` fuera de git (ver `infra.env.example`). El trabajo del día a día está automatizado:

| Script | Dónde se ejecuta | Qué hace |
|---|---|---|
| `scripts/build_layers.sh [--publicar]` | EC2 | Construye el zip de `p3-layer` (PyMySQL + CA de RDS + `common/`) y, opcionalmente, lo publica |
| `scripts/deploy_lambdas.sh [--capa N] [función…]` | EC2 / local | Actualiza el código de las funciones y, opcionalmente, la versión de la capa |
| `scripts/deploy_frontend.sh [ruta-dist]` | EC2 | Toma la web construida en local (`npm run build`, copiada a `~/y-dist`), comprueba `config.js`, la sincroniza con Apache e instala las cabeceras CSP |
| `scripts/inventario.sh [--md]` | EC2 / local | Inventario de solo lectura de todos los recursos `p3-*`; avisa de cualquier regla CORS no limitada al frontend |
| `scripts/limpieza.sh [--dry-run]` | local | Elimina todos los recursos `p3-*` en orden de dependencias y muestra un inventario final |

```bash
pip install -r requirements-dev.txt
pytest
ruff check . && ruff format --check .
cd frontend && npm run dev
```

## Qué cambiaría en producción

El backend usa URLs de función de Lambda porque lo exige el enunciado. En un entorno de producción:

- Pondría **API Gateway** delante de las funciones (throttling, un único autorizador y dominio propio)
- Añadiría **RDS Proxy** para agrupar las conexiones de las Lambdas, además de réplicas de lectura y Multi-AZ
- Serviría el frontend y la multimedia con **CloudFront**, con el frontend en S3 en lugar de EC2 y HTTPS de extremo a extremo
- Gestionaría las identidades con **Cognito** (MFA, recuperación de contraseña) y las credenciales de la BD con **Secrets Manager** (rotación)
- Añadiría **AWS WAF** y limitación de peticiones (sobre todo en login y registro), y guardaría la sesión en una cookie `HttpOnly` + `Secure` + `SameSite`
- Construiría el timeline "Siguiendo" con fan-out asíncrono (**SQS + Lambda**) y lo cachearía en **ElastiCache** a medida que crezca el grafo de seguidores
- Procesaría la multimedia de forma asíncrona con eventos de S3 (miniaturas, transcodificación de vídeo, eliminación de EXIF)
- Definiría todo como código (**Terraform / SAM**) y desplegaría con **GitHub Actions + OIDC**, con alarmas y dashboards en CloudWatch
