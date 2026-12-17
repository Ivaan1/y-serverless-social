---
title: "Y · Red social multimedia en AWS"
subtitle: "Práctica 3 · Programación de Servicios Distribuidos · Opción B"
lang: es
---

# Y · Red social multimedia en AWS

**Práctica 3 · Programación de Servicios Distribuidos · Opción B (arquitectura avanzada)**

**Autor:** Ivan Aranda Atoccsa · **Fecha:** 16/12/2026

## Índice

1. [Introducción](#1-introducción)
2. [Arquitectura](#2-arquitectura)
3. [Servicios y configuración](#3-servicios-y-configuración)
4. [Red y permisos](#4-red-y-permisos)
5. [Autenticación y sesiones](#5-autenticación-y-sesiones)
6. [Inventario de recursos p3-*](#6-inventario-de-recursos-p3-)
7. [Pruebas y evidencias](#7-pruebas-y-evidencias)
8. [Procedimiento de limpieza](#8-procedimiento-de-limpieza)
9. [Conclusiones](#9-conclusiones)

# 1. Introducción

Y es una aplicación de microblogging (al estilo de Twitter) construida en AWS con un backend serverless en Python, almacenamiento privado de multimedia y sesiones con token.

Permite registrarse, iniciar sesión, publicar texto con una imagen o un vídeo, buscar a otros usuarios, seguirlos y leer sus publicaciones en un timeline "Siguiendo". Se ha elegido la opción B completa del enunciado más cuatro ampliaciones funcionales (registro, búsqueda de usuarios, seguir / dejar de seguir y timeline "Siguiendo") y la mejora opcional de revocación de la sesión en el servidor.

Repositorio del proyecto: <https://github.com/Ivaan1/y-serverless-social>

# 2. Arquitectura

Se ha seguido la siguiente arquitectura:

![Arquitectura general de Y](img/01-arquitectura-y.svg)

*Figura 1. Arquitectura general de Y.*

Se han usado los siguientes servicios de AWS:

- **EC2:** sirve el frontend estático programado en Astro; se usa también para preparar la base de datos en RDS, construir la capa de Lambda y desplegar.
- **Lambda:** 10 funciones de responsabilidad única con URLs de función HTTPS y conectadas a la VPC.
- **RDS (MySQL):** solo con conexiones TLS y sin acceso público. Tablas: usuarios, publicaciones, sesiones y seguidores.
- **S3:** bucket privado de multimedia; subidas y descargas solo con URLs prefirmadas.
- **VPC:** security groups de mínimo privilegio, Gateway Endpoint de S3 y sin NAT Gateway.
- **CloudWatch:** logs de las funciones Lambda.

**Funciones base**

| Función                      | Método | Propósito                                                                                     |
| ---------------------------- | ------ | --------------------------------------------------------------------------------------------- |
| `p3-social-login`            | POST   | Verifica las credenciales, aplica el bloqueo y emite el token de sesión                       |
| `p3-social-validate-session` | GET    | Valida el token (existe, no ha caducado y no está revocado)                                   |
| `p3-social-upload-url`       | POST   | Emite un POST prefirmado con límites de tamaño y tipo                                         |
| `p3-social-create-post`      | POST   | Valida propietario, tipo, tamaño y contenido del adjunto y guarda la publicación              |
| `p3-social-get-posts`        | GET    | Lista las publicaciones propias (paginación por cursor) con URLs prefirmadas de lectura       |
| `p3-social-logout`           | POST   | *(Mejora opcional)* Revoca la sesión en el servidor (`revocado_en`), así el token deja de servir antes de caducar |

**Ampliaciones**

| Función                  | Método        | Propósito                                                                                                   |
| ------------------------ | ------------- | ----------------------------------------------------------------------------------------------------------- |
| `p3-social-register`     | POST          | Registro con comprobación de duplicados (409) y contraseña con hash PBKDF2                                  |
| `p3-social-search-users` | GET           | Búsqueda por prefijo del nombre de usuario, sin distinguir mayúsculas; indica si ya sigues a cada resultado |
| `p3-social-follow`       | POST / DELETE | Seguir / dejar de seguir (idempotente, sin seguirse a uno mismo)                                            |
| `p3-social-get-feed`     | GET           | Timeline "Siguiendo": publicaciones de las cuentas seguidas, con su autor y URLs prefirmadas                |

Los ficheros subidos al bucket nunca pasan por Lambda: el navegador sube directamente a S3 con un POST prefirmado y las funciones solo firman y verifican. El código compartido va en una única capa Lambda junto con PyMySQL y el certificado CA de RDS.

## 2.1 Decisiones de diseño

| Decisión                                                 | Motivo                                                                                                                                      |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| URLs de función en lugar de API Gateway                  | Es el diseño de referencia del enunciado y requiere menos configuración. API Gateway queda como mejora (§9.1).                              |
| Lambdas dentro de la VPC                                 | RDS no tiene acceso público: las funciones tienen que estar en la misma red para llegar a ella.                                             |
| Gateway Endpoint de S3 sin NAT Gateway                   | Una Lambda en la VPC no tiene salida a Internet. El endpoint le da acceso a S3 sin salir de la red de AWS y sin el coste de un NAT Gateway. |
| Frontend estático (Astro)                                | Apache solo sirve ficheros; un build estático no necesita Node en el servidor.                                                              |
| Multimedia directa navegador ↔ S3                        | Evita el límite de tamaño de las peticiones a Lambda (6 MB) y el coste de pasar vídeos de 50 MiB por una función.                           |
| Una sola capa con PyMySQL, el certificado CA y `common/` | El código compartido (conexión, sesión, validaciones) se escribe y despliega una vez y lo usan las 10 funciones.                            |

# 3. Servicios y configuración

## 3.1 EC2 y Apache

La instancia usa Ubuntu 24.04 LTS con Apache 2.4, una Elastic IP y el perfil `LabInstanceProfile`, que le da credenciales de AWS sin guardarlas en el disco.

Además de servir el frontend, se usa para preparar la base de datos en RDS (conexión MySQL sobre TLS), construir y publicar la capa de Lambda (`build_layers.sh`) y desplegar el frontend (`deploy_frontend.sh`).

![Configuración de la instancia EC2](img/02-ec2-confgs.png)

![Configuración de la instancia EC2](img/03-ec2-confgs3.png)

![Configuración de la instancia EC2](img/04-ec2-confs2.png)

*Figura 2. Configuración de la instancia EC2.*

![Elastic IP de la EC2](img/05-ec2-ip.png)

*Figura 3. Elastic IP asociada a la EC2.*

![Instalación de paquetes](img/06-ec2-cmd.png)

*Figura 4. Instalación de paquetes en la EC2: Apache, cliente MySQL, Python, venv, zip, unzip y git.*

![Apache en la Elastic IP](img/07-apache-ec2.png)

*Figura 5. Apache respondiendo en la Elastic IP de la EC2.*

![git clone en la EC2](img/08-clone-repo-ec2.png)

*Figura 6. `git clone` del repositorio en la EC2.*

## 3.2 RDS MySQL

Instancia `p3-rds` de MySQL, Single-AZ, de tamaño reducido y **sin acceso público**: solo acepta conexiones desde los security groups de la EC2 y de las Lambdas.

- **Conexión con TLS:** las Lambdas conectan con PyMySQL indicando el certificado CA de AWS (`global-bundle.pem`, incluido en la capa), así que se verifica el certificado del servidor y su nombre.
- **Usuario de la aplicación `p3_app`:** las Lambdas no usan el usuario administrador, sino uno propio con `REQUIRE SSL` y solo permisos sobre datos (`SELECT`, `INSERT`, `UPDATE`, `DELETE`). No puede crear ni borrar tablas; los cambios de esquema se aplican desde la EC2 con el administrador.

**Modelo de datos**

```mermaid
erDiagram
    usuarios ||--o{ sesiones : abre
    usuarios ||--o{ publicaciones : publica
    usuarios ||--o{ seguidores : sigue
    usuarios {
        INT id PK
        VARCHAR username UK "máx. 30"
        VARBINARY password_hash "PBKDF2, 32 bytes"
        VARBINARY salt "16 bytes"
        INT iteraciones
        TINYINT intentos_fallidos
        DATETIME bloqueado_hasta
        DATETIME creado_en
    }
    sesiones {
        BIGINT id PK
        INT usuario_id FK
        CHAR token_hash UK "SHA-256 hex"
        DATETIME creado_en
        DATETIME expira_en
        DATETIME revocado_en "NULL si activa"
    }
    publicaciones {
        BIGINT id PK
        INT usuario_id FK
        VARCHAR texto "máx. 1000"
        VARCHAR media_key "users/id/uuid.ext"
        VARCHAR media_tipo
        DATETIME creado_en
    }
    seguidores {
        INT seguidor_id PK
        INT seguido_id PK
        DATETIME creado_en
    }
```

- `publicaciones` tiene un índice `(usuario_id, creado_en DESC, id DESC)` para listar las publicaciones de un usuario de la más reciente a la más antigua sin recorrer la tabla.
- Restricciones `CHECK`: el texto no puede estar vacío, `media_key` y `media_tipo` van siempre juntos y el tipo solo puede ser JPEG, PNG, WebP o MP4.
- En `seguidores`, la clave primaria `(seguidor_id, seguido_id)` impide seguir dos veces a la misma cuenta.

![Resumen de la instancia RDS](img/09-rds.png)

*Figura 7. Resumen de la instancia RDS `p3-rds`.*

![Reglas de entrada de p3-rds](img/10-captura-20261216231211.png)

*Figura 8. Reglas de entrada de `p3-rds`: solo admite `launch-wizard-4` (EC2) y `p3-lambda`.*

![Conexión a RDS desde la EC2](img/11-conexion-al-rds.png)

*Figura 9. Conexión a RDS desde la EC2 con TLS.*

![Usuario p3_app](img/12-app-user.png)

*Figura 10. Creación del usuario `p3_app` y sus permisos.*

## 3.3 S3

Bucket `p3-s3-ivan-y` con **Block Public Access** activado y cifrado **SSE-S3**. Ningún objeto es público: el navegador solo accede con URLs prefirmadas que generan las Lambdas.

- Los ficheros se guardan en `users/<usuario_id>/<uuid>.<ext>`. El identificador lo pone la Lambda a partir del token, no el cliente.
- **Lectura:** `get-posts` y `get-feed` devuelven URLs prefirmadas de lectura de 5 minutos.
- **CORS:** solo permite `POST` y `GET` desde el origen del frontend.

![Configuración del bucket](img/13-bucket-s3.png)

*Figura 11. Configuración general del bucket `p3-s3-ivan-y`.*

![CORS del bucket](img/14-cors-bucket-s3.png)

*Figura 12. CORS del bucket.*

## 3.4 Lambda

Las 10 funciones comparten la misma configuración:

| Parámetro | Valor |
|---|---|
| Runtime | Python 3.12 |
| Rol | `LabRole` (no se pueden crear roles en el laboratorio) |
| Red | VPC predeterminada, sus subredes y el security group `p3-lambda` |
| Capa | `p3-layer` (PyMySQL + `global-bundle.pem` + paquete `common/`) |
| Variables de entorno | `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` y, en las que usan S3, `BUCKET_NAME` |
| Acceso | URL de función HTTPS (auth `NONE`; la autenticación la hace el código con el token) con CORS limitado al frontend |

Todas las funciones tienen 256 MB de memoria, salvo `p3-social-login` y `p3-social-register`, que tienen 512 MB: ambas calculan el hash PBKDF2 (600.000 iteraciones), y en Lambda más memoria implica más CPU, lo que reduce el tiempo de respuesta.

**Capa compartida.** PyMySQL no viene incluido en Lambda, así que se instala con `pip` en la EC2 (con la misma versión de Python que el runtime) y se empaqueta junto con el certificado CA de RDS y el paquete `common/` en una sola capa, `p3-layer`. `common/` contiene lo que usan al menos dos funciones: conexión a la base de datos, validación de la sesión, validaciones, errores y respuestas JSON. El proceso está automatizado en el script `build_layers.sh`. La versión 1 (solo PyMySQL y el certificado) se construyó a mano para validar la conexión, y la versión 2, que añade `common/`, es la que usan todas las funciones.

![Script build_layers.sh](img/15-captura-20261216230126.png)

*Figura 13. Script `build_layers.sh` ([ver en el repositorio](https://github.com/Ivaan1/y-serverless-social/blob/main/scripts/build_layers.sh)).*

![Ejecución de build_layers.sh](img/16-build-layers-ec2.png)

*Figura 14. Ejecución de `build_layers.sh` en la EC2.*

**Conexión reutilizada.** La conexión a RDS se crea fuera del handler y se reutiliza entre invocaciones del mismo entorno de ejecución (con `ping(reconnect=True)`), en lugar de abrir una conexión nueva en cada petición.

**Responsabilidades y servicios que usa cada función**

| Función | Método | RDS | S3 |
|---|---|---|---|
| `p3-social-login` | POST | Sí | No |
| `p3-social-validate-session` | GET | Sí | No |
| `p3-social-upload-url` | POST | Sí | Sí |
| `p3-social-create-post` | POST | Sí | Sí |
| `p3-social-get-posts` | GET | Sí | Sí |
| `p3-social-logout` | POST | Sí | No |
| `p3-social-register` | POST | Sí | No |
| `p3-social-search-users` | GET | Sí | No |
| `p3-social-follow` | POST / DELETE | Sí | No |
| `p3-social-get-feed` | GET | Sí | Sí |

![Funciones Lambda](img/17-captura-20261216230611.png)

*Figura 15. Las funciones Lambda del proyecto. `p3-test-db` solo se usó para probar la conexión.*

![VPC de las Lambdas](img/18-captura-20261216230729.png)

*Figura 16. Configuración de VPC de las Lambdas: subredes y security group `p3-lambda`.*

![Capa p3-layer versión 2](img/19-captura-20261216230819.png)

*Figura 17. Versión 2 de la capa `p3-layer`.*

![Versiones de la capa](img/20-captura-20261216230946.png)

*Figura 18. Versiones de la capa `p3-layer` (ID de cuenta oculto).*

![Security group p3-lambda](img/21-sg-lambda-con-s3.png)

*Figura 19. Security group `p3-lambda`.*

## 3.5 Frontend

El frontend está hecho con **Astro** y se genera como web estática (`npm run build`). Se construye en el equipo local para no instalar Node.js en la EC2 y mantener la instancia con el mínimo software necesario. Se copia a la EC2 con WinSCP y el script [`deploy_frontend.sh`](https://github.com/Ivaan1/y-serverless-social/blob/main/scripts/deploy_frontend.sh) lo instala en `/var/www/html`.

- No hay backend en Apache: el JavaScript del navegador llama directamente a las URLs de función, que están en `config.js`. Estas URLs son públicas por diseño; la protección está en el token y en el CORS.
- El token de sesión se guarda en `sessionStorage`: se borra al cerrar la pestaña y nunca va en la URL.
- La validación del formulario (longitud, tipo y tamaño del archivo) es solo una ayuda: la validación real está en Lambda y en S3.

Pantallas: inicio de sesión, registro, "Mis publicaciones" con el formulario de publicación, "Siguiendo" y búsqueda de usuarios.

![Pantalla de inicio de sesión](img/22-100-49-131-131-login.png)

*Figura 20. Pantalla de inicio de sesión.*

![Pantalla de inicio](img/23-100-49-131-131-inicio.png)

*Figura 21. Pantalla de inicio ("Mis publicaciones").*

![Buscador de usuarios](img/24-100-49-131-131-buscar.png)

*Figura 22. Buscador de usuarios.*

# 4. Red y permisos

Todo se despliega en la **VPC predeterminada**, sin NAT Gateway. La EC2 está en una subred pública (tiene Elastic IP); las Lambdas y RDS no son accesibles desde Internet.

```mermaid
flowchart LR
    I(("Internet"))
    subgraph VPC["VPC predeterminada"]
        EC2["EC2<br/>launch-wizard-4"]
        L["Lambdas<br/>p3-lambda"]
        RDS[("RDS<br/>p3-rds")]
        GWE["Gateway Endpoint S3"]
    end
    S3[("S3")]
    I -- "80 (web) · 22 (solo IP del alumno)" --> EC2
    EC2 -- "3306" --> RDS
    L -- "3306" --> RDS
    L -- "443 · prefix list de S3" --> GWE --> S3
```

## 4.1 Security groups

| Security group    | Asociado a | Entrada                                                    | Salida                                    |
| ----------------- | ---------- | ---------------------------------------------------------- | ----------------------------------------- |
| `launch-wizard-4` | EC2        | 80 desde cualquier origen · 22 solo desde la IP del alumno | Por defecto                               |
| `p3-lambda`       | Lambdas    | **Ninguna**                                                | 3306 → `p3-rds` · 443 → prefix list de S3 |
| `p3-rds`          | RDS        | 3306 solo desde el SG de la EC2 y `p3-lambda`              | —                                         |

Se aplica el **mínimo privilegio**: las reglas hacen referencia a otros security groups en lugar de a rangos de IP, así que solo las instancias de esos grupos pueden conectar. Las Lambdas no necesitan ninguna regla de entrada (las URLs de función no pasan por el security group), y su salida está limitada a lo único que usan: MySQL y S3.

El security group de la EC2 conserva el nombre que le asignó el asistente de creación (`launch-wizard-4`), ya que el nombre de un security group no se puede cambiar; está etiquetado como `p3-sg-ec2`.

![Reglas de entrada de p3-rds](img/25-captura-20261216232416.png)

*Figura 23. Reglas de entrada de `p3-rds`.*

![Reglas de salida de p3-lambda](img/26-captura-20261216232446.png)

*Figura 24. Reglas de salida de `p3-lambda`.*

![Reglas de entrada de launch-wizard-4](img/27-captura-20261216232544.png)

*Figura 25. Reglas de entrada de `launch-wizard-4` (EC2).*

## 4.2 IAM

En el Learner Lab no se pueden crear roles ni usuarios de IAM, así que todo usa los que da el laboratorio:

- **Lambdas:** rol `LabRole`.
- **EC2:** perfil de instancia `LabInstanceProfile` (con `LabRole`), para usar la AWS CLI desde la EC2 al publicar la capa y ejecutar los scripts.

`LabRole` tiene más permisos de los necesarios. En producción cada función tendría su propio rol con solo los permisos que usa (por ejemplo, `s3:PutObject` solo para `upload-url`).

## 4.3 Gateway Endpoint de S3

Las Lambdas conectadas a una VPC solo tienen IP privada y, sin NAT Gateway, no pueden salir a Internet. Para que puedan llamar a S3 (`head_object` en `create-post`) se crea el **Gateway Endpoint** `p3-s3-endpoint` y se asocia a las tablas de rutas de las subredes de las Lambdas. Así, el tráfico hacia S3 va por la red de AWS, sin pasar por Internet y sin coste adicional.

Las URLs prefirmadas no necesitan el endpoint: las firma boto3 localmente, sin llamar a S3, y luego las usa el navegador desde Internet.

![Creación del Gateway Endpoint](img/28-endpoint.png)

*Figura 26. Creación del Gateway Endpoint `p3-s3-endpoint`.*

![Servicio y tabla de rutas del endpoint](img/29-endpoint3.png)

*Figura 27. Servicio y tabla de rutas asociados al endpoint.*

![Tabla de rutas](img/30-tablas-de-enrutamiento.png)

*Figura 28. Tabla de rutas con la ruta hacia S3 a través del endpoint.*

## 4.4 CORS y cabeceras de seguridad

**CORS.** Cada URL de función y el bucket solo aceptan peticiones del origen del frontend (`http://<Elastic IP>`). Durante el desarrollo se permitió también `http://localhost:4321` y se quitó al terminar, como pide el enunciado. `inventario.sh` comprueba que ningún CORS permite otro origen.

**Cabeceras de seguridad en Apache** (`apache/y-security.conf`):

| Cabecera | Para qué sirve |
|---|---|
| `Content-Security-Policy` | El navegador solo ejecuta scripts y estilos del propio servidor (sin código inline) y solo hace peticiones a las URLs de función de la app y al bucket. Es una segunda barrera contra XSS. |
| `X-Content-Type-Options: nosniff` | El navegador no interpreta un fichero con un tipo distinto del declarado. |
| `Referrer-Policy: no-referrer` | La URL de la página no se envía a Lambda ni a S3. |
| `X-Frame-Options: DENY` | Nadie puede incrustar la web en un iframe (clickjacking). |

![Cabeceras de seguridad](img/31-captura-20261216233545.png)

*Figura 29. Cabeceras de seguridad en la respuesta de Apache.*

![CORS de una URL de función](img/32-captura-20261216233649.png)

*Figura 30. CORS de la URL de función de `p3-social-validate-session`: solo el origen de la Elastic IP, la cabecera `authorization` y el método `GET`.*

# 5. Autenticación y sesiones

**Contraseñas.** Se guardan con **PBKDF2-HMAC-SHA256**, una sal aleatoria de 16 bytes por usuario y 600.000 iteraciones (referencia de OWASP).

**Login.** Si el usuario no existe o la contraseña es incorrecta, la respuesta es la misma (401, "credenciales incorrectas").

**Bloqueo temporal.** Cada fallo suma un intento en `usuarios.intentos_fallidos`. Al tercer fallo seguido se rellena `bloqueado_hasta` con la hora actual más 5 minutos y, mientras dure, cualquier intento responde **423** con la cabecera `Retry-After`, aunque la contraseña sea correcta. Un login correcto pone el contador a cero.

**Token de sesión.** Un login correcto genera un token aleatorio de 256 bits (`secrets.token_urlsafe(32)`). El token solo viaja en esa respuesta; en la tabla `sesiones` se guarda **solo su SHA-256**, junto con la fecha de caducidad (1 hora). Si alguien leyera la base de datos, no podría usar los hashes como tokens.

**Validación.** Todas las funciones privadas reciben el token en la cabecera `Authorization: Bearer` y lo validan con la misma función de la capa (`common.auth.validate_session`): el token tiene que existir, no haber caducado y no estar revocado. La identidad del usuario sale siempre del token: ninguna función acepta un `usuario_id` enviado por el cliente.

![Tabla usuarios](img/33-captura-20261216234535.png)

*Figura 31. Tabla `usuarios`: hash y sal en binario, sin contraseñas en claro.*

![Tabla sesiones](img/34-captura-20261216234607.png)

*Figura 32. Tabla `sesiones`: solo se guarda el hash SHA-256 de cada token.*

# 6. Inventario de recursos p3-*

Con la AWS CLI se ha creado un script, [`inventario.sh`](https://github.com/Ivaan1/y-serverless-social/blob/main/scripts/inventario.sh), que muestra la configuración de todos los recursos usados en la práctica. `p3-test-db` es una función de diagnóstico que solo se usó para probar la conexión de Lambda con RDS y S3.

![Ejecución de inventario.sh](img/35-captura-20261217000440.png)

*Figura 33. Ejecución de `inventario.sh --md`.*

Salida del script:

### EC2

| Instancia | Nombre | Tipo | Estado | IP pública | Security groups | Perfil IAM |
| --- | --- | --- | --- | --- | --- | --- |
| i-06b5b5937147055de | p3-ec2 | t3.small | running | 100.49.131.131 | launch-wizard-4 | LabInstanceProfile |

### Elastic IP

| IP | Asignación | Instancia |
| --- | --- | --- |
| 100.49.131.131 | eipalloc-055ae2dda68c43404 | i-06b5b5937147055de |

### Security group launch-wizard-4 (sg-08de09c6a1a619fb7)

| Sentido | Protocolo | Desde | Hasta | Origen / destino | Descripción |
| --- | --- | --- | --- | --- | --- |
| Salida | todos | todos | -1 | 0.0.0.0/0 | - |
| Entrada | tcp | 22 | 22 | 90.75.x.x/32 | - |
| Entrada | tcp | 80 | 80 | 0.0.0.0/0 | - |

### Security group p3-lambda (sg-06d7668d74d9d33b3)

| Sentido | Protocolo | Desde | Hasta | Origen / destino | Descripción |
| --- | --- | --- | --- | --- | --- |
| Salida | tcp | 443 | 443 | pl-63a5400a | - |
| Salida | tcp | 3306 | 3306 | sg-0e883610b92ba0b53 | p3-rds |

### Security group p3-rds (sg-0e883610b92ba0b53)

| Sentido | Protocolo | Desde | Hasta | Origen / destino | Descripción |
| --- | --- | --- | --- | --- | --- |
| Entrada | tcp | 3306 | 3306 | sg-06d7668d74d9d33b3 | - |
| Entrada | tcp | 3306 | 3306 | sg-08de09c6a1a619fb7 | - |

### RDS

| Instancia | Motor | Versión | Clase | Multi-AZ | Acceso público | Cifrado | GiB | Estado | Security groups |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| p3-rds | mysql | 8.4.11 | db.t4g.micro | False | False | True | 20 | available | sg-0e883610b92ba0b53 |

### S3

| Bucket | Bloqueo público (ACLs · ignorar ACLs · política · restringir) | Cifrado |
| --- | --- | --- |
| p3-s3-ivan-y | True · True · True · True | AES256 |

### S3 · CORS

| Orígenes | Métodos | Cabeceras | Max-Age |
| --- | --- | --- | --- |
| http://100.49.131.131 | POST,GET | * | 3000 |

### Gateway Endpoint de S3

| Endpoint | Nombre | Servicio | Tipo | Estado | Tablas de rutas |
| --- | --- | --- | --- | --- | --- |
| vpce-0bba02533cede338b | p3-s3-endpoint | com.amazonaws.us-east-1.s3 | Gateway | available | rtb-0055ab422a455ac38 |

### Capa p3-layer

| Versión | Creada | Runtime | Descripción |
| --- | --- | --- | --- |
| 2 | 2026-12-14T19:59:22.359+0000 | python3.12 | PyMySQL + global-bundle.pem + common (commit 31f1535) |
| 1 | 2026-12-14T18:01:06.154+0000 | python3.12 | - |

### Funciones Lambda

| Función | Runtime | MB | Timeout (s) | Rol | Subredes | Security groups | Capas |
| --- | --- | --- | --- | --- | --- | --- | --- |
| p3-social-create-post | python3.12 | 256 | 15 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-follow | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-get-feed | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-get-posts | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-login | python3.12 | 512 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-logout | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-register | python3.12 | 512 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-search-users | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-upload-url | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-social-validate-session | python3.12 | 256 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:2 |
| p3-test-db | python3.12 | 128 | 10 | LabRole | 2 | sg-06d7668d74d9d33b3 | p3-layer:1 |

### URLs de función · CORS

| Función | Autenticación | Orígenes | Métodos |
| --- | --- | --- | --- |
| p3-social-create-post | NONE | http://100.49.131.131 | POST |
| p3-social-follow | NONE | http://100.49.131.131 | POST,DELETE |
| p3-social-get-feed | NONE | http://100.49.131.131 | GET |
| p3-social-get-posts | NONE | http://100.49.131.131 | GET |
| p3-social-login | NONE | http://100.49.131.131 | POST |
| p3-social-logout | NONE | http://100.49.131.131 | POST |
| p3-social-register | NONE | http://100.49.131.131 | POST |
| p3-social-search-users | NONE | http://100.49.131.131 | GET |
| p3-social-upload-url | NONE | http://100.49.131.131 | POST |
| p3-social-validate-session | NONE | http://100.49.131.131 | GET |
| p3-test-db | sin URL | - | - |

### CloudWatch Logs

Todos los grupos `/aws/lambda/p3-*` tienen una retención de 7 días:

| Grupo | Retención (días) |
| --- | --- |
| /aws/lambda/p3-social-create-post | 7 |
| /aws/lambda/p3-social-follow | 7 |
| /aws/lambda/p3-social-get-feed | 7 |
| /aws/lambda/p3-social-get-posts | 7 |
| /aws/lambda/p3-social-login | 7 |
| /aws/lambda/p3-social-logout | 7 |
| /aws/lambda/p3-social-register | 7 |
| /aws/lambda/p3-social-search-users | 7 |
| /aws/lambda/p3-social-upload-url | 7 |
| /aws/lambda/p3-social-validate-session | 7 |
| /aws/lambda/p3-test-db | 7 |

# 7. Pruebas y evidencias

| # | Prueba | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Acceso a Apache | 200 y cabeceras de seguridad | ✅ |
| 2 | Conectividad Lambda → RDS | Login correcto y log en CloudWatch | ✅ |
| 3 | Conectividad Lambda → S3 | `create-post` verifica el adjunto con `head_object` | ✅ |
| 4 | Acceso directo a S3 sin firma | `AccessDenied` | ✅ |
| 5 | URL prefirmada válida | Subida y visualización correctas | ✅ |
| 6 | Login correcto e incorrecto | 200 / 401 | ✅ |
| 7 | Publicación de texto, imagen y vídeo | 201 y filas en RDS | ✅ |
| 8 | Listado privado con dos usuarios | Cada uno ve solo lo suyo | ✅ |
| 9 | Logout y petición sin token | Token borrado y 401 | ✅ |
| 10 | Token inválido, caducado o revocado | 401 | ✅ |
| 11 | Bloqueo temporal | 3 fallos → 423 → desbloqueo a los 5 min | ✅ |
| 12 | Archivo fuera de límites | Rechazo de S3 / Lambda | ✅ |
| 13 | Adjunto de otro usuario | 400 | ✅ |
| A1 | Registro y usuario duplicado | 201 / 409 | ✅ |
| A2 | Búsqueda de usuarios | Resultados por prefijo | ✅ |
| A3 | Seguir / dejar de seguir | 200 y fila en `seguidores` | ✅ |
| A4 | Timeline "Siguiendo" | Solo cuentas seguidas | ✅ |

## Prueba 1 · Acceso a Apache

La web carga desde la Elastic IP y Apache devuelve 200 con las cabeceras de seguridad.

![Acceso a Apache](img/36-captura-20261217001029.png)

*Figura 34. Apache responde 200 con las cabeceras de seguridad.*

## Prueba 2 · Conectividad Lambda → RDS

El login consulta la tabla `usuarios` e inserta la sesión en RDS: si responde 200 con un token, la Lambda llega a la base de datos por la VPC y con TLS.

![Logs de p3-social-login](img/37-captura-20261217001203.png)

*Figura 35. Logs de CloudWatch de `p3-social-login`: login correcto contra RDS.*

## Prueba 3 · Conectividad Lambda → S3

Al publicar con adjunto, `create-post` llama a `head_object` y lee los primeros bytes del archivo en S3 a través del Gateway Endpoint. Si la publicación se crea (201), la Lambda llega a S3 sin NAT Gateway.

![Petición a upload-url](img/38-captura-20261217001341.png)

![Respuesta de upload-url](img/39-captura-20261217001349.png)

*Figura 36. `p3-social-upload-url` responde 200 con el POST prefirmado para una imagen JPEG.*

## Prueba 4 · Acceso directo a S3 denegado

Abriendo en el navegador la URL de un objeto del bucket **sin firma** (`https://p3-s3-ivan-y.s3.amazonaws.com/users/<id>/<uuid>.png`), S3 responde `AccessDenied`.

![Acceso sin firma denegado](img/40-captura-20261217001524.png)

*Figura 37. Acceso a un objeto sin firma: `AccessDenied`.*

## Prueba 6 · Login correcto e incorrecto

Con la contraseña correcta, `login` responde **200** con el token; con una incorrecta, **401** con el mensaje "credenciales incorrectas" (el mismo que para un usuario que no existe).

![Login incorrecto](img/41-captura-20261217001740.png)

![Login incorrecto](img/42-captura-20261217001748.png)

*Figura 38. Login con contraseña incorrecta: 401.*

![Login correcto](img/43-captura-20261217001840.png)

*Figura 39. Login correcto: 200 con el token de sesión.*

## Prueba 7 · Publicación de texto, imagen y vídeo

Se publican tres mensajes: solo texto, con imagen y con vídeo MP4. Los tres se guardan en RDS con su clave de S3.

![Publicación con vídeo](img/44-captura-20261217002005.png)

*Figura 40. Publicación con vídeo.*

![Publicación con imagen](img/45-captura-20261217002032.png)

*Figura 41. Publicación con imagen.*

![Publicación de solo texto](img/46-captura-20261217002050.png)

*Figura 42. Publicación de solo texto.*

![Publicaciones en RDS](img/47-captura-20261217002151.png)

*Figura 43. Las tres publicaciones en la tabla `publicaciones`.*

## Prueba 9 · Logout y rechazo de peticiones sin token

Al cerrar sesión, `logout` responde 200, revoca la sesión en el servidor, el token desaparece de `sessionStorage` y la web vuelve al login. Una petición privada con ese token, o sin token, responde **401**.

![Logout](img/48-captura-20261217002530.png)

*Figura 44. `p3-social-logout` responde 200.*

![Token revocado](img/49-evidencia-logout.png)

*Figura 45. Token copiado de una sesión abierta: después del logout, usarlo con curl devuelve 401 Unauthorized.*

## Prueba 11 · Bloqueo temporal

Tres contraseñas incorrectas seguidas responden 401; el cuarto intento, incluso con la contraseña correcta, responde **423** con `Retry-After`. Pasados 5 minutos, el login vuelve a funcionar.

![Cuenta bloqueada](img/50-captura-20261217002722.png)

*Figura 46. Cuenta bloqueada tras tres intentos fallidos: 423.*

## Prueba 12 · Archivo fuera de límites

- Un tipo no permitido (por ejemplo, un script `.py`) lo rechaza `upload-url` con **400**.
- Un archivo mayor del límite lo rechaza `upload-url` con **400** (tamaño declarado), y si se intentara saltar esa validación, lo rechazaría S3 con `EntityTooLarge` por la condición `content-length-range` del POST prefirmado.

![Rechazo en el frontend](img/51-captura-20261217002913.png)

*Figura 47. El frontend rechaza el archivo antes de enviarlo. Es solo una ayuda al usuario: la validación real está en Lambda y en S3.*

![Tipo no permitido](img/52-captura-20261217003315.png)

*Figura 48. `upload-url` rechaza un tipo no permitido: solo admite JPEG, PNG, WebP o MP4.*

![Imagen demasiado grande](img/53-captura-20261217003328.png)

*Figura 49. Imagen por encima del máximo de 10 MiB: rechazada.*

![Vídeo demasiado grande](img/54-captura-20261217003352.png)

*Figura 50. Vídeo por encima del máximo de 50 MiB: rechazado.*

## Tests automáticos

El repositorio incluye 218 tests con **pytest** que prueban la lógica de cada función y del código compartido con la base de datos y S3 simulados, además de **ruff** (estilo y análisis de seguridad) y **gitleaks** (búsqueda de secretos). Se ejecutan en GitHub Actions en cada push.

![Tests en GitHub Actions](img/55-captura-20261217003545.png)

*Figura 51. Tests, ruff y gitleaks en GitHub Actions.*

# 8. Procedimiento de limpieza

Tras la evaluación se ejecuta `./scripts/limpieza.sh` **desde el equipo local** (no desde la EC2, porque el script la termina). Primero muestra qué va a borrar y pide escribir `BORRAR` para continuar; con `--dry-run` solo muestra los comandos, sin ejecutarlos. El orden importa por las dependencias entre recursos:

1. URLs de función y funciones Lambda `p3-*`.
2. Versiones de la capa `p3-layer`.
3. Grupos de logs de CloudWatch `/aws/lambda/p3-*`.
4. Bucket de S3 (se vacía y se borra).
5. Gateway Endpoint de S3.
6. RDS sin snapshot final. **Hay que borrarla, no solo detenerla:** una RDS detenida sigue cobrando el almacenamiento y AWS la vuelve a arrancar a los 7 días.
7. EC2 (terminar) y **liberar la Elastic IP**, que cobra si queda reservada sin instancia.
8. Security groups: primero se revocan sus reglas, porque se referencian entre sí y ninguno se podría borrar. El de las Lambdas puede tardar hasta unos 20 minutos, hasta que AWS libera sus interfaces de red; el script reintenta.
9. Key pair (y la copia local de la clave `.pem`).

Al final ejecuta el inventario, que debe mostrar todos los recursos como "no encontrado".

![Previsualización de la limpieza](img/56-captura-20261217004521.png)

*Figura 52. Previsualización de la limpieza con `limpieza.sh --dry-run`.*

# 9. Conclusiones

Es, de lejos, la práctica que más me ha gustado. Es lo más cercano que he hecho a un trabajo real de DevSecOps: no se trataba solo de programar, sino de montar la infraestructura, conectarla de forma segura y demostrar que funciona. Hoy en día la mayoría de servicios se despliegan en la nube, y tiene sentido: no dependes de las limitaciones de memoria o procesador de una máquina concreta, pagas por lo que usas y cada pieza puede escalar por separado.

Lo que más he aprendido ha sido la parte de red. Los dos problemas más largos de resolver fueron dos *timeouts*: la Lambda no llegaba a RDS porque su security group no tenía regla de salida, y después no llegaba a S3 porque la salida no permitía el puerto 443. Ninguno daba un error claro, solo un tiempo de espera agotado, y los dos me obligaron a entender cómo funcionan de verdad los security groups (con estado, por referencia entre grupos), por qué una Lambda en una VPC pierde la salida a Internet y para qué sirve el Gateway Endpoint. También me ha servido para ver la seguridad como algo que se diseña desde el principio y no al final: mínimo privilegio en la red y en la base de datos, contraseñas con PBKDF2, tokens guardados solo como hash, bucket privado con URLs prefirmadas y validación en varias capas (frontend, Lambda y S3).

La parte que menos me ha convencido es la de usar Lambda como backend completo con una base de datos relacional. Cada función abre su propia conexión con RDS, y con mucho tráfico eso puede saturar la base de datos; además, hay que repetir la misma configuración (VPC, capa, variables, CORS) en diez funciones. Si hubiera sido un proyecto propio, con libertad para elegir y acceso completo a AWS, habría hecho algunas cosas de otra forma, como explico a continuación.

## 9.1 Qué cambiaría ante un aumento de usuarios

- **Backend:** una API en contenedores (por ejemplo, ECS detrás de un balanceador) con un pool de conexiones a la base de datos, o mantener Lambda pero añadiendo **RDS Proxy** para que las funciones compartan conexiones.
- **API Gateway** delante de las funciones, en lugar de las URLs de función: limitación de peticiones (*throttling*), un único punto de autenticación y protección con **AWS WAF**.
- **Base de datos:** RDS Multi-AZ para tener alta disponibilidad y réplicas de lectura para el timeline, que es la consulta más frecuente.
- **CloudFront** delante del frontend y de S3: HTTPS en toda la web, caché cerca de los usuarios y menos carga en la EC2. El frontend estático podría servirse directamente desde S3, sin necesidad de la EC2.
- **Caché (ElastiCache/Redis)** para los timelines y las sesiones, y colas (SQS) para procesar tareas pesadas, como generar miniaturas de imágenes o comprimir vídeos, sin bloquear las peticiones.
- **Seguridad y operación:** un rol de IAM propio para cada función, credenciales de la base de datos en **Secrets Manager**, gestión de usuarios con **Cognito**, toda la infraestructura definida como código con **Terraform** y despliegue automático desde GitHub Actions autenticado con **OIDC**, sin credenciales guardadas.

Aun con las limitaciones del laboratorio, el resultado es una aplicación completa y segura, y me llevo una base muy sólida para seguir trabajando con AWS.
