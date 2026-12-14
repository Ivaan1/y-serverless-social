# Y — Serverless social network on AWS

> A microblogging app (X/Twitter-like) built on AWS with a serverless Python backend, private media storage and token-based sessions.

## Overview

Y lets users sign in, publish posts with text, images or videos, and browse their own timeline. It was built as a university project (Distributed Services Programming) and designed to showcase **AWS integration, network isolation and secure authentication**.

## Demo

<!-- TODO: demo GIF -->
<!-- ![Demo](demo.gif) -->

<!-- TODO: link to the demo video -->

*The AWS resources are removed after the evaluation, so the demo is available as a recording.*

## Architecture

```mermaid
flowchart LR
    U["Browser"]

    subgraph VPC["AWS · default VPC (no NAT Gateway)"]
        EC2["EC2 · Ubuntu + Apache<br/>static frontend"]
        L["5 Lambda functions<br/>Python 3.12"]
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
| **EC2** (Ubuntu + Apache) | Serves the static Astro frontend; bastion for RDS setup and deployments |
| **Lambda** (Python 3.12) | 5 single-purpose functions exposed via HTTPS Function URLs, attached to the VPC |
| **RDS** (MySQL) | Users, posts and sessions; no public access, TLS-only connections |
| **S3** | Private media bucket; uploads and downloads via presigned URLs only |
| **VPC** | Least-privilege security groups, S3 Gateway Endpoint, no NAT Gateway |
| **CloudWatch** | Lambda logs |

| Function | Method | Purpose |
|---|---|---|
| `p3-social-login` | POST | Verify credentials, enforce lockout, issue session token |
| `p3-social-validate-session` | GET | Validate token (exists, not expired, not revoked) |
| `p3-social-upload-url` | POST | Issue a presigned POST with size/type constraints |
| `p3-social-create-post` | POST | Validate attachment ownership/type/size/content and store the post |
| `p3-social-get-posts` | GET | List the user's posts (cursor pagination) with presigned read URLs |

Media never goes through Lambda: the browser uploads straight to S3 with a presigned POST, and the functions only sign and verify. Shared code (DB connection, session validation, responses) ships in a single Lambda layer together with PyMySQL and the RDS CA bundle.

## Security

**Authentication and sessions**
- Passwords hashed with **PBKDF2-HMAC-SHA256** (600,000 iterations, per-user 16-byte salt); constant-time comparison
- Same error and similar timing for unknown users and wrong passwords (no user enumeration)
- Random 256-bit session tokens; **only their SHA-256 hash is stored**; 1-hour expiry
- **Account lockout** for 5 minutes after 3 failed attempts
- User identity always comes from the validated token, never from client input

**Network and data**
- **RDS without public access**, reachable only from the EC2 and Lambda security groups, over **TLS** with certificate and hostname verification
- Dedicated database user for the backend: TLS required, data-only privileges (no DDL)
- Lambda egress restricted to MySQL (RDS security group) and HTTPS to the S3 prefix list
- All SQL parameterized

**Media**
- **Private, encrypted S3 bucket** with Block Public Access; access only through short-lived presigned URLs
- Presigned POST policies enforce file size and content type at S3 level
- Attachments verified server-side: owner prefix, existence, metadata (`head_object`) and file signature (magic bytes)

**Frontend and repository**
- XSS-safe rendering (`textContent`) and Content-Security-Policy headers
- Secret scanning (gitleaks), linting (ruff) and tests (pytest) in CI

## What I would change in production

The backend runs on Lambda Function URLs as required by the assignment. In a production setting I would:

- Put **API Gateway** in front of the functions (throttling, single authorizer, custom domain)
- Add **RDS Proxy** to pool Lambda connections, plus read replicas and Multi-AZ
- Serve the frontend and media through **CloudFront**, with the frontend on S3 instead of EC2
- Manage identities with **Cognito** (MFA, password recovery) and DB credentials with **Secrets Manager** (rotation)
- Add **AWS WAF** and rate limiting, and store the session in an `HttpOnly` + `Secure` + `SameSite` cookie
- Process media asynchronously on S3 events (thumbnails, video transcoding, EXIF removal)
- Define everything as code (**Terraform / SAM**) and deploy via **GitHub Actions + OIDC**, with alarms and dashboards in CloudWatch
