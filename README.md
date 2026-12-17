# Y — Serverless social network on AWS

**English** · [Español](README.es.md)

> A microblogging app (X/Twitter-like) built on AWS with a serverless Python backend, private media storage and token-based sessions.

## Overview

With Y you can sign up, sign in, post text with an image or a video, find other users, follow them and read their posts in a "Following" timeline. It was built as a university project (Distributed Services Programming) to show **AWS integration, network isolation and secure authentication**.

- **Core**: login with token-based sessions, posts with image (JPEG/PNG/WebP, ≤ 10 MiB) or video (MP4, ≤ 50 MiB), private "My posts" list, logout with server-side session revocation
- **Extensions**: sign-up, user search, follow / unfollow, "Following" timeline

## Demo

<p align="center">
  <img src="demo.gif" alt="Demo: sign in, post an image, find and follow a user, read the Following timeline and sign out" width="560">
</p>

*Sign in, post an image, find and follow a user, read the "Following" timeline (image and video) and sign out. The AWS resources are removed after the evaluation, so the demo is available as a recording.*

## Architecture

```mermaid
flowchart LR
    U["Browser"]

    subgraph VPC["AWS · default VPC (no NAT Gateway)"]
        EC2["EC2 · Ubuntu + Apache<br/>static frontend"]
        L["10 Lambda functions<br/>Python 3.12"]
        RDS[("RDS MySQL<br/>private · TLS")]
        GWE["S3 Gateway Endpoint"]
    end
    S3[("S3<br/>private · SSE-S3")]

    U -- "HTML / JS" --> EC2
    U -- "HTTPS · Function URLs" --> L
    L -- "PyMySQL over TLS" --> RDS
    L -- "boto3" --> GWE --> S3
    U -- "presigned POST / GET" --> S3
```

| Service | Role |
|---|---|
| **EC2** (Ubuntu + Apache) | Serves the static Astro frontend with security headers; bastion for RDS setup and deployments |
| **Lambda** (Python 3.12) | 10 single-purpose functions exposed via HTTPS Function URLs, attached to the VPC |
| **RDS** (MySQL) | Users, posts, sessions and follows; no public access, TLS-only connections |
| **S3** | Private media bucket; uploads and downloads via presigned URLs only |
| **VPC** | Least-privilege security groups, S3 Gateway Endpoint, no NAT Gateway |
| **CloudWatch** | Lambda logs |

**Core functions**

| Function | Method | Purpose |
|---|---|---|
| `p3-social-login` | POST | Verify credentials, enforce lockout, issue session token |
| `p3-social-validate-session` | GET | Validate token (exists, not expired, not revoked) |
| `p3-social-upload-url` | POST | Issue a presigned POST with size/type constraints |
| `p3-social-create-post` | POST | Validate attachment ownership/type/size/content and store the post |
| `p3-social-get-posts` | GET | List the user's own posts (cursor pagination) with presigned read URLs |
| `p3-social-logout` | POST | Revoke the session server-side (`revocado_en`), so the token stops working before it expires |

**Extensions**

| Function | Method | Purpose |
|---|---|---|
| `p3-social-register` | POST | Sign up with duplicate check (409) and PBKDF2-hashed password |
| `p3-social-search-users` | GET | Case-insensitive username prefix search, shows whether you already follow each result |
| `p3-social-follow` | POST / DELETE | Follow / unfollow (idempotent, no self-follow) |
| `p3-social-get-feed` | GET | "Following" timeline: posts from followed accounts, with author and presigned media URLs |

Media never goes through Lambda: the browser uploads straight to S3 with a presigned POST, and the functions only sign and verify. Shared code (DB connection, session validation, validation rules, responses) ships in a single Lambda layer together with PyMySQL and the RDS CA bundle.

## Security

**Authentication and sessions**
- Passwords hashed with **PBKDF2-HMAC-SHA256** (600,000 iterations, per-user 16-byte salt); constant-time comparison
- Same error and similar timing for unknown users and wrong passwords (no user enumeration)
- Random 256-bit session tokens; **only their SHA-256 hash is stored**; 1-hour expiry
- **Server-side revocation on logout**; the browser drops the token even if the call fails
- **Account lockout** for 5 minutes after 3 failed attempts
- User identity always comes from the validated token, never from client input

