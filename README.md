# SiteSightAI

**Construction Progress Monitoring, Geofenced Evidence Verification, and Rule-Based Delay Detection Platform**

SiteSightAI is a full-stack web application built with **React**, **Vite**, **FastAPI**, and **PostgreSQL** (`pgvector`) for tracking construction project schedules, verifying site photo and video evidence, estimating component-level progress from vision observations, enforcing manager approval over AI estimates, and evaluating schedule delays.

The platform separates AI-assisted interpretation from authoritative project controls: deterministic backend rules govern schedule calculations, progress authority, and delay status classification, while **Gemini** (`gemini-3.5-flash-lite` and `gemini-embedding-001` by default) powers optional vision inspection, schedule document extraction, RAG-grounded delay explanations, and Project Assistant Q&A.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement](#2-problem-statement)
3. [Key Features](#3-key-features)
4. [User Roles and Permissions](#4-user-roles-and-permissions)
5. [Application Workflow](#5-application-workflow)
6. [AI Progress Analysis Workflow](#6-ai-progress-analysis-workflow)
7. [Schedule Management and Versioning](#7-schedule-management-and-versioning)
8. [Progress Approval and Delay Detection](#8-progress-approval-and-delay-detection)
9. [Technology Stack](#9-technology-stack)
10. [System Architecture](#10-system-architecture)
11. [Project Directory Structure](#11-project-directory-structure)
12. [Database Design Overview](#12-database-design-overview)
13. [API Documentation](#13-api-documentation)
14. [Installation and Setup](#14-installation-and-setup)
15. [Environment Variables](#15-environment-variables)
16. [Running the Application](#16-running-the-application)
17. [Demo Accounts and Seed Data](#17-demo-accounts-and-seed-data)
18. [Testing](#18-testing)
19. [Security Considerations](#19-security-considerations)
20. [Limitations](#20-limitations)
21. [Future Scope](#21-future-scope)
22. [Contributors](#22-contributors)

---

## 1. Project Overview

SiteSightAI provides role-separated workspaces for construction monitoring across project teams and platform administrators:

- **Project Managers** create construction projects, configure site coordinates and geofence radii, upload or build baseline schedules (PDF, `.xlsx`, `.csv`, or manual CRUD), assign site engineers, review field evidence, approve or correct AI-generated progress estimates, trigger deterministic delay assessments, inspect reports, and query a project-scoped RAG assistant.
- **Site Engineers** access only assigned projects, view project schedules and milestones in read-only mode, capture and upload construction photos/videos with browser GPS coordinates, review manager feedback on their own uploads, and trigger evidence analysis jobs.
- **Super Admins** access a dedicated `/admin` platform governance console with cross-project read-only visibility across all users, projects, schedule versions, evidence media, AI analysis records, progress records, delay assessments, and evidence review audit events.

---

## 2. Problem Statement

Construction progress reporting frequently relies on disconnected spreadsheets, unverified chat photos, and subjective percentage estimates. This causes four recurring operational gaps:

1. **Unverified Field Evidence:** Photos or videos submitted off-site or without activity linkage make progress audits unreliable.
2. **Schedule Drift & Overwritten Baselines:** Updating schedules in place erases historical baselines, making it difficult to compare revised plans against original commitments or preserve the schedule context behind earlier assessments.
3. **Unchecked AI Progress Estimates:** Allowing an LLM or vision model to directly output and overwrite official progress introduces hallucinated percentages into project reporting.
4. **Late Delay Visibility:** Without consistent comparison between elapsed schedule duration and verified actual completion, schedule slippage is discovered too late for corrective action.

SiteSightAI addresses these issues by combining geofence consistency checks, immutable schedule versions, deterministic component-weighted progress aggregation, explicit manager approval gates, and rule-based delay calculations.

---

## 3. Key Features

- **JWT & Argon2 Authentication:** Stateless bearer-token authentication (`PyJWT` HS256 + `pwdlib` Argon2 password hashing) with role-based route protection (`project_manager`, `site_engineer`, `super_admin`). Public self-registration rejects `super_admin`.
- **Project & Site Assignment Management:** Project managers own projects, define GPS site coordinates and configurable geofence radii (default `100.0` meters), and assign/remove site engineers with duplicate protection.
- **Schedule Upload, AI Extraction & Versioning:** Upload PDF, Excel (`.xlsx`), or CSV schedules (up to 10 MB), extract draft activities and milestones via LLM, edit previews before approval, and freeze each approved baseline as an immutable `ScheduleUpload` version with side-by-side version comparison.
- **Geofenced Photo/Video Evidence Management:** Upload `.jpg`, `.jpeg`, `.png`, `.webp` photos (default limit 10 MB) and `.mp4`, `.mov`, `.webm` videos (default limit 50 MB) stored locally outside web-served directories. Server-side Haversine distance checks against project coordinates classify evidence as `verified`, `outside_geofence`, or `unverified`.
- **Evidence Review Workflow & Audit History:** Managers can `approve`, `flag`, `request re-upload`, add notes, and reassign evidence to another activity while viewing advisory AI activity-mismatch hints. Every review action writes an immutable `EvidenceReviewEvent`.
- **CPU Media Preprocessing & Gemini Vision Inspection:** Local Pillow EXIF-normalization/resizing and OpenCV video frame sampling feed structured visual inspection (`Foundations`, `Columns`, `Beams`, `Slabs`, `Brickwork`, `Plastering`, `Finishing`) via `GeminiVisionProvider`.
- **Deterministic Progress Aggregation & Approval Gate:** Weighted RCC scope aggregation produces `ai_estimate` records (or `INSUFFICIENT_EVIDENCE` when coverage/confidence thresholds are not met), requiring manager review (`approve`, `correct`, or `reject`) before affecting official progress.
- **Rule-Based Delay Detection & RAG Explanations:** Deterministic classification (`on_track`, `at_risk`, `delayed`, `not_yet_due`) paired with `pgvector`-indexed project context (`rag_documents`) and grounded Gemini delay explanations (`delay_explanations`).
- **Project Intelligence Chatbot:** Manager-only, project-scoped conversation threads grounded in retrieved project RAG documents with source references.
- **Super Admin Console (`/admin`):** Platform-wide overview metrics, SVG charts, paginated inspection tables, project detail drill-downs, evidence media streaming, and review-event log inspection.

---

## 4. User Roles and Permissions

| Capability | `project_manager` | `site_engineer` | `super_admin` |
| --- | --- | --- | --- |
| Register via `/api/auth/register` | Yes | Yes | **Blocked (422)** |
| Workspace UI route | `/app` | `/app/projects` (assigned only) | `/admin` |
| Create / edit / delete owned projects & site geofence | Owned projects only | No | Blocked from PM routes (403) |
| Assign / remove site engineers | Owned projects only | No | No |
| Upload / approve / reject / compare schedule versions | Owned projects only | Read-only (assigned projects) | Read-only across all projects (`/api/admin/schedules`) |
| Upload photo/video evidence | No | Assigned projects only | No |
| View evidence | All evidence in owned projects | **Own uploads only** in assigned projects | All evidence platform-wide (`/api/admin/evidence`) |
| Review / reassign evidence | Owned projects only | View feedback on own evidence | Read-only via `/api/admin` |
| Request / execute evidence AI analysis | Owned projects only | Assigned projects (own evidence) | Read-only via `/api/admin/analyses` |
| Review AI progress estimates / confirm progress | Owned projects only | No | Read-only via `/api/admin/progress` |
| Evaluate delays / generate delay explanations | Owned projects only | View assessments & explanations (assigned) | Read-only via `/api/admin/delays` |
| Use Project Intelligence Assistant (`/app/assistant`) | Owned projects only | No | No |
| Access `/api/admin/*` platform governance endpoints | Forbidden (403) | Forbidden (403) | **Allowed** |

> **Isolation rule:** Cross-project queries by project managers or unassigned site engineers return `404` or `403`. `super_admin` users cannot access manager/engineer workspace routes (`/api/projects`, `/api/projects/assigned`, etc.) so platform administration stays strictly separated from project-level authoring.

---

## 5. Application Workflow

1. **Authentication:** Users register (as `project_manager` or `site_engineer`) or sign in via `/api/auth/login`. The frontend stores the JWT token and routes `project_manager` to `/app`, `site_engineer` to `/app/projects`, and `super_admin` to `/admin`.
2. **Project & Geofence Setup:** A Project Manager creates a project, optionally sets construction site coordinates (`site_latitude`, `site_longitude`) using the map picker, configures `geofence_radius_meters` (default `100.0` m), and assigns Site Engineers.
3. **Baseline Schedule Creation:** The manager either creates activities and milestones manually or uploads a PDF/XLSX/CSV schedule, reviews the AI-extracted draft preview, edits entries as needed, and approves the baseline version.
4. **Field Evidence Capture:** An assigned Site Engineer selects a project and scheduled activity, captures or selects photo/video media, allows browser Geolocation (`latitude`, `longitude`, `gps_accuracy_meters`, timestamp), and uploads the submission.
5. **Geofence & Review Verification:** The backend computes Haversine distance against the project site coordinates and checks GPS accuracy (`MAX_GPS_ACCURACY_METERS`, default `100.0` m) and fix freshness. The manager reviews submissions, sees any advisory AI activity-mismatch flags, and approves, flags, requests re-upload, or reassigns the activity.
6. **AI Vision Analysis & Progress Aggregation:** Executing analysis (`execute=true`) preprocesses media on CPU, invokes the configured vision provider, persists an `AnalysisResult`, and runs deterministic component aggregation to create at most one `ai_estimate` `ProgressRecord` per `AnalysisJob` (unless coverage is `INSUFFICIENT_EVIDENCE`).
7. **Manager Progress Approval & Delay Evaluation:** The manager reviews AI progress estimates (approving, correcting, or rejecting them) or submits a manual confirmation, then runs rule-based delay evaluation and optionally generates RAG-grounded delay explanations or queries the Project Assistant.
8. **Platform Oversight:** A Super Admin monitors platform metrics, users, projects, schedule versions, evidence media, AI analyses, progress/delay records, and `evidence_review_events` logs under `/admin`.

---

## 6. AI Progress Analysis Workflow

SiteSightAI splits visual perception from progress computation so an LLM never invents arbitrary overall completion numbers:

1. **Media Preprocessing (`media_preprocessing_service.py`):**
   - **Images:** Validates MIME/file integrity with Pillow, applies EXIF orientation, normalizes to RGB, and resizes oversized dimensions without altering the original stored upload.
   - **Videos:** Samples representative timestamped frames on CPU via `opencv-python-headless`.
2. **Structured Vision Inspection (`vision_providers.py`, `gemini_vision_provider.py`):**
   - Requests structured observations across seven RCC building components (`foundations`, `columns`, `beams`, `slabs`, `brickwork`, `plastering`, `finishing`), observed construction stage, component assessability, visibility limitations, missing visual evidence, and confidence scores.
   - If `GEMINI_API_KEY` is not set (or `VISION_PROVIDER=disabled`), the analysis service uses `PlaceholderAnalysisProvider`, which returns a clear "AI analysis not configured" outcome without fabricating predictions.
3. **Deterministic Scope-Normalized Aggregation (`progress_aggregation_service.py`):**
   - Applies default RCC component weights (`foundations: 0.15`, `columns: 0.15`, `beams: 0.12`, `slabs: 0.18`, `brickwork: 0.15`, `plastering: 0.12`, `finishing: 0.13`, sum = `1.00`), stage anchor/ceiling caps (capped at `95%` from visual evidence alone; `100%` requires manager confirmation), and keyword condition rules.
   - Missing or unassessable components remain explicitly in the total scope denominator with `0` credit, preventing a single finished element from inflating whole-activity completion.
   - When minimum confidence or effective coverage thresholds are not met, aggregation returns `INSUFFICIENT_EVIDENCE` and creates **no** `ProgressRecord`.
   - When sufficient, a single `ai_estimate` `ProgressRecord` is inserted in `pending_approval` status, guarded at PostgreSQL level by the partial unique index `uq_progress_records_ai_estimate_job`.

---

## 7. Schedule Management and Versioning

- **Supported Formats:** `.pdf`, `.xlsx`, and `.csv` up to `10 MB` (`schedule_upload_service.py`).
- **Draft Extraction & Preview:** Uploaded files are parsed and converted into structured draft activities (`name`, `description`, `planned_start_date`, `planned_end_date`, `duration_days`) and milestones (`name`, `planned_date`). Drafts start in unapproved status (`pending_review`) and do **not** modify active project baselines until explicitly approved.
- **Immutable Approved Baselines:** Approving a draft saves its activities and milestones to the project, marks that `ScheduleUpload` as an immutable version (`version_number`, `uploaded_by_id`, `approved_by_id`, `approved_at`, `status="approved"`, `is_current_baseline=True`), and demotes the prior baseline's `is_current_baseline` flag without deleting or overwriting previous baseline versions.
- **Version Comparison:** Managers can list schedule versions (`GET /api/projects/{project_id}/schedule/uploads`), inspect specific versions (`GET /schedule/versions/{upload_id}`), and diff activities/milestones between two versions (`GET /schedule/versions/compare?base_version_id=...&target_version_id=...`).
- **Historical Lineage:** `ProgressRecord` and `DelayAssessment` rows store `schedule_version_id`, preserving which approved baseline version was active when those records were created.

---

## 8. Progress Approval and Delay Detection

### Core Workflow Rules

- **AI-generated progress is an estimate, not official progress.** Every vision-derived record is created with `source = 'ai_estimate'` and `approval_status = 'pending_approval'`.
- **Manager approval is required before an estimate affects official progress.** Through `POST .../progress/{record_id}/review`, the owning Project Manager sets:
  - `approved` — accepts the AI estimate (creating/marking the authoritative approved snapshot linked to the current baseline version).
  - `corrected` — overrides the percentage with a manager-corrected value (`approved_progress_percentage`), recording `reviewed_by_id` and `reviewed_at`.
  - `rejected` — rejects the AI estimate with notes.
- **Rejected and pending estimates never affect official progress or delay calculations.** Delay evaluation (`_get_latest_progress_record()` in `delay_service.py`) prioritizes `source = 'manual_confirmation'`, then falls back only to AI records whose `approval_status IN ('approved', 'corrected')`, and finally to `Activity.progress` when no approved record exists.
- **Schedule version linkage:** New delay assessments and approved progress snapshots link to the project's currently approved baseline (`is_current_baseline = True AND status = 'approved'`).

### Deterministic Delay Classification

For an activity evaluated on `evaluation_date`:

- **Expected Progress (%)** scales linearly between `planned_start_date` and `planned_end_date` (`0%` before start; `100%` on or after end).
- **Progress Gap (%)** = `expected_progress - actual_progress`.
- **Status & Variance Rules (`delay_service.py`):**

| Condition | Status | `variance_days` |
| --- | --- | --- |
| `actual_progress >= 100.0` | `on_track` | `0` |
| `evaluation_date < planned_start_date` | `not_yet_due` | `0` |
| `evaluation_date > planned_end_date` | `delayed` | `evaluation_date - planned_end_date` |
| `progress_gap > 15.0` | `delayed` | `round((progress_gap / 100) * duration_days)` |
| `5.0 < progress_gap <= 15.0` | `at_risk` | `round((progress_gap / 100) * duration_days)` |
| Otherwise (`progress_gap <= 5.0`) | `on_track` | `0` |

PostgreSQL check constraints on `delay_assessments` enforce `status IN ('on_track', 'at_risk', 'delayed', 'not_yet_due')` and `variance_days >= 0`.

---

## 9. Technology Stack

| Layer | Technologies Used in Repository |
| --- | --- |
| **Frontend** | React `19.0.0`, React Router DOM `7.18.7`, Vite `6.2.0`, JavaScript (ES Modules), custom CSS design tokens & mobile-first responsive CSS |
| **Backend API** | Python 3.10+, FastAPI, Uvicorn, Pydantic Settings (`pydantic-settings`), `python-multipart`, `httpx` |
| **Database & ORM** | PostgreSQL (verified with `pgvector/pgvector:pg18`), `pgvector` extension (`vector(768)`), SQLAlchemy `asyncio` + `asyncpg`, Alembic |
| **Authentication & Security** | `PyJWT` (`HS256`), `pwdlib[argon2]` (Argon2 password hashing), `email-validator` |
| **Media Preprocessing** | `Pillow`, `opencv-python-headless` |
| **AI / Vision / RAG** | Google Gemini API (default `gemini-3.5-flash-lite` for LLM & Vision, `gemini-embedding-001` for 768-dim embeddings) via `httpx`, `pgvector` similarity search |
| **Testing** | `pytest`, `httpx` (`ASGITransport`), `vite build` |

---

## 10. System Architecture

```text
+-------------------------------------------------------------------+
|                     React + Vite Frontend (:5173)                 |
|  - Landing & Auth (/login, /register, /forgot-password)           |
|  - Project Manager & Site Engineer Workspaces (/app/*)            |
|  - Super Admin Console (/admin/*)                                 |
+---------------------------------+---------------------------------+
                                  | HTTP /api proxy -> :8000 (JWT Bearer)
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Backend (:8000)                       |
|  Routes: auth, projects, schedule, evidence, analysis, progress,  |
|          delays, rag, project_chat, admin, health                 |
|  Services: deterministic delay engine, RCC progress aggregation,  |
|            Haversine geofence check, Pillow/OpenCV preprocessor,  |
|            RAG indexer/retriever, Gemini LLM/Vision clients       |
+---------------+-----------------------------------+---------------+
                | SQLAlchemy Async + asyncpg        | Local private storage
                v                                   v
+-------------------------------+       +---------------------------+
| PostgreSQL + pgvector         |       | backend/uploads/          |
| - Relational project/schedule |       | - UUID-named photos/videos|
| - Evidence, Jobs, Results     |       | - Uploaded schedule docs  |
| - Progress, Delays, Audit     |       +---------------------------+
| - rag_documents vector(768)   |
+-------------------------------+
```

---

## 11. Project Directory Structure

```text
Site_Sight_Ai/
├── backend/
│   ├── alembic/
│   │   ├── versions/                  # 17 Alembic migrations (initial schema -> super_admin)
│   │   └── env.py
│   ├── app/
│   │   ├── api/
│   │   │   ├── dependencies.py        # JWT auth & role guards (PM, Engineer, Super Admin)
│   │   │   └── routes/                # 11 FastAPI router modules
│   │   ├── core/
│   │   │   ├── config.py              # Pydantic Settings reading backend/.env
│   │   │   └── security.py            # Argon2 hashing & PyJWT HS256 helpers
│   │   ├── db/
│   │   │   ├── base.py, database.py   # Async SQLAlchemy engine & session factory
│   │   │   ├── bootstrap_admin.py     # Env-driven Super Admin creation/promotion CLI
│   │   │   └── seed_dev_data.py       # Idempotent dev seed script
│   │   ├── models/                    # 17 SQLAlchemy ORM model files
│   │   ├── schemas/                   # Pydantic request/response contracts
│   │   ├── services/                  # Business logic, AI providers, RAG, aggregation
│   │   └── main.py                    # FastAPI app, CORS, router registration
│   ├── tests/                         # 27 Pytest modules (93 collected tests)
│   ├── uploads/                       # Private local upload storage (gitignored)
│   ├── .env.example                   # Environment template (no secrets)
│   ├── alembic.ini
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── assets/                    # Static imagery (site-hero.jpg, evidence-bay.jpg)
│   │   ├── components/
│   │   │   ├── admin/                 # Super Admin dashboard layout, charts, tables, modals
│   │   │   ├── analysis/              # Vision jobs, component results, aggregation views
│   │   │   ├── assistant/             # Manager Project Intelligence Chatbot UI
│   │   │   ├── auth/                  # AuthLayout & RoleRouteGuard
│   │   │   ├── dashboard/             # Project Manager overview dashboard
│   │   │   ├── delays/                # Rule-based delay monitoring & RAG explanation UI
│   │   │   ├── engineer/              # Site Engineer workspace views
│   │   │   ├── evidence/              # Geofenced upload, gallery, review workflow UI
│   │   │   ├── layout/                # AppLayout, Sidebar, Topbar, MobileNav
│   │   │   ├── location/              # SiteLocationMapPicker for project coordinates
│   │   │   ├── progress/              # Progress history, AI review & manual confirm modals
│   │   │   ├── projects/              # Project CRUD, detail, engineer assignment UI
│   │   │   ├── reports/               # Project insight & audit summary views
│   │   │   ├── schedule/              # Activity/milestone forms, schedule upload & versions
│   │   │   └── ui/                    # Reusable Badge, Button, Input, Modal, Panel, Table
│   │   ├── config/                    # appNavigation.js & adminNavigation.js
│   │   ├── context/                   # AuthContext.jsx
│   │   ├── hooks/                     # useAuthSession.js
│   │   ├── pages/                     # LandingPage, Auth pages, WorkspacePages, AdminPages
│   │   ├── services/                  # apiClient.js
│   │   ├── styles/                    # tokens.css & global.css (mobile-first)
│   │   ├── utils/                     # authValidation.js
│   │   └── App.jsx                    # Route definitions and role guards
│   ├── package.json
│   └── vite.config.js
├── docs/                              # Backend completion audit & Phase 8.1 vision design doc
└── README.md
```

---

## 12. Database Design Overview

PostgreSQL stores all domain entities, managed via **17 Alembic migrations** (head revision: `86cbb23739ee`):

| Table | Purpose |
| --- | --- |
| `users` | Accounts with `username`, `email`, Argon2 `password_hash`, and role check (`project_manager`, `site_engineer`, `super_admin`) |
| `projects` | Project metadata, owner (`created_by_id`), `site_latitude`, `site_longitude`, and `geofence_radius_meters` |
| `project_assignments` | Many-to-many link between `projects` and assigned `site_engineer` users |
| `schedule_uploads` | Uploaded schedule files, extracted draft payloads, approval metadata, `version_number`, and `is_current_baseline` |
| `activities` | Planned construction tasks (`planned_start_date`, `planned_end_date`, `progress`, `status`, `schedule_version_id`) |
| `milestones` | Target project dates and completion statuses |
| `evidences` | Photo/video metadata, UUID-based `file_path`, GPS coordinates, `gps_accuracy_meters`, `distance_meters`, `location_verification_status`, and `review_status` |
| `evidence_review_events` | Immutable audit events for manager evidence reviews and activity reassignments |
| `analysis_jobs` | Evidence AI processing jobs (`pending`, `processing`, `completed`, `failed`) with sanitized failure details |
| `analysis_results` | Validated JSON vision output and deterministic progress aggregation diagnostics |
| `progress_records` | Append-only progress history (`ai_estimate` vs `manual_confirmation`, `approval_status`, `approved_progress_percentage`, partial unique index `uq_progress_records_ai_estimate_job`) |
| `progress_updates` | Initial progress update schema entity preserved in model registry |
| `delay_assessments` | Deterministic `status` (`on_track`, `at_risk`, `delayed`, `not_yet_due`), `variance_days >= 0`, `explanation`, and `schedule_version_id` |
| `delay_explanations` | Grounded LLM delay explanation records tied to `delay_assessments` |
| `rag_documents` | Project-scoped text documents with `pgvector` `vector(768)` embeddings |
| `project_chat_conversations` & `project_chat_messages` | Manager-only Project Assistant threads, messages, and retrieved source citations |

---

## 13. API Documentation

Interactive OpenAPI documentation is served automatically when the backend is running:

- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

### API Resource Groups

| Resource Group | Prefix / Routes | Primary Capabilities |
| --- | --- | --- |
| **Health** | `/health` | Service liveness check |
| **Authentication** | `/api/auth` | `POST /register`, `POST /login`, `GET /me` |
| **Projects & Assignments** | `/api/projects` | Owned & assigned project CRUD, site engineer listing, engineer assignment/removal, site GPS & geofence configuration (`/location`) |
| **Schedule & Versioning** | `/api/projects/{project_id}` | Activity & milestone CRUD, `/schedule/comparison`, `/schedule/upload` (PDF/XLSX/CSV), `/schedule/uploads`, `/schedule/versions/{upload_id}`, `/schedule/versions/compare`, draft patch, approve, reject |
| **Evidence & Review** | `/api/projects/{project_id}/evidence` | Geofenced upload, listing, metadata, authenticated file download, uploader delete, manager `/review`, `/reassign-activity`, `/reviews` history |
| **AI Analysis** | `/api/projects/{project_id}` | Trigger/execute evidence analysis (`/evidence/{evidence_id}/analysis`), list/get `/analysis-jobs`, list/get `/analysis-results`, and `/progress-aggregation` diagnostics |
| **Progress Tracking** | `/api/projects/{project_id}/activities/{activity_id}/progress` | Manual confirmation (`/confirm`), AI estimate review (`/{record_id}/review`), progress history list, and `/latest` authoritative record |
| **Delay Detection & Explanations** | `/api/projects/{project_id}` | Single-activity `/activities/{activity_id}/delay-assessment`, batch `/delay-assessments/evaluate`, list assessments, latest per activity, generate/view RAG `/delay-assessments/{assessment_id}/explanation` |
| **RAG Sync** | `/api/projects/{project_id}/rag` | Manual project index synchronization (`POST /synchronize`) |
| **Project Intelligence Chat** | `/api/projects/{project_id}/chat` | Create/list conversations, fetch conversation history, send messages (`POST /conversations/{conversation_id}/messages`) |
| **Super Admin** | `/api/admin` | Platform-wide `overview`, `users`, `projects`, `projects/{id}`, `schedules`, `evidence`, `evidence/{id}/download`, `analyses`, `progress`, `delays`, `activity-logs` |

---

## 14. Installation and Setup

The commands below are written for **Windows PowerShell**.

### Prerequisites

- **Python** 3.10+ (verified with Python 3.13)
- **Node.js** 18+ and **npm**
- **PostgreSQL** with the **`pgvector`** extension installed (or **Docker Desktop** running the `pgvector/pgvector:pg18` image)

### 1. Clone the Repository

```powershell
git clone <repository-url>
cd Site_Sight_Ai
```

### 2. Start PostgreSQL with `pgvector` (Docker)

If you do not have a local PostgreSQL instance with `pgvector` installed, start a container using `pgvector/pgvector:pg18` (replace placeholders before running):

```powershell
docker run -d `
  --name sitesightai-postgres `
  -e POSTGRES_DB=sitesightai `
  -e POSTGRES_USER=sitesightai `
  -e POSTGRES_PASSWORD=replace_with_dev_db_password `
  -p 5433:5432 `
  -v sitesightai_pgdata:/var/lib/postgresql `
  pgvector/pgvector:pg18
```

Ensure the `vector` extension is enabled in the target database (Alembic migrations also require `pgvector` support):

```powershell
docker exec -it sitesightai-postgres psql -U sitesightai -d sitesightai -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

### 3. Configure and Install the Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` with your PostgreSQL `DATABASE_URL` (matching your host/port/user/database), a strong `JWT_SECRET_KEY` (minimum 16 characters), and an optional `GEMINI_API_KEY`.

### 4. Run Database Migrations

From inside `backend/` with `.venv` activated:

```powershell
alembic upgrade head
```

Verify current revision:

```powershell
alembic current
```

### 5. Optional: Create a Super Admin Account

`super_admin` accounts cannot be created via public registration. Use the environment-driven bootstrap utility from inside `backend/`:

```powershell
$env:SITESIGHT_ADMIN_EMAIL="admin@example.com"
$env:SITESIGHT_ADMIN_PASSWORD="replace_with_strong_password"
$env:SITESIGHT_ADMIN_USERNAME="platform_admin"
python -m app.db.bootstrap_admin
```

Clear the temporary session variables afterward if desired (`Remove-Item Env:SITESIGHT_ADMIN_*`).

### 6. Install Frontend Dependencies

From the repository root:

```powershell
cd frontend
npm install
```

---

## 15. Environment Variables

All backend configuration is loaded from `backend/.env` via `app/core/config.py` (using `backend/.env.example` as the template). **Never commit `.env` or real secrets.**

| Variable | Required | Default in `.env.example` / `config.py` | Description |
| --- | --- | --- | --- |
| `APP_NAME` | No | `SiteSightAI Backend` | FastAPI application title |
| `APP_VERSION` | No | `0.1.0` | Application version |
| `DEBUG` | No | `true` | Debug mode flag |
| `DATABASE_URL` | Yes | `postgresql+asyncpg://username:password@localhost:5432/database_name` | Async PostgreSQL connection string (`asyncpg`) |
| `JWT_SECRET_KEY` | **Yes** | *(required, >= 16 chars)* | Secret key used to sign JWT access tokens |
| `JWT_ALGORITHM` | No | `HS256` | JWT signing algorithm |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` | Access token lifetime in minutes |
| `LLM_PROVIDER` | No | `gemini` | Text LLM provider (`gemini`, `mock`, `disabled`) |
| `GEMINI_API_KEY` | Optional | *(empty)* | Google Gemini API key (app starts without it; AI calls fail safely or use placeholder/disabled behavior when absent) |
| `LLM_MODEL` | No | `gemini-3.5-flash-lite` | Default Gemini text model for RAG explanations, schedule extraction, and chat |
| `EMBEDDING_MODEL` | No | `gemini-embedding-001` | Embedding model for `rag_documents` |
| `EMBEDDING_DIMENSION` | No | `768` | Vector column dimension (`128`–`3072`) |
| `LLM_TIMEOUT_SECONDS` | No | `15` | Timeout for text LLM/embedding calls |
| `VISION_PROVIDER` | No | `gemini` | Vision provider (`gemini`, `mock`, `disabled`) |
| `VISION_MODEL` | No | `gemini-3.5-flash-lite` | Gemini model used for visual construction inspection |
| `VISION_TIMEOUT_SECONDS` | No | `30` | Timeout for vision API requests |
| `UPLOAD_DIR` | No | `backend/uploads` | Local directory for uploaded evidence and schedule files |
| `MAX_PHOTO_SIZE_MB` | No | `10` | Maximum allowed photo upload size (MB) |
| `MAX_VIDEO_SIZE_MB` | No | `50` | Maximum allowed video upload size (MB) |
| `MAX_GPS_ACCURACY_METERS` | No | `100.0` | Maximum reported GPS accuracy allowed for geofence verification |
| `CORS_ALLOW_ORIGINS` | No | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed CORS origins |

`frontend/vite.config.js` proxies `/api` requests automatically to `http://127.0.0.1:8000` during local development, so no separate frontend `.env` is required for local runs.

---

## 16. Running the Application

Open two PowerShell terminals:

**Terminal 1 — Backend API (`http://127.0.0.1:8000`):**

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

**Terminal 2 — Frontend Dev Server (`http://localhost:5173`):**

```powershell
cd frontend
npm run dev
```

For a production frontend build check:

```powershell
cd frontend
npm run build
```

---

## 17. Demo Accounts and Seed Data

For local development and demonstration only, `backend/app/db/seed_dev_data.py` provides an idempotent seed script that verifies `DATABASE_URL` points to a local non-production database, downloads/stores royalty-free Wikimedia Commons construction media into `backend/uploads/seed/media/`, and populates three Indian construction projects:

1. **Narmada Greens Residency - Tower A** (Vijay Nagar Sector B, Indore, Madhya Pradesh)
2. **Arera Commerce Plaza** (MP Nagar Zone II, Bhopal, Madhya Pradesh)
3. **Mahakal Ring Road Widening - Package II** (Dewas Road Stretch, Ujjain, Madhya Pradesh)

Run the seed script from inside `backend/` after `alembic upgrade head`:

```powershell
.\.venv\Scripts\Activate.ps1
python -m app.db.seed_dev_data
```

### Seeded Demo Accounts (Development Only)

| Role | Name / Username | Email | Password (in `seed_dev_data.py`) | Scope |
| --- | --- | --- | --- | --- |
| Project Manager | Rajesh Verma (`rajesh.verma`) | `rajesh.verma@sitesight.dev` | `SiteSightDev#2026` | Owns all 3 seeded projects |
| Site Engineer | Amit Sharma (`amit.sharma`) | `amit.sharma@sitesight.dev` | `SiteSightDev#2026` | Assigned to all 3 seeded projects |

> **Warning:** Demo accounts and the development password above exist strictly for local demonstration via `seed_dev_data.py`. Do not run `seed_dev_data.py` in production environments.

---

## 18. Testing

The repository includes **27 Pytest modules** (`93` collected test cases across auth, projects, schedule management & upload versioning, evidence upload, geofence verification, media preprocessing, AI providers, vision pipeline, progress aggregation & uniqueness, delay detection, RAG models/services/sync, project chat, dev seed verification, and Super Admin permissions).

### Run Backend Tests

Ensure your PostgreSQL test/dev database configured in `backend/.env` is running and migrated (`alembic upgrade head`), then run from `backend/`:

```powershell
.\.venv\Scripts\Activate.ps1
pytest -q
```

Example targeted test suites:

```powershell
pytest tests/test_database.py -q
pytest tests/test_auth_login.py tests/test_auth_register.py tests/test_super_admin.py -q
pytest tests/test_schedule_upload.py tests/test_progress_aggregation.py tests/test_delay_detection.py -q
```

### Verify Frontend Production Build

From `frontend/`:

```powershell
npm run build
```

---

## 19. Security Considerations

- **Password & Token Security:** Passwords are hashed with Argon2 (`pwdlib`); JWT signing requires a configured `JWT_SECRET_KEY` (>= 16 characters) loaded from environment variables with configurable expiration (`HS256`).
- **Role & Ownership Enforcement:** Every workspace endpoint validates JWT identity, user role, project ownership (`project.created_by_id`), or engineer assignment (`project_assignments`) on the backend. Engineers can access only their own uploaded evidence.
- **Super Admin Isolation:** `super_admin` cannot be self-assigned during public registration (`422` validation failure) and is rejected (`403`) on manager/engineer workspace routes, while `/api/admin/*` routes enforce `require_super_admin`.
- **Safe File Handling:** Uploaded photos, videos, and schedule documents are validated for extension, MIME type, and file size, written under UUID-generated paths inside `UPLOAD_DIR` (outside web root), and served through authenticated endpoints with `is_relative_to()` path-traversal checks.
- **No Client Secret Exposure:** `GEMINI_API_KEY` is wrapped in `SecretStr` on the backend and is never sent to the browser or returned in API error payloads.

---

## 20. Limitations

- **Geofence Verification Scope:** GPS coordinates come from the browser Geolocation API (`latitude`, `longitude`, `gps_accuracy_meters`) and verify distance/accuracy consistency against configured site coordinates (`verified`, `outside_geofence`, `unverified`). Client-submitted GPS coordinates can still be spoofed on compromised devices; geofencing does not prove physical presence on its own.
- **Forgot Password Flow:** `frontend/src/pages/auth/ForgotPasswordPage.jsx` is a UI-only confirmation preview; no backend password-reset token or email delivery service is implemented.
- **Audit Log Coverage:** The Super Admin **Activity Logs** tab surfaces real immutable records from `evidence_review_events` (manager evidence review and activity reassignment actions). There is currently no separate platform-wide audit table capturing logins, project mutations, or schedule edits.
- **AI Provider Dependency:** Live vision inspection, AI schedule extraction, vector embeddings, RAG explanations, and Project Assistant responses require a valid `GEMINI_API_KEY` and external API quota. Without a key, vision jobs return placeholder results and LLM/RAG endpoints return safe unavailable errors.
- **Local Media Storage:** Evidence files and uploaded schedule files are stored on local disk (`backend/uploads/`) rather than object storage (such as S3 or GCS), which assumes single-host storage unless adapted.

---

## 21. Future Scope

- Cloud object storage integration (e.g., S3-compatible buckets) with signed URLs for scalable multi-instance media hosting.
- Dedicated platform-wide audit logging table covering authentication events, project mutations, schedule approvals, and progress reviews.
- Transactional email service integration for password reset and project assignment notifications.
- Asynchronous worker queue for heavy video preprocessing and vision batch jobs.
- Multi-date visual progress comparison reports across inspection intervals.

---

## 22. Contributors

- **Kushagra Saini**
