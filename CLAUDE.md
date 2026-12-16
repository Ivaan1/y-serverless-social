# CLAUDE.md — Y

Contexto del proyecto para Claude Code. Léelo entero antes de cualquier tarea.

## Qué es

**Y** es una red social de microblogging (inspirada en X/Twitter) desplegada sobre AWS. Es la **Práctica 3 de Programación de Servicios Distribuidos**, resuelta con la **Opción B (arquitectura avanzada)**. También es un proyecto de portfolio, así que la calidad del código y de la documentación importa tanto como que funcione.

Documento de diseño completo: @private/PROPUESTA.md (no se sube al repositorio)
Enunciado original: `private/enunciado.pdf` (no se sube al repositorio).

## Restricciones del enunciado (no negociables)

Estas decisiones vienen impuestas. **No propongas alternativas a ellas** salvo que te lo pida; las alternativas van en la §17 de la propuesta y en la memoria.

- **EC2**: Ubuntu + **Apache**. Sirve el frontend y se usa para preparar el entorno (esquema SQL, capas Lambda, despliegue).
- **Lambda**: backend en **Python 3.12**. Cinco funciones con **URL de función** (HTTPS), no API Gateway:
  `p3-social-login`, `p3-social-validate-session`, `p3-social-upload-url`, `p3-social-create-post`, `p3-social-get-posts`.
- **RDS**: **MySQL**, Single-AZ, sin acceso público, conexión con **PyMySQL sobre TLS** (`global-bundle.pem`).
- **S3**: bucket privado (`p3-s3-<id>`), SSE-S3, bloqueo de acceso público, acceso solo con **URLs prefirmadas** vía **boto3**.
- **IAM**: solo `LabRole` / `LabInstanceProfile` (AWS Academy Learner Lab). No se pueden crear roles ni usuarios.
- **Red**: VPC predeterminada, **sin NAT Gateway**, Gateway Endpoint de S3 para las Lambdas.
- Prefijo `p3-` en todos los recursos.
- Requisitos funcionales: ver §2.2 de la propuesta (PBKDF2 con sal, token de 1 h guardado como hash, bloqueo tras 3 intentos durante 5 min, texto ≤ 1000, imagen JPEG/PNG/WebP ≤ 10 MiB, vídeo MP4 ≤ 50 MiB, listado solo del usuario autenticado).

## Estructura del repositorio

```
frontend/            Astro (build estático → /var/www/html)
lambdas/<nombre>/    lambda_function.py de cada función (handler + su lógica específica)
lambdas/p3-test-db/  Lambda de diagnóstico (RDS + S3); no forma parte del backend entregado
lambdas/layers/      requirements.txt + common/ → una sola capa `p3-layer` (PyMySQL + global-bundle.pem + common)
sql/                 schema.sql, seed.example.sql (el seed.sql real, con hashes, no se versiona)
scripts/             build, despliegue, inventario y limpieza (bash + AWS CLI; utilidades en _comun.sh)
apache/              plantilla de cabeceras de seguridad (CSP) que instala deploy_frontend.sh
tests/               pytest
memoria/             memoria de la entrega (Markdown → PDF con Pandoc)
private/             material no publicable (gitignored)
```

## Backend (Python / Lambda)