**Network and data**
- **RDS without public access**, reachable only from the EC2 and Lambda security groups, over **TLS** with certificate and hostname verification
- Dedicated database user for the backend: TLS required, data-only privileges (no DDL); schema changes are applied as migrations by an admin user
- Lambda egress restricted to MySQL (RDS security group) and HTTPS to the S3 prefix list
- All SQL parameterized (including escaped `LIKE` patterns in user search)

**Media**
- **Private, encrypted S3 bucket** with Block Public Access; access only through short-lived presigned URLs
- Presigned POST policies enforce file size and content type at S3 level
- Attachments verified server-side: owner prefix, existence, metadata (`head_object`) and file signature (magic bytes)

**Frontend and repository**
- CORS on every Function URL and on the bucket restricted to the frontend origin
- XSS-safe rendering (`textContent`, never `innerHTML`) and a strict **Content-Security-Policy** (no inline scripts or styles; `connect-src` limited to the app's Function URLs and the bucket), plus `nosniff`, `no-referrer` and anti-framing headers
- Session token kept in `sessionStorage`, never in URLs or logs
- Secret scanning (gitleaks), linting (ruff) and tests (pytest) in CI

## Repository layout

```
frontend/         Astro static site (served by Apache)
lambdas/          one folder per function + the shared layer (layers/common)
sql/              schema, example seed and migrations
apache/           security headers template (CSP) for Apache
scripts/          build, deploy, inventory and cleanup (bash + AWS CLI)
tests/            pytest suite (boto3 and the database are mocked)
```

## Deployment

Resources are created once (AWS Academy Learner Lab: only the provided `LabRole` can be used, so there is no IaC). Real IDs live in a git-ignored `infra.env` (see `infra.env.example`). Day-to-day work is scripted:

| Script | Runs on | What it does |
|---|---|---|
| `scripts/build_layers.sh [--publicar]` | EC2 | Builds the `p3-layer` zip (PyMySQL + RDS CA bundle + `common/`) and optionally publishes it |
| `scripts/deploy_lambdas.sh [--capa N] [function…]` | EC2 / local | Updates function code and, optionally, the layer version |
| `scripts/deploy_frontend.sh [dist-path]` | EC2 | Takes the site built locally (`npm run build`, copied to `~/y-dist`), checks `config.js`, syncs it to Apache and installs the CSP headers |
| `scripts/inventario.sh [--md]` | EC2 / local | Read-only inventory of every `p3-*` resource; flags any CORS rule not limited to the frontend |
| `scripts/limpieza.sh [--dry-run]` | local | Deletes every `p3-*` resource in dependency order and prints a final inventory |

```bash
pip install -r requirements-dev.txt
pytest
ruff check . && ruff format --check .
cd frontend && npm run dev
```

## What I would change in production

The backend runs on Lambda Function URLs as required by the assignment. In a production setting I would:

- Put **API Gateway** in front of the functions (throttling, single authorizer, custom domain)
- Add **RDS Proxy** to pool Lambda connections, plus read replicas and Multi-AZ
- Serve the frontend and media through **CloudFront**, with the frontend on S3 instead of EC2, and HTTPS end to end
- Manage identities with **Cognito** (MFA, password recovery) and DB credentials with **Secrets Manager** (rotation)
- Add **AWS WAF** and rate limiting (especially on login and sign-up), and store the session in an `HttpOnly` + `Secure` + `SameSite` cookie
- Build the "Following" timeline with asynchronous fan-out (**SQS + Lambda**) and cache it in **ElastiCache** as the follow graph grows
- Process media asynchronously on S3 events (thumbnails, video transcoding, EXIF removal)
- Define everything as code (**Terraform / SAM**) and deploy via **GitHub Actions + OIDC**, with alarms and dashboards in CloudWatch
