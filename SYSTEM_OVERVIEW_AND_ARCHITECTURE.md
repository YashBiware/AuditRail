# AuditRail — System Architecture, Technology Stack, Cloud Design & Workflow Guide

## 1. Problem Statement & Purpose

### The Problem
Modern enterprise and financial applications generate millions of critical audit events—logins, role changes, database updates, transfers, and administrative approvals. Under compliance regulations such as India's **Digital Personal Data Protection (DPDP) Act 2023** (Sections 8(5) and 9), **SOC 2 Type II**, **HIPAA**, and **PCI-DSS**, organizations must prove that historical audit records have not been altered or erased.

Traditional relational audit tables suffer from two fundamental weaknesses:
1. **Insider / Privileged Mutability:** Any actor with Database Administrator (DBA) privileges or compromised infrastructure credentials can execute an `UPDATE` or `DELETE` on an ordinary `audit_logs` table, or truncate and rewrite rows without leaving mathematical evidence.
2. **Blockchain Overhead:** Adopting public or permissioned blockchains to gain immutability introduces high commit latency, consensus overhead, gas/infrastructure costs, and friction with privacy regulations.

### Purpose of AuditRail
**AuditRail** is an application-independent, multi-tenant **tamper-evident audit log integrity platform**. Rather than modifying an application's core business database, external applications forward audit events over HTTP/REST to AuditRail, which:
- Assigns strict per-organization monotonic sequence numbers (`1, 2, 3, ...`) with zero gaps.
- Canonicalizes metadata deterministically and computes a **SHA-256 cryptographic hash chain** linking every event to its predecessor.
- Anchors periodic chain snapshots to **Write-Once-Read-Many (WORM)** cloud storage (**AWS S3 Object Lock in Compliance Mode** / **MinIO** emulator) so even a full database rewrite is detectable.
- Provides a live auditor dashboard and automated mathematical verification engine to prove ledger continuity or pinpoint the exact sequence number where tampering occurred.

*(Note: AuditRail is deliberately **tamper-evident**, not a blockchain, SIEM, or ERP.)*

---

## 2. Complete Technology Stack

| Layer | Technologies Used | Purpose in AuditRail |
| :--- | :--- | :--- |
| **Backend Core** | **Java 17+**, **Spring Boot 3.3.5**, Maven | Modular monolith REST API (`backend/`) handling ingestion, auth, verification, and checkpoints. |
| **Security & Auth** | **Spring Security 6**, **JJWT 0.12.6** (JWT), **BCrypt** (cost 12), **RFC 6238 TOTP** | Dual-track auth: JWT + optional TOTP MFA for human users; SHA-256 hashed API keys (`X-AuditRail-API-Key`) for client apps. |
| **Cryptography & Canonicalization** | **SHA-256** (`java.security.MessageDigest`), **RFC 8785 JCS** (`CanonicalJsonUtil`), `CanonicalPayloadBuilder` | Deterministic JSON sorting, microsecond timestamp normalization, and pipe-delimited hash chaining. |
| **Databases & Migrations** | **MySQL 8.0** (InnoDB) in Docker/prod, **H2** (`MODE=MySQL`) in `dev` profile, **Flyway 10** (`V1`–`V3`), **Spring Data JPA** | Multi-tenant persistence with pessimistic row locking (`SELECT ... FOR UPDATE` on `chain_heads`). |
| **Frontend Console** | **React 19**, **TypeScript**, **Vite 8**, **Tailwind CSS 3**, **Lucide Icons** | Editorial UI (`frontend/`) for landing, org registration/sign-in, live ledger explorer, CSV/PDF export, and verification. |
| **Testing Clients** | **Python 3** (`http.server` + `sqlite3`) & **HTML/JS** | Two standalone clients: **SQL Query Runner** (`sql-test-client/`, port `5055`) and **Sandbox Test Bank** (`aarohi-bank-client/`, port `5050`). |
| **Cloud & WORM Storage** | **AWS SDK for Java v2 (`2.29.23`)**, **AWS S3 Object Lock (COMPLIANCE)**, **AWS KMS**, **MinIO** | Out-of-band immutable checkpoint storage (`AwsS3CheckpointStorageAdapter` & `LocalFilesystemCheckpointStorageAdapter`). |
| **Infrastructure as Code & Containers** | **Docker**, **Docker Compose**, **Terraform** (`hashicorp/aws ~> 5.40`, `kreuzwerker/docker`) | One-command container stack (`docker-compose.yml`) and AWS/Docker provisioning (`terraform/`). |

---