- Punto de entrada: `lambda_function.py` → `lambda_handler(event, context)`.
- **Handler fino**: `@endpoint("MÉTODO")` de `common.responses`, parsea el evento, llama a la lógica y devuelve con `ok(...)`. La lógica va en funciones pequeñas y testeables del mismo `lambda_function.py`.
- **`common/` solo contiene lo que usan al menos dos funciones** (`config`, `db`, `errors`, `events`, `responses`, `security`, `auth`, `validation`). Lo específico de una función va en su carpeta.
- Evento de **URL de función (payload 2.0)**: cabeceras en minúsculas, método en `event["requestContext"]["http"]["method"]`, el cuerpo puede venir en base64 (`isBase64Encoded`).
- **Conexión a RDS creada fuera del handler** y reutilizada (`conn.ping(reconnect=True)`), siempre con `ssl={"ca": "/opt/python/global-bundle.pem"}`.
- **SQL siempre parametrizado** (`cursor.execute(sql, params)`). Nunca f-strings ni concatenación en consultas.
- La identidad del usuario **siempre** sale del token validado (`common.auth.validate_session`). Nunca de un `user_id` enviado por el cliente.
- Configuración por variables de entorno (`DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `BUCKET_NAME`…), leídas siempre con `common.config.require_env` / `optional_env` (aplican `.strip()`). Nada hardcodeado.
- Logging con `logging`. **Nunca registrar** contraseñas, tokens, hashes ni URLs prefirmadas.
- Estilo: `ruff` (lint + format), type hints, funciones pequeñas, docstrings breves en español.
- Tests: `pytest` para `common/` y para cada función (se importan con `load_lambda("p3-social-…")` de `tests/conftest.py`, porque todas se llaman `lambda_function`). Mockear boto3 y la BD.

## Seguridad (reglas fijas)

- PBKDF2-HMAC-SHA256, sal aleatoria de 16 bytes, iteraciones guardadas por usuario; comparación con `hmac.compare_digest`.
- Token: `secrets.token_urlsafe(32)`; en BD solo su SHA-256. Caducidad de 1 h y campo `revocado_en`.
- Mismo mensaje de error para usuario inexistente y contraseña incorrecta.
- Subida con `generate_presigned_post` y las condiciones `content-length-range` + `Content-Type`. Claves `users/<usuario_id>/<uuid>.<ext>`.
- `create-post` verifica con `head_object` que el adjunto existe, que su prefijo es del usuario y su tipo y tamaño reales.
- Frontend: contenido de usuario con `textContent`, **nunca `innerHTML`**. Token en `sessionStorage`.
- **Nunca** escribir en el repo: contraseñas, claves `.pem` privadas, tokens, URLs prefirmadas, credenciales de AWS ni el ID de la cuenta.

## Frontend (Astro)

- `output: "static"`. Sin SSR ni adaptador de Node (Apache solo sirve estáticos).
- No hay backend en Astro: el JS del navegador llama directamente a las URLs de función.
- URLs de las funciones en `frontend/public/config.js` (son públicas por diseño; no son secretos).
- Pantallas del MVP: login, mis publicaciones (listado + formulario de publicación), logout (llama a `p3-social-logout` y borra `sessionStorage` aunque la llamada falle).
- Estilo inspirado en X (el sistema de diseño se definirá al empezar el frontend), pero **sin logos, nombres ni recursos de marca de X**: la identidad es "Y".
- Validación en cliente solo como ayuda de UX; la validación real está en Lambda y S3.

## Infraestructura y AWS CLI

- Los identificadores reales (VPC, SG, ARN, endpoint de RDS, URLs de función…) viven en `infra.env` (**gitignored**). En el repo solo existe `infra.env.example` con placeholders.
- **Nunca inventes IDs ni ARN.** Si falta uno, usa la variable de `infra.env` o pregúntamelo.
- **Antes de ejecutar cualquier comando que cree, modifique o borre recursos en AWS, muéstramelo y espera mi confirmación.** Los comandos de solo lectura (`describe`, `list`, `get`) puedes ejecutarlos directamente.
- Los scripts de `scripts/` deben ser idempotentes cuando sea posible, con `set -euo pipefail` y cargando `infra.env`.

## Documentación

- Solo existen dos documentos: `README.md` (portfolio, en inglés) y `memoria/memoria.md` (entrega, en español).
- No crees archivos de documentación adicionales (ni ADRs, ni docs/ separados) salvo que te lo pida.
- No redactes la memoria por iniciativa propia: la escribo yo. Puedes revisarla o sugerir mejoras cuando te lo pida.
- Al terminar una tarea, dime en el chat qué captura conviene hacer como evidencia, sin crear archivos para ello.

Idioma: comentarios y memoria en **español**. README en **inglés**.

## Comandos

```bash
# Tests y calidad
pytest
ruff check . && ruff format --check .

# Frontend
cd frontend && npm run dev        # desarrollo
cd frontend && npm run build      # genera dist/

# Despliegue (requiere infra.env y credenciales del lab)
./scripts/build_layers.sh [--publicar]   # en la EC2
./scripts/deploy_lambdas.sh [--capa N] [nombre-funcion…]
./scripts/deploy_frontend.sh [ruta-dist]   # en la EC2; build en local, dist copiado a ~/y-dist
./scripts/inventario.sh [--md]
./scripts/limpieza.sh [--dry-run]           # desde local, tras la evaluación
```

## Git

- Conventional Commits en español: `feat(login): bloqueo tras 3 intentos`, `docs: diagrama de red`, `fix(get-posts): orden descendente`.
- Commits pequeños y frecuentes. Revisar `git diff` en busca de secretos antes de cada commit (gitleaks corre en el CI).

## Estado del proyecto

Actualiza esta lista al completar cada paso.

- [x] **Fase 0 · Local**: estructura del repo, `schema.sql`, `seed.example.sql`, `scripts/crear_usuario.py`, `common/` + tests (con mocks, sin base de datos). El seed real se genera en local y no se versiona.
- [x] **Fase 1 · Red**: key pair, security groups `launch-wizard-4` (EC2, etiqueta `p3-sg-ec2`), `sg-p3-lambda`, `sg-p3-rds` con reglas de mínimo privilegio (Lambda: salida solo 3306 → sg-p3-rds y 443 → prefix list de S3).
- [x] **Fase 2 · EC2**: Ubuntu 24.04 LTS, Apache, Elastic IP, `LabInstanceProfile`, cliente MySQL, Python 3.12, AWS CLI.
- [x] **Fase 3 · RDS**: `p3-rds` (MySQL, privada, Single-AZ) · esquema cargado en `p3social` desde la EC2 con TLS · usuario de aplicación `p3_app` (REQUIRE SSL, solo DML) · seed con los usuarios de prueba cargado.
- [x] **Fase 4 · S3**: `p3-s3-ivan-y` privado, Block Public Access, SSE-S3 · Gateway Endpoint `p3-s3-endpoint` · CORS (solo `POST`) restringido al origen del frontend.
- [x] **Fase 5 · Capa**: una sola capa `p3-layer`. v1 (PyMySQL + global-bundle.pem) probada con `p3-test-db`; **v2 con `common/`** publicada desde la EC2 con `./scripts/build_layers.sh --publicar`.
- [x] **Fase 6 · Lambdas**: las 5 funciones desplegadas con URL de función y probadas desde la web (F12 → Red).
- [ ] **Fase 7 · Frontend**: Astro + integración + despliegue en Apache · CSP · CORS restringido. *Hecho: páginas de login y "Mis publicaciones" (Astro 7, sin scripts ni estilos inline), URLs reales en `config.js`, CORS de las 5 funciones y del bucket; probado en local contra AWS. Scripts `deploy_frontend.sh` (con CSP en `apache/y-security.conf`), `deploy_lambdas.sh`, `inventario.sh` y `limpieza.sh` escritos. Pendiente: ejecutar `deploy_frontend.sh` en la EC2, quitar `http://localhost:4321` del CORS y verificarlo con `inventario.sh`. Lo que no entra en el MVP está en `private/pendiente-frontend.md`.*
- [x] **Ampliaciones** (registro, búsqueda, seguidores, timeline): migración `sql/migrations/001_seguidores.sql` aplicada, Lambdas `p3-social-register`, `p3-social-search-users`, `p3-social-follow` (POST/DELETE) y `p3-social-get-feed` desplegadas, y en el frontend `/registro/`, `/buscar/` y pestañas "Mis publicaciones" / "Siguiendo" (solo cuentas seguidas, sin las propias).
- [ ] **Logout con revocación** (mejora opcional del enunciado): Lambda `p3-social-logout` (POST + Bearer → rellena `sesiones.revocado_en`) con tests y botón "Cerrar sesión" conectado. *Pendiente: crear la función en AWS y poner su URL en `config.js` (`logoutUrl`).*
- [ ] **Fase 8 · Pruebas y evidencias**: las 13 pruebas del enunciado (§12 de la propuesta). Pruebas 1–5 ya superadas (2 y 3 con `p3-test-db`; repetir con las funciones reales).
- [ ] **Fase 9 · Entrega**: memoria, vídeo, README, inventario, limpieza.

## Fuera de alcance por ahora

Ampliaciones post-MVP (no empezar sin que lo pida): perfil/avatar, likes. (Registro, búsqueda, seguidores y timeline ya están en marcha.)