## 3. How the System Works (End-to-End System Flow)

### A. Organization Onboarding & Dual Authentication
1. **Human Operators (`ADMIN` / `AUDITOR`):** Sign in or register an organization via `/api/v1/auth/register` or `/api/v1/auth/login`. Passwords are verified with BCrypt (5 failed attempts trigger a 15-minute lockout), optional TOTP MFA is checked, and a signed JWT (`orgId`, `role`) is issued. Registration provisions an `Organization`, initializes its `ChainHead` at sequence `0` with the 64-zero `GENESIS_HASH`, and reveals a one-time secret API key.
2. **External Applications (M2M Ingestion):** Client systems send events to `POST /api/v1/events` with header `X-AuditRail-API-Key`. `ApiKeyAuthenticationFilter` hashes the raw key with SHA-256, looks up the active `api_keys` row, and binds `TenantContext` (`ROLE_INGEST`) strictly to that `organization_id`—preventing client-supplied tenant spoofing.

### B. Event Ingestion & Cryptographic Sealing (`AuditEventIngestionServiceImpl`)
When a client application or the SQL Query Runner executes an action:
1. **Pessimistic Row Lock:** Inside a `READ_COMMITTED` transaction, AuditRail executes `SELECT ... FOR UPDATE` on `chain_heads` for the authenticated `organizationId`. Concurrent requests for the same tenant serialize cleanly while different tenants ingest in parallel without contention.
2. **Sequence & Link Assignment:**
   - `nextSequence = head.latestSequenceNumber + 1`
   - `previousHash = (latestSequenceNumber == 0) ? 64 zeros : head.latestEventHash`
3. **RFC 8785 Metadata Normalization:** `CanonicalJsonUtil.canonicalize(metadataJson)` recursively sorts JSON keys lexicographically and removes non-significant whitespace so identical metadata always yields the exact same `metadataHash = SHA-256(canonicalMetadata)`.
4. **Canonical Payload & Chain Hash:** `CanonicalPayloadBuilder` truncates `eventTimestamp` to microseconds, escapes `\` and `|`, uppercases `action`, and builds:
   ```text
   v1|{organizationId}|{sequenceNumber}|{actorReference}|{ACTION}|{resourceReference}|{isoTimestamp}|{metadataHash}|{previousHash}
   ```
   Then computes `currentHash = SHA-256(canonicalPayload)`.
5. **Atomic Persist:** Inserts the immutable `AuditEvent` row into `audit_events` and updates `chain_heads` (`latestSequenceNumber`, `latestEventHash`) before releasing the lock.

### C. Testing Clients to AuditRail Flow
- **SQL Query Runner (`sql-test-client/`, port `5055`):**
  - Provides a clean browser SQL editor connected to a local SQLite sandbox (`accounts` table).
  - Running `SELECT`, `INSERT`, `UPDATE`, `DELETE`, or DDL queries updates SQLite immediately and forwards the executed SQL statement (`action = SQL_UPDATE`, `SQL_INSERT`, etc.) from `server.py` to `POST http://localhost:8080/api/v1/events` with the configured `X-AuditRail-API-Key`.
- **Sandbox Test Bank (`aarohi-bank-client/`, port `5050`):**
  - Simulates a core banking UI with three roles (`MANAGER`, `CASHIER`, `EMPLOYEE`) and dispatches transactions directly to `POST /api/v1/events`.
- **Enterprise Dashboard (`frontend/`, port `5173`):**
  - Polls `GET /api/v1/audit/events` every 3 seconds so incoming events appear automatically with full 64-character SHA-256 hashes, search filtering, CSV export, and PDF printing.

### D. Two-Tier Integrity Verification Engine (`IntegrityVerificationServiceImpl`)
Triggered manually (`POST /api/v1/verification/run`) or automatically every hour (`@Scheduled` cron `0 0 * * * *`):
1. **Level 1 — Internal Hash-Chain Walk:**
   - Loads all `audit_events` for the organization ordered by `sequenceNumber ASC` starting from `expectedSequence = 1` and `priorHash = GENESIS_HASH`.
   - Checks four invariants for every row:
     1. `event.sequenceNumber == expectedSequence` (detects deletions / `SEQUENCE_GAP`).
     2. `event.previousHash == priorHash` (detects broken chain links / `CHAIN_LINK_MISMATCH`).
     3. `SHA-256(canonicalize(event.metadataJson)) == event.metadataHash` (detects `METADATA_TAMPER`).
     4. Recomputed `CanonicalPayloadBuilder.calculateEventHash(...) == event.currentHash` (detects `CONTENT_TAMPER`).
2. **Level 2 — External Checkpoint Reconciliation:**
   - Queries the latest `Checkpoint` in the database, fetches the out-of-band JSON checkpoint object from external storage, verifies its file SHA-256 against `checkpoint.objectSha256` (`CHECKPOINT_OBJECT_ALTERED`), and confirms the database event hash at `checkpoint.sequenceNumber` still matches `checkpoint.checkpointHash` (detecting full-table `DATABASE_REWRITTEN` attacks).
   - Returns `VERIFIED` (zero hash drift or sequence gaps) or `FAILED` with the exact failing sequence number and reason.

---

## 4. How the Cloud & Storage Architecture Works

AuditRail decouples **checkpoint storage** behind the `CheckpointStorageService` interface (`backend/src/main/java/com/auditrail/service/adapter/`), allowing seamless switching between three modes using environment configuration (`application.yml`):

1. **Local Development Mode (`STORAGE_PROVIDER=LOCAL` — default in `dev` profile):**
   - Uses `LocalFilesystemCheckpointStorageAdapter` to write JSON checkpoint files under `./checkpoints_storage/<bucket>/checkpoints/<orgId>/cp_seq_<N>.json` and computes their SHA-256 digests without requiring cloud credentials or Docker.
2. **Containerized WORM Emulator (`docker-compose.yml`):**
   - Spins up **MinIO** (`minio:9000` S3 API, `9001` Console) and initializes the `auditrail-checkpoints` bucket with `--with-lock` and versioning via `minio-init`.
   - Configures the backend with `STORAGE_PROVIDER=AWS_S3`, `AWS_S3_ENDPOINT=http://minio:9000`, and `AWS_S3_PATH_STYLE_ACCESS=true` so the exact same AWS SDK v2 S3 Object Lock code runs locally.
3. **Production AWS Cloud Infrastructure (`terraform/aws_s3_worm.tf` + `AwsS3CheckpointStorageAdapter`):**
   - **AWS KMS CMK (`aws_kms_key`):** Creates a Customer Managed Key with automatic key rotation (`enable_key_rotation = true`) for server-side envelope encryption (`aws:kms`).
   - **S3 Bucket with Object Lock (`COMPLIANCE` mode):** Provisions `aws_s3_bucket` with `object_lock_enabled = true`, `force_destroy = false`, bucket versioning enabled, full public access block, and default `COMPLIANCE` retention (`retention_period_days = 365`).
   - **Retention & Legal Hold in Java:** `AwsS3CheckpointStorageAdapter` uploads checkpoint JSON with `ServerSideEncryption.AWS_KMS`, attaches `PutObjectRetentionRequest` in `ObjectLockRetentionMode.COMPLIANCE`, and applies `ObjectLockLegalHoldStatus.ON` so **not even the AWS root account** can overwrite or delete the checkpoint before retention expires.
   - **Least-Privilege IAM (`aws_iam_policy`):** Grants the backend service role `s3:PutObject`, `s3:PutObjectRetention`, `s3:PutObjectLegalHold`, `s3:GetObject*`, and `kms:Encrypt/Decrypt`, while **explicitly denying** `s3:DeleteObject`, `s3:DeleteObjectVersion`, `s3:DeleteBucketPolicy`, and `s3:PutLifecycleConfiguration`.

---

## 5. How to Run the Project

### Option 1: Fast Local Mode (No Docker Required)
1. Double-click **`start_dev_local.bat`** (starts Spring Boot on `http://localhost:8080` using H2 + Vite Console on `http://localhost:5173`; runs `npm install` automatically on first run).
2. Double-click **`launch_sql_runner.bat`** to open the minimal **SQL Query Runner** (`http://localhost:5055`) — or **`launch_aarohi_bank.bat`** for **Sandbox Test Bank** (`http://localhost:5050`).
3. In the AuditRail Console (`http://localhost:5173`), click **Organization Sign In** and use:
   - **Sandbox Test Bank:** `admin@sandboxtestbank.com` / `Admin@AuditRail2026!` (API Key: `ar_live_admin-__IWkYasdhUhhYtU18jD3zVci2H6oZ7fJ`)
   - **Acme Global Logistics:** `admin@acme-logistics.com` / `Admin@AuditRail2026!`

### Option 2: Full Docker Stack (MySQL 8.0 + MinIO S3 Object Lock)
1. Ensure Docker Desktop is running.
2. Double-click **`run_auditrail.bat`** (or run `docker compose up -d --build`).
